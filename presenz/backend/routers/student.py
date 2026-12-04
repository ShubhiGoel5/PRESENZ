from fastapi import APIRouter, Depends
from pydantic import BaseModel
from ..auth import require
from ..common import now, iso, parse
from ..database import db
from ..services.analytics import percentage, counts
from ..services.face import face_service
from ..services.verification import mark_attendance, refresh_session

router = APIRouter(prefix="/api/student", tags=["student"])
student_only = require("STUDENT")


class EnrollIn(BaseModel):
    descriptor: list[float]


class MarkIn(BaseModel):
    session_id: str
    descriptor: list[float]
    lat: float | None = None
    lng: float | None = None
    accuracy: float | None = None


def _course_card(c):
    t = db["users"].find_one({"_id": c["teacher_id"]}) or {}
    room = db["classrooms"].find_one({"_id": c.get("classroom_id")}) or {}
    return {"id": c["_id"], "code": c["code"], "name": c["name"], "teacher": t.get("name", ""),
            "days": c.get("days", []), "start": c.get("start"), "end": c.get("end"),
            "classroom": room.get("name", ""), "building": room.get("building", "")}


@router.get("/overview")
def overview(user: dict = Depends(student_only)):
    courses = list(db["courses"].find({"students": user["_id"]}))
    active, cards = [], []
    for c in courses:
        recs = list(db["attendance"].find({"student_id": user["_id"], "course_id": c["_id"]}))
        card = _course_card(c)
        card["percentage"] = percentage(recs)
        card["counts"] = counts(recs)
        cards.append(card)
        for s in db["sessions"].find({"course_id": c["_id"], "is_active": True}):
            refresh_session(s)
            s = db["sessions"].find_one({"_id": s["_id"]})
            if s["is_active"]:
                room = db["classrooms"].find_one({"_id": s["classroom_id"]})
                mine = db["attendance"].find_one({"session_id": s["_id"], "student_id": user["_id"]})
                active.append({"session_id": s["_id"], "course": card, "end_time": s["end_time"],
                               "late_after": s["late_after"], "marked": mine["status"] if mine else None,
                               "geofence": {"lat": room["lat"], "lng": room["lng"], "radius": room["radius"], "name": room["name"]}})
    allrecs = list(db["attendance"].find({"student_id": user["_id"]}))
    return {"face_enrolled": face_service.has_embedding(user["_id"]), "courses": cards, "active_sessions": active,
            "overall": percentage(allrecs), "counts": counts(allrecs), "server_time": iso(now())}


@router.post("/face/enroll")
def enroll(body: EnrollIn, user: dict = Depends(student_only)):
    face_service.store_embedding(user["_id"], body.descriptor)
    return {"ok": True}


@router.post("/attendance/mark")
def mark(body: MarkIn, user: dict = Depends(student_only)):
    rec, course = mark_attendance(user, body.session_id, body.descriptor, body.lat, body.lng, body.accuracy)
    return {"ok": True, "status": rec["status"], "course": course["code"], "timestamp": rec["timestamp"],
            "distance_m": rec["distance_m"]}


@router.get("/history")
def history(course_id: str | None = None, user: dict = Depends(student_only)):
    q = {"student_id": user["_id"]}
    if course_id:
        q["course_id"] = course_id
    recs = list(db["attendance"].find(q).sort("timestamp", -1))
    courses = {c["_id"]: c for c in db["courses"].find({})}
    rows = [{"id": r["_id"], "course": courses.get(r["course_id"], {}).get("code", ""),
             "course_name": courses.get(r["course_id"], {}).get("name", ""), "timestamp": r["timestamp"],
             "status": r["status"], "method": r.get("method"), "distance_m": r.get("distance_m")} for r in recs]
    trend = {}
    for r in sorted(recs, key=lambda x: x["timestamp"]):
        trend.setdefault(parse(r["timestamp"]).date().isoformat(), []).append(r)
    return {"rows": rows, "percentage": percentage(recs), "counts": counts(recs),
            "trend": [{"date": d, "percentage": percentage(v)} for d, v in trend.items()]}
