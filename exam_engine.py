"""COMPONENT 3: Exam engine - creating exams (objective, theory or both) and shuffling per student."""
import json
import random

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from database import get_db
from utils import clean_class, login_required, now_str

bp = Blueprint("exam_engine", __name__)


@bp.route("/teacher/exams", methods=["POST"])
@login_required("admin")
def create_exam():
    # the exam is for one subject AND one class, e.g. "3|SS3"
    sid_text, _, class_text = request.form.get("pool", "").partition("|")
    subject_id = int(sid_text) if sid_text.isdigit() else None
    class_name = clean_class(class_text)
    title = request.form.get("title", "").strip()
    duration = request.form.get("duration", type=int) or 30
    exam_type = request.form.get("exam_type", "objective")        # objective | both | theory
    n_obj = request.form.get("num_questions", type=int) or 20
    n_theory = request.form.get("num_theory", type=int) or 3
    obj_marks = request.form.get("obj_marks", type=int) or 1
    if exam_type == "objective":
        n_theory = 0
    elif exam_type == "theory":
        n_obj = 0
    conn = get_db()
    subject = conn.execute("SELECT * FROM subjects WHERE id=?", (subject_id,)).fetchone()
    if not subject:
        flash("Choose a subject.")
    else:
        def available(kind):
            return conn.execute(
                "SELECT COUNT(*) FROM questions WHERE subject_id=? AND class_name=? AND qtype=?",
                (subject_id, class_name, kind)).fetchone()[0]
        obj_avail, theory_avail = available("objective"), available("theory")
        name = f"{subject['name']} {class_name}".strip()
        if n_obj and obj_avail == 0:
            flash(f"Upload {name} objective questions first.")
        elif n_theory and theory_avail == 0:
            flash(f"Upload {name} theory questions first (a file with type = theory).")
        else:
            if n_obj > obj_avail:
                n_obj = obj_avail
                flash(f"Only {obj_avail} objective questions available, so the exam uses all of them.")
            if n_theory > theory_avail:
                n_theory = theory_avail
                flash(f"Only {theory_avail} theory questions available, so the exam uses all of them.")
            kind = {"objective": "test", "both": "test (objective + theory)", "theory": "theory test"}.get(exam_type, "test")
            conn.execute("""INSERT INTO exams(subject_id, title, duration_minutes, num_questions,
                            is_active, class_name, num_theory, obj_marks, archived)
                            VALUES (?,?,?,?,1,?,?,?,0)""",
                         (subject_id, title or f"{name} {kind}", duration, n_obj,
                          class_name, n_theory, obj_marks))
            conn.commit()
            flash("Exam created and open for students.")
    conn.close()
    return redirect(url_for("teacher.teacher_dashboard"))


def load_pick(conn, ids):
    """The ticked questions must belong to ONE subject and ONE class. Returns (rows, error)."""
    if not ids:
        return None, "Tick the questions you want in the exam first."
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"""SELECT q.*, s.name AS subject FROM questions q
                            JOIN subjects s ON s.id = q.subject_id
                            WHERE q.id IN ({marks}) ORDER BY q.qtype, q.id""", ids).fetchall()
    if not rows:
        return None, "Those questions no longer exist."
    groups = {(r["subject_id"], r["class_name"] or "") for r in rows}
    if len(groups) > 1:
        return None, ("The ticked questions belong to different subjects or classes. "
                      "Filter the list by one subject and one class, then tick again.")
    return rows, None


def picked_ids():
    return [int(i) for i in request.form.getlist("ids") if i.isdigit()]


@bp.route("/teacher/exams/pick", methods=["POST"])
@login_required("admin")
def pick_exam():
    """Step 1: show a summary of the ticked questions and ask for the exam's title and time."""
    ids = picked_ids()
    conn = get_db()
    rows, error = load_pick(conn, ids)
    conn.close()
    if error:
        flash(error)
        return redirect(url_for("upload.question_bank"))
    n_obj = sum(1 for r in rows if (r["qtype"] or "objective") == "objective")
    n_theory = len(rows) - n_obj
    theory_marks = sum(r["marks"] or 0 for r in rows if r["qtype"] == "theory")
    name = f"{rows[0]['subject']} {rows[0]['class_name'] or ''}".strip()
    return render_template("exam_pick.html", rows=rows, ids=[r["id"] for r in rows], name=name,
                           n_obj=n_obj, n_theory=n_theory, theory_marks=theory_marks,
                           default_title=f"{name} test", default_minutes=90 if n_theory else 30)


