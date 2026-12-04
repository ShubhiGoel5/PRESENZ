import uuid
from datetime import datetime
from enum import Enum
from fastapi import HTTPException


class UserRole(str, Enum):
    STUDENT = "STUDENT"
    TEACHER = "TEACHER"
    ADMINISTRATOR = "ADMINISTRATOR"


class AttendanceStatus(str, Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LATE = "LATE"
    PENDING = "PENDING"


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse(s: str) -> datetime:
    return datetime.fromisoformat(s)


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:10]


def fail(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def public_user(u: dict) -> dict:
    return {
        "id": u["_id"], "email": u["email"], "name": u["name"], "role": u["role"],
        "department": u.get("department", ""), "semester": u.get("semester", ""),
        "active": u.get("active", True), "face_enrolled": u.get("face_enrolled", False),
        "must_change_password": u.get("must_change_password", False),
        "last_login": u.get("last_login"), "created_at": u.get("created_at"),
    }
