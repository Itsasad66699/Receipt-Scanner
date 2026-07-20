"""
Standard library sqlite3 database connection manager and schema initialization.
No third-party database dependencies required.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Generator

from app.core.config import settings


def init_db() -> None:
    """Initializes the database schema if tables do not exist."""
    conn = get_db_connection()
    try:
        with conn:
            # Enable Foreign Keys support in SQLite
            conn.execute("PRAGMA foreign_keys = ON;")

            # Create users table for Stage 3 Auth
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE NOT NULL,
                    hashed_password TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

            # Create receipts table (include user_id foreign key)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS receipts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    store TEXT,
                    store_address TEXT,
                    tax_number TEXT,
                    invoice_number TEXT,
                    date TEXT,
                    time TEXT,
                    currency TEXT DEFAULT 'USD',
                    payment_method TEXT,
                    cashier TEXT,
                    customer TEXT,
                    subtotal REAL,
                    tax REAL,
                    discount REAL,
                    grand_total REAL,
                    ocr_confidence REAL,
                    extraction_confidence REAL,
                    validation_flags TEXT, -- JSON array of strings
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                );
                """
            )

            # Alter existing receipts table to add user_id column if it doesn't exist yet (migration safety)
            try:
                conn.execute("ALTER TABLE receipts ADD COLUMN user_id INTEGER REFERENCES users (id) ON DELETE CASCADE;")
            except sqlite3.OperationalError:
                pass  # column already exists, safe to ignore

            # Create receipt_items table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS receipt_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    receipt_id INTEGER,
                    name TEXT NOT NULL,
                    quantity REAL DEFAULT 1.0,
                    unit_price REAL DEFAULT 0.0,
                    total REAL DEFAULT 0.0,
                    FOREIGN KEY (receipt_id) REFERENCES receipts (id) ON DELETE CASCADE
                );
                """
            )

            # Create batch_jobs table for Stage 4 batch upload tracking
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS batch_jobs (
                    id TEXT PRIMARY KEY,           -- UUID job key
                    user_id INTEGER NOT NULL,
                    submitted INTEGER NOT NULL DEFAULT 0,
                    succeeded INTEGER NOT NULL DEFAULT 0,
                    failed INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',  -- pending|complete|partial
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                );
                """
            )

            # Safe migration: add job_id column to receipts if it doesn't already exist
            try:
                conn.execute("ALTER TABLE receipts ADD COLUMN job_id TEXT REFERENCES batch_jobs (id);")
            except sqlite3.OperationalError:
                pass  # column already exists

    finally:
        conn.close()


def get_db_connection() -> sqlite3.Connection:
    """Creates a raw sqlite3 connection to the configured database file."""
    conn = sqlite3.connect(settings.database_path)
    # Return rows as dict-like row objects for easy mapping
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    """FastAPI dependency or general context manager yielding a database connection.
    Ensures the transaction commits on success and connection always closes.
    """
    conn = get_db_connection()
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()