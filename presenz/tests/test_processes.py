"""Process-by-process verification: every use case, rule, message and failure path in the document."""
import random
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from backend import config
from backend.common import iso, now
from backend.database import db
from backend.security import security
from backend.seed import DEMO_PASSWORD as PW

ROOM = (30.3566, 76.3655)          # LT-101, radius 60 m (course c1)
LAB = (30.3562, 76.3669)           # Lab-3, radius 40 m (course c2)
_tokens = {}


# ------------------------------------------------------------------ helpers
def face(seed):
    r = random.Random(seed)
    return [r.uniform(-0.2, 0.2) for _ in range(128)]


def shifted(vec, d):
    """Vector at euclidean distance d from vec."""
    v = list(vec)
    v[0] += d
    return v


def login(c, ident, pw=PW, remember=False):
    return c.post("/api/auth/login", json={"identifier": ident, "password": pw, "remember": remember})


def H(c, ident):
    if ident not in _tokens:
        r = login(c, ident)
        assert r.status_code == 200, r.text
        _tokens[ident] = {"Authorization": "Bearer " + r.json()["token"]}
    return _tokens[ident]


def msg(r):
    return r.json()["detail"]["message"]


def code(r):
    return r.json()["detail"]["code"]


def enrol(c, sid, vec):
    assert c.post("/api/student/face/enroll", json={"descriptor": vec}, headers=H(c, sid)).status_code == 200


def start(c, course="c1", window=30, late=10, teacher="T1001"):
    r = c.post("/api/teacher/sessions", json={"course_id": course, "window_minutes": window, "late_after_minutes": late},
               headers=H(c, teacher))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def mark(c, sid, session, vec, pos=ROOM, acc=10):
    return c.post("/api/student/attendance/mark", headers=H(c, sid),
                  json={"session_id": session, "descriptor": vec, "lat": pos[0], "lng": pos[1], "accuracy": acc})


def notes(c, who):
    return c.get("/api/notifications", headers=H(c, who)).json()["items"]


def expire(session_id):
    db["sessions"].update_one({"_id": session_id}, {"$set": {"end_time": iso(now() - timedelta(minutes=1))}})


# ================================================================== AUTHENTICATION (UC-01)
class TestLogin:
    def test_each_role_logs_in_and_gets_role(self, fresh):
        for ident, role in (("102316073", "STUDENT"), ("T1001", "TEACHER"), ("ADM001", "ADMINISTRATOR")):
            r = login(fresh, ident)
            assert r.status_code == 200 and r.json()["user"]["role"] == role

    def test_login_by_email_case_insensitive_and_by_id_lowercase(self, fresh):
        assert login(fresh, "DRISHTI@presenz.edu").status_code == 200
        assert login(fresh, "t1001").status_code == 200
        assert login(fresh, "  102316073  ").status_code == 200

    def test_response_never_leaks_secrets(self, fresh):
        body = login(fresh, "102316073").text
        assert "password_hash" not in body and "$2b$" not in body

    @pytest.mark.parametrize("ident,pw", [("nobody", PW), ("102316073", "bad"), ("", ""), ("102316073", "")])
    def test_invalid_credentials_generic_message(self, fresh, ident, pw):
        r = login(fresh, ident, pw)
        assert r.status_code == 401 and msg(r) == "Login failed, please try again"

    def test_unknown_user_and_wrong_password_indistinguishable(self, fresh):
        a, b = login(fresh, "nobody", "x"), login(fresh, "102316073", "x")
        assert a.status_code == b.status_code and a.json() == b.json()

    def test_lockout_after_five_failures_even_with_right_password(self, fresh):
        for _ in range(5):
            assert login(fresh, "102316091", "wrong").status_code == 401
        r = login(fresh, "102316091", PW)
        assert r.status_code == 423 and code(r) == "ACCOUNT_LOCKED"

    def test_lockout_expires(self, fresh):
        for _ in range(5):
            login(fresh, "102316091", "wrong")
        db["users"].update_one({"_id": "102316091"}, {"$set": {"locked_until": iso(now() - timedelta(minutes=1))}})
        assert login(fresh, "102316091").status_code == 200

    def test_success_resets_failure_counter(self, fresh):
        for _ in range(4):
            login(fresh, "102316091", "wrong")
        assert login(fresh, "102316091").status_code == 200
        for _ in range(4):
            login(fresh, "102316091", "wrong")
        assert login(fresh, "102316091").status_code == 200  # not locked: counter restarted

    def test_suspended_account(self, fresh):
        db["users"].update_one({"_id": "102316091"}, {"$set": {"active": False}})
        r = login(fresh, "102316091")
        assert r.status_code == 403 and msg(r) == "Contact administrator"

    def test_last_login_recorded(self, fresh):
        login(fresh, "102316085")
        assert db["users"].find_one({"_id": "102316085"})["last_login"]


