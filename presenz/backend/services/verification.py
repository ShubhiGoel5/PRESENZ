"""VerificationEngine (class diagram): dual verification = face + geofence, with session rules."""
from fastapi import HTTPException
from ..common import fail, now, iso, parse, new_id, AttendanceStatus
from ..database import db
from .face import face_service
from .location import location_service
from .notifications import notify, notify_admins


class VerificationEngine:
    def log_attempt(self, student_id, session_id, ok, reason, face_distance=None):
        db["verification_log"].insert_one({"_id": new_id("v"), "student_id": student_id, "session_id": session_id,
                                           "ok": ok, "reason": reason, "face_distance": face_distance,
                                           "at": iso(now())})

    def perform_dual_verification(self, student: dict, session: dict, vec, lat, lng, accuracy):
        classroom = db["classrooms"].find_one({"_id": session["classroom_id"]})
        # 1. identity (face)
        matched, fdist = face_service.compare_faces(student["_id"], vec)
        if not matched:
            self.log_attempt(student["_id"], session["_id"], False, "FACE_MISMATCH", fdist)
            self._check_repeated_failures(student, session)
            fail(403, "FACE_MISMATCH", "Face not recognised. Please retry")
        # 2. location (geofence)
        try:
            dist = location_service.verify_location(classroom, lat, lng, accuracy)
        except HTTPException as e:
            detail = e.detail if isinstance(e.detail, dict) else {}
            self.log_attempt(student["_id"], session["_id"], False, detail.get("code", "LOCATION_ERROR"), fdist)
            self._check_repeated_failures(student, session)
            raise
        self.log_attempt(student["_id"], session["_id"], True, "OK", fdist)
        return fdist, dist

    def _check_repeated_failures(self, student, session):
        n = db["verification_log"].count_documents(
            {"student_id": student["_id"], "session_id": session["_id"], "ok": False})
        if n == 3:  # alert once per session
            notify_admins("Repeated verification failures",
                          f"{student['name']} ({student['_id']}) failed verification 3 times for one session.",
                          "anomaly")


verification_engine = VerificationEngine()


def mark_attendance(student: dict, session_id: str, vec, lat, lng, accuracy):
    session = db["sessions"].find_one({"_id": session_id})
    if not session:
        fail(404, "SESSION_NOT_FOUND", "Invalid class selection")
    course = db["courses"].find_one({"_id": session["course_id"]})
    if student["_id"] not in course.get("students", []):
        fail(403, "NOT_ENROLLED", "You are not enrolled in this class")
    refresh_session(session)
    session = db["sessions"].find_one({"_id": session_id})
    if not session["is_active"]:
        fail(409, "WINDOW_CLOSED", "Attendance window is closed")
    if db["attendance"].find_one({"session_id": session_id, "student_id": student["_id"]}):
        fail(409, "ALREADY_MARKED", "Attendance already marked for this session")
    fdist, dist = verification_engine.perform_dual_verification(student, session, vec, lat, lng, accuracy)
    t = now()
    status = AttendanceStatus.LATE if t > parse(session["late_after"]) else AttendanceStatus.PRESENT
    rec = {"_id": new_id("a"), "student_id": student["_id"], "course_id": course["_id"], "session_id": session_id,
           "timestamp": iso(t), "status": status.value, "lat": lat, "lng": lng, "accuracy": accuracy,
           "distance_m": dist, "face_distance": fdist, "method": "FACE+GPS"}
    db["attendance"].insert_one(rec)
    notify(student["_id"], "Attendance recorded",
           f"{course['code']} marked {status.value.lower()} at {t.strftime('%H:%M')}.", "success")
    return rec, course


def refresh_session(session: dict):
    """Close a session lazily once its window has passed."""
    if session["is_active"] and now() > parse(session["end_time"]):
        finalize_session(session["_id"])


def finalize_session(session_id: str):
    """Ends a session: missing students become ABSENT; notifications + anomaly alerts are sent."""
    session = db["sessions"].find_one({"_id": session_id})
    if not session or session.get("finalized"):
        return
    db["sessions"].update_one({"_id": session_id}, {"$set": {
        "is_active": False, "finalized": True, "end_time": min(session["end_time"], iso(now()))}})
    course = db["courses"].find_one({"_id": session["course_id"]})
    marked = {a["student_id"] for a in db["attendance"].find({"session_id": session_id})}
    active = {u["_id"] for u in db["users"].find({"_id": {"$in": course.get("students", [])}, "active": True})}
    roster = [s for s in course.get("students", []) if s in active or s in marked]   # deactivated students are not counted
    absent = [s for s in roster if s not in marked]
    for sid in absent:
        db["attendance"].insert_one({"_id": new_id("a"), "student_id": sid, "course_id": course["_id"],
                                     "session_id": session_id, "timestamp": iso(now()), "status": "ABSENT",
                                     "lat": None, "lng": None, "accuracy": None, "distance_m": None,
                                     "face_distance": None, "method": "AUTO"})
        notify(sid, "Marked absent", f"You were marked absent for {course['code']} - {course['name']}.", "warning")
    total = len(roster)
    present = total - len(absent)
    pct = round(100 * present / total) if total else 0
    notify(course["teacher_id"], "Daily attendance summary",
           f"{course['code']}: {present}/{total} present ({pct}%).", "info")
    if total >= 4 and len(absent) / total > 0.5:
        notify_admins("Large-scale absenteeism",
                      f"{course['code']} had {len(absent)} of {total} students absent.", "anomaly")
