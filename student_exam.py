"""COMPONENT 4: Student side - exam list, taking the exam, saving answers, submitting, result page."""
import json
from datetime import datetime, timedelta

from flask import (Blueprint, abort, jsonify, redirect, render_template, request,
                   session, url_for)

from database import get_db
from marking import finalize
from utils import FMT, login_required, now

bp = Blueprint("student_exam", __name__)


@bp.route("/student")
@login_required("student")
def student_dashboard():
    conn = get_db()
    me = conn.execute("SELECT class_name FROM users WHERE id=?", (session["user_id"],)).fetchone()
    my_class = (me["class_name"] or "") if me else ""
    exams = conn.execute("""
        SELECT e.*, s.name AS subject, a.id AS attempt_id, a.submitted_at,
               a.total AS atotal, a.result_published
        FROM exams e JOIN subjects s ON s.id = e.subject_id
        LEFT JOIN attempts a ON a.exam_id = e.id AND a.user_id = ?
        WHERE e.archived = 0
          AND ((e.is_active = 1 AND (e.class_name = '' OR e.class_name = ?)) OR a.id IS NOT NULL)
        ORDER BY e.id DESC""", (session["user_id"], my_class)).fetchall()
    released = conn.execute("""SELECT a.id AS attempt_id, e.title, s.name AS subject, a.score, a.total,
                                    e.obj_marks, a.theory_score, a.theory_max, a.theory_marked, a.submitted_at
                             FROM attempts a JOIN exams e ON e.id=a.exam_id JOIN subjects s ON s.id=e.subject_id
                             WHERE a.user_id=? AND a.submitted_at IS NOT NULL AND a.result_published=1
                             ORDER BY a.submitted_at DESC""", (session["user_id"],)).fetchall()
    student_notes = conn.execute("""SELECT n.id,n.title,n.body,n.class_name,n.created_at,n.attachment_path,n.attachment_name,s.name AS subject
        FROM student_notes n LEFT JOIN subjects s ON s.id=n.subject_id
        WHERE n.published=1 AND (n.class_name='' OR n.class_name=?)
        ORDER BY n.created_at DESC,n.id DESC""", (my_class,)).fetchall()
    subject_summary = {}
    for row in released:
        if row["theory_max"] and not row["theory_marked"]:
            continue
        score = (row["score"] or 0) * (row["obj_marks"] or 1) + (row["theory_score"] or 0)
        maximum = (row["total"] or 0) * (row["obj_marks"] or 1) + (row["theory_max"] or 0)
        if not maximum: continue
        item = subject_summary.setdefault(row["subject"], {"n":0,"earned":0,"possible":0,"percentages":[]})
        item["n"] += 1; item["earned"] += score; item["possible"] += maximum
        item["percentages"].append(score/maximum*100)
    subject_summary = [{"subject":name,"exams":d["n"],"earned":round(d["earned"],1),"possible":round(d["possible"],1),
                       "average":round(sum(d["percentages"])/len(d["percentages"]),1)} for name,d in sorted(subject_summary.items())]
    conn.close()
    return render_template("student_dashboard.html", exams=exams, my_class=my_class, released=released, subject_summary=subject_summary, student_notes=student_notes)


def load_attempt(conn, attempt_id):
    att = conn.execute("""
        SELECT a.*, e.duration_minutes, e.title, e.obj_marks, s.name AS subject
        FROM attempts a JOIN exams e ON e.id = a.exam_id
        JOIN subjects s ON s.id = e.subject_id WHERE a.id=?""", (attempt_id,)).fetchone()
    if not att or att["user_id"] != session["user_id"]:
        abort(404)
    return att


def seconds_left(att):
    start = datetime.strptime(att["started_at"], FMT)
    end = start + timedelta(minutes=att["duration_minutes"])
    return int((end - now()).total_seconds())


@bp.route("/exam/attempt/<int:attempt_id>")
@login_required("student")
def take_exam(attempt_id):
    conn = get_db()
    att = load_attempt(conn, attempt_id)
    if att["submitted_at"]:
        conn.close()
        return redirect(url_for("student_exam.exam_result", attempt_id=attempt_id))
    left = seconds_left(att)
    if left <= 0:
        finalize(conn, attempt_id)
        conn.close()
        return redirect(url_for("student_exam.exam_result", attempt_id=attempt_id))

    questions = []
    for item in json.loads(att["question_order"]):
        q = conn.execute("SELECT * FROM questions WHERE id=?", (item["q"],)).fetchone()
        if not q:          # question was deleted by the teacher
            continue
        if q["qtype"] == "theory":
            questions.append({"id": q["id"], "type": "theory", "text": q["question"],
                              "marks": q["marks"]})
        else:
            questions.append({
                "id": q["id"], "type": "objective", "text": q["question"],
                "options": [{"key": k, "text": q["option_" + k.lower()]} for k in item["o"]]})
    student = conn.execute("SELECT id, username, full_name, class_name, photo_path FROM users WHERE id=?",
                           (att["user_id"],)).fetchone()
    student_name = (student["full_name"] or student["username"]) if student else session.get("name", "Student")
    student_username = student["username"] if student else ""
    student_class = student["class_name"] if student else ""
    student_photo_url = url_for("students.student_photo", uid=student["id"]) if student and student["photo_path"] else None
    student_initials = "".join(part[0].upper() for part in student_name.split()[:2]) or "S"
    saved, texts = {}, {}
    for r in conn.execute("SELECT question_id, chosen, text_answer FROM answers WHERE attempt_id=?",
                          (attempt_id,)):
        if r["chosen"]:
            saved[r["question_id"]] = r["chosen"]
        if r["text_answer"]:
            texts[r["question_id"]] = r["text_answer"]
    conn.close()
    return render_template("exam.html", att=att, questions=questions,
                           saved=saved, texts=texts, remaining=left, student_name=student_name,
                           student_username=student_username, student_class=student_class,
                           student_photo_url=student_photo_url, student_initials=student_initials)


