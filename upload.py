"""COMPONENT 2: Question upload (Excel/CSV into the database) and the question bank."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from database import get_db
from marking import finalize_expired
from utils import (clean_class, clean_subject, get_or_create_subject,
                   login_required, normalize_type, read_table)

bp = Blueprint("upload", __name__)


@bp.route("/teacher/upload_questions", methods=["POST"])
@login_required("admin")
def upload_questions():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a file first.")
        return redirect(url_for("teacher.teacher_dashboard"))
    try:
        df = read_table(f)
    except Exception as e:
        flash(f"Could not read the file: {e}")
        return redirect(url_for("teacher.teacher_dashboard"))

    df.columns = [str(c).strip().lower() for c in df.columns]
    default_subject = clean_subject(request.form.get("subject_name", ""))
    needed = ["question"] + ([] if default_subject else ["subject"])
    missing = [c for c in needed if c not in df.columns]
    if missing:
        flash("Missing columns: " + ", ".join(missing) + ". Needed: subject, question, A, B, C, D, answer "
              "(optional: class, type, marks, guide, topic, cognitive_tag; guide supports objective worked solutions and theory marking guides). If the file has no subject column, choose the subject in the box.")
        return redirect(url_for("teacher.teacher_dashboard"))

    default_class = clean_class(request.form.get("class_name", ""))
    if "class" not in df.columns and not default_class:
        flash("Type the class these questions are for (for example SS3), or add a 'class' column to the file.")
        return redirect(url_for("teacher.teacher_dashboard"))

    def cell(row, name):
        return str(row[name]).strip() if name in df.columns else ""

    conn = get_db()
    added = skipped = theory_added = topics_set = 0
    problems = []
    for i, row in df.iterrows():
        line = i + 2
        subject = clean_subject(cell(row, "subject")) or default_subject
        question = cell(row, "question")
        class_name = clean_class(cell(row, "class")) or default_class
        qtype = normalize_type(cell(row, "type"))
        topic = cell(row, "topic")[:60]
        cognitive_tag = cell(row, "cognitive_tag")[:40]
        if qtype == "objective":
            answer = cell(row, "answer").upper()[:1]
            opts = [cell(row, c) for c in "abcd"]
            row_ok = answer in list("ABCD") and all(opts)
            marks, guide = 1, cell(row, "guide")
        else:                                    # theory: typed answer, marked by the teacher
            opts, answer, guide = [None] * 4, "A", cell(row, "guide")   # 'A' is only a placeholder
            marks_text = cell(row, "marks")
            try:
                marks = int(float(marks_text)) if marks_text else 5
            except ValueError:
                marks = 0
            row_ok = marks > 0
        if not subject or not class_name or not question or not row_ok:
            problems.append(f"row {line}")
            continue
        sid = get_or_create_subject(conn, subject)      # a new subject is created automatically
        dup = conn.execute(
            "SELECT id, topic, cognitive_tag FROM questions WHERE subject_id=? AND class_name=? AND qtype=? AND question=?",
            (sid, class_name, qtype, question)).fetchone()
        if dup:
            skipped += 1
            updates=[]; values=[]
            if topic and not dup["topic"]: updates.append("topic=?"); values.append(topic)
            if cognitive_tag and not dup["cognitive_tag"]: updates.append("cognitive_tag=?"); values.append(cognitive_tag)
            if updates: conn.execute("UPDATE questions SET " + ",".join(updates) + " WHERE id=?", (*values,dup["id"]))
            continue
        conn.execute("""INSERT INTO questions
            (subject_id, class_name, question, option_a, option_b, option_c, option_d, correct,
             qtype, marks, guide, topic, cognitive_tag) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (sid, class_name, question, *opts, answer, qtype, marks, guide, topic, cognitive_tag))
        added += 1
        theory_added += qtype == "theory"
    conn.commit()
    conn.close()

    msg = f"{added} question(s) added, {skipped} duplicate(s) skipped."
    if theory_added:
        msg += f" {theory_added} of the new questions are theory questions."
    if topics_set:
        msg += f" Topic filled in for {topics_set} existing question(s)."
    if problems:
        msg += " Fix these rows and upload again: " + ", ".join(problems[:15])
    flash(msg)
    return redirect(url_for("teacher.teacher_dashboard"))


@bp.route("/teacher/questions")
@login_required("admin")
def question_bank():
    subject_id = request.args.get("subject", type=int)
    class_name = clean_class(request.args.get("cls", ""))
    qtype = request.args.get("typ", "")
    conn = get_db()
    classes = [r[0] for r in conn.execute(
        "SELECT DISTINCT class_name FROM questions WHERE class_name != '' ORDER BY class_name")]
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    sql = """SELECT q.*, s.name AS subject FROM questions q
             JOIN subjects s ON s.id = q.subject_id"""
    args = []
    where = []
    if subject_id:
        where.append("q.subject_id=?")
        args.append(subject_id)
    if class_name:
        where.append("q.class_name=?")
        args.append(class_name)
    if qtype in ("objective", "theory"):
        where.append("q.qtype=?")
        args.append(qtype)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY s.name, q.qtype, q.id"
    questions = conn.execute(sql, args).fetchall()
    conn.close()
    return render_template("questions.html", subjects=subjects, classes=classes,
                           questions=questions, subject_id=subject_id,
                           class_name=class_name, qtype=qtype)


