import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from cod_recon_api.cases.router import router as cases_router
from cod_recon_api.config import Settings
from cod_recon_api.db import db_lifespan
from cod_recon_api.intake.router import router as intake_router

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

settings = Settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.settings = settings
    async with db_lifespan(app, settings.database_url):
        yield


app = FastAPI(
    title="COD Reconciliation Desk API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(intake_router)
app.include_router(cases_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "cod-recon-api", "status": "running"}


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}