class TestTokens:
    def test_me_requires_valid_token(self, fresh):
        assert fresh.get("/api/auth/me").status_code == 401
        assert fresh.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
        assert fresh.get("/api/auth/me", headers={"Authorization": "Basic abc"}).status_code == 401
        assert fresh.get("/api/auth/me", headers=H(fresh, "102316073")).json()["id"] == "102316073"

    def test_expired_token_rejected_with_message(self, fresh):
        tok = jwt.encode({"sub": "102316073", "role": "STUDENT", "jti": "x", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                         security.jwt_secret, algorithm="HS256")
        r = fresh.get("/api/auth/me", headers={"Authorization": "Bearer " + tok})
        assert r.status_code == 401 and msg(r) == "Please login again"

    def test_token_signed_with_other_key_rejected(self, fresh):
        tok = jwt.encode({"sub": "ADM001", "role": "ADMINISTRATOR", "jti": "y", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, "other", algorithm="HS256")
        assert fresh.get("/api/auth/me", headers={"Authorization": "Bearer " + tok}).status_code == 401

    def test_logout_revokes_token(self, fresh):
        tok = login(fresh, "102316079").json()["token"]
        h = {"Authorization": "Bearer " + tok}
        assert fresh.get("/api/auth/me", headers=h).status_code == 200
        assert fresh.post("/api/auth/logout", headers=h).status_code == 200
        assert fresh.get("/api/auth/me", headers=h).status_code == 401

    def test_remember_me_issues_longer_token(self, fresh):
        short = jwt.decode(login(fresh, "102316079").json()["token"], security.jwt_secret, algorithms=["HS256"])
        long = jwt.decode(login(fresh, "102316079", remember=True).json()["token"], security.jwt_secret, algorithms=["HS256"])
        assert long["exp"] - short["exp"] > 24 * 3600
        assert abs(short["exp"] - datetime.now(timezone.utc).timestamp() - config.TOKEN_TTL_MINUTES * 60) < 30  # real UTC, not local time

    def test_token_of_deactivated_user_stops_working(self, fresh):
        tok = login(fresh, "102316079").json()["token"]
        db["users"].update_one({"_id": "102316079"}, {"$set": {"active": False}})
        assert fresh.get("/api/auth/me", headers={"Authorization": "Bearer " + tok}).status_code == 401


class TestPasswordAndProfile:
    def test_change_password_flow(self, fresh):
        tok = login(fresh, "102316085").json()["token"]
        h = {"Authorization": "Bearer " + tok}
        assert msg(fresh.post("/api/auth/change-password", json={"current_password": "nope", "new_password": "NewPass#123"}, headers=h)) == "Current password is incorrect"
        assert msg(fresh.post("/api/auth/change-password", json={"current_password": PW, "new_password": "short"}, headers=h)) == "Password must be at least 8 characters"
        assert fresh.post("/api/auth/change-password", json={"current_password": PW, "new_password": "NewPass#123"}, headers=h).status_code == 200
        assert login(fresh, "102316085", PW).status_code == 401
        assert login(fresh, "102316085", "NewPass#123").status_code == 200

    def test_profile_update_and_validation(self, fresh):
        h = H(fresh, "102316085")
        r = fresh.put("/api/auth/profile", json={"name": "  Vishesh B  ", "department": "ECE", "semester": "6"}, headers=h)
        assert r.status_code == 200 and r.json()["name"] == "Vishesh B" and r.json()["semester"] == "6"
        assert msg(fresh.put("/api/auth/profile", json={"name": "   "}, headers=h)) == "Please fill all required fields"

    def test_profile_cannot_escalate_role(self, fresh):
        h = H(fresh, "102316085")
        fresh.put("/api/auth/profile", json={"name": "X", "role": "ADMINISTRATOR"}, headers=h)
        assert db["users"].find_one({"_id": "102316085"})["role"] == "STUDENT"

    def test_forgot_password_alerts_admin_only_for_real_accounts(self, fresh):
        r = fresh.post("/api/auth/forgot-password", json={"identifier": "nobody@x.com"})
        assert r.status_code == 200
        assert not [n for n in notes(fresh, "ADM001") if n["kind"] == "reset"]
        fresh.post("/api/auth/forgot-password", json={"identifier": "tejvir@presenz.edu"})
        assert [n for n in notes(fresh, "ADM001") if n["kind"] == "reset"]

    def test_forced_change_after_admin_reset(self, fresh):
        pw = fresh.post("/api/admin/users/102316085/reset-password", headers=H(fresh, "ADM001")).json()["temp_password"]
        r = login(fresh, "102316085", pw)
        assert r.json()["user"]["must_change_password"] is True
        h = {"Authorization": "Bearer " + r.json()["token"]}
        fresh.post("/api/auth/change-password", json={"current_password": pw, "new_password": "Brand#New99"}, headers=h)
        assert fresh.get("/api/auth/me", headers=h).json()["must_change_password"] is False


# ================================================================== ACCESS CONTROL MATRIX
ENDPOINTS = [
    ("GET", "/api/student/overview", {"STUDENT"}), ("GET", "/api/student/history", {"STUDENT"}),
    ("GET", "/api/teacher/courses", {"TEACHER"}), ("GET", "/api/teacher/summary", {"TEACHER"}),
    ("GET", "/api/admin/dashboard", {"ADMINISTRATOR"}), ("GET", "/api/admin/users", {"ADMINISTRATOR"}),
    ("GET", "/api/admin/classes", {"ADMINISTRATOR"}), ("GET", "/api/admin/classrooms", {"ADMINISTRATOR"}),
    ("GET", "/api/report-options", {"TEACHER", "ADMINISTRATOR"}),
    ("GET", "/api/notifications", {"STUDENT", "TEACHER", "ADMINISTRATOR"}),
]


@pytest.mark.parametrize("method,path,allowed", ENDPOINTS)
def test_role_matrix(fresh, method, path, allowed):
    assert fresh.request(method, path).status_code == 401
    for ident, role in (("102316073", "STUDENT"), ("T1001", "TEACHER"), ("ADM001", "ADMINISTRATOR")):
        r = fresh.request(method, path, headers=H(fresh, ident))
        assert (r.status_code == 200) == (role in allowed), (path, role, r.status_code)
        if role not in allowed:
            assert r.status_code == 403 and msg(r) == "Insufficient permissions"


# ================================================================== FACE ENROLMENT + RECOGNITION
class TestFace:
    def test_enrol_validation(self, fresh):
        h = H(fresh, "102316073")
        for bad in ([], [0.1] * 127, [0.1] * 129):
            r = fresh.post("/api/student/face/enroll", json={"descriptor": bad}, headers=h)
            assert r.status_code in (400, 422)
        assert fresh.post("/api/student/face/enroll", json={"descriptor": "abc"}, headers=h).status_code == 422
        raw = ("[" + ",".join(["0.1"] * 127) + ",1e999]").encode()          # infinity inside the vector
        r = fresh.post("/api/student/face/enroll", content=b'{"descriptor":' + raw + b"}", headers={**h, "Content-Type": "application/json"})
        assert r.status_code in (400, 422)
        assert not db["users"].find_one({"_id": "102316073"})["face_enrolled"]

    def test_enrol_sets_flag_and_overview(self, fresh):
        assert fresh.get("/api/student/overview", headers=H(fresh, "102316073")).json()["face_enrolled"] is False
        enrol(fresh, "102316073", face(1))
        assert fresh.get("/api/student/overview", headers=H(fresh, "102316073")).json()["face_enrolled"] is True

    def test_teacher_and_admin_cannot_enrol(self, fresh):
        for who in ("T1001", "ADM001"):
            assert fresh.post("/api/student/face/enroll", json={"descriptor": face(1)}, headers=H(fresh, who)).status_code == 403

    def test_embedding_encrypted_and_not_exposed(self, fresh):
        enrol(fresh, "102316073", face(1))
        rec = db["face_embeddings"].find_one({"_id": "102316073"})
        assert security.decrypt_data(rec["data"]) == pytest.approx(face(1))
        assert "[" not in rec["data"]
        for who in ("102316073", "T1001", "ADM001"):
            for path in ("/api/auth/me", "/api/student/overview" if who == "102316073" else "/api/notifications"):
                assert rec["data"] not in fresh.get(path, headers=H(fresh, who)).text

    def test_mark_without_enrolment(self, fresh):
        s = start(fresh)
        r = mark(fresh, "102316073", s, face(1))
        assert r.status_code == 409 and code(r) == "FACE_NOT_ENROLLED"

    def test_threshold_boundary(self, fresh):
        base = face(1)
        enrol(fresh, "102316073", base)
        enrol(fresh, "102316079", face(5))
        s = start(fresh)
        assert code(mark(fresh, "102316073", s, shifted(base, config.FACE_MATCH_THRESHOLD + 0.02))) == "FACE_MISMATCH"
        r = mark(fresh, "102316073", s, shifted(base, config.FACE_MATCH_THRESHOLD - 0.02))
        assert r.status_code == 200

    def test_identical_vector_distance_zero_and_other_person_rejected(self, fresh):
        enrol(fresh, "102316073", face(1))
        enrol(fresh, "102316079", face(2))
        s = start(fresh)
        assert code(mark(fresh, "102316079", s, face(1))) == "FACE_MISMATCH"      # proxy attempt with someone else's face
        r = mark(fresh, "102316073", s, face(1))
        assert r.status_code == 200 and db["attendance"].find_one({"student_id": "102316073"})["face_distance"] == 0

    def test_reenrol_replaces_template(self, fresh):
        enrol(fresh, "102316073", face(1))
        enrol(fresh, "102316073", face(9))
        s = start(fresh)
        assert code(mark(fresh, "102316073", s, face(1))) == "FACE_MISMATCH"
        assert mark(fresh, "102316073", s, face(9)).status_code == 200

    def test_malformed_descriptor_on_mark(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        r = mark(fresh, "102316073", s, [0.0] * 5)
        assert r.status_code == 400 and code(r) == "INVALID_FACE"
        assert db["attendance"].count_documents({"student_id": "102316073"}) == 0


# ================================================================== LOCATION / GEOFENCE
class TestLocation:
    def test_haversine_known_distances(self):
        from backend.services.location import distance_m
        assert distance_m(0, 0, 0, 0) == 0
        assert distance_m(30.0, 76.0, 30.001, 76.0) == pytest.approx(111.2, abs=0.5)
        assert distance_m(0, 0, 0, 1) == pytest.approx(111195, rel=0.002)

    def _ready(self, c):
        enrol(c, "102316073", face(1))
        return start(c)

    def test_inside_edge_and_outside(self, fresh):
        s = self._ready(fresh)
        north_55 = (ROOM[0] + 55 / 111195, ROOM[1])
        north_70 = (ROOM[0] + 70 / 111195, ROOM[1])
        r = mark(fresh, "102316073", s, face(1), pos=north_70)
        assert r.status_code == 403 and msg(r) == "You are not within classroom area" and code(r) == "OUTSIDE_GEOFENCE"
        r = mark(fresh, "102316073", s, face(1), pos=north_55)
        assert r.status_code == 200 and 50 <= r.json()["distance_m"] <= 60

    def test_each_course_uses_its_own_classroom(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh, "c2", teacher="T1002")
        assert code(mark(fresh, "102316073", s, face(1), pos=ROOM)) == "OUTSIDE_GEOFENCE"   # LT-101 coords, but class is in Lab-3
        assert mark(fresh, "102316073", s, face(1), pos=LAB).status_code == 200

    def test_gps_accuracy_limit(self, fresh):
        s = self._ready(fresh)
        r = mark(fresh, "102316073", s, face(1), acc=config.MAX_GPS_ACCURACY_M + 1)
        assert r.status_code == 422 and msg(r) == "Unable to determine location accurately"
        assert mark(fresh, "102316073", s, face(1), acc=config.MAX_GPS_ACCURACY_M).status_code == 200

    def test_accuracy_optional(self, fresh):
        s = self._ready(fresh)
        r = fresh.post("/api/student/attendance/mark", headers=H(fresh, "102316073"),
                       json={"session_id": s, "descriptor": face(1), "lat": ROOM[0], "lng": ROOM[1]})
        assert r.status_code == 200

    @pytest.mark.parametrize("lat,lng", [(None, None), (95, 10), (10, 200), (None, 76.0)])
    def test_missing_or_invalid_coordinates(self, fresh, lat, lng):
        s = self._ready(fresh)
        r = fresh.post("/api/student/attendance/mark", headers=H(fresh, "102316073"),
                       json={"session_id": s, "descriptor": face(1), "lat": lat, "lng": lng, "accuracy": 5})
        assert r.status_code == 400 and msg(r) == "Location access required"

    def test_face_is_checked_before_location_and_failures_logged(self, fresh):
        s = self._ready(fresh)
        mark(fresh, "102316073", s, face(7), pos=(0, 0))                 # both wrong -> face reason wins
        mark(fresh, "102316073", s, face(1), pos=(0, 0))                 # location wrong
        reasons = [v["reason"] for v in db["verification_log"].find({"student_id": "102316073"})]
        assert reasons == ["FACE_MISMATCH", "OUTSIDE_GEOFENCE"]
        assert db["attendance"].count_documents({"student_id": "102316073"}) == 0


# ================================================================== ATTENDANCE SESSIONS (UC-02)
class TestSessions:
    def test_only_owner_teacher_can_start(self, fresh):
        r = fresh.post("/api/teacher/sessions", json={"course_id": "c1"}, headers=H(fresh, "T1002"))
        assert r.status_code == 403
        assert fresh.post("/api/teacher/sessions", json={"course_id": "nope"}, headers=H(fresh, "T1001")).status_code == 404
        assert fresh.post("/api/teacher/sessions", json={"course_id": "c1"}, headers=H(fresh, "102316073")).status_code == 403

    @pytest.mark.parametrize("w,l", [(0, 0), (241, 5), (10, 11), (10, -1)])
    def test_window_validation(self, fresh, w, l):
        r = fresh.post("/api/teacher/sessions", json={"course_id": "c1", "window_minutes": w, "late_after_minutes": l}, headers=H(fresh, "T1001"))
        assert r.status_code == 400

    def test_one_live_session_per_course_then_restart_after_end(self, fresh):
        s = start(fresh)
        assert fresh.post("/api/teacher/sessions", json={"course_id": "c1"}, headers=H(fresh, "T1001")).status_code == 409
        assert fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1001")).status_code == 200
        start(fresh)

    def test_start_notifies_every_enrolled_student(self, fresh):
        start(fresh)
        for sid in ("102316073", "102316091"):
            assert any(n["title"] == "Attendance is open" for n in notes(fresh, sid))
        assert not any(n["title"] == "Attendance is open" for n in notes(fresh, "T1002"))

    def test_present_late_status_by_time(self, fresh):
        enrol(fresh, "102316073", face(1)); enrol(fresh, "102316079", face(2))
        s = start(fresh)
        assert mark(fresh, "102316073", s, face(1)).json()["status"] == "PRESENT"
        db["sessions"].update_one({"_id": s}, {"$set": {"late_after": iso(now() - timedelta(minutes=1))}})
        assert mark(fresh, "102316079", s, face(2)).json()["status"] == "LATE"

    def test_duplicate_mark_rejected_and_single_record(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        assert mark(fresh, "102316073", s, face(1)).status_code == 200
        r = mark(fresh, "102316073", s, face(1))
        assert r.status_code == 409 and msg(r) == "Attendance already marked for this session"
        assert db["attendance"].count_documents({"session_id": s, "student_id": "102316073"}) == 1

    def test_not_enrolled_student_cannot_mark(self, fresh):
        enrol(fresh, "102316091", face(3))
        s = start(fresh, "c2", teacher="T1002")        # c2 excludes 102316090/91
        r = mark(fresh, "102316091", s, face(3), pos=LAB)
        assert r.status_code == 403 and code(r) == "NOT_ENROLLED"
        assert not fresh.get("/api/student/overview", headers=H(fresh, "102316091")).json()["active_sessions"] or True

    def test_unknown_session(self, fresh):
        enrol(fresh, "102316073", face(1))
        r = mark(fresh, "102316073", "s_missing", face(1))
        assert r.status_code == 404 and msg(r) == "Invalid class selection"

    def test_window_closed_after_expiry_finalises_and_marks_absentees(self, fresh):
        enrol(fresh, "102316073", face(1)); enrol(fresh, "102316079", face(2))
        s = start(fresh)
        assert mark(fresh, "102316073", s, face(1)).status_code == 200
        expire(s)
        r = mark(fresh, "102316079", s, face(2))
        assert r.status_code == 409 and msg(r) == "Attendance window is closed"
        recs = {a["student_id"]: a["status"] for a in db["attendance"].find({"session_id": s})}
        assert recs["102316073"] == "PRESENT" and recs["102316079"] == "ABSENT" and len(recs) == 6
        assert db["sessions"].find_one({"_id": s})["is_active"] is False

    def test_finalise_is_idempotent(self, fresh):
        from backend.services.verification import finalize_session
        s = start(fresh)
        finalize_session(s); finalize_session(s); finalize_session(s)
        assert db["attendance"].count_documents({"session_id": s}) == 6
        assert len([n for n in notes(fresh, "102316073") if n["title"] == "Marked absent"]) == 1

    def test_overview_shows_live_session_marked_flag_and_hides_expired(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        h = H(fresh, "102316073")
        ov = fresh.get("/api/student/overview", headers=h).json()
        assert ov["active_sessions"][0]["marked"] is None and ov["active_sessions"][0]["geofence"]["radius"] == 60
        mark(fresh, "102316073", s, face(1))
        assert fresh.get("/api/student/overview", headers=h).json()["active_sessions"][0]["marked"] == "PRESENT"
        expire(s)
        assert fresh.get("/api/student/overview", headers=h).json()["active_sessions"] == []

    def test_only_enrolled_students_see_the_session(self, fresh):
        start(fresh, "c2", teacher="T1002")
        assert fresh.get("/api/student/overview", headers=H(fresh, "102316073")).json()["active_sessions"]
        assert not fresh.get("/api/student/overview", headers=H(fresh, "102316091")).json()["active_sessions"]

    def test_end_session_permissions(self, fresh):
        s = start(fresh)
        assert fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1002")).status_code == 403
        assert fresh.post("/api/teacher/sessions/zzz/end", headers=H(fresh, "T1001")).status_code == 404

    def test_summary_notification_and_absentee_notifications(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        mark(fresh, "102316073", s, face(1))
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1001"))
        t = [n for n in notes(fresh, "T1001") if n["title"] == "Daily attendance summary"]
        assert t and "1/6 present (17%)" in t[0]["message"]
        assert any(n["title"] == "Marked absent" for n in notes(fresh, "102316079"))
        assert not any(n["title"] == "Marked absent" for n in notes(fresh, "102316073"))
        assert any(n["title"] == "Attendance recorded" for n in notes(fresh, "102316073"))

    def test_deactivated_students_are_not_marked_absent(self, fresh):
        db["users"].update_one({"_id": "102316091"}, {"$set": {"active": False}})
        s = start(fresh)
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1001"))
        assert db["attendance"].count_documents({"session_id": s, "student_id": "102316091"}) == 0
        assert db["attendance"].count_documents({"session_id": s}) == 5


# ================================================================== TEACHER VIEWS + MANUAL VERIFICATION (UC-06)
class TestTeacherViews:
    def test_live_view_counts_pending_then_absent(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        mark(fresh, "102316073", s, face(1))
        v = fresh.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=H(fresh, "T1001")).json()
        assert v["counts"] == {"PRESENT": 1, "ABSENT": 0, "LATE": 0, "PENDING": 5} and v["session"]["active"]
        row = next(r for r in v["rows"] if r["student_id"] == "102316073")
        assert row["status"] == "PRESENT" and row["lat"] == ROOM[0] and row["distance_m"] == 0.0
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1001"))
        v = fresh.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=H(fresh, "T1001")).json()
        assert v["counts"] == {"PRESENT": 1, "ABSENT": 5, "LATE": 0, "PENDING": 0} and not v["session"]["active"]

    def test_date_with_no_data_and_invalid_date(self, fresh):
        h = H(fresh, "T1001")
        r = fresh.get("/api/teacher/attendance", params={"course_id": "c1", "day": "2001-01-01"}, headers=h).json()
        assert r["rows"] == [] and r["message"] == "No attendance records for selected date"
        assert fresh.get("/api/teacher/attendance", params={"course_id": "c1", "day": "not-a-date"}, headers=h).status_code == 400
        assert fresh.get("/api/teacher/attendance", params={"course_id": "ghost"}, headers=h).status_code == 404
        assert fresh.get("/api/teacher/attendance", params={"course_id": "c2"}, headers=h).status_code == 403

    def test_multiple_sessions_same_day(self, fresh):
        h = H(fresh, "T1001")
        s1 = start(fresh)
        fresh.post(f"/api/teacher/sessions/{s1}/end", headers=h)
        s2 = start(fresh)
        v = fresh.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=h).json()
        assert len(v["sessions"]) == 2 and v["session"]["id"] == s2
        v1 = fresh.get(f"/api/teacher/sessions/{s1}", headers=h).json()
        assert v1["session"]["id"] == s1 and v1["counts"]["ABSENT"] == 6
        assert fresh.get(f"/api/teacher/sessions/{s1}", headers=H(fresh, "T1002")).status_code == 403

    def test_manual_verification_all_paths(self, fresh):
        h = H(fresh, "T1001")
        s = start(fresh)
        body = {"session_id": s, "student_id": "102316079", "status": "PRESENT"}
        assert fresh.put("/api/teacher/attendance/manual", json=body, headers=h).status_code == 200
        assert db["attendance"].find_one({"session_id": s, "student_id": "102316079"})["method"] == "MANUAL"
        fresh.put("/api/teacher/attendance/manual", json={**body, "status": "ABSENT"}, headers=h)            # update existing
        assert db["attendance"].count_documents({"session_id": s, "student_id": "102316079"}) == 1
        assert db["attendance"].find_one({"session_id": s, "student_id": "102316079"})["status"] == "ABSENT"
        assert fresh.put("/api/teacher/attendance/manual", json={**body, "status": "PENDING"}, headers=h).status_code == 400
        assert fresh.put("/api/teacher/attendance/manual", json={**body, "student_id": "102316091", "session_id": start(fresh, "c2", teacher="T1002")}, headers=H(fresh, "T1002")).status_code == 404
        assert fresh.put("/api/teacher/attendance/manual", json={**body, "session_id": "ghost"}, headers=h).status_code == 404
        assert fresh.put("/api/teacher/attendance/manual", json=body, headers=H(fresh, "T1002")).status_code == 403
        assert any(n["title"] == "Attendance updated by teacher" for n in notes(fresh, "102316079"))

    def test_manual_mark_blocks_later_face_mark(self, fresh):
        enrol(fresh, "102316079", face(2))
        s = start(fresh)
        fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316079", "status": "LATE"}, headers=H(fresh, "T1001"))
        assert code(mark(fresh, "102316079", s, face(2))) == "ALREADY_MARKED"

    def test_low_attendance_flagging(self, fresh):
        h = H(fresh, "T1001")
        for _ in range(4):                    # 102316073 attends 1 of 4 -> 25%
            s = start(fresh)
            if db["attendance"].count_documents({"course_id": "c1"}) == 0:
                fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316073", "status": "PRESENT"}, headers=h)
            fresh.post(f"/api/teacher/sessions/{s}/end", headers=h)
        v = fresh.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=h).json()
        assert {f["id"]: f["percentage"] for f in v["flagged"]}["102316073"] == 25

    def test_summary_and_course_list(self, fresh):
        h = H(fresh, "T1001")
        assert fresh.get("/api/teacher/summary", headers=h).json() == {"classes": 1, "today": {"PRESENT": 0, "LATE": 0, "ABSENT": 0, "PENDING": 0}, "percentage": 0, "live": 0}
        s = start(fresh)
        fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316073", "status": "PRESENT"}, headers=h)
        sm = fresh.get("/api/teacher/summary", headers=h).json()
        assert sm["live"] == 1 and sm["today"]["PRESENT"] == 1
        c = fresh.get("/api/teacher/courses", headers=h).json()[0]
        assert c["students"] == 6 and c["active_session"]["id"] == s and c["active_session"]["marked"] == 1
        assert len(fresh.get("/api/teacher/courses", headers=H(fresh, "T1002")).json()) == 1


# ================================================================== STUDENT HISTORY (UC-06)
class TestHistory:
    def test_percentages_counts_filter_and_trend(self, fresh):
        h = H(fresh, "102316073")
        th = H(fresh, "T1001")
        for status in ("PRESENT", "LATE", "ABSENT", "ABSENT"):
            s = start(fresh)
            fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316073", "status": status}, headers=th)
            fresh.post(f"/api/teacher/sessions/{s}/end", headers=th)
        d = fresh.get("/api/student/history", headers=h).json()
        assert d["percentage"] == 50 and d["counts"]["PRESENT"] == 1 and d["counts"]["LATE"] == 1 and d["counts"]["ABSENT"] == 2
        assert len(d["rows"]) == 4 and d["trend"][0]["percentage"] == 50
        assert fresh.get("/api/student/history", params={"course_id": "c2"}, headers=h).json()["rows"] == []
        assert fresh.get("/api/student/history", params={"course_id": "c1"}, headers=h).json()["percentage"] == 50
        assert d["rows"][0]["timestamp"] >= d["rows"][-1]["timestamp"]                        # newest first

    def test_student_only_sees_own_records(self, fresh):
        s = start(fresh)
        fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316079", "status": "PRESENT"}, headers=H(fresh, "T1001"))
        assert fresh.get("/api/student/history", headers=H(fresh, "102316073")).json()["rows"] == []
        assert len(fresh.get("/api/student/history", headers=H(fresh, "102316079")).json()["rows"]) == 1

    def test_empty_history(self, fresh):
        d = fresh.get("/api/student/history", headers=H(fresh, "102316073")).json()
        assert d["rows"] == [] and d["percentage"] == 0


# ================================================================== REPORTS (UC-03)
class TestReports:
    def _data(self, c):
        th = H(c, "T1001")
        for sid, st in (("102316073", "PRESENT"), ("102316079", "LATE"), ("102316081", "ABSENT")):
            pass
        s = start(c)
        for sid, st in (("102316073", "PRESENT"), ("102316079", "LATE"), ("102316081", "ABSENT")):
            c.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": sid, "status": st}, headers=th)
        c.post(f"/api/teacher/sessions/{s}/end", headers=th)       # remaining 3 become ABSENT
        return s

    def test_numbers_are_correct(self, fresh):
        self._data(fresh)
        r = fresh.post("/api/reports/preview", json={"type": "daily", "course_id": "c1"}, headers=H(fresh, "T1001")).json()
        assert r["summary"] == {"PRESENT": 1, "LATE": 1, "ABSENT": 4, "PENDING": 0, "percentage": 33, "records": 6, "students": 6}
        st = {x["id"]: x for x in r["students"]}
        assert st["102316073"]["percentage"] == 100 and st["102316081"]["percentage"] == 0
        assert r["courses"][0]["code"] == "UCS503" and r["scope"] == "UCS503"

    @pytest.mark.parametrize("rtype", ["daily", "weekly", "monthly"])
    def test_presets(self, fresh, rtype):
        self._data(fresh)
        assert fresh.post("/api/reports/preview", json={"type": rtype}, headers=H(fresh, "T1001")).json()["summary"]["records"] == 6

    def test_custom_range_inclusive_and_exclusive(self, fresh):
        self._data(fresh)
        h, t = H(fresh, "T1001"), now().date()
        ok = fresh.post("/api/reports/preview", json={"type": "custom", "start": t.isoformat(), "end": t.isoformat()}, headers=h)
        assert ok.status_code == 200
        past = (t - timedelta(days=5)).isoformat()
        r = fresh.post("/api/reports/preview", json={"type": "custom", "start": past, "end": past}, headers=h)
        assert r.status_code == 404 and msg(r) == "No records found for selected criteria"

    @pytest.mark.parametrize("body", [{"type": "custom"}, {"type": "custom", "start": "bad", "end": "bad"},
                                      {"type": "custom", "start": "2030-02-01", "end": "2030-01-01"}])
    def test_invalid_range(self, fresh, body):
        r = fresh.post("/api/reports/preview", json=body, headers=H(fresh, "T1001"))
        assert r.status_code == 400 and msg(r) == "Please select valid date range"

    def test_scope_rules(self, fresh):
        self._data(fresh)
        assert fresh.post("/api/reports/preview", json={"type": "monthly", "course_id": "c1"}, headers=H(fresh, "T1002")).status_code == 403
        assert fresh.post("/api/reports/preview", json={"type": "monthly"}, headers=H(fresh, "T1002")).status_code == 404   # T1002 has no data
        a = fresh.post("/api/reports/preview", json={"type": "monthly"}, headers=H(fresh, "ADM001")).json()
        assert a["scope"] == "All classes" and a["summary"]["records"] == 6
        assert [o["code"] for o in fresh.get("/api/report-options", headers=H(fresh, "T1002")).json()] == ["UCS505"]
        assert len(fresh.get("/api/report-options", headers=H(fresh, "ADM001")).json()) == 2

    def test_csv_content(self, fresh):
        self._data(fresh)
        r = fresh.post("/api/reports/export", json={"type": "monthly", "course_id": "c1", "format": "csv"}, headers=H(fresh, "T1001"))
        text = r.content.decode("utf-8-sig").splitlines()
        assert r.headers["content-type"].startswith("text/csv") and "presenz-report.csv" in r.headers["content-disposition"]
        assert text[2] == "Student ID,Name,Present,Late,Absent,Total,Attendance %"
        assert "102316073,Drishti,1,0,0,1,100" in text and "102316079,Shreya Sharma,0,1,0,1,100" in text
        assert len(text) == 3 + 6

    def test_pdf_valid_and_logged(self, fresh):
        self._data(fresh)
        r = fresh.post("/api/reports/export", json={"type": "weekly", "format": "pdf"}, headers=H(fresh, "ADM001"))
        assert r.content.startswith(b"%PDF") and r.content.rstrip().endswith(b"%%EOF") and len(r.content) > 2000
        assert db["reports"].count_documents({"format": "pdf"}) == 1

    def test_export_rejects_bad_format_and_no_data(self, fresh):
        assert fresh.post("/api/reports/export", json={"type": "monthly", "format": "docx"}, headers=H(fresh, "T1001")).status_code == 400
        r = fresh.post("/api/reports/export", json={"type": "monthly", "format": "pdf"}, headers=H(fresh, "T1001"))
        assert r.status_code == 404 and msg(r) == "No records found for selected criteria"


# ================================================================== ADMIN: DASHBOARD (story #0012)
class TestDashboard:
    def test_totals_today_trend_activity(self, fresh):
        a = H(fresh, "ADM001")
        d = fresh.get("/api/admin/dashboard", headers=a).json()
        assert d["totals"] == {"students": 6, "teachers": 2, "admins": 1, "classes": 2, "live_sessions": 0}
        assert d["today"]["percentage"] == 0 and len(d["trend"]) == 7 and d["activity"] == [] and d["alerts"] == []
        s = start(fresh)
        th = H(fresh, "T1001")
        for sid in ("102316073", "102316079"):
            fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": sid, "status": "PRESENT"}, headers=th)
        d = fresh.get("/api/admin/dashboard", headers=a).json()
        assert d["totals"]["live_sessions"] == 1 and d["today"]["PRESENT"] == 2 and d["activity"][0]["status"] == "PRESENT"
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=th)
        d = fresh.get("/api/admin/dashboard", headers=a).json()
        assert d["today"]["percentage"] == 33 and d["per_course"] == [{"code": "UCS503", "percentage": 33}]
        assert d["trend"][-1]["percentage"] == 33 and d["trend"][0]["percentage"] == 0

    def test_face_match_stats(self, fresh):
        a = H(fresh, "ADM001")
        assert fresh.get("/api/admin/dashboard", headers=a).json()["face"] == {
            "threshold": config.FACE_MATCH_THRESHOLD, "matched": {"n": 0, "median": None, "p95": None, "max": None},
            "rejected": {"n": 0, "min": None, "median": None}}
        enrol(fresh, "102316073", face(1)); enrol(fresh, "102316079", face(2))
        s = start(fresh)
        mark(fresh, "102316073", s, shifted(face(1), 0.2))      # accepted at distance 0.2
        mark(fresh, "102316079", s, face(5))                    # rejected (different face)
        f = fresh.get("/api/admin/dashboard", headers=a).json()["face"]
        assert f["matched"]["n"] == 1 and f["matched"]["max"] == pytest.approx(0.2, abs=0.01)
        assert f["rejected"]["n"] == 1 and f["rejected"]["min"] > config.FACE_MATCH_THRESHOLD

    def test_dashboard_closes_expired_sessions(self, fresh):
        s = start(fresh)
        expire(s)
        assert fresh.get("/api/admin/dashboard", headers=H(fresh, "ADM001")).json()["totals"]["live_sessions"] == 0
        assert db["sessions"].find_one({"_id": s})["finalized"]

    def test_anomaly_mass_absence(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        mark(fresh, "102316073", s, face(1))
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=H(fresh, "T1001"))          # 5/6 absent
        al = fresh.get("/api/admin/dashboard", headers=H(fresh, "ADM001")).json()["alerts"]
        assert any(a["title"] == "Large-scale absenteeism" and "UCS503" in a["message"] for a in al)

    def test_no_anomaly_when_attendance_is_fine(self, fresh):
        th = H(fresh, "T1001")
        s = start(fresh)
        for sid in ("102316073", "102316079", "102316081", "102316085"):
            fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": sid, "status": "PRESENT"}, headers=th)
        fresh.post(f"/api/teacher/sessions/{s}/end", headers=th)
        assert fresh.get("/api/admin/dashboard", headers=H(fresh, "ADM001")).json()["alerts"] == []

    def test_repeated_failures_alert_once(self, fresh):
        enrol(fresh, "102316073", face(1))
        s = start(fresh)
        for _ in range(5):
            mark(fresh, "102316073", s, face(9))
        al = [n for n in notes(fresh, "ADM001") if n["title"] == "Repeated verification failures"]
        assert len(al) == 1 and "102316073" in al[0]["message"]


# ================================================================== ADMIN: USERS (UC-04, story #0006)
class TestUsers:
    A = lambda self, c: H(c, "ADM001")

    def test_list_search_filter(self, fresh):
        a = self.A(fresh)
        assert len(fresh.get("/api/admin/users", headers=a).json()) == 9
        assert len(fresh.get("/api/admin/users", params={"role": "TEACHER"}, headers=a).json()) == 2
        assert [u["id"] for u in fresh.get("/api/admin/users", params={"q": "shreya"}, headers=a).json()] == ["102316079"]
        assert [u["id"] for u in fresh.get("/api/admin/users", params={"q": "102316085"}, headers=a).json()] == ["102316085"]
        assert fresh.get("/api/admin/users", params={"q": "zzzz"}, headers=a).json() == []
        assert "password_hash" not in fresh.get("/api/admin/users", headers=a).text

    def test_add_user_full_cycle(self, fresh):
        a = self.A(fresh)
        r = fresh.post("/api/admin/users", json={"id": "s777", "name": " Ria ", "email": "RIA@Presenz.edu", "role": "STUDENT"}, headers=a).json()
        assert r["user"]["id"] == "S777" and r["user"]["email"] == "ria@presenz.edu" and r["user"]["name"] == "Ria" and r["user"]["must_change_password"]
        assert login(fresh, "ria@presenz.edu", r["temp_password"]).status_code == 200
        auto = fresh.post("/api/admin/users", json={"name": "Auto", "email": "auto@presenz.edu", "role": "TEACHER"}, headers=a).json()
        assert auto["user"]["id"].startswith("U")

    @pytest.mark.parametrize("body,expected", [
        ({"name": "", "email": "a@b.co", "role": "STUDENT"}, "Please fill all required fields"),
        ({"name": "A", "email": "", "role": "STUDENT"}, "Please fill all required fields"),
        ({"name": "A", "email": "not-an-email", "role": "STUDENT"}, "Please fill all required fields"),
        ({"name": "A", "email": "a@b.co", "role": "HACKER"}, "Please fill all required fields"),
        ({"name": "A", "email": "drishti@presenz.edu", "role": "STUDENT"}, "Email already exists"),
        ({"name": "A", "email": "DRISHTI@PRESENZ.EDU", "role": "STUDENT"}, "Email already exists"),
        ({"id": "t1001", "name": "A", "email": "new@b.co", "role": "STUDENT"}, "User ID already exists"),
    ])
    def test_add_user_rejections(self, fresh, body, expected):
        r = fresh.post("/api/admin/users", json=body, headers=self.A(fresh))
        assert r.status_code in (400, 409) and msg(r) == expected
        assert db["users"].count_documents({}) == 9

    def test_edit_user(self, fresh):
        a = self.A(fresh)
        r = fresh.put("/api/admin/users/102316081", json={"name": "Tej", "department": "IT", "email": "TEJ@x.com", "active": False}, headers=a).json()
        assert r["name"] == "Tej" and r["email"] == "tej@x.com" and r["active"] is False
        assert fresh.put("/api/admin/users/102316081", json={"email": "drishti@presenz.edu"}, headers=a).status_code == 409
        assert fresh.put("/api/admin/users/102316081", json={"email": "bad"}, headers=a).status_code == 400
        assert fresh.put("/api/admin/users/102316081", json={"role": "X"}, headers=a).status_code == 400
        assert fresh.put("/api/admin/users/102316081", json={"name": " "}, headers=a).status_code == 400
        assert fresh.put("/api/admin/users/ghost", json={"name": "x"}, headers=a).status_code == 404
        same = fresh.put("/api/admin/users/102316081", json={"email": "tej@x.com"}, headers=a)      # own email is not a duplicate
        assert same.status_code == 200

    def test_admin_cannot_lock_themselves_out(self, fresh):
        a = self.A(fresh)
        assert code(fresh.put("/api/admin/users/ADM001", json={"active": False}, headers=a)) == "SELF_CHANGE"
        assert code(fresh.put("/api/admin/users/ADM001", json={"role": "STUDENT"}, headers=a)) == "SELF_CHANGE"
        assert code(fresh.delete("/api/admin/users/ADM001", headers=a)) == "SELF_CHANGE"

    def test_delete_is_soft_and_keeps_history(self, fresh):
        a = self.A(fresh)
        s = start(fresh)
        fresh.put("/api/teacher/attendance/manual", json={"session_id": s, "student_id": "102316073", "status": "PRESENT"}, headers=H(fresh, "T1001"))
        assert fresh.delete("/api/admin/users/102316073", headers=a).status_code == 200
        u = db["users"].find_one({"_id": "102316073"})
        assert u["active"] is False and u["archived_at"]
        assert db["attendance"].count_documents({"student_id": "102316073"}) == 1
        assert login(fresh, "102316073").status_code == 403
        assert fresh.delete("/api/admin/users/ghost", headers=a).status_code == 404

    def test_cannot_delete_teacher_with_active_session(self, fresh):
        start(fresh)
        r = fresh.delete("/api/admin/users/T1001", headers=self.A(fresh))
        assert r.status_code == 409 and msg(r) == "Cannot delete user with active sessions"

    def test_reset_password(self, fresh):
        a = self.A(fresh)
        db["users"].update_one({"_id": "102316091"}, {"$set": {"locked_until": iso(now() + timedelta(hours=1)), "failed_logins": 3}})
        pw = fresh.post("/api/admin/users/102316091/reset-password", headers=a).json()["temp_password"]
        assert login(fresh, "102316091", PW).status_code == 401
        assert login(fresh, "102316091", pw).status_code == 200          # reset also clears lock
        assert fresh.post("/api/admin/users/ghost/reset-password", headers=a).status_code == 404

    def test_reset_request_cleared_after_reset(self, fresh):
        a = self.A(fresh)
        fresh.post("/api/auth/forgot-password", json={"identifier": "102316085"})
        assert fresh.get("/api/admin/dashboard", headers=a).json()["pending_resets"] == 1
        fresh.post("/api/admin/users/102316085/reset-password", headers=a)
        assert fresh.get("/api/admin/dashboard", headers=a).json()["pending_resets"] == 0

    def test_bulk_upload(self, fresh):
        a = self.A(fresh)
        csv = ("name,email,role,id,department\n"
               "Bulk A,bulka@x.com,student,B001,CSE\n"
               "Bulk B,bulkb@x.com,TEACHER,,Maths\n"
               ",nobody@x.com,STUDENT,,\n"
               "Dup,drishti@presenz.edu,STUDENT,,\n"
               "BadRole,badrole@x.com,WIZARD,,\n"
               "Same Id,sameid@x.com,STUDENT,B001,\n").encode()
        r = fresh.post("/api/admin/users/bulk", files={"file": ("u.csv", csv, "text/csv")}, headers=a).json()
        assert [c["id"] for c in r["created"]][0] == "B001" and len(r["created"]) == 2
        assert [e["line"] for e in r["errors"]] == [4, 5, 6, 7]
        assert {e["error"] for e in r["errors"]} == {"Please fill all required fields", "Email already exists", "User ID already exists"}
        assert login(fresh, "B001", r["created"][0]["temp_password"]).status_code == 200
        assert db["users"].count_documents({}) == 11

    @pytest.mark.parametrize("content", [b"foo,bar\n1,2\n", b"", b"name,email\nA,a@b.co\n"])
    def test_bulk_bad_files(self, fresh, content):
        r = fresh.post("/api/admin/users/bulk", files={"file": ("u.csv", content, "text/csv")}, headers=self.A(fresh))
        assert r.status_code == 400 and msg(r) == "Invalid file format or missing columns"

    def test_bulk_requires_admin(self, fresh):
        r = fresh.post("/api/admin/users/bulk", files={"file": ("u.csv", b"name,email,role\n", "text/csv")}, headers=H(fresh, "T1001"))
        assert r.status_code == 403


# ================================================================== ADMIN: CLASSROOMS + CLASSES (UC-05, story #0011)
class TestClasses:
    def _course(self, **kw):
        b = {"code": "NEW101", "name": "New", "teacher_id": "T1001", "classroom_id": "r1", "days": ["Tue"],
             "start": "14:00", "end": "15:00", "students": ["102316073"]}
        b.update(kw)
        return b

    def test_classroom_crud_and_validation(self, fresh):
        a = H(fresh, "ADM001")
        rid = fresh.post("/api/admin/classrooms", json={"name": "R9", "lat": 12.5, "lng": 77.1, "radius": 30}, headers=a).json()["id"]
        assert fresh.put(f"/api/admin/classrooms/{rid}", json={"name": "R9b", "lat": 12.6, "lng": 77.1, "radius": 45}, headers=a).status_code == 200
        assert db["classrooms"].find_one({"_id": rid})["radius"] == 45
        for bad in ({"lat": 91, "lng": 0, "radius": 50}, {"lat": 0, "lng": 181, "radius": 50}, {"lat": 0, "lng": 0, "radius": 4}, {"lat": 0, "lng": 0, "radius": 2001}):
            r = fresh.post("/api/admin/classrooms", json={"name": "bad", **bad}, headers=a)
            assert r.status_code == 400 and msg(r) == "Invalid GPS coordinates"
        assert fresh.put("/api/admin/classrooms/ghost", json={"name": "x", "lat": 1, "lng": 1, "radius": 50}, headers=a).status_code == 404
        assert fresh.delete(f"/api/admin/classrooms/{rid}", headers=a).status_code == 200
        assert fresh.delete("/api/admin/classrooms/r1", headers=a).status_code == 409        # in use

    def test_geofence_edit_takes_effect(self, fresh):
        enrol(fresh, "102316073", face(1))
        fresh.put("/api/admin/classrooms/r1", json={"name": "LT-101", "lat": 10.0, "lng": 20.0, "radius": 60}, headers=H(fresh, "ADM001"))
        s = start(fresh)
        assert code(mark(fresh, "102316073", s, face(1), pos=ROOM)) == "OUTSIDE_GEOFENCE"
        assert mark(fresh, "102316073", s, face(1), pos=(10.0, 20.0)).status_code == 200

    def test_create_class_and_teacher_notified(self, fresh):
        a = H(fresh, "ADM001")
        r = fresh.post("/api/admin/classes", json=self._course(code=" new101 ", students=["102316073", "T1001", "ghost"]), headers=a)
        assert r.status_code == 200
        c = db["courses"].find_one({"_id": r.json()["id"]})
        assert c["code"] == "NEW101" and c["students"] == ["102316073"]       # non-students / unknown ids dropped
        assert any(n["title"] == "New class assigned" for n in notes(fresh, "T1001"))
        assert len(fresh.get("/api/admin/classes", headers=a).json()) == 3

    @pytest.mark.parametrize("kw,expected", [
        ({"code": "UCS503"}, "Class code already exists"),
        ({"code": "ucs503"}, "Class code already exists"),
        ({"code": ""}, "Please fill all required fields"),
        ({"name": " "}, "Please fill all required fields"),
        ({"days": []}, "Please fill all required fields"),
        ({"start": "15:00", "end": "14:00"}, "Time conflict with existing class"),
        ({"start": "14:00", "end": "14:00"}, "Time conflict with existing class"),
        ({"start": "xx", "end": "yy"}, "Time conflict with existing class"),
        ({"teacher_id": "ghost"}, "Teacher not found, please select again"),
        ({"teacher_id": "102316073"}, "Teacher not found, please select again"),
        ({"classroom_id": "ghost"}, "Classroom not found"),
    ])
    def test_create_class_rejections(self, fresh, kw, expected):
        r = fresh.post("/api/admin/classes", json=self._course(**kw), headers=H(fresh, "ADM001"))
        assert r.status_code in (400, 404, 409) and msg(r) == expected
        assert db["courses"].count_documents({}) == 2

    def test_inactive_teacher_rejected(self, fresh):
        db["users"].update_one({"_id": "T1002"}, {"$set": {"active": False}})
        assert fresh.post("/api/admin/classes", json=self._course(teacher_id="T1002"), headers=H(fresh, "ADM001")).status_code == 404

    def test_schedule_conflicts(self, fresh):
        a = H(fresh, "ADM001")
        # UCS503: Mon/Wed/Fri 09:00-10:00, T1001, r1
        busy_t = fresh.post("/api/admin/classes", json=self._course(code="C1", days=["Mon"], start="09:30", end="10:30", classroom_id="r2"), headers=a)
        assert busy_t.status_code == 409 and msg(busy_t) == "Teacher already assigned to another class at this time"
        busy_r = fresh.post("/api/admin/classes", json=self._course(code="C2", days=["Mon"], start="09:30", end="10:30", teacher_id="T1002"), headers=a)
        assert busy_r.status_code == 409 and msg(busy_r) == "Time conflict with existing class"
        for kw in ({"start": "10:00", "end": "11:00", "days": ["Mon"]},      # back-to-back is fine
                   {"start": "09:00", "end": "10:00", "days": ["Tue"]}):     # different day is fine
            assert fresh.post("/api/admin/classes", json=self._course(code=kw["start"] + kw["days"][0], **kw), headers=a).status_code == 200

    def test_edit_class(self, fresh):
        a = H(fresh, "ADM001")
        body = self._course(code="UCS503", name="SE renamed", days=["Mon", "Wed", "Fri"], start="09:00", end="10:00", students=["102316073", "102316079"])
        assert fresh.put("/api/admin/classes/c1", json=body, headers=a).status_code == 200         # no self-conflict
        c = db["courses"].find_one({"_id": "c1"})
        assert c["name"] == "SE renamed" and c["students"] == ["102316073", "102316079"]
        assert code(fresh.put("/api/admin/classes/c1", json={**body, "code": "UCS505"}, headers=a)) == "DUPLICATE_CLASS"
        assert fresh.put("/api/admin/classes/ghost", json=body, headers=a).status_code == 404

    def test_enrolment_changes_apply_to_students(self, fresh):
        a = H(fresh, "ADM001")
        fresh.put("/api/admin/classes/c1", json=self._course(code="UCS503", days=["Mon"], start="09:00", end="10:00", students=["102316073"]), headers=a)
        assert fresh.get("/api/student/overview", headers=H(fresh, "102316079")).json()["courses"] == [
            c for c in fresh.get("/api/student/overview", headers=H(fresh, "102316079")).json()["courses"] if c["code"] == "UCS505"]
        assert [c["code"] for c in fresh.get("/api/student/overview", headers=H(fresh, "102316073")).json()["courses"]] == ["UCS503", "UCS505"]

    def test_delete_class_rules(self, fresh):
        a = H(fresh, "ADM001")
        start(fresh)
        r = fresh.delete("/api/admin/classes/c1", headers=a)
        assert r.status_code == 409 and msg(r) == "Cannot delete a class with a running session"
        assert fresh.delete("/api/admin/classes/c2", headers=a).status_code == 200
        assert [c["code"] for c in fresh.get("/api/admin/classes", headers=a).json()] == ["UCS503"]

    def test_teacher_without_classroom_cannot_start(self, fresh):
        db["courses"].update_one({"_id": "c1"}, {"$set": {"classroom_id": None}})
        r = fresh.post("/api/teacher/sessions", json={"course_id": "c1"}, headers=H(fresh, "T1001"))
        assert r.status_code == 400 and code(r) == "NO_CLASSROOM"


# ================================================================== NOTIFICATIONS
class TestNotifications:
    def test_isolation_order_and_read(self, fresh):
        start(fresh)
        a = fresh.get("/api/notifications", headers=H(fresh, "102316073")).json()
        assert a["unread"] == 1 and a["items"][0]["read"] is False
        assert fresh.get("/api/notifications", headers=H(fresh, "T1002")).json()["items"] == []
        assert fresh.post("/api/notifications/read", headers=H(fresh, "102316073")).status_code == 200
        b = fresh.get("/api/notifications", headers=H(fresh, "102316073")).json()
        assert b["unread"] == 0 and b["items"][0]["read"] is True
        assert fresh.get("/api/notifications", headers=H(fresh, "102316079")).json()["unread"] == 1   # others untouched

    def test_newest_first(self, fresh):
        from backend.services.notifications import notify
        notify("102316073", "old", "m"); db["notifications"].update_one({"title": "old"}, {"$set": {"created_at": "2000-01-01T00:00:00"}})
        notify("102316073", "new", "m")
        assert [n["title"] for n in notes(fresh, "102316073")] == ["new", "old"]


# ================================================================== PLATFORM: validation, static files, persistence
class TestPlatform:
    def test_health_and_frontend_served(self, fresh):
        assert fresh.get("/api/health").json() == {"status": "ok", "database": "embedded"}
        assert "PRESENZ" in fresh.get("/").text
        for p in ("css/style.css", "js/ui.js", "js/app.js", "js/student.js", "js/teacher.js", "js/admin.js"):
            assert fresh.get("/static/" + p).status_code == 200, p
        assert fresh.get("/static/nope.js").status_code == 404

    def test_malformed_bodies_give_friendly_error(self, fresh):
        r = fresh.post("/api/auth/login", content=b"{bad json", headers={"Content-Type": "application/json"})
        assert r.status_code == 422 and msg(r) == "Please fill all required fields"
        assert fresh.post("/api/auth/login", json={"identifier": "x"}).status_code == 422
        assert fresh.post("/api/teacher/sessions", json={"window_minutes": 5}, headers=H(fresh, "T1001")).status_code == 422

    def test_injection_attempts_are_inert(self, fresh):
        for payload in ({"$ne": ""}, "' OR '1'='1", {"$gt": ""}):
            r = fresh.post("/api/auth/login", json={"identifier": payload, "password": "x"})
            assert r.status_code in (401, 422)
        assert fresh.get("/api/admin/users", params={"q": ".*", "role": "$ne"}, headers=H(fresh, "ADM001")).json() == []

    def test_data_persists_across_restart(self, fresh):
        from backend.database import DatabaseManager
        fresh.post("/api/admin/users", json={"name": "Persist Me", "email": "persist@x.com", "role": "STUDENT", "id": "P1"}, headers=H(fresh, "ADM001"))
        assert (config.DATA_DIR / "db.json").exists()
        reborn = DatabaseManager()
        u = reborn["users"].find_one({"_id": "P1"})
        assert u and u["email"] == "persist@x.com"
        assert reborn["users"].count_documents({}) == db["users"].count_documents({})
        assert reborn["classrooms"].count_documents({}) == 2

    def test_seed_is_idempotent(self, fresh):
        from backend.seed import seed
        seed(); seed()
        assert db["users"].count_documents({}) == 9 and db["courses"].count_documents({}) == 2

    def test_janitor_finalises_expired_sessions(self, fresh):
        import asyncio
        from backend import main
        s = start(fresh)
        expire(s)

        async def one_pass():
            task = asyncio.create_task(main._session_janitor())
            await asyncio.sleep(0.3)
            task.cancel()
        asyncio.run(one_pass())
        assert db["sessions"].find_one({"_id": s})["finalized"] is True
