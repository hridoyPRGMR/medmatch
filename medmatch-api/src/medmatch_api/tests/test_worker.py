import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from medmatch_api import worker
from medmatch_api.config import Settings
from medmatch_api.invoices import repo
from medmatch_api.invoices.drafting import DRAFT_ATTEMPTS
from medmatch_api.invoices.schemas import DisputeDraft
from medmatch_api.tests.factories import invoice, invoice_line, procurement

SETTINGS = Settings(_env_file=None)


class FakeRepo:
    """In-memory stand-in for the repo functions the worker calls."""

    def __init__(self, monkeypatch) -> None:
        self.blobs = {}
        self.claims = {}
        self.completed = []
        self.failed = []
        self.lock = asyncio.Lock()
        self.found = procurement()
        for name in (
            "get_blob",
            "save_blob",
            "find_procurement",
            "claim_invoice_ref",
            "complete_job",
            "fail_job",
        ):
            monkeypatch.setattr(repo, name, getattr(self, name))

        @asynccontextmanager
        async def no_lock(pool, key):
            yield

        monkeypatch.setattr(worker, "file_lock", no_lock)

    async def get_blob(self, pool, scope, sha):
        return self.blobs.get((scope, sha))

    async def save_blob(
        self, pool, *, vendor_scope, file_sha256, invoice_id, extraction
    ):
        self.blobs.setdefault(
            (vendor_scope, file_sha256),
            {"canonical_invoice_id": invoice_id, "extracted_json": extraction},
        )

    async def find_procurement(self, pool, po_number, grn_number, vendor_code):
        return self.found, "" if self.found else "not found"

    async def claim_invoice_ref(self, pool, scope, ref, invoice_id):
        async with self.lock:
            return self.claims.setdefault((scope, ref), invoice_id)

    async def complete_job(self, pool, job, **saved):
        self.completed.append(saved)
        return len(self.completed)

    async def fail_job(self, pool, job, **failure):
        self.failed.append(failure)


class FakeClient:
    def __init__(self, extraction=None, extract_error=None, draft_error=None):
        self.extraction = extraction or invoice()
        self.extract_error = extract_error
        self.draft_error = draft_error
        self.extract_calls = 0
        self.draft_facts = []

    async def extract(self, document, mime_type):
        self.extract_calls += 1
        if self.extract_error:
            raise self.extract_error
        return self.extraction

    async def draft_dispute(self, facts):
        self.draft_facts.append(facts)
        if self.draft_error:
            raise self.draft_error
        return DisputeDraft(
            manager_summary="Summary", email_subject="Query", email_body="Please check"
        )


class MemoryStorage:
    async def get(self, key):
        return b"%PDF-1.4"


def job(invoice_id=1, **overrides):
    return {
        "job_id": uuid4(),
        "invoice_id": invoice_id,
        "attempts": 1,
        "max_attempts": 5,
        "vendor_scope": "unassigned",
        "storage_key": "k",
        "file_sha256": "a" * 64,
        "mime_type": "application/pdf",
        "po_number_hint": None,
        "grn_number_hint": None,
        **overrides,
    }


def run(a_job, client):
    asyncio.run(
        worker.run_job(
            a_job,
            pool=None,
            storage=MemoryStorage(),
            settings=SETTINGS,
            client=client,
        )
    )


def test_clean_match_completes_without_prompt_two(monkeypatch) -> None:
    fake, client = FakeRepo(monkeypatch), FakeClient()

    run(job(), client)

    saved = fake.completed[0]
    assert saved["job_status"] == "completed"
    assert saved["case"]["status"] == "RESOLVED"
    assert saved["outcome"]["total_variance"] == "0.00"
    assert client.draft_facts == []


def test_same_file_skips_prompt_one_and_links_the_audit_row(monkeypatch) -> None:
    fake, client = FakeRepo(monkeypatch), FakeClient()

    run(job(1), client)
    run(job(2), client)

    second = fake.completed[1]
    assert client.extract_calls == 1
    assert second["case"]["duplicate_of_invoice_id"] == 1
    assert second["case"]["mismatch_type"] == "DUPLICATE_INVOICE_REF"
    assert "EXACT_DUPLICATE_FILE" in second["case"]["review_flags"]
    assert second["job_status"] == "needs_review"


def test_retried_job_does_not_flag_itself(monkeypatch) -> None:
    fake, client = FakeRepo(monkeypatch), FakeClient()

    run(job(1), client)
    run(job(1, attempts=2), client)

    assert fake.completed[1]["case"]["duplicate_of_invoice_id"] is None
    assert fake.completed[1]["job_status"] == "completed"


def test_concurrent_claims_flag_exactly_one_duplicate(monkeypatch) -> None:
    fake = FakeRepo(monkeypatch)

    async def both():
        await asyncio.gather(
            *(
                worker.run_job(
                    job(n, file_sha256=str(n) * 64),
                    pool=None,
                    storage=MemoryStorage(),
                    settings=SETTINGS,
                    client=FakeClient(),
                )
                for n in (1, 2)
            )
        )

    asyncio.run(both())

    types = sorted(saved["case"]["mismatch_type"] for saved in fake.completed)
    assert types == ["DUPLICATE_INVOICE_REF", "MATCHED"]


