import csv
import io
import re
import secrets
from fastapi import APIRouter, Depends, UploadFile, File
from pydantic import BaseModel
from ..auth import require
from ..common import fail, now, iso, new_id, public_user, parse
from ..database import db
from ..security import security
from ..services.analytics import daily_trend, detect_anomalies, face_match_stats, percentage, counts
from ..services.location import valid_coords
from ..services.notifications import notify
from ..services.verification import refresh_session

router = APIRouter(prefix="/api/admin", tags=["admin"])
admin_only = require("ADMINISTRATOR")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROLES = ("STUDENT", "TEACHER", "ADMINISTRATOR")


def temp_password() -> str:
    return "Pz-" + secrets.token_urlsafe(6)


class UserIn(BaseModel):
    id: str | None = None
    name: str
    email: str
    role: str
    department: str = ""
    semester: str = ""


class UserEdit(BaseModel):
    name: str | None = None
    email: str | None = None
    role: str | None = None
    department: str | None = None
    semester: str | None = None
    active: bool | None = None


class ClassroomIn(BaseModel):
    name: str
    building: str = ""
    lat: float
    lng: float
    radius: float = 50
    capacity: int = 60


class CourseIn(BaseModel):
    code: str
    name: str
    teacher_id: str
    classroom_id: str
    days: list[str]
    start: str
    end: str
    students: list[str] = []


# ---------------------------------------------------------------- dashboard (story #0012)
@router.get("/dashboard")
def dashboard(user: dict = Depends(admin_only)):
    users = list(db["users"].find({}))
    today = now().date().isoformat()
    for s in db["sessions"].find({"is_active": True}):
        refresh_session(s)
    today_recs = [a for a in db["attendance"].find({}) if a["timestamp"][:10] == today]
    courses = list(db["courses"].find({}))
    per_course = []
    for c in courses:
        recs = list(db["attendance"].find({"course_id": c["_id"]}))
        if recs:
            per_course.append({"code": c["code"], "percentage": percentage(recs)})
    activity = []
    for a in db["attendance"].find({"method": {"$ne": "AUTO"}}).sort("timestamp", -1).limit(8):
        u = db["users"].find_one({"_id": a["student_id"]}) or {}
        c = db["courses"].find_one({"_id": a["course_id"]}) or {}
        activity.append({"student": u.get("name", a["student_id"]), "course": c.get("code", ""),
                         "status": a["status"], "at": a["timestamp"], "method": a.get("method")})
    resets = [n for n in db["notifications"].find({"kind": "reset", "read": False})]
    return {"totals": {"students": sum(u["role"] == "STUDENT" for u in users),
                       "teachers": sum(u["role"] == "TEACHER" for u in users),
                       "admins": sum(u["role"] == "ADMINISTRATOR" for u in users),
                       "classes": len(courses), "live_sessions": db["sessions"].count_documents({"is_active": True})},
            "today": {**counts(today_recs), "percentage": percentage(today_recs)},
            "trend": daily_trend(7), "per_course": per_course, "activity": activity,
            "alerts": detect_anomalies(), "pending_resets": len(resets), "face": face_match_stats()}


# ---------------------------------------------------------------- users (UC-04, story #0006)
def _validate_user(name, email, role):
    if not name or not name.strip() or not email or role not in ROLES:
        fail(400, "INVALID_DATA", "Please fill all required fields")
    if not EMAIL_RE.match(email.strip()):
        fail(400, "INVALID_DATA", "Please fill all required fields")


def _create_user(data: dict) -> tuple[dict, str]:
    _validate_user(data.get("name"), data.get("email"), data.get("role"))
    email = data["email"].strip().lower()
    if db["users"].find_one({"email": email}):
        fail(409, "DUPLICATE_EMAIL", "Email already exists")
    uid = (data.get("id") or "").strip().upper() or new_id("U").upper()
    if db["users"].find_one({"_id": uid}):
        fail(409, "DUPLICATE_ID", "User ID already exists")
    pw = temp_password()
    doc = {"_id": uid, "email": email, "name": data["name"].strip(), "role": data["role"],
           "department": data.get("department", ""), "semester": data.get("semester", ""),
           "password_hash": security.hash_password(pw), "active": True, "face_enrolled": False,
           "must_change_password": True, "failed_logins": 0, "locked_until": None,
           "created_at": iso(now()), "last_login": None}
    db["users"].insert_one(doc)
    return doc, pw


@router.get("/users")
def list_users(q: str = "", role: str = "", user: dict = Depends(admin_only)):
    query = {}
    if role:
        query["role"] = role
    rows = [public_user(u) for u in db["users"].find(query)]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["name"].lower() or ql in r["id"].lower() or ql in r["email"].lower()]
    return sorted(rows, key=lambda r: (r["role"], r["name"]))


