from fastapi import APIRouter, Depends
from pydantic import BaseModel
from ..auth import auth_service, current_user
from ..common import fail, public_user
from ..database import db
from ..security import security
from ..services.notifications import notify_admins

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    identifier: str
    password: str
    remember: bool = False


class ForgotIn(BaseModel):
    identifier: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class ProfileIn(BaseModel):
    name: str | None = None
    department: str | None = None
    semester: str | None = None


@router.post("/login")
def login(body: LoginIn):
    user = auth_service.authenticate(body.identifier, body.password)
    return {"token": auth_service.generate_token(user, body.remember), "user": public_user(user)}


@router.post("/logout")
def logout(user: dict = Depends(current_user)):
    auth_service.revoke_token(user["_token"])
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return public_user(user)


@router.post("/forgot-password")
def forgot(body: ForgotIn):
    """No e-mail service is configured: the request is raised as an alert for administrators,
    who issue a temporary password from Manage Users (documented deviation)."""
    ident = body.identifier.strip()
    u = db["users"].find_one({"$or": [{"email": ident.lower()}, {"_id": ident}, {"_id": ident.upper()}]})
    if u:
        notify_admins("Password reset requested", f"{u['name']} ({u['_id']}) asked for a password reset.", "reset")
    return {"ok": True, "message": "If the account exists, an administrator has been asked to reset the password."}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, user: dict = Depends(current_user)):
    if not security.verify_password(body.current_password, user["password_hash"]):
        fail(400, "WRONG_PASSWORD", "Current password is incorrect")
    if len(body.new_password) < 8:
        fail(400, "WEAK_PASSWORD", "Password must be at least 8 characters")
    db["users"].update_one({"_id": user["_id"]}, {"$set": {
        "password_hash": security.hash_password(body.new_password), "must_change_password": False}})
    return {"ok": True}


@router.put("/profile")
def update_profile(body: ProfileIn, user: dict = Depends(current_user)):
    upd = {k: v.strip() for k, v in body.model_dump().items() if v is not None}
    if "name" in upd and not upd["name"]:
        fail(400, "INVALID_DATA", "Please fill all required fields")
    if upd:
        db["users"].update_one({"_id": user["_id"]}, {"$set": upd})
    return public_user(db["users"].find_one({"_id": user["_id"]}))
