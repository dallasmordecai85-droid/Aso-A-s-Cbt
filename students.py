"""Student accounts (with their class), login slips and password resets."""
import io
import json
import re
import secrets
import os
import uuid

import pandas as pd
from flask import (Blueprint, flash, redirect, render_template, request,
                   send_file, send_from_directory, url_for, abort, session)
from werkzeug.security import generate_password_hash

from database import get_db
from paths import DATA_DIR
from werkzeug.utils import secure_filename
from PIL import Image
from utils import class_where, clean_class, local_ip, login_required, now, read_table

bp = Blueprint("students", __name__)

PHOTO_DIR = os.path.join(DATA_DIR, "student_photos")
PHOTO_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
os.makedirs(PHOTO_DIR, exist_ok=True)

def valid_photo(filename):
    return bool(filename and "." in filename and filename.rsplit(".", 1)[1].lower() in PHOTO_EXTENSIONS)


@bp.route("/teacher/students")
@login_required("admin")
def students():
    class_name = clean_class(request.args.get("cls", ""))
    conn = get_db()
    sql = "SELECT * FROM users WHERE role='student'"
    args = []
    frag, extra = class_where(class_name)
    sql += frag
    args += extra
    rows = conn.execute(sql + " ORDER BY class_name, full_name, username", args).fetchall()
    classes = [r[0] for r in conn.execute(
        "SELECT DISTINCT class_name FROM users WHERE role='student' AND class_name != '' ORDER BY class_name")]
    conn.close()
    return render_template("students.html", students=rows, classes=classes,
                           class_name=class_name)


def add_student(conn, username, full_name, password, class_name=""):
    username = username.strip()
    if not username:
        return False
    try:
        conn.execute(
            "INSERT INTO users(username, password, full_name, class_name, role) VALUES (?,?,?,?,'student')",
            (username, generate_password_hash(password or username),
             full_name.strip() or username, clean_class(class_name)))
        return True
    except Exception:
        return False


@bp.route("/teacher/students/add", methods=["POST"])
@login_required("admin")
def add_one_student():
    conn = get_db()
    ok = add_student(conn, request.form["username"], request.form.get("full_name", ""),
                     request.form.get("password", ""), request.form.get("class_name", ""))
    conn.commit()
    conn.close()
    flash("Student added." if ok else "Could not add student (username may already exist).")
    return redirect(url_for("students.students"))


@bp.route("/teacher/students/upload", methods=["POST"])
@login_required("admin")
def upload_students():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a file first.")
        return redirect(url_for("students.students"))
    try:
        df = read_table(f)
    except Exception as e:
        flash(f"Could not read the file: {e}")
        return redirect(url_for("students.students"))
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "username" not in df.columns:
        flash("The file needs a 'username' column (optional: full_name, password, class).")
        return redirect(url_for("students.students"))
    default_class = clean_class(request.form.get("class_name", ""))
    conn = get_db()
    added = 0
    for _, r in df.iterrows():
        row_class = clean_class(r.get("class", "")) or default_class
        if add_student(conn, r["username"], r.get("full_name", ""), r.get("password", ""), row_class):
            added += 1
    conn.commit()
    conn.close()
    flash(f"{added} student(s) added. Rows with existing usernames were skipped.")
    return redirect(url_for("students.students"))


@bp.route("/teacher/students/<int:uid>/password", methods=["POST"])
@login_required("admin")
def reset_password(uid):
    pw = request.form.get("password", "").strip()
    if pw:
        conn = get_db()
        conn.execute("UPDATE users SET password=? WHERE id=? AND role='student'",
                     (generate_password_hash(pw), uid))
        conn.commit()
        conn.close()
        flash("Password updated.")
    return redirect(request.referrer or url_for("students.students"))


