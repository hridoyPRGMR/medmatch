from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg_pool import AsyncConnectionPool

from cod_recon_api.cases.repo import get_case as fetch_case
from cod_recon_api.cases.repo import (
    get_case_image,
    list_cases,
    resolve_case,
)
from cod_recon_api.db import get_db_pool
from cod_recon_api.intake.schemas import ResolveCaseRequest

router = APIRouter(prefix="/api/cases", tags=["cases"])
pool_dependency = Depends(get_db_pool)


@router.get("")
async def get_cases(
    status: str | None = None,
    pool: AsyncConnectionPool = pool_dependency,
):
    if status is not None and status not in {"OPEN", "FOLLOWUP_SENT", "RESOLVED"}:
        raise HTTPException(status_code=422, detail="Unsupported case status")
    return await list_cases(pool, status)


@router.get("/{case_id}")
async def get_case(case_id: int, pool: AsyncConnectionPool = pool_dependency):
    result = await fetch_case(pool, case_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return result


@router.get("/{case_id}/image")
async def get_case_proof(case_id: int, pool: AsyncConnectionPool = pool_dependency):
    result = await get_case_image(pool, case_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Slip image not found")
    image_data, mime_type = result
    return Response(
        content=image_data,
        media_type=mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{case_id}/resolve")
async def resolve_reconciliation_case(
    case_id: int,
    payload: ResolveCaseRequest,
    pool: AsyncConnectionPool = pool_dependency,
):
    result = await resolve_case(
        pool,
        case_id,
        status=payload.status,
        adjustment_verified=payload.adjustment_verified,
        verified_adjustment_amount=payload.verified_adjustment_amount,
        resolution_note=payload.resolution_note,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return result
