"""COMPONENT 8: Analytics - class statistics, grades, ranking and question analysis for finished exams.
The administrator sees every exam; a subject teacher sees only the subjects assigned to them.
Students never see any of this."""
import io
import json
import statistics
from datetime import datetime

import pandas as pd
from flask import Blueprint, abort, render_template, request, send_file, url_for, redirect, session

from database import get_db
from marking import finalize_expired
from results import sheet_name, summarise
from utils import FMT, class_where, clean_class, login_required, now, teacher_subjects

bp = Blueprint("analytics", __name__)

# WAEC-style grades (percentage from, grade, meaning). Change the numbers here to suit your school.
GRADES = [(75, "A1", "Excellent"), (70, "B2", "Very good"), (65, "B3", "Good"), (60, "C4", "Credit"),
          (55, "C5", "Credit"), (50, "C6", "Credit"), (45, "D7", "Pass"), (40, "E8", "Pass"), (0, "F9", "Fail")]
CREDIT_FROM = 50          # C6 or better is a credit
MIN_FOR_FLAGS = 10        # questions are only judged when at least this many students had them


def grade_of(pct):
    for low, grade, _ in GRADES:
        if pct >= low:
            return grade
    return "F9"


def describe(values):
    """Average, middle value, highest and lowest of a list of percentages."""
    if not values:
        return None
    return {"n": len(values), "mean": round(statistics.fmean(values), 1),
            "median": round(statistics.median(values), 1), "high": round(max(values), 1),
            "low": round(min(values), 1)}


def rank(rows):
    """Best first; students with the same percentage share a position (1, 2, 2, 4)."""
    ordered = sorted(rows, key=lambda r: (-r["percentage"], (r["full_name"] or r["username"] or "").lower()))
    position, previous = 0, None
    for i, r in enumerate(ordered, 1):
        if r["percentage"] != previous:
            position, previous = i, r["percentage"]
        r["position"] = position
    return ordered


def minutes_taken(r):
    try:
        start = datetime.strptime(r["started_at"], FMT)
        end = datetime.strptime(r["submitted_at"], FMT)
        return max(round((end - start).total_seconds() / 60, 1), 0)
    except (TypeError, ValueError):
        return None


def pass_mark_from_request():
    value = request.args.get("pass", type=float)
    return min(max(value, 1), 100) if value else 50.0


def allowed_or_403(conn, subject_id):
    allowed = teacher_subjects(conn)
    if allowed is not None and subject_id not in allowed:
        conn.close()
        abort(403)
    return allowed


def chunks(items, size=400):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def exam_attempts(conn, exam_id):
    """Every submitted attempt of an exam, with the combined scores worked out."""
    rows = conn.execute("""SELECT a.id AS attempt_id, a.user_id, u.username, u.full_name,
                                  u.class_name AS student_class, e.title, e.class_name, e.obj_marks,
                                  a.score, a.total, a.theory_score, a.theory_max, a.theory_marked,
                                  a.started_at, a.submitted_at, a.question_order
                           FROM attempts a JOIN users u ON u.id = a.user_id JOIN exams e ON e.id = a.exam_id
                           WHERE a.exam_id = ? AND a.submitted_at IS NOT NULL
                           ORDER BY u.full_name, u.username""", (exam_id,)).fetchall()
    out = []
    for r in rows:
        d = summarise(r)
        d["minutes"] = minutes_taken(d)
        d["grade"] = grade_of(d["percentage"]) if d["percentage"] is not None else ""
        out.append(d)
    return out


