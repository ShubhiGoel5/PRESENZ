"""AuthenticationService (class diagram): authenticate, token generation / validation / revocation."""
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, Header
from . import config
from .common import fail, now, iso, new_id, public_user
from .database import db
from .security import security


class AuthenticationService:
    def generate_token(self, user: dict, remember: bool = False) -> str:
        ttl = config.TOKEN_TTL_REMEMBER_MINUTES if remember else config.TOKEN_TTL_MINUTES
        payload = {"sub": user["_id"], "role": user["role"], "jti": new_id(),
                   "exp": datetime.now(timezone.utc) + timedelta(minutes=ttl)}  # JWT exp must be real UTC
        return jwt.encode(payload, security.jwt_secret, algorithm=config.JWT_ALGORITHM)

    def validate_token(self, token: str) -> dict:
        try:
            payload = jwt.decode(token, security.jwt_secret, algorithms=[config.JWT_ALGORITHM])
        except jwt.ExpiredSignatureError:
            fail(401, "SESSION_EXPIRED", "Please login again")
        except jwt.PyJWTError:
            fail(401, "INVALID_TOKEN", "Please login again")
        if db["revoked_tokens"].find_one({"_id": payload["jti"]}):
            fail(401, "SESSION_EXPIRED", "Please login again")
        return payload

    def revoke_token(self, token: str):
        try:
            p = jwt.decode(token, security.jwt_secret, algorithms=[config.JWT_ALGORITHM], options={"verify_exp": False})
            db["revoked_tokens"].replace_one({"_id": p["jti"]}, {"_id": p["jti"], "at": iso(now())}, upsert=True)
        except jwt.PyJWTError:
            pass

    def authenticate(self, identifier: str, password: str) -> dict:
        ident = (identifier or "").strip()
        user = db["users"].find_one({"$or": [{"email": ident.lower()}, {"_id": ident}, {"_id": ident.upper()}]})
        generic = ("LOGIN_FAILED", "Login failed, please try again")
        if not user:
            fail(401, *generic)
        if user.get("locked_until") and user["locked_until"] > iso(now()):
            fail(423, "ACCOUNT_LOCKED", "Account locked. Contact administrator or try again later")
        if not security.verify_password(password or "", user["password_hash"]):
            n = user.get("failed_logins", 0) + 1
            upd = {"failed_logins": n}
            if n >= config.MAX_FAILED_LOGINS:
                upd = {"failed_logins": 0, "locked_until": iso(now() + timedelta(minutes=config.LOCKOUT_MINUTES))}
            db["users"].update_one({"_id": user["_id"]}, {"$set": upd})
            fail(401, *generic)
        if not user.get("active", True):
            fail(403, "ACCOUNT_SUSPENDED", "Contact administrator")
        db["users"].update_one({"_id": user["_id"]},
                               {"$set": {"failed_logins": 0, "locked_until": None, "last_login": iso(now())}})
        return db["users"].find_one({"_id": user["_id"]})


auth_service = AuthenticationService()


def current_user(authorization: str = Header(default="")) -> dict:
    if not authorization.lower().startswith("bearer "):
        fail(401, "UNAUTHENTICATED", "Please login again")
    payload = auth_service.validate_token(authorization[7:])
    user = db["users"].find_one({"_id": payload["sub"]})
    if not user or not user.get("active", True):
        fail(401, "UNAUTHENTICATED", "Please login again")
    user["_token"] = authorization[7:]
    return user


def require(*roles):
    def dep(user: dict = Depends(current_user)):
        if user["role"] not in roles:
            fail(403, "FORBIDDEN", "Insufficient permissions")
        return user
    return dep
