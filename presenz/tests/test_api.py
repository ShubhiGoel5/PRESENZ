"""API tests mirroring the doc's test cases (1.1-1.6) plus the extra business rules."""
import random

import pytest
from backend.seed import DEMO_PASSWORD

PW = DEMO_PASSWORD
ROOM = (30.3566, 76.3655)  # seeded LT-101


@pytest.fixture(scope="module", autouse=True)
def _clean_module(client):
    from tests.conftest import reset_db
    reset_db()


def login(client, ident, pw=PW):
    r = client.post("/api/auth/login", json={"identifier": ident, "password": pw})
    return r


def hdr(client, ident):
    r = login(client, ident)
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def face(seed):
    rnd = random.Random(seed)
    return [rnd.uniform(-0.2, 0.2) for _ in range(128)]


def noisy(vec, amount=0.01):
    rnd = random.Random(99)
    return [v + rnd.uniform(-amount, amount) for v in vec]


# ---- TC 1.1 / 1.6 login
def test_student_login_ok(client):
    r = login(client, "102316073")
    assert r.status_code == 200 and r.json()["user"]["role"] == "STUDENT"


def test_login_by_email(client):
    assert login(client, "drishti@presenz.edu").status_code == 200


def test_invalid_login(client):
    r = login(client, "102316073", "wrong")
    assert r.status_code == 401 and r.json()["detail"]["message"] == "Login failed, please try again"


def test_account_locks_after_failures(client):
    for _ in range(5):
        login(client, "102316091", "nope")
    r = login(client, "102316091")
    assert r.status_code == 423


def test_role_protection(client):
    h = hdr(client, "102316073")
    assert client.get("/api/admin/users", headers=h).status_code == 403
    assert client.get("/api/student/overview").status_code == 401


# ---- main attendance flow (TC 1.2, 1.3, 1.4)
def test_full_attendance_flow(client):
    t = hdr(client, "T1001")
    s1 = hdr(client, "102316073")
    s2 = hdr(client, "102316079")
    enrol = face(1)
    assert client.post("/api/student/face/enroll", json={"descriptor": enrol}, headers=s1).status_code == 200
    assert client.post("/api/student/face/enroll", json={"descriptor": face(2)}, headers=s2).status_code == 200

    # no open session -> window closed / no active session
    ov = client.get("/api/student/overview", headers=s1).json()
    assert ov["face_enrolled"] and ov["active_sessions"] == []

    r = client.post("/api/teacher/sessions", json={"course_id": "c1", "window_minutes": 30, "late_after_minutes": 10}, headers=t)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert client.post("/api/teacher/sessions", json={"course_id": "c1"}, headers=t).status_code == 409

    ov = client.get("/api/student/overview", headers=s1).json()
    assert ov["active_sessions"][0]["session_id"] == sid

    base = {"session_id": sid, "lat": ROOM[0], "lng": ROOM[1], "accuracy": 10}
    # wrong face -> rejected, nothing stored (TC 1.3)
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": face(77)}, headers=s1)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FACE_MISMATCH"
    # right face but outside geofence
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol), "lat": 30.40}, headers=s1)
    assert r.status_code == 403 and r.json()["detail"]["message"] == "You are not within classroom area"
    # weak gps
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol), "accuracy": 900}, headers=s1)
    assert r.status_code == 422 and r.json()["detail"]["message"] == "Unable to determine location accurately"
    # success (TC 1.2)
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol)}, headers=s1)
    assert r.status_code == 200 and r.json()["status"] == "PRESENT"
    # duplicate
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol)}, headers=s1)
    assert r.status_code == 409 and r.json()["detail"]["message"] == "Attendance already marked for this session"
    # student 2 cannot use student 1's face
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol)}, headers=s2)
    assert r.status_code == 403

    # teacher views (TC 1.4)
    v = client.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=t).json()
    assert v["counts"]["PRESENT"] == 1 and v["counts"]["PENDING"] == 5
    # teacher cannot see a course that is not theirs
    assert client.get("/api/teacher/attendance", params={"course_id": "c2"}, headers=t).status_code == 403

    # manual verification
    r = client.put("/api/teacher/attendance/manual", json={"session_id": sid, "student_id": "102316079", "status": "LATE"}, headers=t)
    assert r.status_code == 200

    # ending the session records absentees and sends notifications
    assert client.post(f"/api/teacher/sessions/{sid}/end", headers=t).status_code == 200
    v = client.get("/api/teacher/attendance", params={"course_id": "c1"}, headers=t).json()
    assert v["counts"]["ABSENT"] == 4 and v["counts"]["LATE"] == 1
    r = client.post("/api/student/attendance/mark", json={**base, "descriptor": noisy(enrol)}, headers=s1)
    assert r.status_code == 409 and r.json()["detail"]["message"] == "Attendance window is closed"
    s3 = hdr(client, "102316081")
    notes = client.get("/api/notifications", headers=s3).json()["items"]
    assert any("absent" in n["title"].lower() for n in notes)

    hist = client.get("/api/student/history", headers=s1).json()
    assert hist["rows"][0]["status"] == "PRESENT" and hist["percentage"] == 100


