"""Real PostgreSQL checks. Skipped unless TEST_DATABASE_URL is set.

Each run builds the schema and seed inside its own temporary PostgreSQL schema
and drops only that schema afterwards.
"""

import asyncio
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo
from psycopg_pool import AsyncConnectionPool

from medmatch_api import worker
from medmatch_api.cases import repo as cases_repo
from medmatch_api.config import Settings
from medmatch_api.invoices import repo
from medmatch_api.invoices.schemas import DisputeDraft, InvoiceExtraction
from medmatch_api.storage import LocalObjectStorage

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL not set")
ROOT = Path(__file__).resolve().parents[3]

EXPECTED = {
    "clean_match": "MATCHED",
    "rate_variance": "RATE_VARIANCE",
    "short_quantity": "SHORT_QUANTITY",
    "missing_bonus": "MISSING_BONUS_UNITS",
    "vat_discount_mismatch": "VAT_OR_DISCOUNT_MISMATCH",
    "short_expiry": "SHORT_EXPIRY_BATCH",
    "duplicate_ref": "DUPLICATE_INVOICE_REF",
}


def load_samples() -> dict:
    spec = importlib.util.spec_from_file_location(
        "samples", ROOT / "scripts" / "make_sample_invoices.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SAMPLES


def extraction_for(sample: dict) -> InvoiceExtraction:
    keys = (
        "sku", "item_name", "qty", "bonus_qty", "unit_rate",
        "discount_percent", "vat_percent", "batch_no", "expiry_date",
    )  # fmt: skip
    return InvoiceExtraction(
        vendor_name=sample["vendor"],
        invoice_ref=sample["invoice_ref"],
        po_ref=sample["po"],
        total_amount=sample["total"],
        ocr_confidence=0.99,
        lines=[dict(zip(keys, line, strict=True)) for line in sample["lines"]],
    )


class SampleClient:
    """Answers Prompt 1 with what is printed on the named sample."""

    def __init__(self) -> None:
        self.samples = load_samples()
        self.extract_calls = 0

    async def extract(self, document: bytes, mime_type: str) -> InvoiceExtraction:
        self.extract_calls += 1
        await asyncio.sleep(0.05)
        return extraction_for(self.samples[document.decode().split()[1]])

    async def draft_dispute(self, facts: dict) -> DisputeDraft:
        return DisputeDraft(manager_summary="s", email_subject="s", email_body="b")


def with_database(scenario):
    async def run() -> None:
        schema = f"medmatch_test_{uuid4().hex[:12]}"
        async with await AsyncConnection.connect(
            DATABASE_URL, autocommit=True
        ) as admin:
            await admin.execute(f"CREATE SCHEMA {schema}")
            try:
                conninfo = make_conninfo(
                    DATABASE_URL, options=f"-c search_path={schema}"
                )
                async with AsyncConnectionPool(
                    conninfo, open=False, max_size=20
                ) as pool:
                    async with pool.connection() as connection:
                        for name in ("001_schema.sql", "002_seed.sql"):
                            sql = (ROOT / "sql" / name).read_text(encoding="utf-8")
                            await connection.execute(sql)
                    await scenario(pool)
            finally:
                await admin.execute(f"DROP SCHEMA {schema} CASCADE")

    # psycopg's async mode cannot run on the Windows proactor loop.
    asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)


async def submit(pool, storage, name: str, *, key: str | None = None) -> int:
    """Save an upload the way the router does; the file body names the sample."""
    data = f"%PDF {name}".encode()
    storage_key = f"invoices/{name}"
    await storage.put(storage_key, data, "application/pdf")
    return await repo.create_invoice_job(
        pool,
        job_id=uuid4(),
        invoice={
            "vendor_scope": "unassigned",
            "po_number_hint": None,
            "grn_number_hint": None,
            "storage_key": storage_key,
            "file_sha256": f"{sum(data):064x}",
            "mime_type": "application/pdf",
        },
        max_attempts=3,
        idempotency_key=key,
    )


async def drain(pool, storage, client, slots: int = 4) -> None:
    async def slot() -> None:
        while jobs := await repo.claim_jobs(pool, 1):
            await worker.run_job(
                jobs[0],
                pool=pool,
                storage=storage,
                settings=Settings(_env_file=None),
                client=client,
            )

    await asyncio.gather(*(slot() for _ in range(slots)))


