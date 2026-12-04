from datetime import date, timedelta
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from .. import config
from ..auth import require
from ..common import fail, now, iso, parse, new_id
from ..database import db
from ..services.analytics import counts, percentage, low_attendance_students
from ..services.notifications import notify
from ..services.verification import finalize_session, refresh_session

router = APIRouter(prefix="/api/teacher", tags=["teacher"])
teacher_only = require("TEACHER")


class SessionIn(BaseModel):
    course_id: str
    window_minutes: int = config.DEFAULT_WINDOW_MINUTES
    late_after_minutes: int = config.DEFAULT_LATE_AFTER_MINUTES


class ManualIn(BaseModel):
    session_id: str
    student_id: str
    status: str


def _my_course(teacher, course_id):
    c = db["courses"].find_one({"_id": course_id})
    if not c:
        fail(404, "CLASS_NOT_FOUND", "Invalid class selection")
    if c["teacher_id"] != teacher["_id"]:
        fail(403, "FORBIDDEN", "Insufficient permissions")
    return c


def _live_session(course_id):
    s = db["sessions"].find_one({"course_id": course_id, "is_active": True})
    if s:
        refresh_session(s)
        s = db["sessions"].find_one({"_id": s["_id"]})
        if not s["is_active"]:
            return None
    return s


@router.get("/courses")
def my_courses(user: dict = Depends(teacher_only)):
    out = []
    for c in db["courses"].find({"teacher_id": user["_id"]}):
        room = db["classrooms"].find_one({"_id": c.get("classroom_id")}) or {}
        s = _live_session(c["_id"])
        out.append({"id": c["_id"], "code": c["code"], "name": c["name"], "days": c.get("days", []),
                    "start": c.get("start"), "end": c.get("end"), "students": len(c.get("students", [])),
                    "classroom": room.get("name", ""),
                    "active_session": ({"id": s["_id"], "end_time": s["end_time"], "late_after": s["late_after"],
                                        "marked": db["attendance"].count_documents({"session_id": s["_id"]})} if s else None)})
    return out


@router.get("/summary")
def summary(user: dict = Depends(teacher_only)):
    """Today's attendance summary shown on login (story #0007)."""
    ids = [c["_id"] for c in db["courses"].find({"teacher_id": user["_id"]})]
    today = now().date().isoformat()
    recs = [a for a in db["attendance"].find({"course_id": {"$in": ids}}) if a["timestamp"][:10] == today]
    return {"classes": len(ids), "today": counts(recs), "percentage": percentage(recs),
            "live": sum(1 for i in ids if _live_session(i))}


@router.post("/sessions")
def start_session(body: SessionIn, user: dict = Depends(teacher_only)):
    c = _my_course(user, body.course_id)
    if not c.get("classroom_id"):
        fail(400, "NO_CLASSROOM", "This class has no classroom with a location set")
    if _live_session(c["_id"]):
        fail(409, "SESSION_ACTIVE", "A session is already running for this class")
    if not (1 <= body.window_minutes <= 240) or not (0 <= body.late_after_minutes <= body.window_minutes):
        fail(400, "INVALID_DATA", "Please fill all required fields")
    t = now()
    s = {"_id": new_id("s"), "course_id": c["_id"], "classroom_id": c["classroom_id"], "start_time": iso(t),
         "end_time": iso(t + timedelta(minutes=body.window_minutes)),
         "late_after": iso(t + timedelta(minutes=body.late_after_minutes)), "is_active": True, "finalized": False,
         "started_by": user["_id"]}
    db["sessions"].insert_one(s)
    for sid in c.get("students", []):
        notify(sid, "Attendance is open", f"{c['code']} - {c['name']}: mark your attendance now.", "info")
    return {"id": s["_id"], "end_time": s["end_time"]}


@router.post("/sessions/{session_id}/end")
def end_session(session_id: str, user: dict = Depends(teacher_only)):
    s = db["sessions"].find_one({"_id": session_id})
    if not s:
        fail(404, "SESSION_NOT_FOUND", "Invalid class selection")
    _my_course(user, s["course_id"])
    finalize_session(session_id)
    return {"ok": True}


