# PRESENZ - Software Engineering project (UCS503, Group 5)

```
softwareproject/
├── presenz/            the working application (FastAPI + MongoDB backend, responsive web frontend)
│   ├── backend/        API, services (face, location, verification, reports, analytics), security
│   ├── frontend/       student / teacher / admin web UI (no build step)
│   ├── tests/          157 automated tests
│   ├── docs/DECISIONS.md   every conflict in the report and how it was resolved
│   └── README.md       how to run, diagram-to-code mapping
└── source-document/
    ├── project-report.txt   text of the Google Doc the app was built from
    └── diagrams/            all 57 images from that document (use cases, DFDs, class, sequence, state, ...)
```

## Run
```powershell
cd presenz
pip install -r requirements.txt
python -m uvicorn backend.main:app --port 8000
```
Open http://localhost:8000. Demo logins (password `Presenz@123`): student `102316073`, teacher `T1001`, admin `ADM001`.

## Test
```powershell
cd presenz
python -m pytest -q tests
```

Start with `presenz/docs/DECISIONS.md` for the design decisions and known limitations.
