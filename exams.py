"""Exam management: list and filter exams, close/reopen, archive (hide but keep results) and delete."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from database import get_db
from marking import finalize_expired
from utils import clean_class, login_required

bp = Blueprint("exams", __name__)
PER_PAGE = 30


def ids_from_form():
    return [int(i) for i in request.form.getlist("ids") if i.isdigit()]


@bp.route("/teacher/exams")
@login_required("admin")
def exams():
    subject_id = request.args.get("subject", type=int)
    class_name = clean_class(request.args.get("cls", ""))
    status = request.args.get("status", "current")      # current | open | closed | archived | all
    search = request.args.get("q", "").strip()
    page = max(request.args.get("page", 1, type=int), 1)

    where, args = [], []
    if status == "archived":
        where.append("e.archived = 1")
    elif status == "open":
        where.append("e.archived = 0 AND e.is_active = 1")
    elif status == "closed":
        where.append("e.archived = 0 AND e.is_active = 0")
    elif status != "all":
        where.append("e.archived = 0")
    if subject_id:
        where.append("e.subject_id = ?")
        args.append(subject_id)
    if class_name:
        where.append("e.class_name = ?")
        args.append(class_name)
    if search:
        where.append("e.title LIKE ?")
        args.append(f"%{search}%")
    cond = (" WHERE " + " AND ".join(where)) if where else ""

    conn = get_db()
    total = conn.execute(f"SELECT COUNT(*) FROM exams e{cond}", args).fetchone()[0]
    rows = conn.execute(f"""
        SELECT e.*, s.name AS subject,
          (SELECT COUNT(*) FROM attempts a WHERE a.exam_id = e.id) AS taken,
          (SELECT COUNT(*) FROM exam_questions eq WHERE eq.exam_id = e.id) AS picked
        FROM exams e JOIN subjects s ON s.id = e.subject_id{cond}
        ORDER BY e.id DESC LIMIT ? OFFSET ?""", args + [PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    classes = [r[0] for r in conn.execute(
        "SELECT DISTINCT class_name FROM exams WHERE class_name != '' ORDER BY class_name")]
    conn.close()
    pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
    return render_template("exams.html", exams=rows, subjects=subjects, classes=classes,
                           subject_id=subject_id, class_name=class_name, status=status,
                           search=search, page=page, pages=pages, total=total)


@bp.route("/teacher/exams/<int:exam_id>/toggle", methods=["POST"])
@login_required("admin")
def toggle_exam(exam_id):
    conn = get_db()
    conn.execute("UPDATE exams SET is_active = 1 - is_active WHERE id=? AND archived = 0", (exam_id,))
    conn.commit()
    conn.close()
    return redirect(request.referrer or url_for("exams.exams"))


@bp.route("/teacher/exams/<int:exam_id>/archive", methods=["POST"])
@login_required("admin")
def archive_exam(exam_id):
    """Hide an exam from the lists (and from students). Its results are kept."""
    conn = get_db()
    conn.execute("""UPDATE exams SET archived = 1 - archived,
                    is_active = CASE WHEN archived = 0 THEN 0 ELSE is_active END WHERE id=?""", (exam_id,))
    conn.commit()
    conn.close()
    return redirect(request.referrer or url_for("exams.exams"))


@bp.route("/teacher/exams/archive_selected", methods=["POST"])
@login_required("admin")
def archive_selected():
    ids = ids_from_form()
    if not ids:
        flash("Tick the exams first.")
        return redirect(request.referrer or url_for("exams.exams"))
    conn = get_db()
    for i in ids:
        conn.execute("UPDATE exams SET archived = 1, is_active = 0 WHERE id=?", (i,))
    conn.commit()
    conn.close()
    flash(f"{len(ids)} exam(s) archived. Their results are still in the Results page.")
    return redirect(request.referrer or url_for("exams.exams"))


@bp.route("/teacher/exams/archive_closed", methods=["POST"])
@login_required("admin")
def archive_closed():
    conn = get_db()
    cur = conn.execute("UPDATE exams SET archived = 1 WHERE is_active = 0 AND archived = 0")
    conn.commit()
    conn.close()
    flash(f"{cur.rowcount} closed exam(s) archived. Their results are still in the Results page.")
    return redirect(request.referrer or url_for("exams.exams"))


def remove_exams(conn, ids):
    """Delete exams together with their results. Exams that students are writing right now are kept."""
    finalize_expired(conn)
    deleted = blocked = 0
    for eid in ids:
        if not conn.execute("SELECT 1 FROM exams WHERE id=?", (eid,)).fetchone():
            continue
        if conn.execute("SELECT 1 FROM attempts WHERE exam_id=? AND submitted_at IS NULL", (eid,)).fetchone():
            blocked += 1
            continue
        conn.execute("DELETE FROM answers WHERE attempt_id IN (SELECT id FROM attempts WHERE exam_id=?)", (eid,))
        conn.execute("DELETE FROM attempts WHERE exam_id=?", (eid,))
        conn.execute("DELETE FROM exam_questions WHERE exam_id=?", (eid,))
        conn.execute("DELETE FROM exams WHERE id=?", (eid,))
        deleted += 1
    conn.commit()
    return deleted, blocked


def report_delete(deleted, blocked):
    msg = f"{deleted} exam(s) deleted together with their results."
    if blocked:
        msg += f" {blocked} kept because students are writing them right now."
    flash(msg)


@bp.route("/teacher/exams/<int:exam_id>/delete", methods=["POST"])
@login_required("admin")
def delete_exam(exam_id):
    conn = get_db()
    report_delete(*remove_exams(conn, [exam_id]))
    conn.close()
    return redirect(request.referrer or url_for("exams.exams"))


@bp.route("/teacher/exams/delete_selected", methods=["POST"])
@login_required("admin")
def delete_selected_exams():
    ids = ids_from_form()
    if not ids:
        flash("Tick the exams first.")
        return redirect(request.referrer or url_for("exams.exams"))
    conn = get_db()
    report_delete(*remove_exams(conn, ids))
    conn.close()
    return redirect(request.referrer or url_for("exams.exams"))
