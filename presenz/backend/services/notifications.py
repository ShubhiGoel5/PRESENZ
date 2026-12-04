from ..common import new_id, now, iso
from ..database import db


def notify(user_id: str, title: str, message: str, kind: str = "info"):
    db["notifications"].insert_one({"_id": new_id("n"), "user_id": user_id, "title": title,
                                    "message": message, "kind": kind, "read": False, "created_at": iso(now())})


def notify_admins(title: str, message: str, kind: str = "alert"):
    for a in db["users"].find({"role": "ADMINISTRATOR", "active": True}):
        notify(a["_id"], title, message, kind)