def delete_questions(conn, qids):
    """Delete questions and their saved answers. Questions of a subject+class that
    students are writing right now are kept. Finished results keep their scores."""
    finalize_expired(conn)
    busy = {(r[0], r[1] or "") for r in conn.execute(
        """SELECT DISTINCT e.subject_id, e.class_name FROM attempts a
           JOIN exams e ON e.id = a.exam_id WHERE a.submitted_at IS NULL""")}
    deleted = blocked = in_exam = 0
    for qid in qids:
        q = conn.execute("SELECT subject_id, class_name FROM questions WHERE id=?",
                         (qid,)).fetchone()
        if not q:
            continue
        if (q["subject_id"], q["class_name"] or "") in busy:
            blocked += 1
            continue
        if conn.execute("""SELECT 1 FROM exam_questions eq JOIN exams e ON e.id = eq.exam_id
                           WHERE eq.question_id=? AND e.archived=0 LIMIT 1""", (qid,)).fetchone():
            in_exam += 1          # part of an exam you built by hand and have not archived
            continue
        conn.execute("DELETE FROM exam_questions WHERE question_id=?", (qid,))
        conn.execute("DELETE FROM answers WHERE question_id=?", (qid,))
        conn.execute("DELETE FROM questions WHERE id=?", (qid,))
        deleted += 1
    conn.commit()
    return deleted, blocked, in_exam


def report_delete(deleted, blocked, in_exam=0):
    msg = f"{deleted} question(s) deleted."
    if in_exam:
        msg += (f" {in_exam} kept because they are part of an exam you built from chosen questions. "
                "Archive or delete that exam first.")
    if blocked:
        msg += (f" {blocked} kept because students are writing an exam for that subject and "
                "class right now. Close the exam, wait until they finish, and try again.")
    flash(msg)


def ids_from_form():
    return [int(i) for i in request.form.getlist("ids") if i.isdigit()]


@bp.route("/teacher/questions/<int:qid>/delete", methods=["POST"])
@login_required("admin")
def delete_question(qid):
    conn = get_db()
    report_delete(*delete_questions(conn, [qid]))
    conn.close()
    return redirect(request.referrer or url_for("upload.question_bank"))


@bp.route("/teacher/questions/delete_selected", methods=["POST"])
@login_required("admin")
def delete_selected_questions():
    ids = ids_from_form()
    if not ids:
        flash("Tick the questions you want to delete first.")
        return redirect(request.referrer or url_for("upload.question_bank"))
    conn = get_db()
    report_delete(*delete_questions(conn, ids))
    conn.close()
    return redirect(request.referrer or url_for("upload.question_bank"))


@bp.route("/teacher/questions/delete_all", methods=["POST"])
@login_required("admin")
def delete_all_questions():
    """Delete every question of one subject in one class."""
    subject_id = request.form.get("subject", type=int)
    class_name = clean_class(request.form.get("cls", ""))
    if not subject_id or not class_name:
        flash("Choose a subject and a class first.")
        return redirect(url_for("upload.question_bank"))
    conn = get_db()
    qids = [r[0] for r in conn.execute(
        "SELECT id FROM questions WHERE subject_id=? AND class_name=?", (subject_id, class_name))]
    report_delete(*delete_questions(conn, qids))
    conn.close()
    return redirect(url_for("upload.question_bank"))


@bp.route("/teacher/questions/<int:qid>/edit", methods=["GET", "POST"])
@login_required("admin")
def edit_question(qid):
    conn = get_db()
    q = conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if not q:
        conn.close()
        flash("That question no longer exists.")
        return redirect(url_for("upload.question_bank"))
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        class_name = clean_class(request.form.get("class_name", ""))
        subject_id = request.form.get("subject_id", type=int)
        topic = request.form.get("topic", "").strip()[:60]
        cognitive_tag = request.form.get("cognitive_tag", "").strip()[:40]
        if q["qtype"] == "theory":
            marks = request.form.get("marks", type=int) or 0
            guide = request.form.get("guide", "").strip()
            ok = question and class_name and subject_id and marks > 0
            sql = "UPDATE questions SET subject_id=?, class_name=?, question=?, marks=?, guide=?, topic=?, cognitive_tag=? WHERE id=?"
            values = (subject_id, class_name, question, marks, guide, topic, cognitive_tag, qid)
        else:
            opts = [request.form.get(k, "").strip() for k in ("a", "b", "c", "d")]
            answer = request.form.get("answer", "").upper()[:1]
            guide = request.form.get("guide", "").strip()
            ok = question and class_name and subject_id and all(opts) and answer in list("ABCD")
            sql = """UPDATE questions SET subject_id=?, class_name=?, question=?,
                     option_a=?, option_b=?, option_c=?, option_d=?, correct=?, guide=?, topic=?, cognitive_tag=? WHERE id=?"""
            values = (subject_id, class_name, question, *opts, answer, guide, topic, cognitive_tag, qid)
        if not ok:
            flash("Fill in every box (the subject, class, question and the rest).")
        else:
            conn.execute(sql, values)
            conn.commit()
            conn.close()
            flash("Question saved. Students who already finished keep their scores.")
            return redirect(url_for("upload.question_bank"))
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    conn.close()
    return render_template("question_edit.html", q=q, subjects=subjects)