@router.post("/users")
def add_user(body: UserIn, user: dict = Depends(admin_only)):
    doc, pw = _create_user(body.model_dump())
    return {"user": public_user(doc), "temp_password": pw}


@router.put("/users/{uid}")
def edit_user(uid: str, body: UserEdit, user: dict = Depends(admin_only)):
    u = db["users"].find_one({"_id": uid})
    if not u:
        fail(404, "NOT_FOUND", "User not found")
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "email" in upd:
        upd["email"] = upd["email"].strip().lower()
        if not EMAIL_RE.match(upd["email"]):
            fail(400, "INVALID_DATA", "Please fill all required fields")
        other = db["users"].find_one({"email": upd["email"], "_id": {"$ne": uid}})
        if other:
            fail(409, "DUPLICATE_EMAIL", "Email already exists")
    if "role" in upd and upd["role"] not in ROLES:
        fail(400, "INVALID_DATA", "Please fill all required fields")
    if "name" in upd and not upd["name"].strip():
        fail(400, "INVALID_DATA", "Please fill all required fields")
    if uid == user["_id"] and (upd.get("active") is False or ("role" in upd and upd["role"] != u["role"])):
        fail(400, "SELF_CHANGE", "You cannot deactivate or change the role of your own account")
    db["users"].update_one({"_id": uid}, {"$set": upd})
    return public_user(db["users"].find_one({"_id": uid}))


@router.delete("/users/{uid}")
def delete_user(uid: str, user: dict = Depends(admin_only)):
    """Deactivates and archives (soft delete) - attendance history is kept."""
    u = db["users"].find_one({"_id": uid})
    if not u:
        fail(404, "NOT_FOUND", "User not found")
    if uid == user["_id"]:
        fail(400, "SELF_CHANGE", "You cannot deactivate or change the role of your own account")
    if u["role"] == "TEACHER" and db["sessions"].count_documents(
            {"started_by": uid, "is_active": True}):
        fail(409, "ACTIVE_SESSION", "Cannot delete user with active sessions")
    db["users"].update_one({"_id": uid}, {"$set": {"active": False, "archived_at": iso(now())}})
    return {"ok": True}


@router.post("/users/{uid}/reset-password")
def reset_password(uid: str, user: dict = Depends(admin_only)):
    u = db["users"].find_one({"_id": uid})
    if not u:
        fail(404, "NOT_FOUND", "User not found")
    pw = temp_password()
    db["users"].update_one({"_id": uid}, {"$set": {"password_hash": security.hash_password(pw),
                                                   "must_change_password": True, "failed_logins": 0,
                                                   "locked_until": None}})
    db["notifications"].update_many({"kind": "reset", "message": {"$regex": f"\\({re.escape(uid)}\\)"}},
                                    {"$set": {"read": True}})
    return {"temp_password": pw}


@router.post("/users/bulk")
async def bulk_upload(file: UploadFile = File(...), user: dict = Depends(admin_only)):
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        reader = csv.DictReader(io.StringIO(raw))
        cols = {c.strip().lower() for c in (reader.fieldnames or [])}
        if not {"name", "email", "role"} <= cols:
            raise ValueError
        rows = [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in reader]
    except (ValueError, csv.Error):
        fail(400, "CSV_ERROR", "Invalid file format or missing columns")
    created, errors = [], []
    for i, r in enumerate(rows, start=2):
        try:
            r["role"] = r.get("role", "").upper()
            doc, pw = _create_user(r)
            created.append({"id": doc["_id"], "name": doc["name"], "email": doc["email"], "temp_password": pw})
        except Exception as e:  # HTTPException from validation
            detail = getattr(e, "detail", {"message": str(e)})
            errors.append({"line": i, "email": r.get("email", ""), "error": detail.get("message", "error")})
    return {"created": created, "errors": errors}


# ---------------------------------------------------------------- classrooms + classes (UC-05, story #0011)
@router.get("/classrooms")
def list_classrooms(user: dict = Depends(admin_only)):
    return [{"id": r["_id"], **{k: v for k, v in r.items() if k != "_id"}} for r in db["classrooms"].find({})]


@router.post("/classrooms")
def add_classroom(body: ClassroomIn, user: dict = Depends(admin_only)):
    if not valid_coords(body.lat, body.lng) or not (5 <= body.radius <= 2000):
        fail(400, "INVALID_GPS", "Invalid GPS coordinates")
    rid = new_id("r")
    db["classrooms"].insert_one({"_id": rid, **body.model_dump()})
    return {"id": rid}


