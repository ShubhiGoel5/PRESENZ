"""Runtime configuration (environment variables with safe defaults)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path):
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v:
            os.environ.setdefault(k, v)


_load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("PRESENZ_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# MongoDB Atlas / server URI. When empty an embedded, file-persisted
# MongoDB-compatible store (mongomock) is used so the app runs out of the box.
MONGODB_URI = os.getenv("MONGODB_URI", "")
MONGODB_DB = os.getenv("MONGODB_DB", "presenz")

JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
FERNET_KEY = os.getenv("FERNET_KEY", "").strip()
JWT_SECRET_FILE = DATA_DIR / "jwt.secret"
FERNET_KEY_FILE = DATA_DIR / "embedding.key"
JWT_ALGORITHM = "HS256"
TOKEN_TTL_MINUTES = 30            # normal session (inactivity timeout enforced client-side too)
TOKEN_TTL_REMEMBER_MINUTES = 60 * 24 * 7

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15

FACE_MATCH_THRESHOLD = float(os.getenv("FACE_MATCH_THRESHOLD", "0.55"))  # euclidean distance, lower = stricter (face-api default is 0.6)
MAX_GPS_ACCURACY_M = float(os.getenv("MAX_GPS_ACCURACY_M", "150"))
DEFAULT_WINDOW_MINUTES = 15
DEFAULT_LATE_AFTER_MINUTES = 5
LOW_ATTENDANCE_PERCENT = 75