@bp.route("/teacher/exams/pick/create", methods=["POST"])
@login_required("admin")
def create_picked_exam():
    """Step 2: create the exam from exactly these questions."""
    ids = picked_ids()
    conn = get_db()
    rows, error = load_pick(conn, ids)
    if error:
        conn.close()
        flash(error)
        return redirect(url_for("upload.question_bank"))
    n_obj = sum(1 for r in rows if (r["qtype"] or "objective") == "objective")
    n_theory = len(rows) - n_obj
    name = f"{rows[0]['subject']} {rows[0]['class_name'] or ''}".strip()
    title = request.form.get("title", "").strip() or f"{name} test"
    duration = max(request.form.get("duration", type=int) or 30, 1)
    obj_marks = max(request.form.get("obj_marks", type=int) or 1, 1)
    cur = conn.execute("""INSERT INTO exams(subject_id, title, duration_minutes, num_questions,
                          is_active, class_name, num_theory, obj_marks, archived)
                          VALUES (?,?,?,?,1,?,?,?,0)""",
                       (rows[0]["subject_id"], title, duration, n_obj,
                        rows[0]["class_name"] or "", n_theory, obj_marks))
    conn.executemany("INSERT INTO exam_questions(exam_id, question_id) VALUES (?,?)",
                     [(cur.lastrowid, r["id"]) for r in rows])
    conn.commit()
    conn.close()
    flash(f"Exam created from your {len(rows)} chosen questions ({n_obj} objective, {n_theory} theory) "
          "and open for students.")
    return redirect(url_for("exams.exams"))


@bp.route("/exam/<int:exam_id>/start", methods=["POST"])
@login_required("student")
def start_exam(exam_id):
    conn = get_db()
    exam = conn.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not exam or exam["archived"]:
        conn.close()
        abort(404)
    me = conn.execute("SELECT class_name FROM users WHERE id=?", (session["user_id"],)).fetchone()
    my_class = (me["class_name"] or "") if me else ""
    if exam["class_name"] and exam["class_name"] != my_class:   # students only enter their own class's exams
        conn.close()
        flash("This exam is not for your class.")
        return redirect(url_for("student_exam.student_dashboard"))
    attempt = conn.execute("SELECT * FROM attempts WHERE user_id=? AND exam_id=?",
                           (session["user_id"], exam_id)).fetchone()
    if not attempt:
        if not exam["is_active"]:
            conn.close()
            flash("This exam is closed.")
            return redirect(url_for("student_exam.student_dashboard"))

        # an exam built from hand-picked questions uses exactly those questions
        fixed = conn.execute("SELECT 1 FROM exam_questions WHERE exam_id=? LIMIT 1", (exam_id,)).fetchone()

        def pool(kind):
            if fixed:
                return [r["id"] for r in conn.execute(
                    """SELECT q.id FROM exam_questions eq JOIN questions q ON q.id = eq.question_id
                       WHERE eq.exam_id=? AND q.qtype=?""", (exam_id, kind))]
            return [r["id"] for r in conn.execute(
                "SELECT id FROM questions WHERE subject_id=? AND class_name=? AND qtype=?",
                (exam["subject_id"], exam["class_name"] or "", kind))]
        obj_ids, theory_ids = pool("objective"), pool("theory")
        random.shuffle(obj_ids)                    # shuffle question order
        random.shuffle(theory_ids)
        if not fixed:
            obj_ids = obj_ids[:exam["num_questions"]]
            theory_ids = theory_ids[:exam["num_theory"] or 0]
        if not obj_ids and not theory_ids:
            conn.close()
            flash("This exam has no questions yet.")
            return redirect(url_for("student_exam.student_dashboard"))
        order = []
        for qid in obj_ids:                        # Section A: objective
            opts = list("ABCD")
            random.shuffle(opts)                   # shuffle option order
            order.append({"q": qid, "o": opts})
        for qid in theory_ids:                     # Section B: theory
            order.append({"q": qid, "t": 1})
        theory_max = sum(conn.execute("SELECT marks FROM questions WHERE id=?", (q,)).fetchone()[0] or 0
                         for q in theory_ids)
        cur = conn.execute("""INSERT INTO attempts(user_id, exam_id, question_order, started_at,
                              total, theory_max, theory_marked) VALUES (?,?,?,?,?,?,?)""",
                           (session["user_id"], exam_id, json.dumps(order), now_str(),
                            len(obj_ids), theory_max, 0 if theory_ids else 1))
        conn.commit()
        attempt_id = cur.lastrowid
    else:
        attempt_id = attempt["id"]
    conn.close()
    return redirect(url_for("student_exam.take_exam", attempt_id=attempt_id))
