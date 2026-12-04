"""FaceRecognitionService: embeddings are computed in the browser (hybrid approach from the
feasibility study) and compared here. Only encrypted embeddings are stored - never raw images."""
import math
from .. import config
from ..common import fail, now, iso
from ..database import db
from ..security import security


def _valid(vec) -> bool:
    return (isinstance(vec, list) and len(vec) == 128
            and all(isinstance(x, (int, float)) and math.isfinite(x) for x in vec))


def _dist(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


class FaceRecognitionService:
    def store_embedding(self, student_id: str, vec):
        if not _valid(vec):
            fail(400, "INVALID_FACE", "Face not detected. Please try again")
        t = iso(now())
        existing = db["face_embeddings"].find_one({"_id": student_id})
        db["face_embeddings"].replace_one(
            {"_id": student_id},
            {"_id": student_id, "student_id": student_id, "data": security.encrypt_data(vec),
             "created_at": existing["created_at"] if existing else t, "last_updated": t}, upsert=True)
        db["users"].update_one({"_id": student_id}, {"$set": {"face_enrolled": True}})

    def has_embedding(self, student_id: str) -> bool:
        return db["face_embeddings"].count_documents({"_id": student_id}) > 0

    def compare_faces(self, student_id: str, vec):
        """Returns (matched, distance)."""
        if not _valid(vec):
            fail(400, "INVALID_FACE", "Face not detected. Please try again")
        rec = db["face_embeddings"].find_one({"_id": student_id})
        if not rec:
            fail(409, "FACE_NOT_ENROLLED", "Register your face before marking attendance")
        d = _dist(security.decrypt_data(rec["data"]), vec)
        return d <= config.FACE_MATCH_THRESHOLD, round(d, 4)


face_service = FaceRecognitionService()
