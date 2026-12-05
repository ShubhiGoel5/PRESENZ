"""DatabaseManager (class diagram): MongoDB connection with an embedded fallback.

With MONGODB_URI set, a real MongoDB / Atlas cluster is used. Otherwise a
mongomock store is used and snapshotted to data/db.json after every write so
data survives restarts.
"""
import json
import threading
from . import config


class DatabaseManager:
    COLLECTIONS = ["users", "classrooms", "courses", "sessions", "attendance", "face_embeddings",
                   "notifications", "reports", "verification_log", "revoked_tokens"]

    def __init__(self):
        self.embedded = not config.MONGODB_URI
        self._lock = threading.Lock()
        self._snapshot = config.DATA_DIR / "db.json"
        self.connect()

    def connect(self):
        if self.embedded:
            import mongomock
            self.client = mongomock.MongoClient()
            self.db = self.client[config.MONGODB_DB]
            self._restore()
        else:
            from pymongo import MongoClient
            self.client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=8000)
            self.client.admin.command("ping")
            self.db = self.client[config.MONGODB_DB]
        self._ensure_indexes()

    def _ensure_indexes(self):
        self.db["users"].create_index("email")
        self.db["sessions"].create_index([("course_id", 1), ("is_active", 1)])
        self.db["attendance"].create_index([("session_id", 1), ("student_id", 1)])
        self.db["attendance"].create_index("course_id")
        self.db["notifications"].create_index([("user_id", 1), ("created_at", -1)])
        self.db["verification_log"].create_index([("student_id", 1), ("session_id", 1)])

    def disconnect(self):
        if not self.embedded:
            self.client.close()

    def __getitem__(self, name):
        return self.db[name]

    # --- embedded persistence
    def _restore(self):
        if self._snapshot.exists():
            try:
                data = json.loads(self._snapshot.read_text(encoding="utf-8"))
                for name, docs in data.items():
                    if docs:
                        self.db[name].insert_many(docs)
            except (ValueError, OSError):
                pass

    def persist(self):
        if not self.embedded:
            return
        with self._lock:
            data = {n: list(self.db[n].find({})) for n in self.COLLECTIONS}
            tmp = self._snapshot.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, default=str), encoding="utf-8")
            tmp.replace(self._snapshot)

    def is_empty(self):
        return self.db["users"].count_documents({}) == 0


db = DatabaseManager()
