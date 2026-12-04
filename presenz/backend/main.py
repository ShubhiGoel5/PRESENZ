"""PRESENZ - face + GPS attendance. Run:  python -m uvicorn backend.main:app --port 8000"""
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import config
from .common import now, parse
from .database import db
from .routers import admin, auth_routes, shared, student, teacher
from .seed import seed
from .services.verification import finalize_session

FRONTEND = config.BASE_DIR / "frontend"


async def _session_janitor():
    """Closes expired attendance windows so absentees are recorded and alerts are sent."""
    while True:
        try:
            for s in list(db["sessions"].find({"is_active": True})):
                if now() > parse(s["end_time"]):
                    finalize_session(s["_id"])
            db.persist()
        except Exception as e:  # keep the loop alive
            print("janitor error:", e)
        await asyncio.sleep(20)


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    task = asyncio.create_task(_session_janitor())
    yield
    task.cancel()
    db.disconnect()


app = FastAPI(title="PRESENZ", version="1.0", lifespan=lifespan)


@app.middleware("http")
async def persist_after_write(request: Request, call_next):
    resp = await call_next(request)
    if request.method != "GET":
        db.persist()
    return resp


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "ERROR", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"detail": detail})


@app.exception_handler(RequestValidationError)
async def validation_error(_, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": {"code": "INVALID_DATA",
                                                             "message": "Please fill all required fields"}})


for r in (auth_routes.router, student.router, teacher.router, admin.router, shared.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "embedded" if db.embedded else "mongodb"}


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