def question_data(conn, attempts):
    """Objective and theory question analysis, worked out from what the students answered."""
    obj_had, theory_had = {}, {}                 # question id -> [attempt ids that had it]
    for r in attempts:
        try:
            order = json.loads(r["question_order"] or "[]")
        except ValueError:
            order = []
        for item in order:
            (theory_had if item.get("t") else obj_had).setdefault(item["q"], []).append(r["attempt_id"])
    qids = list(obj_had) + list(theory_had)
    meta, answers = {}, {}
    for part in chunks(qids):
        marks = ",".join("?" * len(part))
        for q in conn.execute(f"SELECT * FROM questions WHERE id IN ({marks})", part):
            meta[q["id"]] = q
    attempt_ids = [r["attempt_id"] for r in attempts]
    for part in chunks(attempt_ids):
        marks = ",".join("?" * len(part))
        for a in conn.execute(f"""SELECT attempt_id, question_id, chosen, text_answer, awarded
                                  FROM answers WHERE attempt_id IN ({marks})""", part):
            answers[(a["attempt_id"], a["question_id"])] = a

    # strong and weak groups (top and bottom 27% by objective score) for the discrimination index
    scored = [(r["score"] / r["total"], r["attempt_id"]) for r in attempts if r["total"]]
    scored.sort(reverse=True)
    k = max(1, round(0.27 * len(scored)))
    upper = {a for _, a in scored[:k]} if len(scored) >= MIN_FOR_FLAGS else set()
    lower = {a for _, a in scored[-k:]} if len(scored) >= MIN_FOR_FLAGS else set()

    objective = []
    for qid, had in obj_had.items():
        q = meta.get(qid)
        if not q:
            continue
        counts = {"A": 0, "B": 0, "C": 0, "D": 0}
        for aid in had:
            a = answers.get((aid, qid))
            if a and a["chosen"] in counts:
                counts[a["chosen"]] += 1
        n_had, answered = len(had), sum(counts.values())
        correct = counts[q["correct"]]
        pct = round(correct / n_had * 100, 1) if n_had else 0
        wrong = {k2: v for k2, v in counts.items() if k2 != q["correct"]}
        top_wrong = max(wrong, key=wrong.get) if any(wrong.values()) else None
        disc = None
        up = [a for a in had if a in upper]
        lo = [a for a in had if a in lower]
        if len(up) >= 3 and len(lo) >= 3:
            p = lambda group: sum(1 for a in group if (answers.get((a, qid)) or {"chosen": None})["chosen"] == q["correct"]) / len(group)
            disc = round(p(up) - p(lo), 2)
        flag = ""
        if n_had >= MIN_FOR_FLAGS:
            if top_wrong and wrong[top_wrong] > correct:
                flag = f"Most students chose {top_wrong}, not the key ({q['correct']}). Check the answer key and the wording."
            elif disc is not None and disc < 0:
                flag = "Weaker students did better than stronger ones. Check the question."
        objective.append({
            "id": qid, "text": q["question"], "topic": q["topic"] or "", "key": q["correct"],
            "n_had": n_had, "answered": answered, "correct_count": correct,
            "skipped": n_had - answered, "pct": pct,
            "option_counts": counts,
            "options": {k2: round(v / n_had * 100, 1) if n_had else 0 for k2, v in counts.items()},
            "top_wrong": top_wrong,
            "top_wrong_pct": round(wrong[top_wrong] / n_had * 100, 1) if top_wrong and n_had else 0,
            "difficulty": "Easy" if pct >= 80 else ("Hard" if pct < 40 else "Medium"),
            "disc": disc, "flag": flag, "judged": n_had >= MIN_FOR_FLAGS})

    theory = []
    for qid, had in theory_had.items():
        q = meta.get(qid)
        if not q:
            continue
        got = [answers.get((aid, qid)) for aid in had]
        written = sum(1 for a in got if a and (a["text_answer"] or "").strip())
        marked = [a["awarded"] for a in got if a and a["awarded"] is not None]
        maxm = q["marks"] or 0
        theory.append({
            "id": qid, "text": q["question"], "topic": q["topic"] or "", "max": maxm, "n_had": len(had),
            "written": written, "n_marked": len(marked),
            "mean": round(statistics.fmean(marked), 1) if marked else None,
            "mean_pct": round(statistics.fmean(marked) / maxm * 100, 1) if marked and maxm else None,
            "full": round(sum(1 for m in marked if maxm and m >= maxm) / len(marked) * 100) if marked else None,
            "zero": round(sum(1 for m in marked if m == 0) / len(marked) * 100) if marked else None})

    topics = {}
    for o in objective:
        if o["topic"]:
            t = topics.setdefault(o["topic"], {"topic": o["topic"], "got": 0, "of": 0, "questions": 0})
            t["got"] += o["correct_count"]; t["of"] += o["n_had"]; t["questions"] += 1
    for t in theory:
        if t["topic"] and t["mean_pct"] is not None:
            tt = topics.setdefault(t["topic"], {"topic": t["topic"], "got": 0, "of": 0, "questions": 0})
            tt["got"] += t["mean_pct"] / 100 * t["n_marked"]; tt["of"] += t["n_marked"]; tt["questions"] += 1
    topic_rows = [{"topic": t["topic"], "questions": t["questions"],
                   "pct": round(t["got"] / t["of"] * 100, 1) if t["of"] else None}
                  for t in topics.values()]
    topic_rows.sort(key=lambda t: (t["pct"] is None, t["pct"]))
    objective.sort(key=lambda o: (o["pct"], o["id"]))
    return objective, theory, topic_rows



def _chart_png(fig):
    import base64
    from matplotlib import pyplot as plt
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")

