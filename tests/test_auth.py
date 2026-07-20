"""
Unit and integration tests for JWT authentication and multi-tenant boundary isolation.
"""
from __future__ import annotations

import os
import sys

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings

# Force tests to use a temporary database file
TEST_DB_PATH = "test_temp.db"
settings.database_path = TEST_DB_PATH

from app.main import app
from app.core.database import get_db, init_db
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password


@pytest.fixture(autouse=True)
def setup_teardown_db():
    """Initializes schema before each test, and deletes the test database after."""
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)

    init_db()
    yield

    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass


def test_password_hashing():
    """Check standard-library PBKDF2 hashing works."""
    raw = "my-secure-password"
    hashed = hash_password(raw)
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password(raw, hashed)
    assert not verify_password("wrong-password", hashed)


def test_jwt_tokens():
    """Check standard-library HMAC-SHA256 tokens can be signed and verified."""
    payload = {"uid": 42, "sub": "test@example.com"}
    token = create_access_token(payload, expires_delta=5)
    
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["uid"] == 42
    assert decoded["sub"] == "test@example.com"
    
    # Test signature tampering
    tampered_token = token[:-4] + "aaaa"
    assert decode_access_token(tampered_token) is None


def test_user_registration_and_login():
    """Test user registration API, token generation, and authorization endpoints."""
    client = TestClient(app)

    # 1. Register User
    reg_response = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "supersecretpassword"},
    )
    assert reg_response.status_code == 201
    data = reg_response.json()
    assert data["email"] == "alice@example.com"
    assert "tenant_id" in data
    assert "id" in data

    # Try duplicate registration
    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "anotherpassword"},
    )
    assert duplicate.status_code == 400

    # 2. Login to retrieve token
    login_response = client.post(
        "/api/v1/auth/token",
        data={"username": "alice@example.com", "password": "supersecretpassword"},
    )
    assert login_response.status_code == 200
    token_data = login_response.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"

    # Test bad login
    bad_login = client.post(
        "/api/v1/auth/token",
        data={"username": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401


def test_tenant_boundary_isolation():
    """Verify that User B cannot query or read User A's scanned receipts."""
    client = TestClient(app)

    # 1. Register and login Alice
    client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "password123"},
    )
    alice_token = client.post(
        "/api/v1/auth/token",
        data={"username": "alice@example.com", "password": "password123"},
    ).json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}

    # 2. Register and login Bob
    client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "password456"},
    )
    bob_token = client.post(
        "/api/v1/auth/token",
        data={"username": "bob@example.com", "password": "password456"},
    ).json()["access_token"]
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    # 3. Alice inserts a receipt manually in DB — look up her real ID
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = 'alice@example.com'")
        alice_id = cursor.fetchone()["id"]
        cursor.execute(
            "INSERT INTO receipts (user_id, store, grand_total, validation_flags) VALUES (?, ?, ?, ?)",
            (alice_id, "ALICE GROCERIES", 15.75, "[]"),
        )
        alice_receipt_id = cursor.lastrowid
        conn.commit()

    # 4. Alice gets her receipt list
    alice_list = client.get("/api/v1/receipts", headers=alice_headers)
    assert alice_list.status_code == 200
    assert len(alice_list.json()) == 1
    assert alice_list.json()[0]["store"] == "ALICE GROCERIES"

    # 5. Bob gets his receipt list (should be empty!)
    bob_list = client.get("/api/v1/receipts", headers=bob_headers)
    assert bob_list.status_code == 200
    assert len(bob_list.json()) == 0

    # 6. Bob tries to access Alice's receipt directly (should throw 404)
    bob_direct = client.get(f"/api/v1/receipts/{alice_receipt_id}", headers=bob_headers)
    assert bob_direct.status_code == 404

    # 7. Alice accesses her receipt directly (should succeed)
    alice_direct = client.get(f"/api/v1/receipts/{alice_receipt_id}", headers=alice_headers)
    assert alice_direct.status_code == 200
    assert alice_direct.json()["store"] == "ALICE GROCERIES"
