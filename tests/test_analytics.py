"""
Tests for Stage 5: Analytics engine.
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
    # We will just insert directly into the DB for speed, but we need the user IDs.
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM users WHERE email = 'user1@example.com'")
        user1_id = cursor.fetchone()["id"]
        
        cursor.execute("SELECT id FROM users WHERE email = 'user2@example.com'")
        user2_id = cursor.fetchone()["id"]
        
        # User 1 data
        receipts_a = [
            (user1_id, "Target", "2023-10-15", 50.00),
            (user1_id, "Target", "2023-10-16", 25.00),
            (user1_id, "Walmart", "2023-11-01", 100.00)
        ]
        
        for r in receipts_a:
            cursor.execute(
                "INSERT INTO receipts (user_id, store, date, grand_total) VALUES (?, ?, ?, ?)",
                r
            )
            receipt_id = cursor.lastrowid
            # add items
            if r[1] == "Target":
                cursor.execute(
                    "INSERT INTO receipt_items (receipt_id, name, quantity, total) VALUES (?, ?, ?, ?)",
                    (receipt_id, "Milk", 1, 5.00)
                )
            else:
                cursor.execute(
                    "INSERT INTO receipt_items (receipt_id, name, quantity, total) VALUES (?, ?, ?, ?)",
                    (receipt_id, "TV", 1, 100.00)
                )

        # User 2 data (should not affect User 1's analytics)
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


def test_analytics_summary():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/analytics/summary", headers=headers_a)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_receipts"] == 3
    assert data["total_spent"] == 175.00
    assert data["average_receipt_total"] == round(175.00 / 3, 2)
    assert data["min_date"] == "2023-10-15"
    assert data["max_date"] == "2023-11-01"


def test_analytics_by_store():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/analytics/by-store", headers=headers_a)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    # Walmart has 100, Target has 75. Sorted by total_spent DESC.
    assert data[0]["store"] == "Walmart"
    assert data[0]["total_spent"] == 100.0
    assert data[0]["receipt_count"] == 1
    
    assert data[1]["store"] == "Target"
    assert data[1]["total_spent"] == 75.0
    assert data[1]["receipt_count"] == 2


def test_analytics_by_month():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/analytics/by-month", headers=headers_a)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    # Sorted chronologically (ASC)
    assert data[0]["month"] == "2023-10"
    assert data[0]["total_spent"] == 75.0
    assert data[0]["receipt_count"] == 2
    
    assert data[1]["month"] == "2023-11"
    assert data[1]["total_spent"] == 100.0
    assert data[1]["receipt_count"] == 1


def test_analytics_top_items():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/analytics/top-items", headers=headers_a)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    # TV (100.0) and Milk (10.0: 5+5)
    assert data[0]["name"] == "TV"
    assert data[0]["total_spent"] == 100.0
    
    assert data[1]["name"] == "Milk"
    assert data[1]["total_quantity"] == 2.0
    assert data[1]["total_spent"] == 10.0


def test_analytics_tenant_isolation():
    client = TestClient(app)
    headers_a = _auth_headers(client, "user1@example.com", "pwd")
    headers_b = _auth_headers(client, "user2@example.com", "pwd")
    _seed_data(client, headers_a, headers_b)
    
    resp = client.get("/api/v1/analytics/summary", headers=headers_b)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_receipts"] == 1
    assert data["total_spent"] == 500.00
    
    resp = client.get("/api/v1/analytics/by-store", headers=headers_b)
    assert len(resp.json()) == 1
    assert resp.json()[0]["store"] == "Best Buy"
