"""Subjects: the admin adds, renames and removes subjects (for example when the ministry adds one)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from database import get_db
from utils import clean_subject, find_subject, login_required

bp = Blueprint("subjects", __name__)


@bp.route("/teacher/subjects")
@login_required("admin")
def subjects():
    conn = get_db()
    rows = conn.execute("""
        SELECT s.id, s.name,
          (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.qtype = 'objective') AS obj_count,
          (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.qtype = 'theory') AS theory_count,
          (SELECT COUNT(*) FROM exams e WHERE e.subject_id = s.id) AS exam_count
        FROM subjects s ORDER BY s.name COLLATE NOCASE""").fetchall()
    conn.close()
    return render_template("subjects.html", subjects=rows)


@bp.route("/teacher/subjects/add", methods=["POST"])
@login_required("admin")
def add_subjects():
    """Add one or several subjects (one name per line)."""
    names = [clean_subject(n) for n in request.form.get("names", "").splitlines()]
    names = [n for n in names if n]
    if not names:
        flash("Type the name of the subject first.")
        return redirect(url_for("subjects.subjects"))
    conn = get_db()
    added, existing = [], []
    for name in names[:50]:
        if find_subject(conn, name):
            existing.append(name)
            continue
        conn.execute("INSERT INTO subjects(name) VALUES (?)", (name,))
        added.append(name)
    conn.commit()
    conn.close()
    msg = []
    if added:
        msg.append("Added: " + ", ".join(added) + ". Now upload its questions from the dashboard.")
    if existing:
        msg.append("Already in the list: " + ", ".join(existing) + ".")
    flash(" ".join(msg))
    return redirect(url_for("subjects.subjects"))


@bp.route("/teacher/subjects/<int:sid>/rename", methods=["POST"])
@login_required("admin")
def rename_subject(sid):
    name = clean_subject(request.form.get("name", ""))
    conn = get_db()
    clash = find_subject(conn, name) if name else None
    if not name:
        flash("The subject name cannot be empty.")
    elif clash and clash["id"] != sid:
        flash(f"There is already a subject called {clash['name']}.")
    else:
        conn.execute("UPDATE subjects SET name=? WHERE id=?", (name, sid))
        conn.commit()
        flash("Subject renamed. Old exam titles keep the name they were created with.")
    conn.close()
    return redirect(url_for("subjects.subjects"))


@bp.route("/teacher/subjects/<int:sid>/delete", methods=["POST"])
@login_required("admin")
def delete_subject(sid):
    """Only an unused subject can be removed, so no questions or results are lost by accident."""
    conn = get_db()
    s = conn.execute("SELECT * FROM subjects WHERE id=?", (sid,)).fetchone()
    if not s:
        flash("That subject no longer exists.")
    else:
        n_q = conn.execute("SELECT COUNT(*) FROM questions WHERE subject_id=?", (sid,)).fetchone()[0]
        n_e = conn.execute("SELECT COUNT(*) FROM exams WHERE subject_id=?", (sid,)).fetchone()[0]
        if n_q or n_e:
            flash(f"{s['name']} still has {n_q} question(s) and {n_e} exam(s). "
                  "Delete its questions (Questions page) and its exams (Exams page) first.")
        else:
            conn.execute("DELETE FROM teacher_subjects WHERE subject_id=?", (sid,))
            conn.execute("DELETE FROM subjects WHERE id=?", (sid,))
            conn.commit()
            flash(f"{s['name']} was removed.")
    conn.close()
    return redirect(url_for("subjects.subjects"))
