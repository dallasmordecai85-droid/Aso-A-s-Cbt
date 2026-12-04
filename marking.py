"""COMPONENT 5: Marking - objective questions are marked by the system, theory questions by the teacher."""
import json
from datetime import datetime, timedelta

from utils import FMT, now, now_str


def finalize(conn, attempt_id, when=None):
    """Close an attempt and mark its objective questions."""
    att = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if att["submitted_at"]:
        return
    score = conn.execute("""SELECT COUNT(*) FROM answers a
                            JOIN questions q ON q.id = a.question_id
                            WHERE a.attempt_id=? AND q.qtype='objective' AND a.chosen = q.correct""",
                         (attempt_id,)).fetchone()[0]
    conn.execute("UPDATE attempts SET submitted_at=?, score=? WHERE id=?",
                 (when or now_str(), score, attempt_id))
    conn.commit()


def finalize_expired(conn):
    """Mark every attempt whose time has run out but was never submitted
    (for example a student who closed the browser or lost power)."""
    rows = conn.execute("""SELECT a.id, a.started_at, e.duration_minutes FROM attempts a
                           JOIN exams e ON e.id = a.exam_id
                           WHERE a.submitted_at IS NULL""").fetchall()
    for r in rows:
        end = datetime.strptime(r["started_at"], FMT) + timedelta(minutes=r["duration_minutes"])
        if now() >= end:
            finalize(conn, r["id"], end.strftime(FMT))   # recorded as finished when time ran out
    conn.commit()


# ---------------------------------------------------------------- theory
def theory_questions(conn, attempt_id):
    """The theory questions of an attempt (in the order the student saw them) with the
    student's typed answer and the marks the teacher has given so far."""
    att = conn.execute("SELECT question_order FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    out = []
    for item in json.loads(att["question_order"] or "[]"):
        q = conn.execute("SELECT * FROM questions WHERE id=?", (item["q"],)).fetchone()
        if not q or q["qtype"] != "theory":
            continue
        a = conn.execute("SELECT text_answer, awarded FROM answers WHERE attempt_id=? AND question_id=?",
                         (attempt_id, q["id"])).fetchone()
        out.append({"id": q["id"], "text": q["question"], "marks": q["marks"] or 0,
                    "guide": q["guide"] or "", "answer": (a["text_answer"] if a else "") or "",
                    "awarded": a["awarded"] if a else None})
    return out


def save_theory_marks(conn, attempt_id, awarded_by_question, by=None):
    """Save the teacher's marks ({question_id: marks or None}) and update the attempt's theory total."""
    for qid, value in awarded_by_question.items():
        conn.execute("""INSERT INTO answers(attempt_id, question_id, awarded) VALUES (?,?,?)
                        ON CONFLICT(attempt_id, question_id) DO UPDATE SET awarded=excluded.awarded""",
                     (attempt_id, qid, value))
    qs = theory_questions(conn, attempt_id)
    total = sum(q["awarded"] or 0 for q in qs)
    all_marked = all(q["awarded"] is not None for q in qs)
    conn.execute("UPDATE attempts SET theory_score=?, theory_marked=?, marked_by=?, marked_at=? WHERE id=?",
                 (total, 1 if all_marked else 0, by, now_str(), attempt_id))
    conn.commit()
    return total, all_marked