@router.put("/classrooms/{rid}")
def edit_classroom(rid: str, body: ClassroomIn, user: dict = Depends(admin_only)):
    if not valid_coords(body.lat, body.lng) or not (5 <= body.radius <= 2000):
        fail(400, "INVALID_GPS", "Invalid GPS coordinates")
    if not db["classrooms"].find_one({"_id": rid}):
        fail(404, "NOT_FOUND", "Classroom not found")
    db["classrooms"].update_one({"_id": rid}, {"$set": body.model_dump()})
    return {"ok": True}


@router.delete("/classrooms/{rid}")
def delete_classroom(rid: str, user: dict = Depends(admin_only)):
    if db["courses"].count_documents({"classroom_id": rid}):
        fail(409, "IN_USE", "Classroom is used by a class")
    db["classrooms"].delete_one({"_id": rid})
    return {"ok": True}


def _minutes(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _validate_course(body: CourseIn, cid: str | None):
    if not body.code.strip() or not body.name.strip() or not body.days:
        fail(400, "INVALID_DATA", "Please fill all required fields")
    try:
        s, e = _minutes(body.start), _minutes(body.end)
    except ValueError:
        fail(400, "INVALID_SCHEDULE", "Time conflict with existing class")
    if s >= e:
        fail(400, "INVALID_SCHEDULE", "Time conflict with existing class")
    code = body.code.strip().upper()
    dup = db["courses"].find_one({"code": code, "_id": {"$ne": cid}})
    if dup:
        fail(409, "DUPLICATE_CLASS", "Class code already exists")
    teacher = db["users"].find_one({"_id": body.teacher_id, "role": "TEACHER", "active": True})
    if not teacher:
        fail(404, "TEACHER_NOT_FOUND", "Teacher not found, please select again")
    if not db["classrooms"].find_one({"_id": body.classroom_id}):
        fail(404, "NOT_FOUND", "Classroom not found")
    for o in db["courses"].find({"_id": {"$ne": cid}}):
        if not set(o.get("days", [])) & set(body.days):
            continue
        os_, oe = _minutes(o["start"]), _minutes(o["end"])
        if s < oe and os_ < e:
            if o["teacher_id"] == body.teacher_id:
                fail(409, "TEACHER_BUSY", "Teacher already assigned to another class at this time")
            if o["classroom_id"] == body.classroom_id:
                fail(409, "SCHEDULE_CONFLICT", "Time conflict with existing class")
    valid = {u["_id"] for u in db["users"].find({"role": "STUDENT", "active": True, "_id": {"$in": body.students}})}
    return code, sorted(valid)


@router.get("/classes")
def list_classes(user: dict = Depends(admin_only)):
    out = []
    for c in db["courses"].find({}):
        t = db["users"].find_one({"_id": c["teacher_id"]}) or {}
        r = db["classrooms"].find_one({"_id": c["classroom_id"]}) or {}
        out.append({"id": c["_id"], "code": c["code"], "name": c["name"], "teacher_id": c["teacher_id"],
                    "teacher": t.get("name", ""), "classroom_id": c["classroom_id"], "classroom": r.get("name", ""),
                    "days": c.get("days", []), "start": c["start"], "end": c["end"], "students": c.get("students", [])})
    return sorted(out, key=lambda x: x["code"])


@router.post("/classes")
def add_class(body: CourseIn, user: dict = Depends(admin_only)):
    code, students = _validate_course(body, None)
    cid = new_id("c")
    db["courses"].insert_one({"_id": cid, "code": code, "name": body.name.strip(), "teacher_id": body.teacher_id,
                              "classroom_id": body.classroom_id, "days": body.days, "start": body.start,
                              "end": body.end, "students": students})
    notify(body.teacher_id, "New class assigned", f"You have been assigned {code} - {body.name}.", "info")
    return {"id": cid}


@router.put("/classes/{cid}")
def edit_class(cid: str, body: CourseIn, user: dict = Depends(admin_only)):
    if not db["courses"].find_one({"_id": cid}):
        fail(404, "NOT_FOUND", "Class not found")
    code, students = _validate_course(body, cid)
    db["courses"].update_one({"_id": cid}, {"$set": {
        "code": code, "name": body.name.strip(), "teacher_id": body.teacher_id, "classroom_id": body.classroom_id,
        "days": body.days, "start": body.start, "end": body.end, "students": students}})
    return {"ok": True}


@router.delete("/classes/{cid}")
def delete_class(cid: str, user: dict = Depends(admin_only)):
    if db["sessions"].count_documents({"course_id": cid, "is_active": True}):
        fail(409, "ACTIVE_SESSION", "Cannot delete a class with a running session")
    db["courses"].delete_one({"_id": cid})
    return {"ok": True}
