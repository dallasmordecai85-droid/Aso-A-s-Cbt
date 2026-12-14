"""Pre-exam study notes authored by administrators and subject teachers, with secure attachments."""
import os
import uuid
import mimetypes
import html
import zipfile
import xml.etree.ElementTree as ET
from flask import Blueprint, flash, redirect, render_template, request, session, url_for, abort, send_from_directory, Response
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

@bp.route("/student/notes/<int:note_id>/view")
@login_required("student")
def student_note_view(note_id):
    conn = get_db()
    row = conn.execute("""SELECT n.title,n.body,n.attachment_path,n.attachment_name
        FROM student_notes n JOIN users u ON u.id=? WHERE n.id=? AND n.published=1
        AND (n.class_name='' OR n.class_name=u.class_name)""", (session["user_id"], note_id)).fetchone()
    conn.close()
    if not row: abort(404)
    title = row["title"] or "Study note"
    note_body = row["body"] or ""
    attachment = row["attachment_path"]
    filename = row["attachment_name"] or "study-note"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if attachment:
        full_path = os.path.join(NOTE_UPLOAD_DIR, attachment)
        if not os.path.isfile(full_path): abort(404)
        if ext in {"docx", "pptx"}:
            extracted = _extract_office_text(full_path, ext)
            if extracted:
                preview_html = "<pre style='white-space:pre-wrap;font:inherit;line-height:1.65'>" + html.escape(extracted) + "</pre>"
                return Response(_viewer_page(title, note_body, preview_html, filename, note_id), mimetype="text/html")
        if ext == "txt":
            with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                extracted = f.read()
            preview_html = "<pre style='white-space:pre-wrap;font:inherit;line-height:1.65'>" + html.escape(extracted) + "</pre>"
            return Response(_viewer_page(title, note_body, preview_html, filename, note_id), mimetype="text/html")
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        if ext == "pdf" or mime.startswith("image/"):
            return send_from_directory(NOTE_UPLOAD_DIR, attachment, mimetype=mime, as_attachment=False, download_name=filename)
    fallback = "<p class='hint'>This attachment format cannot be previewed in the browser here. Use the download link below to open it.</p>"
    return Response(_viewer_page(title, note_body, fallback, filename, note_id), mimetype="text/html")


def _extract_office_text(path, ext):
    """Extract readable text from DOCX/PPTX using their XML files (no extra dependencies)."""
    texts = []
    try:
        with zipfile.ZipFile(path) as zf:
            xml_names = ["word/document.xml"] if ext == "docx" else sorted(
                n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
                  "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            for name in xml_names:
                root = ET.fromstring(zf.read(name))
                tag = "w" if ext == "docx" else "a"
                for para in root.findall(f".//{tag}:p", ns):
                    line = "".join((node.text or "") for node in para.findall(f".//{tag}:t", ns)).strip()
                    if line: texts.append(line)
                if ext == "pptx": texts.append("\n--- Slide ---\n")
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n".join(texts).strip()



def _viewer_page(title, note_body, preview_html, filename, note_id):
    safe_title = html.escape(title or "Study note")
    safe_body = html.escape(note_body or "")
    safe_filename = html.escape(filename or "Attachment")
    download_url = url_for("notes.student_attachment", note_id=note_id)
    return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{safe_title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:850px;margin:auto;padding:18px;color:#172033;line-height:1.6}}.card{{border:1px solid #dce3ed;border-radius:14px;padding:18px;margin:16px 0}}.download{{display:inline-block;background:#1f5e91;color:white;padding:10px 15px;border-radius:9px;text-decoration:none;font-weight:600}}.hint{{background:#f5f7fb;padding:12px;border-radius:8px}}</style></head><body><h1>{safe_title}</h1>
<div class='card'><h2>Teacher's note</h2><div style='white-space:pre-wrap'>{safe_body}</div></div>
<div class='card'><h2>Study material preview</h2>{preview_html}<p><a class='download' href='{download_url}'>Download {safe_filename}</a></p></div></body></html>"""


@bp.route("/student/notes/<int:note_id>/download")
@login_required("student")
def student_download(note_id):
    return student_attachment(note_id)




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