@router.get("/attendance")
def class_attendance(course_id: str, day: str | None = None, user: dict = Depends(teacher_only)):
    c = _my_course(user, course_id)
    try:
        d = date.fromisoformat(day) if day else now().date()
    except ValueError:
        fail(400, "INVALID_RANGE", "Please select valid date range")
    sessions = [s for s in db["sessions"].find({"course_id": course_id}).sort("start_time", 1)
                if s["start_time"][:10] == d.isoformat()]
    for s in sessions:
        refresh_session(s)
    sessions = [s for s in db["sessions"].find({"course_id": course_id}).sort("start_time", 1)
                if s["start_time"][:10] == d.isoformat()]
    if not sessions:
        return {"course": {"id": c["_id"], "code": c["code"], "name": c["name"]}, "sessions": [], "session": None,
                "rows": [], "counts": counts([]), "flagged": low_attendance_students(course_id),
                "message": "No attendance records for selected date"}
    return _session_view(c, sessions, sessions[-1]["_id"])


@router.get("/sessions/{session_id}")
def session_view(session_id: str, user: dict = Depends(teacher_only)):
    s = db["sessions"].find_one({"_id": session_id})
    if not s:
        fail(404, "SESSION_NOT_FOUND", "Invalid class selection")
    c = _my_course(user, s["course_id"])
    refresh_session(s)
    sessions = [x for x in db["sessions"].find({"course_id": c["_id"]}).sort("start_time", 1)
                if x["start_time"][:10] == s["start_time"][:10]]
    return _session_view(c, sessions, session_id)


def _session_view(c, sessions, session_id):
    s = next(x for x in sessions if x["_id"] == session_id)
    s = db["sessions"].find_one({"_id": session_id})
    marks = {a["student_id"]: a for a in db["attendance"].find({"session_id": session_id})}
    users = {u["_id"]: u for u in db["users"].find({"_id": {"$in": c.get("students", [])}})}
    rows = []
    for sid in c.get("students", []):
        a = marks.get(sid)
        rows.append({"student_id": sid, "name": users.get(sid, {}).get("name", sid),
                     "status": a["status"] if a else ("PENDING" if s["is_active"] else "ABSENT"),
                     "time": a["timestamp"] if a else None, "method": a.get("method") if a else None,
                     "lat": a.get("lat") if a else None, "lng": a.get("lng") if a else None,
                     "distance_m": a.get("distance_m") if a else None})
    rows.sort(key=lambda r: r["name"])
    return {"course": {"id": c["_id"], "code": c["code"], "name": c["name"]},
            "sessions": [{"id": x["_id"], "start": x["start_time"], "active": x["is_active"]} for x in sessions],
            "session": {"id": s["_id"], "start": s["start_time"], "end": s["end_time"], "late_after": s["late_after"],
                        "active": s["is_active"]},
            "rows": rows, "counts": counts(rows), "flagged": low_attendance_students(c["_id"])}


@router.put("/attendance/manual")
def manual_verify(body: ManualIn, user: dict = Depends(teacher_only)):
    """Alternate flow of UC-02: teacher verifies / corrects a student's attendance manually."""
    if body.status not in ("PRESENT", "LATE", "ABSENT"):
        fail(400, "INVALID_DATA", "Please fill all required fields")
    s = db["sessions"].find_one({"_id": body.session_id})
    if not s:
        fail(404, "SESSION_NOT_FOUND", "Invalid class selection")
    c = _my_course(user, s["course_id"])
    if body.student_id not in c.get("students", []):
        fail(404, "NOT_ENROLLED", "Student is not enrolled in this class")
    rec = db["attendance"].find_one({"session_id": s["_id"], "student_id": body.student_id})
    if rec:
        db["attendance"].update_one({"_id": rec["_id"]}, {"$set": {"status": body.status, "method": "MANUAL"}})
    else:
        db["attendance"].insert_one({"_id": new_id("a"), "student_id": body.student_id, "course_id": c["_id"],
                                     "session_id": s["_id"], "timestamp": iso(now()), "status": body.status,
                                     "lat": None, "lng": None, "accuracy": None, "distance_m": None,
                                     "face_distance": None, "method": "MANUAL"})
    notify(body.student_id, "Attendance updated by teacher",
           f"{c['code']} is now marked {body.status.lower()}.", "info")
    return {"ok": True}
