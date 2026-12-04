"""COMPONENT 6: Results - objective + theory scores, filtered by subject/exam/class, exported to Excel (one sheet per subject)."""
import io
import re

import pandas as pd
from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for

from database import get_db
from marking import finalize_expired
from utils import class_where, clean_class, login_required, now

bp = Blueprint("results", __name__)


def sheet_name(subject, used):
    """A valid, unique Excel sheet name for a subject (Excel forbids / \\ ? * [ ] : and over 31 letters)."""
    base = re.sub(r"[\\/?*\[\]:]", "-", str(subject)).strip("' ")[:31] or "Subject"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def summarise(r):
    """Objective marks + theory marks = total. 'pending' means theory is not fully marked yet."""
    d = dict(r)
    obj_marks = d["obj_marks"] or 1
    d["obj_score"] = (d["score"] or 0) * obj_marks
    d["obj_max"] = (d["total"] or 0) * obj_marks
    d["theory_max"] = d["theory_max"] or 0
    d["has_theory"] = d["theory_max"] > 0
    d["pending"] = d["has_theory"] and not d["theory_marked"]
    d["theory_score"] = d["theory_score"] or 0
    d["total_score"] = d["obj_score"] + (d["theory_score"] if d["has_theory"] else 0)
    d["total_max"] = d["obj_max"] + d["theory_max"]
    d["percentage"] = (None if d["pending"] or not d["total_max"]
                       else round(d["total_score"] / d["total_max"] * 100, 1))
    return d


def results_rows(subject_id=None, exam_id=None, class_name=None):
    sql = """SELECT a.id AS attempt_id, u.username, u.full_name, s.name AS subject,
                    e.title, e.class_name, e.obj_marks, a.score, a.total, a.theory_score,
                    a.theory_max, a.theory_marked, a.result_published, a.submitted_at
             FROM attempts a
             JOIN users u ON u.id = a.user_id
             JOIN exams e ON e.id = a.exam_id
             JOIN subjects s ON s.id = e.subject_id
             WHERE a.submitted_at IS NOT NULL"""
    args = []
    if subject_id:
        sql += " AND s.id=?"
        args.append(subject_id)
    if exam_id:
        sql += " AND e.id=?"
        args.append(exam_id)
    frag, extra = class_where(class_name, "e.class_name")
    sql += frag
    args += extra
    sql += " ORDER BY s.name, u.full_name, u.username"
    conn = get_db()
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return [summarise(r) for r in rows]


@bp.route("/teacher/results")
@login_required("admin")
def results():
    subject_id = request.args.get("subject", type=int)
    exam_id = request.args.get("exam", type=int)
    class_name = clean_class(request.args.get("cls", ""))
    conn = get_db()
    finalize_expired(conn)
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    exams = conn.execute("""SELECT e.id, e.title, s.name AS subject FROM exams e
                            JOIN subjects s ON s.id=e.subject_id
                            WHERE e.archived = 0 OR e.id = ? ORDER BY e.id DESC""",
                         (exam_id or 0,)).fetchall()
    classes = [r[0] for r in conn.execute(
        "SELECT DISTINCT class_name FROM exams WHERE class_name != '' ORDER BY class_name")]
    conn.close()
    rows = results_rows(subject_id, exam_id, class_name)
    return render_template("results.html", rows=rows, subjects=subjects, exams=exams,
                           classes=classes, subject_id=subject_id, exam_id=exam_id,
                           class_name=class_name)


@bp.route("/teacher/attempts/<int:attempt_id>/reset", methods=["POST"])
@login_required("admin")
def reset_attempt(attempt_id):
    """Lets a student retake an exam (e.g. after a power cut)."""
    conn = get_db()
    conn.execute("DELETE FROM answers WHERE attempt_id=?", (attempt_id,))
    conn.execute("DELETE FROM attempts WHERE id=?", (attempt_id,))
    conn.commit()
    conn.close()
    flash("Attempt cleared. The student can take this exam again.")
    return redirect(request.referrer or url_for("results.results"))


@bp.route("/teacher/export")
@login_required("admin")
def export_results():
    subject_id = request.args.get("subject", type=int)
    exam_id = request.args.get("exam", type=int)
    class_name = clean_class(request.args.get("cls", ""))
    conn = get_db()
    finalize_expired(conn)
    conn.close()
    rows = results_rows(subject_id, exam_id, class_name)
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        if not rows:
            pd.DataFrame({"Info": ["No submitted results yet"]}).to_excel(
                writer, sheet_name="Results", index=False)
        else:
            records = []
            for r in rows:
                records.append({
                    "Subject": r["subject"], "Username": r["username"], "Full Name": r["full_name"],
                    "Class": r["class_name"], "Exam": r["title"],
                    "Objective": r["obj_score"], "Objective Max": r["obj_max"],
                    "Theory": "" if not r["has_theory"] else ("Pending" if r["pending"] else r["theory_score"]),
                    "Theory Max": r["theory_max"] if r["has_theory"] else "",
                    "Total": "Pending" if r["pending"] else r["total_score"],
                    "Total Max": r["total_max"],
                    "Percentage": "" if r["percentage"] is None else r["percentage"],
                    "Submitted At": r["submitted_at"]})
            df = pd.DataFrame(records)
            used = set()
            for subject, group in df.groupby("Subject"):   # one sheet per subject
                group.drop(columns="Subject").to_excel(writer, sheet_name=sheet_name(subject, used), index=False)
    out.seek(0)
    return send_file(out, as_attachment=True,
                     download_name=f"cbt_results_{now().strftime('%Y%m%d_%H%M')}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/teacher/attempts/<int:attempt_id>/release", methods=["POST"])
@login_required("admin")
def release_result(attempt_id):
    """Publish or withdraw an individual student's completed result and review."""
    conn = get_db()
    row = conn.execute("SELECT submitted_at, theory_max, theory_marked FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not row or not row["submitted_at"]:
        conn.close()
        flash("Only submitted exams can be released.")
        return redirect(request.referrer or url_for("results.results"))
    if request.form.get("publish") == "1" and row["theory_max"] and not row["theory_marked"]:
        conn.close()
        flash("Mark the theory section before releasing this result.")
        return redirect(request.referrer or url_for("results.results"))
    publish = 1 if request.form.get("publish") == "1" else 0
    conn.execute("UPDATE attempts SET result_published=? WHERE id=?", (publish, attempt_id))
    conn.commit(); conn.close()
    flash("Result released to student." if publish else "Result hidden from student.")
    return redirect(request.referrer or url_for("results.results"))