# ---- reports
def test_reports(client):
    t = hdr(client, "T1001")
    r = client.post("/api/reports/preview", json={"type": "monthly", "course_id": "c1"}, headers=t)
    assert r.status_code == 200 and r.json()["summary"]["records"] == 6
    for fmt, magic in (("pdf", b"%PDF"), ("csv", b"\xef\xbb\xbfPRESENZ")):
        r = client.post("/api/reports/export", json={"type": "monthly", "course_id": "c1", "format": fmt}, headers=t)
        assert r.status_code == 200 and r.content.startswith(magic)
    r = client.post("/api/reports/preview", json={"type": "custom", "start": "2030-01-02", "end": "2030-01-01"}, headers=t)
    assert r.json()["detail"]["message"] == "Please select valid date range"
    r = client.post("/api/reports/preview", json={"type": "custom", "start": "2020-01-01", "end": "2020-01-02"}, headers=t)
    assert r.status_code == 404 and r.json()["detail"]["message"] == "No records found for selected criteria"
    s = hdr(client, "102316073")
    assert client.post("/api/reports/preview", json={"type": "monthly"}, headers=s).status_code == 403


# ---- admin
def test_admin_dashboard_and_users(client):
    a = hdr(client, "ADM001")
    d = client.get("/api/admin/dashboard", headers=a).json()
    assert d["totals"]["students"] == 6 and len(d["trend"]) == 7

    r = client.post("/api/admin/users", json={"name": "New Student", "email": "new@presenz.edu", "role": "STUDENT"}, headers=a)
    assert r.status_code == 200 and r.json()["temp_password"]
    uid = r.json()["user"]["id"]
    r = client.post("/api/admin/users", json={"name": "Dup", "email": "new@presenz.edu", "role": "STUDENT"}, headers=a)
    assert r.status_code == 409 and r.json()["detail"]["message"] == "Email already exists"
    r = client.post("/api/admin/users", json={"name": "", "email": "x@y.com", "role": "STUDENT"}, headers=a)
    assert r.json()["detail"]["message"] == "Please fill all required fields"
    assert client.put(f"/api/admin/users/{uid}", json={"name": "Renamed"}, headers=a).json()["name"] == "Renamed"
    assert client.delete(f"/api/admin/users/{uid}", headers=a).status_code == 200
    assert login(client, uid, "anything").status_code == 401

    csv_ok = b"name,email,role\nBulk One,b1@presenz.edu,STUDENT\nBulk Two,b2@presenz.edu,TEACHER\n"
    r = client.post("/api/admin/users/bulk", files={"file": ("u.csv", csv_ok, "text/csv")}, headers=a)
    assert len(r.json()["created"]) == 2
    r = client.post("/api/admin/users/bulk", files={"file": ("u.csv", b"foo,bar\n1,2\n", "text/csv")}, headers=a)
    assert r.json()["detail"]["message"] == "Invalid file format or missing columns"

    # forgot password -> admin alert -> temp password
    client.post("/api/auth/forgot-password", json={"identifier": "102316085"})
    assert client.get("/api/admin/dashboard", headers=a).json()["pending_resets"] >= 1
    pw = client.post("/api/admin/users/102316085/reset-password", headers=a).json()["temp_password"]
    r = login(client, "102316085", pw)
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True


def test_admin_classes(client):
    a = hdr(client, "ADM001")
    body = {"code": "UCS503", "name": "Dup", "teacher_id": "T1001", "classroom_id": "r1", "days": ["Mon"],
            "start": "14:00", "end": "15:00", "students": []}
    assert client.post("/api/admin/classes", json=body, headers=a).json()["detail"]["message"] == "Class code already exists"
    body["code"] = "UCS999"
    body["start"], body["end"] = "09:30", "10:30"
    assert client.post("/api/admin/classes", json=body, headers=a).status_code == 409  # teacher/room clash with UCS503
    body["start"], body["end"] = "14:00", "15:00"
    r = client.post("/api/admin/classes", json=body, headers=a)
    assert r.status_code == 200
    body["teacher_id"] = "nobody"
    body["code"] = "UCS998"
    assert client.post("/api/admin/classes", json=body, headers=a).status_code == 404
    assert client.post("/api/admin/classrooms", json={"name": "X", "lat": 200, "lng": 0, "radius": 50}, headers=a).json()["detail"]["message"] == "Invalid GPS coordinates"


def test_embeddings_are_encrypted_at_rest(client):
    from backend.database import db
    rec = db["face_embeddings"].find_one({"_id": "102316073"})
    assert isinstance(rec["data"], str) and "[" not in rec["data"]
