# PRESENZ - face + GPS attendance (website)

Built from the group's SRS, use cases, activity/DFD, class, sequence, state, component and deployment diagrams.

## Run

```powershell
pip install -r requirements.txt
python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. The camera and GPS need `localhost` or HTTPS (a plain `http://192.168.x.x` address will not work on phones; use an HTTPS tunnel or deploy to Render).
First load needs internet (face models, charts and map tiles come from CDNs).

Demo logins (password `Presenz@123`): student `102316073`, teacher `T1001`, admin `ADM001`.

### Database & Deployment
- Default: embedded MongoDB-compatible store (mongomock) saved to `data/db.json` - nothing to install.
- Real MongoDB / Atlas: set `MONGODB_URI` (and optionally `MONGODB_DB`, `JWT_SECRET`, `FERNET_KEY`) in `.env` locally or in Render environment variables (see `presenz/.env.example` and root `render.yaml`).

### Tests
`python -m pytest -q tests` (covers the doc's test cases 1.1-1.6 plus permissions, reports, admin rules).

## Trying a live attendance
1. Admin > Classes > Classrooms: edit LT-101 and press **Use my location** (seed coordinates are TIET Patiala).
2. Student: register face once, then wait for a session.
3. Teacher: **Start attendance** on UCS503. Student: **Mark attendance** (face + GPS).

## Mapping to the diagrams
| Diagram element | Code |
|---|---|
| AuthenticationService, SecurityManager | `backend/auth.py`, `backend/security.py` |
| DatabaseManager | `backend/database.py` |
| VerificationEngine, FaceRecognitionService, LocationService | `backend/services/verification.py`, `face.py`, `location.py` |
| ReportGenerator, Analytics | `backend/services/reports.py`, `analytics.py` |
| Student / Teacher / Administrator roles, UC-01..06 | `backend/routers/*`, `frontend/js/*` |
| AttendanceSession, AttendanceRecord, Course, Classroom, FaceEmbedding | MongoDB collections `sessions`, `attendance`, `courses`, `classrooms`, `face_embeddings` |

See `docs/DECISIONS.md` for every place the documents disagreed and how it was resolved.
