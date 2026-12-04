"""Analytics (class diagram): attendance percentages, trends, anomalies."""
from collections import defaultdict
from datetime import timedelta
from .. import config
from ..common import now, iso, parse
from ..database import db

ATTENDED = ("PRESENT", "LATE")


def percentage(records) -> int:
    recs = [r for r in records if r["status"] != "PENDING"]
    if not recs:
        return 0
    return round(100 * sum(1 for r in recs if r["status"] in ATTENDED) / len(recs))


def counts(records) -> dict:
    c = {"PRESENT": 0, "LATE": 0, "ABSENT": 0, "PENDING": 0}
    for r in records:
        c[r["status"]] = c.get(r["status"], 0) + 1
    return c


def student_percentages(course_id: str) -> dict:
    by = defaultdict(list)
    for a in db["attendance"].find({"course_id": course_id}):
        by[a["student_id"]].append(a)
    return {sid: percentage(recs) for sid, recs in by.items()}


def low_attendance_students(course_id: str):
    course = db["courses"].find_one({"_id": course_id})
    pcts = student_percentages(course_id)
    out = []
    for sid in course.get("students", []):
        if sid in pcts and pcts[sid] < config.LOW_ATTENDANCE_PERCENT:
            u = db["users"].find_one({"_id": sid}) or {}
            out.append({"id": sid, "name": u.get("name", sid), "percentage": pcts[sid]})
    return sorted(out, key=lambda x: x["percentage"])


def daily_trend(days: int = 7):
    """Institution-wide attendance % per day for the last N days."""
    start = (now() - timedelta(days=days - 1)).date()
    buckets = defaultdict(list)
    for a in db["attendance"].find({}):
        d = parse(a["timestamp"]).date()
        if d >= start:
            buckets[d].append(a)
    return [{"date": (start + timedelta(days=i)).isoformat(),
             "percentage": percentage(buckets.get(start + timedelta(days=i), []))} for i in range(days)]


def _pct(vals, p):
    vals = sorted(vals)
    return round(vals[min(len(vals) - 1, int(len(vals) * p))], 3) if vals else None


def face_match_stats():
    """Real-world distances behind every face check, to help tune FACE_MATCH_THRESHOLD."""
    ok, bad = [], []
    for v in db["verification_log"].find({"face_distance": {"$ne": None}}):
        (bad if v["reason"] == "FACE_MISMATCH" else ok).append(v["face_distance"])
    return {"threshold": config.FACE_MATCH_THRESHOLD,
            "matched": {"n": len(ok), "median": _pct(ok, .5), "p95": _pct(ok, .95), "max": max(ok) if ok else None},
            "rejected": {"n": len(bad), "min": min(bad) if bad else None, "median": _pct(bad, .5)}}


def detect_anomalies(limit: int = 10):
    alerts = []
    for n in db["notifications"].find({"kind": "anomaly"}).sort("created_at", -1).limit(limit):
        alerts.append({"title": n["title"], "message": n["message"], "at": n["created_at"]})
    seen, unique = set(), []
    for a in alerts:
        k = (a["title"], a["message"])
        if k not in seen:
            seen.add(k)
            unique.append(a)
    return unique
