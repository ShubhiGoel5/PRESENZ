from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from ..auth import current_user, require
from ..common import fail, new_id, now, iso
from ..database import db
from ..services.reports import build_report, to_csv, to_pdf

router = APIRouter(prefix="/api", tags=["shared"])


@router.get("/notifications")
def notifications(user: dict = Depends(current_user)):
    rows = list(db["notifications"].find({"user_id": user["_id"]}).sort("created_at", -1).limit(50))
    return {"unread": sum(1 for r in rows if not r["read"]),
            "items": [{"id": r["_id"], "title": r["title"], "message": r["message"], "kind": r["kind"],
                       "read": r["read"], "at": r["created_at"]} for r in rows]}


@router.post("/notifications/read")
def mark_read(user: dict = Depends(current_user)):
    db["notifications"].update_many({"user_id": user["_id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True}


class ReportIn(BaseModel):
    type: str = "monthly"
    course_id: str | None = None
    start: str | None = None
    end: str | None = None
    format: str = "pdf"


reporters = require("TEACHER", "ADMINISTRATOR")


@router.get("/report-options")
def report_options(user: dict = Depends(reporters)):
    q = {"teacher_id": user["_id"]} if user["role"] == "TEACHER" else {}
    return [{"id": c["_id"], "code": c["code"], "name": c["name"]} for c in db["courses"].find(q)]


@router.post("/reports/preview")
def preview(body: ReportIn, user: dict = Depends(reporters)):
    return build_report(user, body.type, body.course_id, body.start, body.end)


@router.post("/reports/export")
def export(body: ReportIn, user: dict = Depends(reporters)):
    if body.format not in ("pdf", "csv"):
        fail(400, "INVALID_DATA", "Please fill all required fields")
    try:
        rep = build_report(user, body.type, body.course_id, body.start, body.end)
        data = to_pdf(rep) if body.format == "pdf" else to_csv(rep)
    except Exception as e:
        if hasattr(e, "status_code"):
            raise
        fail(500, "REPORT_FAILED", "Unable to create report, try again")
    db["reports"].insert_one({"_id": new_id("rp"), "type": body.type, "scope": rep["scope"], "start": rep["start"],
                              "end": rep["end"], "format": body.format, "generated_by": user["_id"],
                              "summary": rep["summary"], "created_at": iso(now())})
    media = "application/pdf" if body.format == "pdf" else "text/csv"
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="presenz-report.{body.format}"'})
