"""Teacher accounts. Only the administrator creates them, chooses the subjects each one may mark,
and changes their login details. A subject teacher can do nothing else."""
import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from database import get_db
from students import make_password, show_slips
from utils import login_required

bp = Blueprint("teachers", __name__)


def chosen_subjects():
    return sorted({int(i) for i in request.form.getlist("subjects") if i.isdigit()})


def tidy(name):
    return re.sub(r"\s+", " ", name or "").strip()


@bp.route("/teacher/teachers")
@login_required("admin")
def teachers():
    conn = get_db()
    rows = conn.execute("""
        SELECT u.id, u.username, u.full_name,
          (SELECT GROUP_CONCAT(s.name, ', ') FROM teacher_subjects ts
           JOIN subjects s ON s.id = ts.subject_id WHERE ts.user_id = u.id) AS subjects
        FROM users u WHERE u.role = 'teacher' AND u.is_admin = 0
        ORDER BY u.full_name, u.username""").fetchall()
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name COLLATE NOCASE").fetchall()
    conn.close()
    return render_template("teachers.html", teachers=rows, subjects=subjects)


@bp.route("/teacher/teachers/add", methods=["POST"])
@login_required("admin")
def add_teacher():
    full_name = tidy(request.form.get("full_name"))
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    ids = chosen_subjects()
    if not full_name or not username:
        flash("Type the teacher's name and a username.")
        return redirect(url_for("teachers.teachers"))
    if not ids:
        flash("Choose at least one subject for this teacher.")
        return redirect(url_for("teachers.teachers"))
    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        conn.close()
        flash(f"The username {username} is already used. Choose another one.")
        return redirect(url_for("teachers.teachers"))
    new_password = password or make_password()
    uid = conn.execute("""INSERT INTO users(username, password, full_name, class_name, role, is_admin)
                          VALUES (?,?,?,'','teacher',0)""",
                       (username, generate_password_hash(new_password), full_name)).lastrowid
    for sid in ids:
        conn.execute("INSERT OR IGNORE INTO teacher_subjects(user_id, subject_id) VALUES (?,?)", (uid, sid))
    conn.commit()
    conn.close()
    if not password:             # random password: show a slip, it cannot be shown again
        return show_slips([{"username": username, "full_name": full_name, "class_name": "",
                            "password": new_password}],
                          back_url=url_for("teachers.teachers"), back_label="Back to teachers")
    flash(f"Teacher {full_name} added.")
    return redirect(url_for("teachers.teachers"))


@bp.route("/teacher/teachers/<int:uid>/edit", methods=["GET", "POST"])
@login_required("admin")
def edit_teacher(uid):
    conn = get_db()
    t = conn.execute("SELECT * FROM users WHERE id=? AND role='teacher' AND is_admin=0", (uid,)).fetchone()
    if not t:
        conn.close()
        flash("That teacher no longer exists.")
        return redirect(url_for("teachers.teachers"))
    mine = {r[0] for r in conn.execute("SELECT subject_id FROM teacher_subjects WHERE user_id=?", (uid,))}
    if request.method == "POST":
        full_name = tidy(request.form.get("full_name"))
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        action = request.form.get("action", "save")
        ids = chosen_subjects()
        taken = conn.execute("SELECT 1 FROM users WHERE username=? AND id != ?", (username, uid)).fetchone()
        if not full_name or not username:
            flash("The name and the username cannot be empty.")
        elif not ids:
            flash("Choose at least one subject for this teacher.")
        elif taken:
            flash(f"The username {username} is already used by someone else.")
        else:
            conn.execute("UPDATE users SET full_name=?, username=? WHERE id=?", (full_name, username, uid))
            conn.execute("DELETE FROM teacher_subjects WHERE user_id=?", (uid,))
            for sid in ids:
                conn.execute("INSERT OR IGNORE INTO teacher_subjects(user_id, subject_id) VALUES (?,?)", (uid, sid))
            new_password = make_password() if action == "random" else password
            if new_password:
                conn.execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(new_password), uid))
            conn.commit()
            conn.close()
            if action == "random":
                return show_slips([{"username": username, "full_name": full_name, "class_name": "",
                                    "password": new_password}],
                                  back_url=url_for("teachers.teachers"), back_label="Back to teachers")
            flash("Teacher saved." + (" The password was changed." if password else ""))
            return redirect(url_for("teachers.teachers"))
        t = {**dict(t), "full_name": full_name, "username": username}
        mine = set(ids)
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name COLLATE NOCASE").fetchall()
    conn.close()
    return render_template("teacher_edit.html", t=t, subjects=subjects, mine=mine)


@bp.route("/teacher/teachers/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def delete_teacher(uid):
    conn = get_db()
    t = conn.execute("SELECT full_name FROM users WHERE id=? AND role='teacher' AND is_admin=0", (uid,)).fetchone()
    if t:
        conn.execute("DELETE FROM teacher_subjects WHERE user_id=?", (uid,))
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        conn.commit()
        flash(f"{t['full_name']} was removed. Marks already given are kept.")
    conn.close()
    return redirect(url_for("teachers.teachers"))