@bp.route("/teacher/students/<int:uid>/edit", methods=["GET", "POST"])
@login_required("admin")
def edit_student(uid):
    """Change a student's name, username, class and password in one place."""
    conn = get_db()
    st = conn.execute("SELECT * FROM users WHERE id=? AND role='student'", (uid,)).fetchone()
    if not st:
        conn.close()
        flash("That student no longer exists.")
        return redirect(url_for("students.students"))
    if request.method == "POST":
        full_name = re.sub(r"\s+", " ", request.form.get("full_name", "")).strip()
        username = request.form.get("username", "").strip()
        class_name = clean_class(request.form.get("class_name", ""))
        password = request.form.get("password", "").strip()
        action = request.form.get("action", "save")
        taken = conn.execute("SELECT 1 FROM users WHERE username=? AND id != ?",
                             (username, uid)).fetchone()
        if not username or not full_name:
            flash("The name and the username cannot be empty.")
        elif taken:
            flash(f"The username {username} is already used by another student.")
        else:
            conn.execute("UPDATE users SET full_name=?, username=?, class_name=? WHERE id=?",
                         (full_name, username, class_name, uid))
            photo = request.files.get("photo")
            if photo and photo.filename:
                if not valid_photo(photo.filename):
                    flash("Photo must be JPG, JPEG, PNG or WEBP.")
                    conn.close()
                    return redirect(url_for("students.edit_student", uid=uid))
                photo.stream.seek(0, os.SEEK_END)
                size = photo.stream.tell()
                photo.stream.seek(0)
                if size > 5 * 1024 * 1024:
                    flash("Student photo must be 5 MB or smaller.")
                    conn.close()
                    return redirect(url_for("students.edit_student", uid=uid))
                try:
                    image_check = Image.open(photo.stream)
                    image_check.verify()
                    photo.stream.seek(0)
                except Exception:
                    flash("That file is not a valid image. Please choose a JPG, PNG or WEBP photo.")
                    conn.close()
                    return redirect(url_for("students.edit_student", uid=uid))
                ext = photo.filename.rsplit(".", 1)[1].lower()
                new_photo = f"student_{uid}_{uuid.uuid4().hex}.{ext}"
                photo.save(os.path.join(PHOTO_DIR, secure_filename(new_photo)))
                conn.execute("UPDATE users SET photo_path=? WHERE id=?", (new_photo, uid))
            new_password = None
            if action == "random":
                new_password = make_password()
            elif password:
                new_password = password
            if new_password:
                conn.execute("UPDATE users SET password=? WHERE id=?",
                             (generate_password_hash(new_password), uid))
            conn.commit()
            conn.close()
            if action == "random":
                return show_slips([{"username": username, "full_name": full_name,
                                    "class_name": class_name, "password": new_password}])
            flash("Student saved." + (" The password was changed." if password else ""))
            return redirect(url_for("students.students"))
        st = {**dict(st), "full_name": full_name, "username": username, "class_name": class_name}
    conn.close()
    return render_template("student_edit.html", s=st)


@bp.route("/teacher/students/<int:uid>/class", methods=["POST"])
@login_required("admin")
def set_class(uid):
    conn = get_db()
    conn.execute("UPDATE users SET class_name=? WHERE id=? AND role='student'",
                 (clean_class(request.form.get("class_name", "")), uid))
    conn.commit()
    conn.close()
    flash("Class updated.")
    return redirect(request.referrer or url_for("students.students"))


@bp.route("/teacher/students/set_class_bulk", methods=["POST"])
@login_required("admin")
def set_class_bulk():
    """Give one class to every student who has no class yet."""
    class_name = clean_class(request.form.get("class_name", ""))
    if not class_name:
        flash("Type the class first.")
        return redirect(url_for("students.students"))
    conn = get_db()
    cur = conn.execute("UPDATE users SET class_name=? WHERE role='student' AND class_name=''",
                       (class_name,))
    conn.commit()
    conn.close()
    flash(f"{cur.rowcount} student(s) without a class were placed in {class_name}.")
    return redirect(url_for("students.students"))