def test_unresolved_po_does_not_claim_the_reference(monkeypatch) -> None:
    fake = FakeRepo(monkeypatch)
    fake.found = None

    run(job(), FakeClient())

    assert fake.claims == {}
    assert fake.completed[0]["case"]["mismatch_type"] == "PO_OR_GRN_NOT_FOUND"


@pytest.mark.parametrize(
    "extraction",
    [
        invoice([invoice_line(unit_rate="13.00")], total_amount="1465.10"),
        invoice(ocr_confidence=0.2),
        invoice(uncertain_fields=["lines[0].batch_no"]),
    ],
)
def test_mismatch_and_low_confidence_need_review(monkeypatch, extraction) -> None:
    fake = FakeRepo(monkeypatch)

    run(job(), FakeClient(extraction))

    assert fake.completed[0]["job_status"] == "needs_review"
    assert fake.completed[0]["case"]["status"] == "OPEN"


def test_prompt_two_receives_only_computed_variance(monkeypatch) -> None:
    FakeRepo(monkeypatch)
    client = FakeClient(
        invoice([invoice_line(unit_rate="13.00")], total_amount="1465.10")
    )

    run(job(), client)

    facts = client.draft_facts[0]
    assert facts["total_variance"] == "112.70"
    assert facts["mismatch_type"] == "RATE_VARIANCE"
    assert "lines" not in facts


@pytest.fixture
def sleeps(monkeypatch):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(worker.asyncio, "sleep", sleep)
    return waited


def test_transient_prompt_two_error_is_retried(monkeypatch, sleeps) -> None:
    fake = FakeRepo(monkeypatch)
    client = FakeClient(invoice([invoice_line(unit_rate="13.00")]))
    succeed = client.draft_dispute

    async def flaky(facts):
        if not client.draft_facts:
            client.draft_facts.append(facts)
            raise TimeoutError("503")
        return await succeed(facts)

    client.draft_dispute = flaky

    run(job(), client)

    assert sleeps == [2.0]
    assert fake.completed[0]["case"]["dispute_email_body"] == "Please check"


def test_prompt_two_failure_keeps_the_deterministic_case(monkeypatch, sleeps) -> None:
    fake = FakeRepo(monkeypatch)
    client = FakeClient(
        invoice([invoice_line(unit_rate="13.00")]), draft_error=TimeoutError("slow")
    )

    run(job(), client)

    saved = fake.completed[0]
    assert saved["case"]["mismatch_type"] == "RATE_VARIANCE"
    assert saved["case"]["dispute_email_body"] is None
    assert saved["error"].startswith("Draft unavailable")
    assert fake.failed == []
    assert len(client.draft_facts) == DRAFT_ATTEMPTS


@pytest.mark.parametrize(("attempts", "delay"), [(1, 2), (3, 8)])
def test_transient_prompt_one_error_backs_off(monkeypatch, attempts, delay) -> None:
    fake = FakeRepo(monkeypatch)
    before = datetime.now(UTC)

    run(job(attempts=attempts), FakeClient(extract_error=TimeoutError("429")))

    failure = fake.failed[0]
    assert before + timedelta(seconds=delay) <= failure["retry_at"]
    assert failure["retry_at"] <= datetime.now(UTC) + timedelta(seconds=delay)
    assert failure["extraction_failed"] is True


@pytest.mark.parametrize(
    ("error", "attempts"),
    [(ValueError("bad output"), 1), (TimeoutError("still down"), 5)],
)
def test_permanent_or_exhausted_prompt_one_fails(monkeypatch, error, attempts) -> None:
    fake = FakeRepo(monkeypatch)

    run(job(attempts=attempts), FakeClient(extract_error=error))

    assert fake.failed[0]["retry_at"] is None
    assert fake.completed == []


def test_lost_lease_writes_no_failure(monkeypatch) -> None:
    fake = FakeRepo(monkeypatch)

    async def lost(pool, a_job, **saved):
        raise repo.JobLeaseLostError("reclaimed")

    monkeypatch.setattr(repo, "complete_job", lost)

    run(job(), FakeClient())

    assert fake.failed == []


def test_worker_slot_claims_one_job_at_a_time(monkeypatch) -> None:
    claimed, ran = [], []

    async def claim(pool, limit):
        claimed.append(limit)
        if len(claimed) > 1:
            raise asyncio.CancelledError
        return [job()]

    async def fake_run(a_job, **dependencies):
        ran.append(a_job)

    monkeypatch.setattr(repo, "claim_jobs", claim)
    monkeypatch.setattr(worker, "run_job", fake_run)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.worker_slot(pool=None, settings=SETTINGS))

    assert claimed == [1, 1]
    assert len(ran) == 1
