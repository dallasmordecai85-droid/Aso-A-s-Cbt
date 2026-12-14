"""Diagnostic analytics helpers for ASO A's CBT Exam Prep.

All functions accept ordinary mappings/iterables and are safe for small cohorts.
The dashboard treats absent timing/cognitive metadata as unavailable, never as zero.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from math import sqrt
from statistics import fmean, median
from typing import Any, Iterable, Mapping

COGNITIVE_TAGS = ("Recall/Definition", "Comprehension", "Application/Calculation", "Analysis")


def _corr(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    mx, my = fmean(x), fmean(y)
    numerator = sum((a-mx)*(b-my) for a,b in zip(x,y))
    den = sqrt(sum((a-mx)**2 for a in x) * sum((b-my)**2 for b in y))
    return round(numerator/den, 3) if den else None


def question_psychometrics(question_rows: Iterable[Mapping[str, Any]], attempt_scores: Mapping[int, float]) -> list[dict[str, Any]]:
    """Point-biserial item discrimination, distractor consensus and optional time profile.

    question_rows contain question metadata and answer observations with attempt_id,
    chosen, is_correct and optional seconds_spent. Scores are percentages.
    """
    result=[]
    for q in question_rows:
        obs=list(q.get("observations", [])); valid=[o for o in obs if o.get("attempt_id") in attempt_scores]
        binary=[1.0 if o.get("is_correct") else 0.0 for o in valid]
        scores=[float(attempt_scores[o["attempt_id"]]) for o in valid]
        pb=_corr(binary,scores)
        choices=Counter(str(o.get("chosen") or "").upper() for o in valid if o.get("chosen"))
        wrong={k:v for k,v in choices.items() if k in "ABCD" and k != q.get("correct")}
        wrong_total=sum(wrong.values()); top=max(wrong,key=wrong.get) if wrong else None
        consensus=(wrong[top]/wrong_total*100) if top and wrong_total else 0.0
        times=[float(o["seconds_spent"]) for o in valid if o.get("seconds_spent") is not None and float(o["seconds_spent"])>=0]
        accuracy=(sum(binary)/len(binary)*100) if binary else None
        flags=[]
        if pb is not None and pb < 0: flags.append("Negative discrimination: inspect key, wording and teaching alignment")
        if consensus > 75: flags.append(f"{consensus:.1f}% of wrong selections chose distractor {top}")
        if len(valid)>=10 and flags: quality="⚠️ Possible Key Error or Ambiguous Wording"
        elif flags: quality="Review suggested (small sample)"
        else: quality="No automatic flag"
        conceptual=bool(accuracy is not None and accuracy < 50 and times and fmean(times) > 60)
        rushed=bool(accuracy is not None and accuracy < 50 and times and fmean(times) < 15)
        result.append({"id":q.get("id"),"text":q.get("text",""),"topic":q.get("topic") or "Uncategorized",
            "correct":q.get("correct"),"options":q.get("options",{}),"n":len(valid),"accuracy":round(accuracy,1) if accuracy is not None else None,
            "point_biserial":pb,"top_wrong":top,"wrong_consensus":round(consensus,1),"avg_seconds":round(fmean(times),1) if times else None,
            "time_signal":"Conceptual struggle" if conceptual else ("Possible rushed guessing" if rushed else "Not enough evidence / no signal"),
            "quality_flag":quality,"flags":flags,"choices":dict(choices)})
    return result


def student_topic_matrix(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Build student × topic mastery from rows {student, topic, correct, seen}."""
    acc=defaultdict(lambda:[0,0]); names={}; topics=set()
    for r in records:
        sid=r["student_id"]; topic=r.get("topic") or "Uncategorized"; topics.add(topic)
        names[sid]=r.get("student_name") or str(sid)
        acc[(sid,topic)][0]+=int(r.get("correct",0)); acc[(sid,topic)][1]+=int(r.get("seen",1))
    cols=sorted(topics); rows=[]
    for sid,name in sorted(names.items(),key=lambda x:x[1].lower()):
        cells=[]; total_c=total_n=0
        for topic in cols:
            c,n=acc.get((sid,topic),(0,0)); total_c+=c; total_n+=n
            cells.append(round(c/n*100,1) if n else None)
        rows.append({"student_id":sid,"student":name,"values":cells,"average":round(total_c/total_n*100,1) if total_n else None})
    averages=[]
    for topic in cols:
        c=sum(acc[(sid,topic)][0] for sid in names); n=sum(acc[(sid,topic)][1] for sid in names)
        averages.append(round(c/n*100,1) if n else None)
    return {"topics":cols,"rows":rows,"column_averages":averages}