@bp.route("/api/answer", methods=["POST"])
@login_required("student")
def api_answer():
    """Saves one answer as the student works: a letter for objective, typed text for theory."""
    data = request.get_json(silent=True) or {}
    conn = get_db()
    att = load_attempt(conn, int(data.get("attempt_id", 0)))
    allowed = {item["q"] for item in json.loads(att["question_order"])}
    qid = data.get("question_id")
    q = conn.execute("SELECT qtype FROM questions WHERE id=?", (qid,)).fetchone() if qid in allowed else None
    if att["submitted_at"] or seconds_left(att) <= 0 or not q:
        conn.close()
        return jsonify(ok=False), 400
    if q["qtype"] == "theory":
        text = str(data.get("text", ""))[:10000]
        conn.execute("""INSERT INTO answers(attempt_id, question_id, text_answer) VALUES (?,?,?)
                        ON CONFLICT(attempt_id, question_id) DO UPDATE SET text_answer=excluded.text_answer""",
                     (att["id"], qid, text))
    else:
        chosen = str(data.get("chosen", "")).upper()
        if chosen not in list("ABCD"):
            conn.close()
            return jsonify(ok=False), 400
        conn.execute("""INSERT INTO answers(attempt_id, question_id, chosen) VALUES (?,?,?)
                        ON CONFLICT(attempt_id, question_id) DO UPDATE SET chosen=excluded.chosen""",
                     (att["id"], qid, chosen))
    conn.commit()
    conn.close()
    return jsonify(ok=True)


@bp.route("/exam/attempt/<int:attempt_id>/submit", methods=["POST"])
@login_required("student")
def submit_exam(attempt_id):
    conn = get_db()
    load_attempt(conn, attempt_id)
    finalize(conn, attempt_id)
    conn.close()
    return redirect(url_for("student_exam.exam_result", attempt_id=attempt_id))


@bp.route("/exam/attempt/<int:attempt_id>/result")
@login_required("student")
def exam_result(attempt_id):
    conn = get_db()
    att = load_attempt(conn, attempt_id)
    conn.close()
    if not att["submitted_at"]:
        return redirect(url_for("student_exam.take_exam", attempt_id=attempt_id))
    return render_template("result.html", att=att)      # students never see their score


@bp.route("/student/result/<int:attempt_id>/review")
@login_required("student")
def result_review(attempt_id):
    conn = get_db()
    att = load_attempt(conn, attempt_id)
    if not att["submitted_at"] or not att["result_published"]:
        conn.close()
        abort(404)
    questions = []
    order = json.loads(att["question_order"] or "[]")
    answers = {r["question_id"]: r for r in conn.execute("SELECT * FROM answers WHERE attempt_id=?", (attempt_id,)).fetchall()}
    for item in order:
        q = conn.execute("SELECT * FROM questions WHERE id=?", (item["q"],)).fetchone()
        if not q: continue
        a = answers.get(q["id"])
        if q["qtype"] == "theory":
            questions.append({"type":"theory", "question":q["question"], "topic":q["topic"],
                "response":(a["text_answer"] if a else "") , "marks":q["marks"],
                "awarded":(a["awarded"] if a and a["awarded"] is not None else 0),
                "guide":q["guide"] or "Your teacher has not added a marking guide for this question."})
        else:
            options = [(k, q["option_"+k.lower()]) for k in item.get("o", list("ABCD"))]
            chosen = a["chosen"] if a else None
            questions.append({"type":"objective", "question":q["question"], "topic":q["topic"],
                "options":options, "chosen":chosen, "correct":q["correct"],
                "correct_text":q["option_"+q["correct"].lower()], "guide":q["guide"] or "",
                "is_correct":bool(chosen and chosen==q["correct"])})
    objective_score = (att["score"] or 0) * (att["obj_marks"] or 1)
    objective_max = (att["total"] or 0) * (att["obj_marks"] or 1)
    has_theory = (att["theory_max"] or 0) > 0
    overall_score = objective_score + ((att["theory_score"] or 0) if has_theory else 0)
    overall_max = objective_max + (att["theory_max"] or 0)
    overall_percent = round(overall_score/overall_max*100,1) if overall_max and (not has_theory or att["theory_marked"]) else None
    conn.close()
    return render_template("student_review.html", att=att, questions=questions, objective_score=objective_score,
                          objective_max=objective_max, overall_score=overall_score, overall_max=overall_max, overall_percent=overall_percent)
