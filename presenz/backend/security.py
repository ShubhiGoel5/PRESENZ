"""SecurityManager (class diagram): hashing, encryption of embeddings, permission checks."""
import json
import secrets
import bcrypt
from cryptography.fernet import Fernet
from . import config


def _load_or_create(path, factory):
    if path.exists():
        return path.read_text().strip()
    value = factory()
    path.write_text(value)
    return value


class SecurityManager:
    def __init__(self):
        key = config.FERNET_KEY or _load_or_create(config.FERNET_KEY_FILE, lambda: Fernet.generate_key().decode())
        self._fernet = Fernet(key.encode())
        self.jwt_secret = config.JWT_SECRET or _load_or_create(config.JWT_SECRET_FILE, lambda: secrets.token_hex(32))

    # --- passwords
    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()

    @staticmethod
    def verify_password(password: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode()[:72], hashed.encode())
        except ValueError:
            return False

    # --- embeddings are stored encrypted (SRS 5.2): never raw images
    def encrypt_data(self, obj) -> str:
        return self._fernet.encrypt(json.dumps(obj).encode()).decode()

    def decrypt_data(self, token: str):
        return json.loads(self._fernet.decrypt(token.encode()).decode())

    # --- role based access control
    PERMISSIONS = {
        "STUDENT": {"mark_attendance", "view_own_attendance", "update_profile"},
        "TEACHER": {"view_class_attendance", "verify_attendance", "generate_report", "manage_sessions", "update_profile"},
        "ADMINISTRATOR": {"manage_users", "manage_classes", "generate_report", "view_analytics", "view_class_attendance", "update_profile"},
    }

    def validate_permissions(self, role: str, permission: str) -> bool:
        return permission in self.PERMISSIONS.get(role, set())


security = SecurityManager()