def test_every_seeded_scenario(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage, client = LocalObjectStorage(tmp_path), SampleClient()
        invoices = {name: await submit(pool, storage, name) for name in EXPECTED}

        await drain(pool, storage, client)

        cases = await cases_repo.list_cases(pool, None, 100)
        by_invoice = {case["vendor_invoice_id"]: case for case in cases}
        actual = {
            name: by_invoice[invoice_id]["mismatch_type"]
            for name, invoice_id in invoices.items()
        }
        assert actual == EXPECTED

        duplicate = await cases_repo.get_case(
            pool, by_invoice[invoices["duplicate_ref"]]["id"]
        )
        assert duplicate["duplicate_of_invoice_id"] is not None
        assert await cases_repo.resolve_case(pool, duplicate["id"], "RESOLVED", "ok")

    with_database(scenario)


def test_same_file_twice_reuses_the_extraction(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage, client = LocalObjectStorage(tmp_path), SampleClient()
        first = await submit(pool, storage, "clean_match")
        second = await submit(pool, storage, "clean_match")

        await drain(pool, storage, client, slots=2)

        assert client.extract_calls == 1
        cases = await cases_repo.list_cases(pool, None, 100)
        assert sorted(case["mismatch_type"] for case in cases) == [
            "DUPLICATE_INVOICE_REF",
            "MATCHED",
        ]
        linked = [
            (await cases_repo.get_case(pool, case["id"]))["duplicate_of_invoice_id"]
            for case in cases
        ]
        assert sorted(linked, key=bool)[1] in (first, second)

    with_database(scenario)


def test_concurrent_reference_claims_have_one_winner(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage = LocalObjectStorage(tmp_path)
        ids = [await submit(pool, storage, f"file-{n}") for n in range(8)]

        owners = await asyncio.gather(
            *(repo.claim_invoice_ref(pool, "PDD", "SAMEREF", i) for i in ids)
        )

        assert len(set(owners)) == 1
        assert owners[0] in ids

    with_database(scenario)


def test_skip_locked_claims_do_not_overlap(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage = LocalObjectStorage(tmp_path)
        for n in range(10):
            await submit(pool, storage, f"file-{n}")

        batches = await asyncio.gather(*(repo.claim_jobs(pool, 3) for _ in range(4)))

        claimed = [job["job_id"] for batch in batches for job in batch]
        assert len(claimed) == len(set(claimed)) == 10

    with_database(scenario)


def test_backoff_failed_and_manual_retry(tmp_path) -> None:
    class Down(SampleClient):
        async def extract(self, document, mime_type):
            raise TimeoutError("timed out")

    async def scenario(pool) -> None:
        storage = LocalObjectStorage(tmp_path)
        await submit(pool, storage, "clean_match")
        settings = Settings(_env_file=None)
        dependencies = {
            "pool": pool,
            "storage": storage,
            "settings": settings,
            "client": Down(),
        }

        for attempt in (1, 2, 3):
            [job] = await repo.claim_jobs(pool, 1)
            await worker.run_job(job, **dependencies)
            state = await repo.get_job(pool, job["job_id"])
            assert state["status"] == ("failed" if attempt == 3 else "queued")
            assert await repo.claim_jobs(pool, 1) == []  # backoff not yet due
            if attempt < 3:
                async with pool.connection() as connection:
                    await connection.execute(
                        "UPDATE match_jobs SET next_run_at = NOW()"
                    )

        assert await storage.get(job["storage_key"])  # file survives failure
        assert await repo.retry_failed_job(pool, job["job_id"])
        await drain(pool, storage, SampleClient())
        assert (await repo.get_job(pool, job["job_id"]))["status"] == "completed"

    with_database(scenario)


def test_stale_attempt_cannot_write(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage = LocalObjectStorage(tmp_path)
        await submit(pool, storage, "clean_match")
        [stale] = await repo.claim_jobs(pool, 1)
        async with pool.connection() as connection:
            await connection.execute(
                "UPDATE match_jobs SET updated_at = NOW() - INTERVAL '11 minutes'"
            )
        [fresh] = await repo.claim_jobs(pool, 1)
        assert fresh["attempts"] == stale["attempts"] + 1

        await repo.fail_job(pool, stale, error="late", retry_at=None)

        assert (await repo.get_job(pool, fresh["job_id"]))["status"] == "processing"

    with_database(scenario)


def test_idempotency_reservation(tmp_path) -> None:
    async def scenario(pool) -> None:
        storage = LocalObjectStorage(tmp_path)
        held = await asyncio.gather(
            *(repo.reserve_idempotency(pool, "PDD", "k", "a" * 64) for _ in range(5))
        )
        assert sum(row["is_new"] for row in held) == 1

        async with pool.connection() as connection:
            await connection.execute(
                "UPDATE invoice_idempotency SET vendor_scope = 'unassigned'"
            )
        invoice_id = await submit(pool, storage, "clean_match", key="k")
        replay = await repo.reserve_idempotency(pool, "unassigned", "k", "a" * 64)
        assert replay["status"] == "completed"
        assert replay["response_json"]["invoice_id"] == invoice_id

    with_database(scenario)
