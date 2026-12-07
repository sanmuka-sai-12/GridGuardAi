from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routers.auth import router as auth_router
from backend.routers.digital_twin import router as digital_twin_router
from backend.routers.jobs_and_ops import router as jobs_and_ops_router
from backend.routers.ml_routes import router as ml_router
from backend.routers.quantum import router as quantum_router
from backend.routers.reports import router as reports_router

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)

app = FastAPI(
    title="GridGuardAi API",
    version="1.0.0",
    description="Unified Decision-Support API for GridGuardAI ML, Digital Twin, MILP Dispatch, Hybrid QAOA, Auth & Exports",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(ml_router)
app.include_router(digital_twin_router)
app.include_router(quantum_router)
app.include_router(jobs_and_ops_router)
app.include_router(reports_router)


@app.get("/")
async def read_root() -> dict[str, str]:
    """Return basic API metadata."""
    return {"message": "GridGuardAi FastAPI backend is running"}


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}
