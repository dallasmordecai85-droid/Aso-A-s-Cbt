"""Pre-exam study notes authored by administrators and subject teachers, with secure attachments."""
import os
import uuid
from flask import Blueprint, flash, redirect, render_template, request, session, url_for, abort, send_from_directory
from werkzeug.utils import secure_filename
from database import get_db
from paths import DATA_DIR
from utils import login_required, clean_class, teacher_subjects, now_str

bp = Blueprint("notes", __name__)
NOTE_UPLOAD_DIR = os.path.join(DATA_DIR, "note_uploads")
os.makedirs(NOTE_UPLOAD_DIR, exist_ok=True)
ALLOWED_EXT = {"pdf", "doc", "docx", "ppt", "pptx", "txt", "jpg", "jpeg", "png", "webp"}
MAX_NOTE_FILE = 15 * 1024 * 1024

def allowed_file(file):
    return bool(file and file.filename and "." in file.filename and file.filename.rsplit(".",1)[1].lower() in ALLOWED_EXT)

@bp.route("/teacher/notes", methods=["GET", "POST"])
@login_required("teacher")
def manage_notes():
    conn = get_db()
    allowed = teacher_subjects(conn)
    subjects = conn.execute("SELECT id,name FROM subjects ORDER BY name COLLATE NOCASE").fetchall()
    if allowed is not None:
        subjects = [s for s in subjects if s["id"] in allowed]
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()[:160]
        body = (request.form.get("body") or "").strip()[:12000]
        class_name = clean_class(request.form.get("class_name", ""))
        sid_raw = request.form.get("subject_id", "").strip()
        sid = int(sid_raw) if sid_raw.isdigit() else None
        uploaded = request.files.get("attachment")
        if uploaded and uploaded.filename:
            if not allowed_file(uploaded):
                flash("Attachment type not allowed. Use PDF, Word, PowerPoint, text or an image.")
                conn.close(); return redirect(url_for("notes.manage_notes"))
            uploaded.seek(0, os.SEEK_END); size = uploaded.tell(); uploaded.seek(0)
            if size > MAX_NOTE_FILE:
                flash("Attachment is too large. Maximum size is 15 MB.")
                conn.close(); return redirect(url_for("notes.manage_notes"))
        if not title or (not body and not (uploaded and uploaded.filename)):
            flash("Enter a title and either note text or attach a file.")
        elif allowed is not None and (not sid or sid not in allowed):
            flash("Subject teachers must choose one of their assigned subjects for each note.")
        else:
            stored_path = stored_name = ""
            if uploaded and uploaded.filename:
                original = secure_filename(uploaded.filename)[:180]
                ext = original.rsplit(".",1)[1].lower()
                stored_name = original
                stored_path = uuid.uuid4().hex + "." + ext
                uploaded.save(os.path.join(NOTE_UPLOAD_DIR, stored_path))
            conn.execute("INSERT INTO student_notes(title,body,class_name,subject_id,published,author_id,created_at,attachment_path,attachment_name) VALUES (?,?,?,?,1,?,?,?,?)",
                (title, body, class_name, sid, session["user_id"], now_str(), stored_path, stored_name))
            conn.commit(); flash("Note published to students.")
    rows = conn.execute("""SELECT n.*, s.name AS subject, u.full_name AS author
                        FROM student_notes n LEFT JOIN subjects s ON s.id=n.subject_id
                        JOIN users u ON u.id=n.author_id ORDER BY n.id DESC LIMIT 100""").fetchall()
    conn.close()
    return render_template("notes.html", notes=rows, subjects=subjects)

@bp.route("/student/notes/<int:note_id>/attachment")
@login_required("student")
def student_attachment(note_id):
    conn=get_db()
    row=conn.execute("""SELECT n.attachment_path,n.attachment_name,u.class_name FROM student_notes n
                      JOIN users u ON u.id=? WHERE n.id=? AND n.published=1
                      AND (n.class_name='' OR n.class_name=u.class_name)""", (session["user_id"],note_id)).fetchone()
    conn.close()
    if not row or not row["attachment_path"]: abort(404)
    return send_from_directory(NOTE_UPLOAD_DIR, row["attachment_path"], as_attachment=True, download_name=row["attachment_name"] or "study-note")


@bp.route("/teacher/notes/<int:note_id>/attachment")
@login_required("teacher")
def teacher_attachment(note_id):
    conn=get_db(); allowed=teacher_subjects(conn)
    row=conn.execute("SELECT attachment_path,attachment_name,subject_id,author_id FROM student_notes WHERE id=?",(note_id,)).fetchone()
    conn.close()
    if not row or not row["attachment_path"]: abort(404)
    if not session.get("is_admin") and (row["author_id"] != session["user_id"] or (allowed is not None and row["subject_id"] not in allowed)): abort(403)
    return send_from_directory(NOTE_UPLOAD_DIR, row["attachment_path"], as_attachment=True, download_name=row["attachment_name"] or "study-note")

@bp.route("/teacher/notes/<int:note_id>/delete", methods=["POST"])
@login_required("teacher")
def delete_note(note_id):
    conn=get_db(); allowed=teacher_subjects(conn)
    row=conn.execute("SELECT subject_id,author_id,attachment_path FROM student_notes WHERE id=?",(note_id,)).fetchone()
    if not row:
        conn.close(); abort(404)
    if not session.get("is_admin") and (row["author_id"] != session["user_id"] or (allowed is not None and row["subject_id"] not in allowed)):
        conn.close(); abort(403)
    conn.execute("DELETE FROM student_notes WHERE id=?",(note_id,)); conn.commit(); conn.close()
    if row["attachment_path"]:
        try: os.remove(os.path.join(NOTE_UPLOAD_DIR,row["attachment_path"]))
        except OSError: pass
    flash("Note removed."); return redirect(url_for("notes.manage_notes"))
