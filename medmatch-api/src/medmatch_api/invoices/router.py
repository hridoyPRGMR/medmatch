from pathlib import Path
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from psycopg import Error as PsycopgError
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from medmatch_api.db import get_db_pool
from medmatch_api.invoices import repo
from medmatch_api.invoices.files import detect_mime_type, sha256_hex
from medmatch_api.invoices.schemas import JobAccepted, JobDetail
from medmatch_api.rate_limit import limit_ai_requests

router = APIRouter(prefix="/api", tags=["invoices"])
pool_dependency = Depends(get_db_pool)

_PERSIST_ERRORS = (
    BotoCoreError,
    ClientError,
    OSError,
    PsycopgError,
    PoolTimeout,
    RuntimeError,
)


@router.post(
    "/invoices/match",
    status_code=202,
    response_model=JobAccepted,
    dependencies=[Depends(limit_ai_requests)],
)
async def match_invoice(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008 - FastAPI declaration
    po_number: str | None = Form(default=None, max_length=40),
    grn_number: str | None = Form(default=None, max_length=40),
    vendor_code: str | None = Form(default=None, max_length=32),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    pool: AsyncConnectionPool = pool_dependency,
):
    settings = request.app.state.settings
    storage = request.app.state.storage

    document = await file.read(settings.max_upload_bytes + 1)
    if len(document) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File is too large")
    mime_type = detect_mime_type(document)
    if mime_type is None:
        raise HTTPException(
            status_code=422, detail="Upload a PDF, JPEG, PNG or WebP invoice"
        )

    po_number = (po_number or "").strip() or None
    grn_number = (grn_number or "").strip() or None
    vendor_scope = (vendor_code or "").strip().upper() or settings.default_vendor_scope
    file_sha256 = sha256_hex(document)

    key = (idempotency_key or "").strip() or None
    if key:
        if len(key) > 200:
            raise HTTPException(status_code=422, detail="Idempotency-Key is too long")
        fingerprint = "\0".join(
            (file_sha256, po_number or "", grn_number or "", vendor_scope)
        )
        request_sha256 = sha256_hex(fingerprint.encode())
        held = await repo.reserve_idempotency(pool, vendor_scope, key, request_sha256)
        if held["request_sha256"] != request_sha256:
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used with a different request",
            )
        if not held["is_new"]:
            if held["status"] != "completed":
                raise HTTPException(
                    status_code=409,
                    detail="A request with this key is still in progress",
                )
            return held["response_json"]

    storage_key = (
        f"invoices/{sha256_hex(vendor_scope.encode())[:24]}/"
        f"{file_sha256}{Path(file.filename or '').suffix.lower()[:8]}"
    )
    job_id = uuid4()
    saved = False
    try:
        await storage.put(storage_key, document, mime_type)
        invoice_id = await repo.create_invoice_job(
            pool,
            job_id=job_id,
            invoice={
                "vendor_scope": vendor_scope,
                "po_number_hint": po_number,
                "grn_number_hint": grn_number,
                "storage_key": storage_key,
                "file_sha256": file_sha256,
                "mime_type": mime_type,
            },
            max_attempts=settings.worker_max_attempts,
            idempotency_key=key,
        )
        saved = True
    except _PERSIST_ERRORS as error:
        raise HTTPException(
            status_code=503, detail="Could not persist the invoice for processing"
        ) from error
    finally:
        # Also covers cancellation, so the client is not stuck on a 409.
        if not saved and key:
            await repo.release_idempotency(pool, vendor_scope, key)
    return JobAccepted(invoice_id=invoice_id, job_id=job_id, status="queued")


@router.get("/jobs/{job_id}", response_model=JobDetail)
async def get_job(job_id: UUID, pool: AsyncConnectionPool = pool_dependency):
    job = await repo.get_job(pool, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post(
    "/jobs/{job_id}/retry",
    status_code=202,
    response_model=JobAccepted,
    dependencies=[Depends(limit_ai_requests)],
)
async def retry_job(job_id: UUID, pool: AsyncConnectionPool = pool_dependency):
    job = await repo.get_job(pool, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if not await repo.retry_failed_job(pool, job_id):
        raise HTTPException(status_code=409, detail="Only failed jobs can be retried")
    return JobAccepted(invoice_id=job["invoice_id"], job_id=job_id, status="queued")
