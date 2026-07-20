"""
Data schemas for extracted receipts.

Implemented as stdlib dataclasses (not pydantic BaseModel) so this module
has zero third-party dependencies and can be tested/imported anywhere.
FastAPI supports dataclasses natively for request/response models, so
nothing is lost in production — see app/api/routes.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class ReceiptItem:
    name: str
    quantity: float = 1
    unit_price: float = 0
    total: float = 0


@dataclass
class ExtractedReceipt:
    id: int | None = None
    store: str | None = None
    store_address: str | None = None
    tax_number: str | None = None
    invoice_number: str | None = None
    date: str | None = None
    time: str | None = None
    currency: str | None = "USD"
    payment_method: str | None = None
    cashier: str | None = None
    customer: str | None = None
    items: list[ReceiptItem] = field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    discount: float | None = None
    grand_total: float | None = None

    # Quality / trust signals -- required for the manual-correction workflow
    ocr_confidence: float | None = None
    extraction_confidence: float | None = None
    validation_flags: list[str] = field(default_factory=list)

    def model_dump(self) -> dict:
        return asdict(self)


@dataclass
class BatchError:
    """Represents a single file that failed to process in a batch upload."""
    filename: str
    reason: str


@dataclass
class BatchResult:
    """Aggregated result returned from POST /receipts/scan/batch."""
    job_id: str
    submitted: int
    succeeded: int
    failed: int
    # pending → processing, complete → all ok, partial → some failed
    status: str
    results: list[ExtractedReceipt] = field(default_factory=list)
    errors: list[BatchError] = field(default_factory=list)

    def model_dump(self) -> dict:
        return asdict(self)


@dataclass
class AnalyticsSummary:
    total_spent: float
    total_receipts: int
    average_receipt_total: float
    min_date: str | None
    max_date: str | None


@dataclass
class StoreSpending:
    store: str | None
    total_spent: float
    receipt_count: int


@dataclass
class MonthlySpending:
    month: str | None
    total_spent: float
    receipt_count: int


@dataclass
class TopItem:
    name: str
    total_quantity: float
    total_spent: float
