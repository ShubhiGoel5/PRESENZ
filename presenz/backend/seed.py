"""Demo data so the app is usable straight away. Runs only on an empty database."""
from .common import now, iso
from .database import db
from .security import security

DEMO_PASSWORD = "Presenz@123"

USERS = [
    ("ADM001", "admin@presenz.edu", "Dr. Anita Verma", "ADMINISTRATOR", "Administration", ""),
    ("T1001", "rohan.mehta@presenz.edu", "Prof. Rohan Mehta", "TEACHER", "Computer Science", ""),
    ("T1002", "neha.kapoor@presenz.edu", "Dr. Neha Kapoor", "TEACHER", "Computer Science", ""),
    ("102316073", "drishti@presenz.edu", "Drishti", "STUDENT", "CSE", "5"),
    ("102316079", "shreya@presenz.edu", "Shreya Sharma", "STUDENT", "CSE", "5"),
    ("102316081", "tejvir@presenz.edu", "Tejvir Singh Grewal", "STUDENT", "CSE", "5"),
    ("102316085", "vishesh@presenz.edu", "Vishesh Kumar Bansal", "STUDENT", "CSE", "5"),
    ("102316090", "aarav@presenz.edu", "Aarav Singh", "STUDENT", "CSE", "5"),
    ("102316091", "meera@presenz.edu", "Meera Nair", "STUDENT", "CSE", "5"),
]


def seed():
    if not db.is_empty():
        return
    pw = security.hash_password(DEMO_PASSWORD)
    for uid, email, name, role, dept, sem in USERS:
        db["users"].insert_one({"_id": uid, "email": email, "name": name, "role": role, "department": dept,
                                "semester": sem, "password_hash": pw, "active": True, "face_enrolled": False,
                                "must_change_password": False, "failed_logins": 0, "locked_until": None,
                                "created_at": iso(now()), "last_login": None})
    # Demo classrooms use TIET Patiala coordinates. Admins should re-centre a classroom on their real
    # location (Manage Classes > Classrooms > "Use my location") before trying a live attendance session.
    db["classrooms"].insert_many([
        {"_id": "r1", "name": "LT-101", "building": "Lecture Theatre Block", "lat": 30.3566, "lng": 76.3655, "radius": 60, "capacity": 120},
        {"_id": "r2", "name": "Lab-3", "building": "CSED Block", "lat": 30.3562, "lng": 76.3669, "radius": 40, "capacity": 60},
    ])
    students = [u[0] for u in USERS if u[3] == "STUDENT"]
    db["courses"].insert_many([
        {"_id": "c1", "code": "UCS503", "name": "Software Engineering", "teacher_id": "T1001", "classroom_id": "r1",
         "days": ["Mon", "Wed", "Fri"], "start": "09:00", "end": "10:00", "students": students},
        {"_id": "c2", "code": "UCS505", "name": "Computer Networks", "teacher_id": "T1002", "classroom_id": "r2",
         "days": ["Tue", "Thu"], "start": "11:00", "end": "12:30", "students": students[:4]},
    ])
    db.persist()
