"""
Tests for Stage 4: Batch upload and job tracking.
"""

import gc
import io
import os

import pytest
from fastapi.testclient import TestClient

# Ensure settings point at a test-only DB before importing the app
from app.core.config import settings

TEST_DB_PATH = "test_temp.db"
settings.database_path = TEST_DB_PATH

from app.main import app
from app.core.database import init_db, get_db


@pytest.fixture(autouse=True)
def _fresh_db():
    """Delete and re-create the test database for every test."""
    gc.collect()
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
    init_db()
    yield
    gc.collect()
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)


def _auth_headers(client: TestClient, email="batch@example.com", password="pass123") -> dict:
    """Register a user and return Authorization headers."""
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    token = client.post(
        "/api/v1/auth/token", data={"username": email, "password": password}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ------- helpers to build fake but valid receipt images -------

SAMPLE_RECEIPT_DIR = os.path.join(os.path.dirname(__file__), "..", "sample_data")


def _get_sample_image(name: str = "sample_receipt_clean.png") -> bytes:
    """Load a real test receipt image from the sample_data directory."""
    path = os.path.join(SAMPLE_RECEIPT_DIR, name)
    with open(path, "rb") as f:
        return f.read()


# ===================== Tests =====================


def test_batch_upload_two_valid_images():
    """Upload two valid receipt images in a batch — both should succeed."""
    client = TestClient(app)
    headers = _auth_headers(client)

    img_bytes = _get_sample_image()

    response = client.post(
        "/api/v1/receipts/scan/batch",
        headers=headers,
        files=[
            ("files", ("receipt1.png", io.BytesIO(img_bytes), "image/png")),
            ("files", ("receipt2.png", io.BytesIO(img_bytes), "image/png")),
        ],
    )
    assert response.status_code == 200
    data = response.json()
    assert data["submitted"] == 2
    assert data["succeeded"] == 2
    assert data["failed"] == 0
    assert data["status"] == "complete"
    assert len(data["results"]) == 2
    assert len(data["errors"]) == 0
    assert data["job_id"]  # non-empty UUID string


def test_batch_partial_failure():
    """Upload one valid image + one corrupt file — partial success expected."""
    client = TestClient(app)
    headers = _auth_headers(client)

    good_image = _get_sample_image()
    bad_file = b"this is not an image at all"

    response = client.post(
        "/api/v1/receipts/scan/batch",
        headers=headers,
        files=[
            ("files", ("good.png", io.BytesIO(good_image), "image/png")),
            ("files", ("bad.png", io.BytesIO(bad_file), "image/png")),
        ],
    )
    assert response.status_code == 200
    data = response.json()
    assert data["submitted"] == 2
    assert data["succeeded"] == 1
    assert data["failed"] == 1
    assert data["status"] == "partial"
    assert len(data["results"]) == 1
    assert len(data["errors"]) == 1
    assert data["errors"][0]["filename"] == "bad.png"


def test_batch_job_recorded_in_db():
    """After a batch upload, the job should appear in GET /jobs."""
    client = TestClient(app)
    headers = _auth_headers(client)

    img_bytes = _get_sample_image()

    # Upload a batch
    batch_resp = client.post(
        "/api/v1/receipts/scan/batch",
        headers=headers,
        files=[("files", ("r1.png", io.BytesIO(img_bytes), "image/png"))],
    )
    assert batch_resp.status_code == 200
    job_id = batch_resp.json()["job_id"]

    # List jobs
    jobs_resp = client.get("/api/v1/receipts/jobs", headers=headers)
    assert jobs_resp.status_code == 200
    jobs = jobs_resp.json()
    assert len(jobs) == 1
    assert jobs[0]["id"] == job_id
    assert jobs[0]["submitted"] == 1
    assert jobs[0]["succeeded"] == 1
    assert jobs[0]["status"] == "complete"

    # Get specific job
    detail_resp = client.get(f"/api/v1/receipts/jobs/{job_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["id"] == job_id
    assert len(detail["receipt_ids"]) == 1
    assert len(detail["receipts_summary"]) == 1


def test_batch_too_many_files():
    """Uploading more than 20 files should fail with 400."""
    client = TestClient(app)
    headers = _auth_headers(client)

    # Create 21 tiny fake files (they won't even be processed — limit check comes first)
    files = [
        ("files", (f"img_{i}.png", io.BytesIO(b"\x89PNG fake"), "image/png"))
        for i in range(21)
    ]
    response = client.post("/api/v1/receipts/scan/batch", headers=headers, files=files)
    assert response.status_code == 400
    assert "Too many files" in response.json()["detail"]


def test_batch_tenant_isolation():
    """User B should not see User A's batch jobs."""
    client = TestClient(app)
    headers_a = _auth_headers(client, email="alice@batch.com", password="aaa")
    headers_b = _auth_headers(client, email="bob@batch.com", password="bbb")

    img_bytes = _get_sample_image()

    # Alice uploads a batch
    batch = client.post(
        "/api/v1/receipts/scan/batch",
        headers=headers_a,
        files=[("files", ("r.png", io.BytesIO(img_bytes), "image/png"))],
    )
    assert batch.status_code == 200
    job_id = batch.json()["job_id"]

    # Bob lists jobs — should see nothing
    bob_jobs = client.get("/api/v1/receipts/jobs", headers=headers_b)
    assert bob_jobs.status_code == 200
    assert len(bob_jobs.json()) == 0

    # Bob tries to access Alice's job directly — should get 404
    bob_detail = client.get(f"/api/v1/receipts/jobs/{job_id}", headers=headers_b)
    assert bob_detail.status_code == 404
