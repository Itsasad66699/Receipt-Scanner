"""
Tests for Stage 10: CSV Export.
"""
import gc
import os
import pytest
from fastapi.testclient import TestClient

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
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass
    init_db()
    yield
    gc.collect()
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass


def _auth_headers(client: TestClient, email="user1@example.com", password="pwd"):
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    token = client.post("/api/v1/auth/token", data={"username": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_data(client: TestClient, headers_a: dict, headers_b: dict):
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM users WHERE email = 'user1@example.com'")
        user1_id = cursor.fetchone()["id"]
        
        cursor.execute("SELECT id FROM users WHERE email = 'user2@example.com'")
        user2_id = cursor.fetchone()["id"]
        
        # User 1 data
        cursor.execute(
            "INSERT INTO receipts (user_id, store, date, grand_total) VALUES (?, ?, ?, ?)",
            (user1_id, "Target", "2023-10-15", 50.00)
        )
        receipt_id_1 = cursor.lastrowid
        cursor.execute(
            "INSERT INTO receipt_items (receipt_id, name, quantity, total) VALUES (?, ?, ?, ?)",
            (receipt_id_1, "Milk", 1, 5.00)
        )
        cursor.execute(
            "INSERT INTO receipt_items (receipt_id, name, quantity, total) VALUES (?, ?, ?, ?)",
            (receipt_id_1, "Eggs", 2, 4.00)
        )

        # Empty receipt (no items) for user 1
        cursor.execute(
            "INSERT INTO receipts (user_id, store, date, grand_total) VALUES (?, ?, ?, ?)",
            (user1_id, "Gas Station", "2023-10-16", 25.00)
        )

        # User 2 data
        cursor.execute(
            "INSERT INTO receipts (user_id, store, date, grand_total) VALUES (?, ?, ?, ?)",
            (user2_id, "Best Buy", "2023-11-05", 500.00)
        )
        receipt_id_2 = cursor.lastrowid
        cursor.execute(
            "INSERT INTO receipt_items (receipt_id, name, quantity, total) VALUES (?, ?, ?, ?)",
            (receipt_id_2, "Laptop", 1, 500.00)
        )
        
        db.commit()


def test_export_csv():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/export/csv", headers=headers_a)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/csv; charset=utf-8"
    assert "attachment" in resp.headers["content-disposition"]
    
    # Read the text body
    text = resp.text
    lines = text.strip().split("\r\n")
    
    # Header + 2 items + 1 empty receipt = 4 lines total
    assert len(lines) == 4
    assert lines[0] == "Receipt ID,Store,Date,Receipt Total,Item Name,Quantity,Item Total"
    
    # Check that Gas Station (empty receipt) appears
    assert "Gas Station" in text
    
    # Check that Best Buy (User 2) DOES NOT appear
    assert "Best Buy" not in text
    assert "Laptop" not in text