def remove_students(conn, ids):
    """Remove students together with their attempts and answers."""
    removed = 0
    for uid in ids:
        if not conn.execute("SELECT 1 FROM users WHERE id=? AND role='student'", (uid,)).fetchone():
            continue
        conn.execute("DELETE FROM answers WHERE attempt_id IN (SELECT id FROM attempts WHERE user_id=?)", (uid,))
        conn.execute("DELETE FROM attempts WHERE user_id=?", (uid,))
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        removed += 1
    conn.commit()
    return removed


@bp.route("/teacher/students/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def delete_student(uid):
    conn = get_db()
    n = remove_students(conn, [uid])
    conn.close()
    flash("Student removed." if n else "That student no longer exists.")
    return redirect(request.referrer or url_for("students.students"))


@bp.route("/teacher/students/delete_selected", methods=["POST"])
@login_required("admin")
def delete_selected_students():
    ids = [int(i) for i in request.form.getlist("ids") if i.isdigit()]
    if not ids:
        flash("Tick the students you want to remove first.")
        return redirect(request.referrer or url_for("students.students"))
    conn = get_db()
    n = remove_students(conn, ids)
    conn.close()
    flash(f"{n} student(s) removed.")
    return redirect(request.referrer or url_for("students.students"))


@bp.route("/teacher/students/delete_class", methods=["POST"])
@login_required("admin")
def delete_class():
    """Remove every student of one class (for example students who have left)."""
    class_name = clean_class(request.form.get("cls", ""))
    if not class_name:
        flash("Choose a class first.")
        return redirect(url_for("students.students"))
    conn = get_db()
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM users WHERE role='student' AND class_name=?", (class_name,))]
    n = remove_students(conn, ids)
    conn.close()
    flash(f"{n} student(s) of {class_name} removed.")
    return redirect(url_for("students.students"))


# ---------------------------------------------------------- login slips
PASSWORD_CHARS = "abcdefghjkmnpqrstuvwxyz23456789"   # no look-alike characters (0/o, 1/l/i)


def make_password(length=6):
    return "".join(secrets.choice(PASSWORD_CHARS) for _ in range(length))


def show_slips(credentials, back_url=None, back_label="Back to students"):
    return render_template("slips.html", credentials=credentials,
                           back_url=back_url or url_for("students.students"), back_label=back_label,
                           address=f"http://{local_ip()}:5000",
                           data=json.dumps(credentials))


NAME_COLUMNS = ["full_name", "full name", "fullname", "name", "names", "student",
                "student name", "student_name"]


@bp.route("/teacher/students/generate", methods=["POST"])
@login_required("admin")
def generate_students():
    """Create students from typed names and/or a names file (Excel/CSV), with
    automatic usernames and random passwords, then show login slips."""
    prefix = re.sub(r"[^A-Za-z0-9]", "", request.form.get("prefix", ""))      # empty = use the class
    default_class = clean_class(request.form.get("class_name", ""))
    entries = [(re.sub(r"\s+", " ", n).strip(), default_class)
               for n in request.form.get("names", "").splitlines() if n.strip()]

    f = request.files.get("file")
    if f and f.filename:
        try:
            df = read_table(f)
        except Exception as e:
            flash(f"Could not read the file: {e}")
            return redirect(url_for("students.students"))
        df.columns = [str(c).strip().lower() for c in df.columns]
        if len(df.columns) == 0:
            flash("The file is empty.")
            return redirect(url_for("students.students"))
        name_col = next((c for c in NAME_COLUMNS if c in df.columns), df.columns[0])
        class_col = next((c for c in ("class", "class_name") if c in df.columns), None)
        for _, r in df.iterrows():
            name = re.sub(r"\s+", " ", str(r[name_col])).strip()
            row_class = clean_class(r[class_col]) if class_col else ""
            entries.append((name, row_class or default_class))

    if not entries:
        flash("Type some names or choose a names file first.")
        return redirect(url_for("students.students"))

    conn = get_db()
    existing = {((r["full_name"] or "").strip().lower(), r["class_name"] or "")
                for r in conn.execute("SELECT full_name, class_name FROM users WHERE role='student'")}
    counters = {}

    def next_username(user_prefix):
        """SS3001, SS3002 ... (or KOK001 ... when a prefix was typed), numbered separately for each prefix."""
        if user_prefix not in counters:
            top = 0
            for row in conn.execute("SELECT username FROM users WHERE username LIKE ?", (user_prefix + "%",)):
                mt = re.fullmatch(re.escape(user_prefix) + r"(\d+)", row["username"])
                if mt:
                    top = max(top, int(mt.group(1)))
            counters[user_prefix] = top
        counters[user_prefix] += 1
        return f"{user_prefix}{counters[user_prefix]:03d}"

    credentials, skipped, no_class = [], 0, 0
    for name, class_name in entries[:1000]:
        if not name:
            continue
        if not class_name:
            no_class += 1
            continue
        key = (name.lower(), class_name)
        if key in existing:          # already on the list for that class
            skipped += 1
            continue
        existing.add(key)
        username = next_username(prefix or re.sub(r"[^A-Za-z0-9]", "", class_name))
        password = make_password()
        conn.execute(
            "INSERT INTO users(username, password, full_name, class_name, role) VALUES (?,?,?,?,'student')",
            (username, generate_password_hash(password), name, class_name))
        credentials.append({"username": username, "full_name": name,
                            "class_name": class_name, "password": password})
    conn.commit()
    conn.close()

    notes = []
    if skipped:
        notes.append(f"{skipped} name(s) skipped because that student is already in the class.")
    if no_class:
        notes.append(f"{no_class} name(s) skipped because no class was given (add a class column or type the class).")
    if notes:
        flash(" ".join(notes))
    if not credentials:
        flash("No new students were created.")
        return redirect(url_for("students.students"))
    return show_slips(credentials)


@bp.route("/teacher/students/regenerate", methods=["POST"])
@login_required("admin")
def regenerate_passwords():
    """New random passwords for all students (or only one class), then show login slips."""
    class_name = clean_class(request.form.get("class_name", ""))
    conn = get_db()
    sql = "SELECT id, username, full_name, class_name FROM users WHERE role='student'"
    args = []
    frag, extra = class_where(class_name)
    sql += frag
    args += extra
    rows = conn.execute(sql + " ORDER BY class_name, full_name, username", args).fetchall()
    if not rows:
        conn.close()
        flash("There are no students to update.")
        return redirect(url_for("students.students"))
    credentials = []
    for r in rows:
        password = make_password()
        conn.execute("UPDATE users SET password=? WHERE id=?",
                     (generate_password_hash(password), r["id"]))
        credentials.append({"username": r["username"], "full_name": r["full_name"] or "",
                            "class_name": r["class_name"] or "", "password": password})
    conn.commit()
    conn.close()
    return show_slips(credentials)


@bp.route("/teacher/students/credentials.xlsx", methods=["POST"])
@login_required("admin")
def download_credentials():
    """Excel copy of the login slips (passwords are only known right after generating)."""
    try:
        credentials = json.loads(request.form.get("data", "[]"))
    except ValueError:
        credentials = []
    df = pd.DataFrame(credentials, columns=["username", "full_name", "class_name", "password"])
    df.columns = ["Username", "Full Name", "Class", "Password"]
    out = io.BytesIO()
    df.to_excel(out, index=False, sheet_name="Logins")
    out.seek(0)
    return send_file(out, as_attachment=True,
                     download_name=f"student_logins_{now().strftime('%Y%m%d_%H%M')}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/student/photo/<int:uid>")
@login_required()
def student_photo(uid):
    """Serve a student's profile/passport photo only to the student or staff logged in."""
    conn = get_db()
    st = conn.execute("SELECT photo_path FROM users WHERE id=? AND role='student'", (uid,)).fetchone()
    conn.close()
    if not st or not st["photo_path"]:
        abort(404)
    # Student may view only their own photo; teachers/admin may view student identity photos.
    if session.get("role") == "student" and session.get("user_id") != uid:
        abort(403)
    return send_from_directory(PHOTO_DIR, st["photo_path"], max_age=0)
