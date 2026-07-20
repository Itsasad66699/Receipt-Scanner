from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.routes import router as receipts_router
from app.api.analytics import router as analytics_router
from app.api.export import router as export_router
from app.core.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize the local database schema on startup
    init_db()
    yield


app = FastAPI(
    title="Receipt Intelligence API",
    description="Upload a receipt image, get back structured sales data.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten before production
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(receipts_router)
app.include_router(analytics_router)
app.include_router(export_router)




@app.get("/")
async def root():
    return {"service": "receipt-intelligence-api", "docs": "/docs"}
