"""Teacher dashboard and teacher password."""
import io

from flask import (Blueprint, flash, redirect, render_template, request, send_file,
                   session, url_for)
from werkzeug.security import generate_password_hash

from database import get_db
import backup
from marking import finalize_expired
from utils import local_ip, login_required, now

bp = Blueprint("teacher", __name__)


@bp.route("/teacher")
@login_required("admin")
def teacher_dashboard():
    conn = get_db()
    subjects = conn.execute("""
        SELECT s.id, s.name, COUNT(q.id) AS qcount FROM subjects s
        LEFT JOIN questions q ON q.subject_id = s.id
        GROUP BY s.id ORDER BY s.name""").fetchall()
    pools = conn.execute("""
        SELECT s.id AS subject_id, s.name AS subject, q.class_name,
               SUM(CASE WHEN q.qtype = 'objective' THEN 1 ELSE 0 END) AS obj_count,
               SUM(CASE WHEN q.qtype = 'theory' THEN 1 ELSE 0 END) AS theory_count
        FROM questions q JOIN subjects s ON s.id = q.subject_id
        GROUP BY s.id, q.class_name ORDER BY s.name, q.class_name""").fetchall()
    exams = conn.execute("""
        SELECT e.*, s.name AS subject,
          (SELECT COUNT(*) FROM attempts a WHERE a.exam_id = e.id) AS taken
        FROM exams e JOIN subjects s ON s.id = e.subject_id
        WHERE e.archived = 0 ORDER BY e.id DESC LIMIT 8""").fetchall()
    n_exams = conn.execute("SELECT COUNT(*) FROM exams WHERE archived = 0").fetchone()[0]
    finalize_expired(conn)
    waiting = conn.execute("""SELECT COUNT(*) FROM attempts WHERE submitted_at IS NOT NULL
                              AND theory_max > 0 AND theory_marked = 0""").fetchone()[0]
    nstud = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]
    conn.close()
    return render_template("teacher_dashboard.html", subjects=subjects, pools=pools,
                           exams=exams, n_exams=n_exams, waiting=waiting, nstud=nstud,
                           address=request.host_url.rstrip("/"))


@bp.route("/teacher/password", methods=["POST"])
@login_required("admin")
def change_teacher_password():
    pw = request.form.get("password", "").strip()
    if len(pw) < 6:
        flash("Use at least 6 characters.")
    else:
        conn = get_db()
        conn.execute("UPDATE users SET password=? WHERE id=?",
                     (generate_password_hash(pw), session["user_id"]))
        conn.commit()
        conn.close()
        flash("Your password was changed.")
    return redirect(url_for("teacher.teacher_dashboard"))


@bp.route("/teacher/backup")
@login_required("admin")
def download_backup():
    """A copy of ALL the portal's data (students, questions, exams, results) for safe keeping."""
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = backup.make_backup(tmp)
        if not path:
            import database
            if getattr(database, "USE_POSTGRES", False):
                flash("Your live database is hosted by Supabase. Use Supabase's database backup/export tools for a PostgreSQL backup.")
            else:
                flash("There is no data to back up yet.")
            return redirect(url_for("teacher.teacher_dashboard"))
        with open(path, "rb") as f:
            data = io.BytesIO(f.read())
    return send_file(data, as_attachment=True, mimetype="application/octet-stream",
                     download_name=f"cbt_backup_{now().strftime('%Y%m%d_%H%M')}.db")
