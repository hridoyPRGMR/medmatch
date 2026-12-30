"""HTTP behaviour with the repo mocked. The app lifespan (real DB) is not run."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from medmatch_api.cases import repo as cases_repo
from medmatch_api.config import Settings
from medmatch_api.db import get_db_pool
from medmatch_api.invoices import repo
from medmatch_api.main import app

PDF = b"%PDF-1.4 sample"
HEADERS = {"Idempotency-Key": "key-1"}


class Store:
    def __init__(self, monkeypatch) -> None:
        self.reservations = {}
        self.jobs = []
        self.files = {}
        self.fail_create = False
        monkeypatch.setattr(repo, "reserve_idempotency", self.reserve)
        monkeypatch.setattr(repo, "release_idempotency", self.release)
        monkeypatch.setattr(repo, "create_invoice_job", self.create)

    async def reserve(self, pool, scope, key, request_sha256):
        is_new = (scope, key) not in self.reservations
        row = self.reservations.setdefault(
            (scope, key),
            {
                "request_sha256": request_sha256,
                "status": "in_progress",
                "response_json": None,
            },
        )
        return {**row, "is_new": is_new}

    async def release(self, pool, scope, key):
        self.reservations.pop((scope, key), None)

    async def create(self, pool, *, job_id, invoice, idempotency_key, **_):
        if self.fail_create:
            raise OSError("database down")
        self.jobs.append(invoice)
        invoice_id = len(self.jobs)
        if idempotency_key:
            self.reservations[(invoice["vendor_scope"], idempotency_key)].update(
                status="completed",
                response_json={
                    "invoice_id": invoice_id,
                    "job_id": str(job_id),
                    "status": "queued",
                },
            )
        return invoice_id

    async def put(self, key, data, content_type):
        self.files[key] = data


@pytest.fixture
def store(monkeypatch):
    fake = Store(monkeypatch)
    app.state.settings = Settings(_env_file=None, max_upload_bytes=1000)
    app.state.storage = fake
    app.dependency_overrides[get_db_pool] = lambda: SimpleNamespace()
    yield fake
    app.dependency_overrides.clear()


client = TestClient(app)


def upload(data=PDF, headers=HEADERS, **form):
    return client.post(
        "/api/invoices/match",
        files={"file": ("invoice.pdf", data, "application/pdf")},
        data=form,
        headers=headers,
    )


def test_upload_returns_202_and_saves_the_file(store) -> None:
    response = upload(po_number="PO-2026-001")

    assert response.status_code == 202
    assert response.json()["invoice_id"] == 1
    assert list(store.files.values()) == [PDF]
    assert store.jobs[0]["po_number_hint"] == "PO-2026-001"


def test_completed_retry_returns_the_original_response(store) -> None:
    first, second = upload(), upload()

    assert second.status_code == 202
    assert second.json() == first.json()
    assert len(store.jobs) == 1


def test_key_reuse_with_another_request_conflicts(store) -> None:
    upload()

    assert upload(po_number="PO-2026-002").status_code == 409


def test_in_progress_key_conflicts(store) -> None:
    upload()
    next(iter(store.reservations.values()))["status"] = "in_progress"

    assert upload().status_code == 409


def test_failed_save_releases_the_key(store) -> None:
    store.fail_create = True
    assert upload().status_code == 503

    store.fail_create = False
    assert upload().status_code == 202


@pytest.mark.parametrize(
    ("data", "status"), [(b"<html>", 422), (b"%PDF" + b"x" * 2000, 413)]
)
def test_bad_uploads_are_rejected(store, data, status) -> None:
    assert upload(data).status_code == status
    assert store.jobs == []


def test_only_failed_jobs_can_be_retried(store, monkeypatch) -> None:
    job_id = uuid4()
    state = {"status": "completed"}

    async def get_job(pool, requested):
        return {"job_id": requested, "invoice_id": 1, **state}

    async def retry(pool, requested):
        return state["status"] == "failed"

    monkeypatch.setattr(repo, "get_job", get_job)
    monkeypatch.setattr(repo, "retry_failed_job", retry)

    assert client.post(f"/api/jobs/{job_id}/retry").status_code == 409
    state["status"] = "failed"
    assert client.post(f"/api/jobs/{job_id}/retry").status_code == 202


def test_unknown_job_and_case_are_404(store, monkeypatch) -> None:
    async def nothing(*args):
        return None

    async def not_updated(*args):
        return False

    monkeypatch.setattr(repo, "get_job", nothing)
    monkeypatch.setattr(cases_repo, "get_case", nothing)
    monkeypatch.setattr(cases_repo, "resolve_case", not_updated)

    assert client.get(f"/api/jobs/{uuid4()}").status_code == 404
    assert client.get("/api/cases/9").status_code == 404
    response = client.patch("/api/cases/9/resolve", json={"status": "RESOLVED"})
    assert response.status_code == 404