def analytics_charts(objective, topics, histogram=None):
    """Render clean, readable charts from real counts. Chart failures are logged, not hidden."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import pyplot as plt
        charts = {}
        if histogram:
            fig, ax = plt.subplots(figsize=(10, 4.2))
            counts = [h["count"] for h in histogram]
            labels = [h["label"] for h in histogram]
            colors = ["#DC5454" if i < 4 else "#D99B24" if i < 7 else "#239A68" for i in range(len(histogram))]
            bars = ax.bar(labels, counts, color=colors, edgecolor="white", linewidth=.6)
            ax.set_title("Score distribution · students by score band", pad=12, fontweight="bold")
            ax.set_xlabel("Score range (%)")
            ax.set_ylabel("Number of students")
            ax.grid(axis="y", alpha=.2)
            ax.set_axisbelow(True)
            for bar, value in zip(bars, counts):
                ax.annotate(str(value), (bar.get_x() + bar.get_width()/2, bar.get_height()),
                            xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)
            fig.tight_layout()
            charts["score_distribution"] = _chart_png(fig)
        if objective:
            # Plot hardest at the top: barh places the first row at the bottom.
            data = sorted(objective, key=lambda q: (q["pct"], q["id"]))[:12][::-1]
            fig, ax = plt.subplots(figsize=(10, max(4.0, len(data) * .42)))
            colors = ["#DC5454" if q["pct"] < 40 else "#D99B24" if q["pct"] < 70 else "#239A68" for q in data]
            bars = ax.barh([f'Q{q["id"]}' for q in data], [q["pct"] for q in data], color=colors, height=.68)
            ax.set_xlim(0, 100)
            ax.set_xlabel("Students correct (%)")
            ax.set_title("Question accuracy · hardest first", pad=12, fontweight="bold")
            ax.text(0.01, 1.01, "Each row shows correct answers / students who saw the question. With one student, accuracy is 0% or 100%.", transform=ax.transAxes, fontsize=8, color="#526078")
            ax.grid(axis="x", alpha=.2)
            ax.set_axisbelow(True)
            zero_rows = [q for q in data if q["pct"] == 0]
            if zero_rows:
                ax.scatter([0] * len(zero_rows), [f'Q{q["id"]}' for q in zero_rows],
                          color="#DC5454", s=32, zorder=4, clip_on=False)
            for bar, q in zip(bars, data):
                ax.text(min(q["pct"] + 1.2, 96), bar.get_y() + bar.get_height()/2,
                        f'{q["correct_count"]}/{q["n_had"]}  ({q["pct"]:.1f}%)', va="center", fontsize=8, color="#26344a", fontweight="bold")
            fig.tight_layout()
            charts["question_accuracy"] = _chart_png(fig)

            # Show every selection as a percentage of all students who saw the question.
            # Skips are a separate segment, so every bar totals 100%.
            data = sorted(objective, key=lambda q: (q["pct"], q["id"]))[:8][::-1]
            fig, ax = plt.subplots(figsize=(10, max(4.2, len(data) * .5)))
            option_colors = {"A": "#3B82F6", "B": "#06B6D4", "C": "#D99B24", "D": "#8B9AAF"}
            left = [0.0] * len(data)
            for option in "ABCD":
                vals = [q["options"][option] for q in data]
                colors = ["#239A68" if q["key"] == option else option_colors[option] for q in data]
                ax.barh([f'Q{q["id"]}' for q in data], vals, left=left, label=option,
                        color=colors, edgecolor="white", linewidth=.5, height=.68)
                for idx, (v, q) in enumerate(zip(vals, data)):
                    if v >= 8:
                        ax.text(left[idx] + v/2, idx, f'{option} {q["option_counts"][option]} ({v:.0f}%)',
                                va="center", ha="center", fontsize=7, color="white" if v >= 16 else "#26344a")
                left = [a + b for a, b in zip(left, vals)]
            skipped = [q["skipped"] / q["n_had"] * 100 if q["n_had"] else 0 for q in data]
            ax.barh([f'Q{q["id"]}' for q in data], skipped, left=left, label="Skipped",
                    color="#E5EAF0", edgecolor="white", linewidth=.5, height=.68)
            for idx, (v, q) in enumerate(zip(skipped, data)):
                if v >= 8:
                    ax.text(left[idx] + v/2, idx, f'Skip {q["skipped"]} ({v:.0f}%)',
                            va="center", ha="center", fontsize=7, color="#344054")
            from matplotlib.patches import Patch
            legend_items = [Patch(facecolor=option_colors[k], label=k) for k in "ABCD"]
            legend_items += [Patch(facecolor="#239A68", label="Correct key"), Patch(facecolor="#E5EAF0", label="Skipped")]
            ax.set_xlim(0, 100)
            ax.set_xlabel("")
            ax.set_title("Answer-choice distribution · who selected A, B, C or D", pad=12, fontweight="bold")
            ax.text(0.01, 1.01, "Stacked segments are option-selection percentages; labels and table below include actual counts.", transform=ax.transAxes, fontsize=8, color="#526078")
            ax.legend(handles=legend_items, ncol=6, loc="lower center", bbox_to_anchor=(.5, -.19), frameon=False)
            ax.grid(axis="x", alpha=.18)
            ax.set_axisbelow(True)
            fig.subplots_adjust(bottom=.18, top=.88)
            charts["option_distribution"] = _chart_png(fig)
        if topics:
            data = sorted([t for t in topics if t["pct"] is not None], key=lambda t: t["pct"])[:12][::-1]
            if data:
                fig, ax = plt.subplots(figsize=(10, max(3.8, len(data) * .42)))
                topic_colors = ["#DC5454" if t["pct"] < 40 else "#D99B24" if t["pct"] < 70 else "#239A68" for t in data]
                bars = ax.barh([t["topic"] for t in data], [t["pct"] for t in data], color=topic_colors, height=.68)
                ax.set_xlim(0, 100)
                ax.set_xlabel("Topic mastery (%)")
                ax.set_title("Topic mastery · weakest first", pad=12, fontweight="bold")
                ax.grid(axis="x", alpha=.2)
                ax.set_axisbelow(True)
                for bar, t in zip(bars, data):
                    ax.text(min(t["pct"] + 1.2, 96), bar.get_y() + bar.get_height()/2,
                            f'{t["pct"]:.1f}%', va="center", fontsize=8)
                fig.tight_layout()
                charts["topic_mastery"] = _chart_png(fig)
        return charts
    except Exception as exc:
        import logging
        logging.exception("Analytics chart generation failed: %s", exc)
        return {}

def build_report(conn, exam_id, pass_mark):
    exam = conn.execute("""SELECT e.*, s.name AS subject FROM exams e JOIN subjects s ON s.id = e.subject_id
                           WHERE e.id = ?""", (exam_id,)).fetchone()
    if not exam:
        conn.close()
        abort(404)
    allowed_or_403(conn, exam["subject_id"])
    finalize_expired(conn)
    attempts = exam_attempts(conn, exam_id)
    scored = [r for r in attempts if r["percentage"] is not None]
    pending = [r for r in attempts if r["pending"]]
    pcts = [r["percentage"] for r in scored]
    stats = describe(pcts)
    ranking = rank(scored)
    grades = []
    for low, grade, word in GRADES:
        n = sum(1 for r in scored if r["grade"] == grade)
        grades.append({"grade": grade, "word": word, "from": low, "count": n,
                       "share": round(n / len(scored) * 100) if scored else 0})
    bins = [0] * 10
    for p in pcts:
        bins[min(int(p // 10), 9)] += 1
    top = max(bins) if bins else 0
    histogram = [{"label": f"{i * 10}-{i * 10 + 9 if i < 9 else 100}", "count": c,
                  "height": round(c / top * 100) if top else 0} for i, c in enumerate(bins)]
    obj_pcts = [r["obj_score"] / r["obj_max"] * 100 for r in scored if r["obj_max"]]
    th_pcts = [r["theory_score"] / r["theory_max"] * 100 for r in scored if r["has_theory"] and r["theory_max"]]
    times = [r["minutes"] for r in attempts if r["minutes"] is not None]
    summary = {
        "stats": stats, "n_sat": len(attempts), "n_scored": len(scored), "n_pending": len(pending),
        "pass_mark": pass_mark, "passed": sum(1 for p in pcts if p >= pass_mark),
        "credit": sum(1 for p in pcts if p >= CREDIT_FROM),
        "obj_mean": round(statistics.fmean(obj_pcts), 1) if obj_pcts else None,
        "theory_mean": round(statistics.fmean(th_pcts), 1) if th_pcts else None,
        "time_mean": round(statistics.fmean(times), 1) if times else None}
    objective, theory, topics = question_data(conn, attempts)
    charts = analytics_charts(objective, topics, histogram)
    insights = []
    if objective:
        hardest = min(objective, key=lambda o: (o["pct"], o["id"]))
        insights.append({"kind": "question", "title": f"Q{hardest['id']} is the hardest question",
                       "detail": f"Only {hardest['correct_count']} of {hardest['n_had']} students got it right ({hardest['pct']}%)."})
        distractors = [o for o in objective if o["top_wrong"] and o["top_wrong_pct"] > 0]
        if distractors:
            most = max(distractors, key=lambda o: (o["option_counts"][o["top_wrong"]], -o["id"]))
            insights.append({"kind": "distractor", "title": f"Option {most['top_wrong']} attracts the most wrong answers on Q{most['id']}",
                           "detail": f"{most['option_counts'][most['top_wrong']]} students selected it. Key: {most['key']}. Review the explanation and distractor wording."})
    weak_topics = [t for t in topics if t["pct"] is not None]
    if weak_topics:
        weak = min(weak_topics, key=lambda t: (t["pct"], t["topic"]))
        insights.append({"kind": "topic", "title": f"{weak['topic']} is the weakest topic",
                       "detail": f"Average mastery is {weak['pct']}% across {weak['questions']} question(s). Consider revisiting this topic."})
    return {"charts": charts, "exam": exam, "summary": summary, "grades": grades, "histogram": histogram, "ranking": ranking,
            "pending": pending, "objective": objective, "theory": theory, "topics": topics, "insights": insights}


def list_filters():
    return (request.args.get("subject", type=int), clean_class(request.args.get("cls", "")),
            request.args.get("q", "").strip(), bool(request.args.get("archived")))


@bp.route("/teacher/analytics")
@login_required("teacher")
def index():
    subject_id, class_name, text, archived = list_filters()
    conn = get_db()
    finalize_expired(conn)
    allowed = teacher_subjects(conn)
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    if allowed is not None:
        subjects = [s for s in subjects if s["id"] in allowed]
    sql = """SELECT e.id, e.title, e.class_name, e.archived, s.name AS subject,
               (SELECT COUNT(*) FROM attempts a WHERE a.exam_id = e.id AND a.submitted_at IS NOT NULL) AS sat,
               (SELECT COUNT(*) FROM attempts a WHERE a.exam_id = e.id AND a.submitted_at IS NOT NULL
                  AND a.theory_max > 0 AND a.theory_marked = 0) AS pending
             FROM exams e JOIN subjects s ON s.id = e.subject_id WHERE 1 = 1"""
    args = []
    if not archived:
        sql += " AND e.archived = 0"
    if allowed is not None:
        sql += " AND e.subject_id IN (%s)" % ",".join("?" * len(allowed)) if allowed else " AND 0"
        args += allowed
    if subject_id:
        sql += " AND e.subject_id = ?"
        args.append(subject_id)
    frag, extra = class_where(class_name, "e.class_name")
    sql += frag
    args += extra
    if text:
        sql += " AND e.title LIKE ?"
        args.append(f"%{text}%")
    exams = conn.execute(sql + " ORDER BY e.id DESC LIMIT 100", args).fetchall()
    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM exams WHERE class_name != '' ORDER BY class_name")]
    conn.close()
    return render_template("analytics.html", exams=exams, subjects=subjects, classes=classes,
                           subject_id=subject_id, class_name=class_name, text=text, archived=archived)


@bp.route("/teacher/analytics/exam/<int:exam_id>")
@login_required("teacher")
def exam_report(exam_id):
    conn = get_db()
    report = build_report(conn, exam_id, pass_mark_from_request())
    conn.close()
    return render_template("analytics_exam.html", **report, grade_scale=GRADES, credit_from=CREDIT_FROM,
                           min_for_flags=MIN_FOR_FLAGS)


def autosize(ws):
    for col in ws.columns:
        width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 70)


@bp.route("/teacher/analytics/exam/<int:exam_id>/export")
@login_required("teacher")
def exam_export(exam_id):
    conn = get_db()
    rep = build_report(conn, exam_id, pass_mark_from_request())
    conn.close()
    ex, sm = rep["exam"], rep["summary"]
    st = sm["stats"] or {}
    facts = [("Exam", ex["title"]), ("Subject", ex["subject"]), ("Class", ex["class_name"] or "all"),
             ("Students who sat the exam", sm["n_sat"]), ("Counted in the statistics", sm["n_scored"]),
             ("Waiting for theory marking", sm["n_pending"]), ("Average %", st.get("mean", "")),
             ("Median %", st.get("median", "")), ("Highest %", st.get("high", "")), ("Lowest %", st.get("low", "")),
             (f"Passed (at least {sm['pass_mark']:g}%)", sm["passed"]), ("Credit or better (C6 and above)", sm["credit"]),
             ("Objective average %", sm["obj_mean"] if sm["obj_mean"] is not None else ""),
             ("Theory average %", sm["theory_mean"] if sm["theory_mean"] is not None else ""),
             ("Average time taken (minutes)", sm["time_mean"] if sm["time_mean"] is not None else "")]
    sheets = {
        "Summary": pd.DataFrame(facts, columns=["Measure", "Value"]),
        "Ranking": pd.DataFrame([{
            "Position": r["position"], "Username": r["username"], "Full Name": r["full_name"],
            "Class": r["student_class"], "Objective": r["obj_score"], "Objective Max": r["obj_max"],
            "Theory": r["theory_score"] if r["has_theory"] else "", "Theory Max": r["theory_max"] if r["has_theory"] else "",
            "Total": r["total_score"], "Total Max": r["total_max"], "Percentage": r["percentage"],
            "Grade": r["grade"], "Minutes": r["minutes"]} for r in rep["ranking"]]),
        "Grades": pd.DataFrame([{"Grade": g["grade"], "Meaning": g["word"], "From %": g["from"],
                                 "Students": g["count"], "Share %": g["share"]} for g in rep["grades"]]),
        "Objective questions": pd.DataFrame([{
            "Question": o["text"], "Topic": o["topic"], "Key": o["key"], "Had it": o["n_had"],
            "Correct %": o["pct"], "A %": o["options"]["A"], "B %": o["options"]["B"], "C %": o["options"]["C"],
            "D %": o["options"]["D"], "Skipped": o["skipped"], "Difficulty": o["difficulty"],
            "Discrimination": o["disc"] if o["disc"] is not None else "", "Note": o["flag"]} for o in rep["objective"]]),
        "Theory questions": pd.DataFrame([{
            "Question": t["text"], "Topic": t["topic"], "Marks": t["max"], "Had it": t["n_had"], "Answered": t["written"],
            "Marked": t["n_marked"], "Average mark": t["mean"] if t["mean"] is not None else "",
            "Average %": t["mean_pct"] if t["mean_pct"] is not None else "",
            "Full marks %": t["full"] if t["full"] is not None else "", "Zero %": t["zero"] if t["zero"] is not None else ""}
            for t in rep["theory"]]),
        "Topics": pd.DataFrame([{"Topic": t["topic"], "Questions": t["questions"],
                                 "Average %": t["pct"] if t["pct"] is not None else ""} for t in rep["topics"]]),
    }
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        used = set()
        for name, frame in sheets.items():
            if frame.empty and name not in ("Summary",):
                frame = pd.DataFrame({"Info": ["Nothing to show for this exam yet"]})
            sn = sheet_name(name, used)
            frame.to_excel(writer, sheet_name=sn, index=False)
            autosize(writer.sheets[sn])
    out.seek(0)
    return send_file(out, as_attachment=True, download_name=f"analysis_{now().strftime('%Y%m%d_%H%M')}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def student_percentages(conn, exam_id, cache):
    if exam_id not in cache:
        cache[exam_id] = [r["percentage"] for r in exam_attempts(conn, exam_id) if r["percentage"] is not None]
    return cache[exam_id]


@bp.route("/teacher/analytics/student/<int:uid>")
@login_required("teacher")
def student_profile(uid):
    conn = get_db()
    finalize_expired(conn)
    user = conn.execute("SELECT id, username, full_name, class_name FROM users WHERE id=? AND role='student'",
                        (uid,)).fetchone()
    if not user:
        conn.close()
        abort(404)
    allowed = teacher_subjects(conn)
    rows = conn.execute("""SELECT a.id AS attempt_id, e.id AS exam_id, e.title, e.class_name, e.obj_marks,
                                  e.subject_id, s.name AS subject, a.score, a.total, a.theory_score,
                                  a.theory_max, a.theory_marked, a.submitted_at
                           FROM attempts a JOIN exams e ON e.id = a.exam_id JOIN subjects s ON s.id = e.subject_id
                           WHERE a.user_id = ? AND a.submitted_at IS NOT NULL
                           ORDER BY a.submitted_at DESC""", (uid,)).fetchall()
    cache, history, by_subject = {}, [], {}
    for r in rows:
        if allowed is not None and r["subject_id"] not in allowed:
            continue
        d = summarise(r)
        others = student_percentages(conn, d["exam_id"], cache)
        if d["percentage"] is not None and others:
            d["class_mean"] = round(statistics.fmean(others), 1)
            d["position"] = 1 + sum(1 for p in others if p > d["percentage"])
            d["of"] = len(others)
            d["grade"] = grade_of(d["percentage"])
            by_subject.setdefault(d["subject"], []).append(d["percentage"])
        history.append(d)
    subject_rows = [{"subject": k, "exams": len(v), "mean": round(statistics.fmean(v), 1)}
                    for k, v in sorted(by_subject.items())]
    overall = round(statistics.fmean([p for v in by_subject.values() for p in v]), 1) if by_subject else None
    conn.close()
    return render_template("analytics_student.html", user=user, history=history,
                           subject_rows=subject_rows, overall=overall)


@bp.route("/teacher/analytics/compare")
@login_required("teacher")
def compare():
    subject_id = request.args.get("subject", type=int)
    class_name = clean_class(request.args.get("cls", ""))
    pass_mark = pass_mark_from_request()
    conn = get_db()
    finalize_expired(conn)
    allowed = teacher_subjects(conn)
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    if allowed is not None:
        subjects = [s for s in subjects if s["id"] in allowed]
    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM exams WHERE class_name != '' ORDER BY class_name")]
    exams, by_class = [], []
    if subject_id:
        allowed_or_403(conn, subject_id)
        frag, args = class_where(class_name, "e.class_name")
        rows = conn.execute(f"""SELECT a.id AS attempt_id, e.id AS exam_id, e.title, e.class_name, e.obj_marks,
                                       a.score, a.total, a.theory_score, a.theory_max, a.theory_marked,
                                       a.submitted_at
                                FROM attempts a JOIN exams e ON e.id = a.exam_id
                                WHERE e.subject_id = ? AND a.submitted_at IS NOT NULL {frag}""",
                            [subject_id] + args).fetchall()
        groups, class_groups = {}, {}
        for r in rows:
            d = summarise(r)
            g = groups.setdefault(d["exam_id"], {"exam_id": d["exam_id"], "title": d["title"],
                                                 "class_name": d["class_name"], "first": d["submitted_at"], "p": [], "pending": 0})
            g["first"] = min(g["first"], d["submitted_at"])
            if d["percentage"] is None:
                g["pending"] += 1
            else:
                g["p"].append(d["percentage"])
                class_groups.setdefault(d["class_name"] or "all", []).append(d["percentage"])
        for g in groups.values():
            p = g["p"]
            g.update({"n": len(p), "mean": round(statistics.fmean(p), 1) if p else None,
                      "median": round(statistics.median(p), 1) if p else None,
                      "pass_rate": round(sum(1 for x in p if x >= pass_mark) / len(p) * 100) if p else None,
                      "date": (g["first"] or "")[:10]})
            exams.append(g)
        exams.sort(key=lambda g: (g["first"] or "", g["exam_id"]))
        for name, p in sorted(class_groups.items()):
            by_class.append({"class_name": name, "n": len(p), "mean": round(statistics.fmean(p), 1),
                             "pass_rate": round(sum(1 for x in p if x >= pass_mark) / len(p) * 100)})
    conn.close()
    return render_template("analytics_compare.html", subjects=subjects, classes=classes, subject_id=subject_id,
                           class_name=class_name, exams=exams, by_class=by_class, pass_mark=pass_mark)


@bp.route("/teacher/analytics/insights", methods=["GET", "POST"])
@login_required("teacher")
def insights():
    """Cross-exam topic mastery, growth, early-warning indicators and teacher interventions."""
    conn = get_db()
    finalize_expired(conn)
    allowed = teacher_subjects(conn)
    subjects = conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    if allowed is not None:
        subjects = [s for s in subjects if s["id"] in allowed]
    subject_id = request.args.get("subject", type=int) or request.form.get("subject", type=int)
    if subject_id and allowed is not None and subject_id not in allowed:
        conn.close(); abort(403)
    if request.method == "POST":
        student_id = request.form.get("student_id", type=int)
        action = request.form.get("action", "").strip()
        topic = request.form.get("topic", "").strip()
        review_date = request.form.get("review_date", "").strip()
        if student_id and subject_id and action:
            conn.execute("INSERT INTO analytics_interventions(student_id,subject_id,topic,action,status,created_at,review_date,teacher_id) VALUES(?,?,?,?,?,?,?,?)",
                         (student_id, subject_id, topic, action, "Planned", now().strftime(FMT), review_date, session["user_id"]))
            conn.commit()
        conn.close()
        return redirect(url_for("analytics.insights", subject=subject_id))

    # Submitted attempts only; teacher visibility is limited to assigned subjects.
    sql = """SELECT a.id attempt_id,a.user_id,a.score,a.total,a.theory_score,a.theory_max,a.theory_marked,a.submitted_at,
                    e.id exam_id,e.subject_id,e.title,e.title exam_title,e.obj_marks,e.class_name,s.name subject,u.full_name,u.username,u.class_name student_class,a.question_order
             FROM attempts a JOIN exams e ON e.id=a.exam_id JOIN subjects s ON s.id=e.subject_id JOIN users u ON u.id=a.user_id
             WHERE a.submitted_at IS NOT NULL AND u.role='student'"""
    args=[]
    if allowed is not None:
        sql += " AND e.subject_id IN (%s)" % (",".join("?"*len(allowed)) if allowed else "NULL")
        args += allowed
    if subject_id:
        sql += " AND e.subject_id=?"; args.append(subject_id)
    sql += " ORDER BY a.submitted_at ASC,a.id ASC"
    attempts = conn.execute(sql,args).fetchall()
    student_history = {}
    for row in attempts:
        r = summarise(row)
        if r["percentage"] is None: continue
        student_history.setdefault(row["user_id"], []).append({"pct":r["percentage"],"date":row["submitted_at"],"title":row["exam_title"],"subject":row["subject"],"class":row["student_class"]})
    growth=[]; alerts=[]
    for uid, history in student_history.items():
        u=history[-1]
        recent=history[-3:]
        avg=round(statistics.fmean(x["pct"] for x in recent),1)
        trend=round(recent[-1]["pct"]-recent[0]["pct"],1) if len(recent)>1 else 0
        reasons=[]
        if avg < 50: reasons.append("Recent average below 50%")
        if len(recent)>=2 and trend <= -15: reasons.append("Sharp score decline")
        if reasons: alerts.append({"id":uid,"name":(conn.execute("SELECT full_name,username,class_name FROM users WHERE id=?",(uid,)).fetchone()["full_name"] or conn.execute("SELECT username FROM users WHERE id=?",(uid,)).fetchone()["username"]),"class":u["class"],"avg":avg,"trend":trend,"n":len(history),"reasons":reasons})
        growth.append({"id":uid,"name":(conn.execute("SELECT full_name,username FROM users WHERE id=?",(uid,)).fetchone()["full_name"] or conn.execute("SELECT username FROM users WHERE id=?",(uid,)).fetchone()["username"]),"class":u["class"],"count":len(history),"avg":round(statistics.fmean(x["pct"] for x in history),1),"first":history[0]["pct"],"latest":history[-1]["pct"],"change":round(history[-1]["pct"]-history[0]["pct"],1),"history":history[-8:]})
    growth.sort(key=lambda x:(-x["change"],x["name"].lower()))
    alerts.sort(key=lambda x:(x["avg"],x["name"].lower()))

    # Aggregate topic results from the actual questions students received.
    topic_acc={}
    for row in attempts:
        try: order=json.loads(row["question_order"] or "[]")
        except (TypeError,ValueError): order=[]
        qids=[item.get("q") for item in order if not item.get("t") and item.get("q")]
        if not qids: continue
        ans=conn.execute("SELECT question_id,chosen FROM answers WHERE attempt_id=?",(row["attempt_id"])) .fetchall()
        answer_map={a["question_id"]:a["chosen"] for a in ans}
        qs=conn.execute("SELECT id,topic,correct FROM questions WHERE id IN (%s)" % ",".join("?"*len(qids)),qids).fetchall()
        for q in qs:
            topic=(q["topic"] or "Uncategorized"); t=topic_acc.setdefault(topic,{"topic":topic,"seen":0,"correct":0,"student_ids":set()})
            t["seen"]+=1; t["student_ids"].add(row["user_id"]); t["correct"]+=int(answer_map.get(q["id"])==q["correct"])
    topic_rows=[{"topic":t["topic"],"seen":t["seen"],"students":len(t["student_ids"]),"pct":round(t["correct"]/t["seen"]*100,1) if t["seen"] else 0} for t in topic_acc.values()]
    topic_rows.sort(key=lambda t:(t["pct"],t["topic"].lower()))
    interventions_sql="SELECT i.*,u.full_name,u.username,u.class_name,s.name subject FROM analytics_interventions i JOIN users u ON u.id=i.student_id JOIN subjects s ON s.id=i.subject_id WHERE 1=1"
    iv_args=[]
    if allowed is not None:
        interventions_sql += " AND i.subject_id IN (%s)" % (",".join("?"*len(allowed)) if allowed else "NULL"); iv_args += allowed
    if subject_id:
        interventions_sql += " AND i.subject_id=?"; iv_args.append(subject_id)
    interventions_sql += " ORDER BY CASE i.status WHEN 'Planned' THEN 0 WHEN 'In progress' THEN 1 ELSE 2 END, i.id DESC"
    interventions=conn.execute(interventions_sql,iv_args).fetchall()
    students=conn.execute("SELECT id,full_name,username,class_name FROM users WHERE role='student' ORDER BY class_name,full_name").fetchall()
    if allowed is not None:
        # Only students who have attempted an exam in an assigned subject are offered.
        visible_ids=set(student_history); students=[st for st in students if st["id"] in visible_ids]
    conn.close()
    return render_template("analytics_insights.html",subjects=subjects,subject_id=subject_id,topics=topic_rows,alerts=alerts,growth=growth,interventions=interventions,students=students)

@bp.route("/teacher/analytics/intervention/<int:intervention_id>/update", methods=["POST"])
@login_required("teacher")
def update_intervention(intervention_id):
    conn=get_db(); allowed=teacher_subjects(conn)
    row=conn.execute("SELECT subject_id FROM analytics_interventions WHERE id=?",(intervention_id,)).fetchone()
    if not row: conn.close(); abort(404)
    if allowed is not None and row["subject_id"] not in allowed: conn.close(); abort(403)
    status=request.form.get("status", "Planned")
    if status not in ("Planned","In progress","Completed"): status="Planned"
    outcome=request.form.get("outcome","").strip()
    conn.execute("UPDATE analytics_interventions SET status=?,outcome=? WHERE id=?",(status,outcome,intervention_id)); conn.commit(); conn.close()
    return redirect(url_for("analytics.insights",subject=request.form.get("subject",type=int)))

# Advanced diagnostic dashboard modules
from analytics_diagnostics import (question_psychometrics, student_topic_matrix,
    longitudinal_and_alerts, cognitive_breakdown, teaching_takeaways)


def diagnostic_payload(conn, exam_id):
    """Collect exam-level item, topic, cognitive and timing evidence for diagnostics."""
    exam=conn.execute("SELECT e.*,s.name subject FROM exams e JOIN subjects s ON s.id=e.subject_id WHERE e.id=?",(exam_id,)).fetchone()
    if not exam:
        abort(404)
    allowed_or_403(conn,exam["subject_id"])
    attempts=exam_attempts(conn,exam_id)
    attempt_scores={r["attempt_id"]:float(r["percentage"]) for r in attempts if r.get("percentage") is not None}
    attempt_by_id={r["attempt_id"]:r for r in attempts}
    observations={}; qmeta={}; topic_records=[]; cognitive_records=[]
    for r in attempts:
        try: order=json.loads(r.get("question_order") or "[]")
        except (TypeError,ValueError): order=[]
        qids=[int(x.get("q")) for x in order if x.get("q") and not x.get("t")]
        if not qids: continue
        answers={a["question_id"]:a for a in conn.execute("SELECT question_id,chosen,seconds_spent FROM answers WHERE attempt_id=?",(r["attempt_id"],))}
        marks=",".join("?"*len(qids))
        for q in conn.execute(f"SELECT id,question,topic,correct,cognitive_tag,option_a,option_b,option_c,option_d FROM questions WHERE id IN ({marks})",qids):
            qmeta[q["id"]]=q
            a=answers.get(q["id"]); chosen=(a["chosen"] or "").upper() if a else ""
            ok=chosen==q["correct"]
            observations.setdefault(q["id"],[]).append({"attempt_id":r["attempt_id"],"chosen":chosen,"is_correct":ok,"seconds_spent":a["seconds_spent"] if a else None})
            topic=q["topic"] or "Uncategorized"
            topic_records.append({"student_id":r["user_id"],"student_name":r["full_name"] or r["username"],"topic":topic,"correct":int(ok),"seen":1})
            cognitive_records.append({"cognitive_tag":q["cognitive_tag"],"correct":int(ok),"seen":1})
    qrows=[{"id":qid,"text":q["question"],"topic":q["topic"],"correct":q["correct"],"options":{"A":q["option_a"],"B":q["option_b"],"C":q["option_c"],"D":q["option_d"]},"observations":observations.get(qid,[])} for qid,q in qmeta.items()]
    psych=question_psychometrics(qrows,attempt_scores)
    matrix=student_topic_matrix(topic_records)
    topics=[]
    for i,t in enumerate(matrix["topics"]):
        vals=[r["values"][i] for r in matrix["rows"] if r["values"][i] is not None]
        topics.append({"topic":t,"pct":round(sum(vals)/len(vals),1) if vals else None,"students":len(vals)})
    # Historical trajectory across all submitted exams in the same subject.
    hist=[]
    hrows=conn.execute("""SELECT a.id attempt_id,a.user_id,a.score,a.total,a.theory_score,a.theory_max,a.theory_marked,a.submitted_at,
        e.duration_minutes,e.obj_marks,a.started_at,a.question_order,u.full_name,u.username FROM attempts a JOIN exams e ON e.id=a.exam_id JOIN users u ON u.id=a.user_id
        WHERE e.subject_id=? AND a.submitted_at IS NOT NULL ORDER BY a.submitted_at""",(exam["subject_id"],)).fetchall()
    for h in hrows:
        sm=summarise(h)
        if sm.get("percentage") is None: continue
        total_q=conn.execute("SELECT COUNT(*) FROM answers WHERE attempt_id=? AND (chosen IS NOT NULL OR text_answer IS NOT NULL)",(h["attempt_id"],)).fetchone()[0]
        order_count=0
        try: order_count=len(json.loads(conn.execute("SELECT question_order FROM attempts WHERE id=?",(h["attempt_id"],)).fetchone()[0] or "[]"))
        except Exception: pass
        skip=max(order_count-total_q,0)
        elapsed=None
        try: elapsed=max((datetime.strptime(h["submitted_at"],FMT)-datetime.strptime(h["started_at"],FMT)).total_seconds(),0)
        except (TypeError,ValueError): pass
        hist.append({"student_id":h["user_id"],"student":h["full_name"] or h["username"],"date":h["submitted_at"],"attempt_id":h["attempt_id"],"percentage":sm["percentage"],"skip_rate":skip/order_count*100 if order_count else None,"duration_seconds":elapsed})
    valid_times=[x["duration_seconds"] for x in hist if x.get("duration_seconds") is not None]
    class_median=statistics.median(valid_times) if valid_times else None
    for item in hist: item["class_median_seconds"]=class_median
    growth,alerts=longitudinal_and_alerts(hist)
    cognitive=cognitive_breakdown(cognitive_records)
    class_pct=statistics.fmean([x for x in attempt_scores.values()]) if attempt_scores else None
    takeaways=teaching_takeaways(class_pct,topics,psych,alerts)
    review=[q for q in psych if q["accuracy"] is not None and q["accuracy"]<50]
    return {"exam":exam,"psychometrics":psych,"matrix":matrix,"topics":topics,"growth":growth,"alerts":alerts,
            "cognitive":cognitive,"takeaways":takeaways,"review":review}


@bp.route("/teacher/analytics/exam/<int:exam_id>/diagnostics")
@login_required("teacher")
def diagnostics(exam_id):
    conn=get_db(); data=diagnostic_payload(conn,exam_id); conn.close()
    return render_template("analytics_diagnostics.html",**data)


@bp.route("/teacher/analytics/exam/<int:exam_id>/classroom-review")
@login_required("teacher")
def classroom_review(exam_id):
    conn=get_db(); data=diagnostic_payload(conn,exam_id); conn.close()
    return render_template("analytics_classroom_review.html",exam=data["exam"],questions=data["review"])


@bp.route("/teacher/analytics/exam/<int:exam_id>/remedial/<path:topic>")
@login_required("teacher")
def remedial_quiz(exam_id,topic):
    """Prepare a 10–15 item targeted question set from unattempted bank items.

    This creates a teacher preview, not a live exam; teacher confirms/creates it through
    the existing exam workflow so it cannot unexpectedly publish a test to students.
    """
    conn=get_db(); exam=conn.execute("SELECT * FROM exams WHERE id=?",(exam_id,)).fetchone()
    if not exam: conn.close(); abort(404)
    allowed_or_403(conn,exam["subject_id"])
    student_ids=[r[0] for r in conn.execute("SELECT DISTINCT user_id FROM attempts WHERE exam_id=?",(exam_id,))]
    seen=set()
    if student_ids:
        marks=",".join("?"*len(student_ids))
        for row in conn.execute(f"SELECT DISTINCT an.question_id FROM answers an JOIN attempts a ON a.id=an.attempt_id WHERE a.user_id IN ({marks})",student_ids): seen.add(row[0])
    rows=conn.execute("SELECT * FROM questions WHERE subject_id=? AND class_name=? AND topic=? AND qtype='objective' ORDER BY id",(exam["subject_id"],exam["class_name"] or "",topic)).fetchall()
    candidates=[dict(r) for r in rows if r["id"] not in seen][:15]
    conn.close()
    return render_template("analytics_remedial.html",exam=exam,topic=topic,questions=candidates,minimum=10)
