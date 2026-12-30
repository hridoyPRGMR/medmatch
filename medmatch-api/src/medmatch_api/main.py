import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from medmatch_api.cases.router import router as cases_router
from medmatch_api.config import Settings
from medmatch_api.db import db_lifespan
from medmatch_api.invoices.gemini_client import GeminiMatchClient
from medmatch_api.invoices.router import router as invoices_router
from medmatch_api.invoices.try_router import router as try_router
from medmatch_api.storage import create_storage

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

settings = Settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.settings = settings
    app.state.storage = create_storage(settings)
    app.state.gemini = GeminiMatchClient(
        settings.gemini_api_key,
        settings.gemini_model,
        settings.gemini_timeout_seconds,
    )
    async with db_lifespan(app, settings.database_url):
        yield


app = FastAPI(
    title="MedMatch API",
    description="Hospital pharmacy and reagent 3-way match (PO, GRN, invoice).",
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

app.include_router(invoices_router)
app.include_router(try_router)
app.include_router(cases_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "medmatch-api", "status": "running"}


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}