def longitudinal_and_alerts(history: Iterable[Mapping[str, Any]], pass_mark: float=50.0) -> tuple[list[dict[str,Any]],list[dict[str,Any]]]:
    """History rows ordered by student and date; emits trajectories and transparent alerts."""
    grouped=defaultdict(list)
    for r in history: grouped[r["student_id"]].append(dict(r))
    growth=[]; alerts=[]
    for sid,items in grouped.items():
        items.sort(key=lambda x:(x.get("date") or "",x.get("attempt_id",0)))
        p=[float(x["percentage"]) for x in items if x.get("percentage") is not None]
        if not p: continue
        baseline=fmean(p[:-1]) if len(p)>1 else p[0]
        delta=round(p[-1]-baseline,1); roll=round(fmean(p[-3:]),1)
        last=items[-1]; reasons=[]
        if len(p)>1 and delta <= -15: reasons.append("Latest score is at least 15 percentage points below historical average")
        med_time=last.get("class_median_seconds"); duration=last.get("duration_seconds")
        if med_time and duration and duration < .4*med_time and p[-1] < pass_mark: reasons.append("Rushed completion with a failing score")
        skip=last.get("skip_rate")
        if skip is not None and skip > 15: reasons.append(f"High unanswered rate ({skip:.1f}%)")
        growth.append({"student_id":sid,"student":last.get("student") or str(sid),"history":items,"rolling_average":roll,"baseline":round(baseline,1),"delta":delta,"latest":p[-1]})
        if reasons: alerts.append({"student_id":sid,"student":last.get("student") or str(sid),"latest":p[-1],"reasons":reasons})
    return growth,alerts


def cognitive_breakdown(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    groups=defaultdict(lambda:[0,0])
    for r in records:
        tag=r.get("cognitive_tag") or "Untagged"
        groups[tag][0]+=int(r.get("correct",0)); groups[tag][1]+=int(r.get("seen",1))
    return [{"tag":k,"correct":v[0],"seen":v[1],"pct":round(v[0]/v[1]*100,1) if v[1] else None} for k,v in sorted(groups.items())]


def teaching_takeaways(class_pct: float|None, topics: list[dict[str,Any]], questions: list[dict[str,Any]], alerts: list[dict[str,Any]]) -> list[str]:
    """Rule-based, plain-language teacher actions; does not infer causes as facts."""
    out=[]
    if class_pct is not None: out.append(f"Class average is {class_pct:.1f}%. Compare it with the class median before judging overall performance.")
    weak=[t for t in topics if t.get("pct") is not None and t["pct"]<50]
    if weak:
        weakest=min(weak,key=lambda t:t["pct"]); out.append(f"Revisit {weakest['topic']} ({weakest['pct']:.1f}% mastery); use a short reteach lesson followed by a fresh check.")
    flagged=[q for q in questions if q.get("quality_flag","").startswith("⚠️")]
    if flagged: out.append("Review answer key/wording for: "+", ".join(f"Q{q['id']}" for q in flagged[:5])+" before reusing these items.")
    if alerts: out.append(f"{len(alerts)} student(s) meet early-support rules. Check in individually and record an intervention.")
    return out[:4]
