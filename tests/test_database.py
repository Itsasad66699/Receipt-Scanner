"""
Unit and integration tests for database persistence.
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


@pytest.fixture(autouse=True)
def setup_teardown_db():
    """Initializes schema before each test, and deletes the test database after."""
    # Ensure database starts clean
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)

    init_db()
    yield

    # Clean up file after test runs
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass  # file locked by python on windows, will clean next run


def test_init_db_creates_tables():
    """Check that the tables actually exist in sqlite_master."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [row["name"] for row in cursor.fetchall()]
        assert "receipts" in tables
        assert "receipt_items" in tables


def test_insert_and_retrieve_receipt():
    """Verify raw insert and fetch works and relationships exist."""
    with get_db() as conn:
        cursor = conn.cursor()
        # Insert a receipt
        cursor.execute(
            """
            INSERT INTO receipts (store, grand_total, validation_flags)
            VALUES (?, ?, ?)
            """,
            ("TEST STORE", 45.99, '["source:rule_based"]'),
        )
        receipt_id = cursor.lastrowid
        assert receipt_id is not None

        # Insert a related item
        cursor.execute(
            """
            INSERT INTO receipt_items (receipt_id, name, quantity, unit_price, total)
            VALUES (?, ?, ?, ?, ?)
            """,
            (receipt_id, "TEST ITEM", 2.0, 15.00, 30.00),
        )

        # Retrieve and assert
        cursor.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,))
        receipt = cursor.fetchone()
        assert receipt["store"] == "TEST STORE"
        assert receipt["grand_total"] == 45.99

        cursor.execute("SELECT * FROM receipt_items WHERE receipt_id = ?", (receipt_id,))
        item = cursor.fetchone()
        assert item["name"] == "TEST ITEM"
        assert item["quantity"] == 2.0


def test_api_endpoints():
    """Test standard list and get endpoints using TestClient (with auth)."""
    client = TestClient(app)

    # Register and login a test user
    client.post("/api/v1/auth/register", json={"email": "test@example.com", "password": "testpass"})
    token = client.post(
        "/api/v1/auth/token", data={"username": "test@example.com", "password": "testpass"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Fetch the user id from DB
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = 'test@example.com'")
        user_id = cursor.fetchone()["id"]

        # Insert a dummy receipt assigned to this user
        cursor.execute(
            "INSERT INTO receipts (user_id, store, grand_total, validation_flags) VALUES (?, ?, ?, ?)",
            (user_id, "API TEST STORE", 99.95, '[]'),
        )
        receipt_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO receipt_items (receipt_id, name, quantity, unit_price, total) VALUES (?, ?, ?, ?, ?)",
            (receipt_id, "GIZMO", 1.0, 99.95, 99.95),
        )
        conn.commit()

    # Test list receipts endpoint
    response = client.get("/api/v1/receipts", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert data[0]["store"] == "API TEST STORE"
    assert data[0]["items"][0]["name"] == "GIZMO"

    # Test get receipt by ID endpoint
    response = client.get(f"/api/v1/receipts/{receipt_id}", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["store"] == "API TEST STORE"
    assert data["grand_total"] == 99.95
    assert len(data["items"]) == 1

    # Test get missing receipt ID
    response = client.get("/api/v1/receipts/9999", headers=headers)
    assert response.status_code == 404
