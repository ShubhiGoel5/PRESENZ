# Conflicts in the project document and how they were resolved

| # | Conflict | Decision |
|---|---|---|
| 1 | Mobile app (Flutter + Firebase) vs MongoDB + Render (component/deployment/test plan) | Responsive **website** (user's choice) + FastAPI + MongoDB Atlas + Render (with embedded `mongomock` fallback for local dev/tests). |
| 2 | QR attendance in UC-02, swimlane, story #0003/#0011; absent from SRS, class, sequence, state diagrams | **Not built** (face + GPS only). |
| 3 | UC-02 shows GPS as `<<extends>>` (optional); SRS/state chart require it | GPS is **mandatory** (SRS 4.2). |
| 4 | Teachers add/remove classes (use-case + activity diagrams) vs admin-only (UC-05, story #0011, class diagram) | **Admin-only**; teachers see assigned classes. |
| 5 | Reports: teacher only (story #0010) vs teacher + admin (UC-03) | Both roles. |
| 6 | Login by username (stories), email (class diagram), User ID (tests) | Email **or** User ID. |
| 7 | No diagram shows face enrolment, but SRS stores embeddings | First-login **face registration**; browser computes the embedding, server stores it encrypted. No photo is uploaded (differs from sequence diagram sending an image; feasibility study suggests this hybrid). |
| 8 | Google Maps API (SRS) | Geofence maths done server-side; maps use OpenStreetMap/Leaflet (no API key). Swap in Google Maps if a key is provided. |
| 9 | Forgot password (extends Login) but no e-mail service defined | Request alerts administrators, who issue a temporary password (forced change at next login). |
| 10 | Admin 2FA in story #0009, not in SRS | Not built. |
| 11 | Notifications: channel undefined | In-app notification centre (student confirmation/absence, teacher summary, admin anomalies). |
| 12 | LATE/PENDING statuses exist but no rule for lateness | Teacher sets session window and "late after" minutes when starting a session. |
| 13 | Face-match threshold, GPS accuracy limit not specified | 0.55 euclidean distance (face-api default is 0.6; the admin dashboard shows real match distances so it can be tuned); GPS accuracy worse than 150 m is rejected ("Unable to determine location accurately"). Configurable via env. |
| 14 | Local key files (`jwt.secret`, `embedding.key`) lost on ephemeral PaaS restarts | `JWT_SECRET` and `FERNET_KEY` can be set via environment variables (used on Render with MongoDB Atlas) with local file fallback for development. |
| 15 | Demo password hint on login page vs production login UI | Removed the `Demo accounts (password Presenz@123):` text from the login screen while keeping the Student/Teacher/Admin quick-fill buttons; initial accounts are still seeded once when an empty database starts. |

## Known limitations
- No liveness detection: a printed photo or screen replay of the student's face could pass the face check.
- A real webcam and phone GPS were not available in the automated browser; those steps were exercised with a stubbed camera/GPS (real UI and API code), and the face model was checked on sample photos. Please try one live attendance on your own device.
- The face threshold (0.55) is a reasoned default, not tuned on webcam data from your students. Check "Face match quality" on the admin dashboard after real use and adjust `FACE_MATCH_THRESHOLD`.
- Offline use is not supported (SRS 2.5).
