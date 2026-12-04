"""COMPONENT 7: Theory marking - teachers read each student's typed answers and give marks.
The administrator can mark every subject; any other teacher only sees the subjects given to him or her."""
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from database import get_db
from marking import finalize_expired, save_theory_marks, theory_questions
from utils import class_where, login_required, teacher_subjects

bp = Blueprint("theory", __name__)


def subject_filter(allowed, column="e.subject_id"):
    """SQL piece (and arguments) that keeps only the subjects this teacher may mark."""
    if allowed is None:                       # administrator: no limit
        return "", []
    if not allowed:                           # a teacher with no subject sees nothing
        return " AND 1 = 0", []
    return f" AND {column} IN ({','.join('?' * len(allowed))})", list(allowed)


@bp.route("/teacher/marking")
@login_required("teacher")
def marking_list():
    exam_id = request.args.get("exam", type=int)
    class_name = (request.args.get("cls", "") or "").strip()
    show = request.args.get("show", "waiting")             # waiting | all
    conn = get_db()
    finalize_expired(conn)
    allowed = teacher_subjects(conn)
    sub_sql, sub_args = subject_filter(allowed)
    sql = """SELECT a.id AS attempt_id, u.username, u.full_name, e.title, e.class_name, s.name AS subject,
                    a.submitted_at, a.theory_marked, a.theory_score, a.theory_max, m.full_name AS marker
             FROM attempts a JOIN users u ON u.id = a.user_id JOIN exams e ON e.id = a.exam_id
             JOIN subjects s ON s.id = e.subject_id
             LEFT JOIN users m ON m.id = a.marked_by
             WHERE a.submitted_at IS NOT NULL AND a.theory_max > 0""" + sub_sql
    args = list(sub_args)
    if show != "all":
        sql += " AND a.theory_marked = 0"
    if exam_id:
        sql += " AND e.id = ?"
        args.append(exam_id)
    frag, extra = class_where(class_name, "e.class_name")
    sql += frag
    args += extra
    rows = conn.execute(sql + " ORDER BY e.id DESC, u.full_name, u.username", args).fetchall()
    exams = conn.execute("""SELECT e.id, e.title FROM exams e WHERE e.num_theory > 0 AND (e.archived = 0 OR e.id = ?)"""
                         + sub_sql + " ORDER BY e.id DESC", [exam_id or 0] + sub_args).fetchall()
    classes = [r[0] for r in conn.execute(
        "SELECT DISTINCT e.class_name FROM exams e WHERE e.num_theory > 0 AND e.class_name != ''"
        + sub_sql + " ORDER BY e.class_name", sub_args)]
    mine = None
    if allowed is not None:
        names = [r[0] for r in conn.execute(
            f"SELECT name FROM subjects WHERE id IN ({','.join('?' * len(allowed)) or 'NULL'}) ORDER BY name", allowed)]
        mine = ", ".join(names)
    conn.close()
    return render_template("marking_list.html", rows=rows, exams=exams, classes=classes,
                           exam_id=exam_id, class_name=class_name, show=show, mine=mine)


@bp.route("/teacher/marking/<int:attempt_id>", methods=["GET", "POST"])
@login_required("teacher")
def mark_attempt(attempt_id):
    conn = get_db()
    att = conn.execute("""SELECT a.*, u.full_name, u.username, e.title, e.class_name, e.subject_id AS subject_id,
                                 s.name AS subject
                          FROM attempts a JOIN users u ON u.id = a.user_id JOIN exams e ON e.id = a.exam_id
                          JOIN subjects s ON s.id = e.subject_id
                          WHERE a.id = ? AND a.submitted_at IS NOT NULL AND a.theory_max > 0""",
                       (attempt_id,)).fetchone()
    if not att:
        conn.close()
        flash("That student has no submitted theory answers to mark.")
        return redirect(url_for("theory.marking_list"))
    allowed = teacher_subjects(conn)
    if allowed is not None and att["subject_id"] not in allowed:
        conn.close()
        abort(403)                                           # not this teacher's subject
    qs = theory_questions(conn, attempt_id)

    if request.method == "POST":
        if request.form.get("stamp", "") != (att["marked_at"] or ""):
            # someone else saved marks for this student after this page was opened
            conn.close()
            flash("Another teacher saved marks for this student while you were working. "
                  "Their marks are shown below. Check them and save again if needed.")
            return redirect(url_for("theory.mark_attempt", attempt_id=attempt_id))
        values, error = {}, None
        for q in qs:
            raw = request.form.get(f"mark_{q['id']}", "").strip().replace(",", ".")
            q["input"] = raw
            if raw == "":
                values[q["id"]] = None                      # not marked yet
                continue
            try:
                mark = float(raw)
            except ValueError:
                error = f"'{raw}' is not a number."
                continue
            if mark < 0 or mark > q["marks"]:
                error = f"Marks must be between 0 and {q['marks']:g}."
                continue
            values[q["id"]] = mark
        if error:
            flash(error)
        else:
            save_theory_marks(conn, attempt_id, values, by=session["user_id"])
            flash("Marks saved.")
            if request.form.get("action") == "next":
                nxt = conn.execute("""SELECT id FROM attempts WHERE exam_id = ? AND submitted_at IS NOT NULL
                                      AND theory_max > 0 AND theory_marked = 0 AND id != ?
                                      ORDER BY id LIMIT 1""", (att["exam_id"], attempt_id)).fetchone()
                conn.close()
                if nxt:
                    return redirect(url_for("theory.mark_attempt", attempt_id=nxt["id"]))
                flash("Everyone in this exam has been marked.")
                return redirect(url_for("theory.marking_list"))
            conn.close()
            return redirect(url_for("theory.mark_attempt", attempt_id=attempt_id))
    conn.close()
    return render_template("marking_attempt.html", att=att, qs=qs)
