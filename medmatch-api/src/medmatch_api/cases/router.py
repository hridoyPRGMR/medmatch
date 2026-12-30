from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg_pool import AsyncConnectionPool

from medmatch_api.cases import repo
from medmatch_api.db import get_db_pool
from medmatch_api.invoices.schemas import (
    CaseDetail,
    CaseStatus,
    CaseSummary,
    ResolveCaseRequest,
)

router = APIRouter(prefix="/api/cases", tags=["cases"])
pool_dependency = Depends(get_db_pool)

_PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


@router.get("", response_model=list[CaseSummary])
async def list_cases(
    status: CaseStatus | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    pool: AsyncConnectionPool = pool_dependency,
):
    return await repo.list_cases(pool, status, limit)


@router.get("/{case_id}", response_model=CaseDetail)
async def get_case(case_id: int, pool: AsyncConnectionPool = pool_dependency):
    case = await repo.get_case(pool, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


@router.get("/{case_id}/document")
async def get_case_document(
    case_id: int, request: Request, pool: AsyncConnectionPool = pool_dependency
):
    document = await repo.get_document(pool, case_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Invoice file not found")
    try:
        data = await request.app.state.storage.get(document["storage_key"])
    except OSError as error:
        raise HTTPException(status_code=404, detail="Invoice file not found") from error
    return Response(content=data, media_type=document["mime_type"], headers=_PRIVATE)


@router.patch("/{case_id}/resolve", response_model=CaseDetail)
async def resolve_case(
    case_id: int,
    payload: ResolveCaseRequest,
    pool: AsyncConnectionPool = pool_dependency,
):
    if not await repo.resolve_case(
        pool, case_id, payload.status, payload.resolution_note
    ):
        raise HTTPException(status_code=404, detail="Case not found")
    return await repo.get_case(pool, case_id)
