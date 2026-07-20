import json
import os
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.schemas import BatchError, BatchResult, ExtractedReceipt, ReceiptItem
from app.services.ocr_engine import get_ocr_engine
from app.services.preprocessing import ReceiptPreprocessor
from app.services.llm_extractor import get_extractor

router = APIRouter(prefix="/api/v1/receipts", tags=["receipts"])

# Engines are stateless-ish and safe to reuse across requests
_preprocessor = ReceiptPreprocessor()
_ocr = get_ocr_engine(settings.ocr_engine)
_extractor = get_extractor(settings.extractor)

# Max files allowed in a single batch upload
_BATCH_LIMIT = 20


def _process_one_file(raw: bytes, filename: str) -> tuple[ExtractedReceipt | None, str | None]:
    """Run the full preprocessing → OCR → extraction pipeline on raw image bytes.
    Returns (receipt, None) on success or (None, error_reason) on failure.
    """
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in settings.allowed_extensions:
        return None, f"Unsupported file type '{ext}'"

    size_mb = len(raw) / (1024 * 1024)
    if size_mb > settings.max_upload_mb:
        return None, f"File too large ({size_mb:.1f}MB > {settings.max_upload_mb}MB limit)"

    if ext == ".pdf":
        return None, "PDF not yet supported; use image formats"

    try:
        processed_image = _preprocessor.process(raw)
    except ValueError as e:
        return None, str(e)

    ocr_text = ""
    ocr_confidence = 0.0

    if settings.ocr_engine != "none":
        ocr_result = _ocr.extract_text(processed_image)
        if ocr_result.word_count < 3:
            ocr_text = ""
            ocr_confidence = 0.0
        else:
            ocr_text = ocr_result.raw_text
            ocr_confidence = ocr_result.mean_confidence

    structured = _extractor.extract(
        ocr_text=ocr_text,
        ocr_confidence=ocr_confidence,
        image_bytes=raw,
    )
    return structured, None


def _save_receipt(db, user_id: int, structured: ExtractedReceipt, job_id: str | None = None) -> int:
    """Insert one receipt + its items into the database and return the new receipt ID."""
    cursor = db.cursor()
    cursor.execute(
        """
        INSERT INTO receipts (
            user_id, job_id, store, store_address, tax_number, invoice_number, date, time, currency,
            payment_method, cashier, customer, subtotal, tax, discount, grand_total,
            ocr_confidence, extraction_confidence, validation_flags
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            job_id,
            structured.store,
            structured.store_address,
            structured.tax_number,
            structured.invoice_number,
            structured.date,
            structured.time,
            structured.currency,
            structured.payment_method,
            structured.cashier,
            structured.customer,
            structured.subtotal,
            structured.tax,
            structured.discount,
            structured.grand_total,
            structured.ocr_confidence,
            structured.extraction_confidence,
            json.dumps(structured.validation_flags),
        ),
    )
    receipt_id = cursor.lastrowid
    if structured.items:
        cursor.executemany(
            "INSERT INTO receipt_items (receipt_id, name, quantity, unit_price, total) VALUES (?, ?, ?, ?, ?)",
            [(receipt_id, i.name, i.quantity, i.unit_price, i.total) for i in structured.items],
        )
    return receipt_id


@router.post("/scan", response_model=ExtractedReceipt)
async def scan_receipt(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
) -> ExtractedReceipt:
    """
    Upload a single receipt image, process it, extract structured data,
    and save both receipt metadata (assigned to user) and items to the database.
    """
    raw = await file.read()
    t0 = time.time()

    structured, error = await run_in_threadpool(_process_one_file, raw, file.filename or "")
    if error:
        if "too large" in error:
            raise HTTPException(413, error)
        elif "Unsupported" in error:
            raise HTTPException(400, error)
        elif "OCR found" in error:
            raise HTTPException(422, error)
        else:
            raise HTTPException(400, error)

    elapsed = round(time.time() - t0, 2)
    structured.validation_flags = list(structured.validation_flags) + (
        [] if elapsed < 10 else ["slow_processing"]
    )

    with get_db() as db:
        receipt_id = _save_receipt(db, current_user["id"], structured)
        structured.id = receipt_id
        db.commit()

    return structured


@router.post("/scan/batch", response_model=BatchResult)
async def scan_batch(
    files: list[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
) -> BatchResult:
    """
    Upload up to 20 receipt images in one request. Each is processed independently
    through the full pipeline and saved under the user's tenant. Returns a BatchResult
    with per-file outcomes and a job ID for later status lookup.
    """
    if len(files) > _BATCH_LIMIT:
        raise HTTPException(400, f"Too many files. Max allowed per batch: {_BATCH_LIMIT}")

    job_id = str(uuid.uuid4())
    results: list[ExtractedReceipt] = []
    errors: list[BatchError] = []

    with get_db() as db:
        # Create the batch job record first so receipts can FK reference it
        db.execute(
            """
            INSERT INTO batch_jobs (id, user_id, submitted, succeeded, failed, status)
            VALUES (?, ?, ?, 0, 0, 'pending')
            """,
            (job_id, current_user["id"], len(files)),
        )

        for upload in files:
            raw = await upload.read()
            structured, error = await run_in_threadpool(_process_one_file, raw, upload.filename or "")
            if error:
                errors.append(BatchError(filename=upload.filename or "unknown", reason=error))
                continue
            receipt_id = _save_receipt(db, current_user["id"], structured, job_id=job_id)
            structured.id = receipt_id
            results.append(structured)

        succeeded = len(results)
        failed = len(errors)
        status = "complete" if failed == 0 else ("partial" if succeeded > 0 else "failed")

        # Update the batch job record with final counts
        db.execute(
            "UPDATE batch_jobs SET succeeded = ?, failed = ?, status = ? WHERE id = ?",
            (succeeded, failed, status, job_id),
        )
        db.commit()

    return BatchResult(
        job_id=job_id,
        submitted=len(files),
        succeeded=succeeded,
        failed=failed,
        status=status,
        results=results,
        errors=errors,
    )




@router.get("", response_model=list[ExtractedReceipt])
async def list_receipts(
    limit: int = 20,
    offset: int = 0,
    current_user: dict = Depends(get_current_user),
):
    """
    Get a list of all parsed receipts belonging to the active user's tenant account.
    """
    res = []
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT * FROM receipts 
            WHERE user_id = ?
            ORDER BY created_at DESC 
            LIMIT ? OFFSET ?
            """,
            (current_user["id"], limit, offset),
        )
        rows = cursor.fetchall()
        for row in rows:
            flags = json.loads(row["validation_flags"]) if row["validation_flags"] else []
            receipt = ExtractedReceipt(
                id=row["id"],
                store=row["store"],
                store_address=row["store_address"],
                tax_number=row["tax_number"],
                invoice_number=row["invoice_number"],
                date=row["date"],
                time=row["time"],
                currency=row["currency"],
                payment_method=row["payment_method"],
                cashier=row["cashier"],
                customer=row["customer"],
                subtotal=row["subtotal"],
                tax=row["tax"],
                discount=row["discount"],
                grand_total=row["grand_total"],
                ocr_confidence=row["ocr_confidence"],
                extraction_confidence=row["extraction_confidence"],
                validation_flags=flags,
                items=[],
            )
            # Fetch items for this receipt
            cursor.execute("SELECT * FROM receipt_items WHERE receipt_id = ?", (row["id"],))
            item_rows = cursor.fetchall()
            receipt.items = [
                ReceiptItem(
                    name=ir["name"],
                    quantity=ir["quantity"],
                    unit_price=ir["unit_price"],
                    total=ir["total"],
                )
                for ir in item_rows
            ]
            res.append(receipt)
    return res


@router.get("/jobs", response_model=list[dict])
async def list_batch_jobs(
    limit: int = 20,
    offset: int = 0,
    current_user: dict = Depends(get_current_user),
):
    """
    List all batch upload jobs created by the current user, newest first.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, submitted, succeeded, failed, status, created_at
            FROM batch_jobs
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            (current_user["id"], limit, offset),
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


@router.get("/jobs/{job_id}", response_model=dict)
async def get_batch_job(
    job_id: str,
    current_user: dict = Depends(get_current_user),
):
    """
    Get the status and receipt IDs for a specific batch job, verifying tenant ownership.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            "SELECT * FROM batch_jobs WHERE id = ? AND user_id = ?",
            (job_id, current_user["id"]),
        )
        job = cursor.fetchone()
        if not job:
            raise HTTPException(404, f"Batch job '{job_id}' not found")

        cursor.execute(
            "SELECT id, store, grand_total, created_at FROM receipts WHERE job_id = ? AND user_id = ?",
            (job_id, current_user["id"]),
        )
        receipt_rows = cursor.fetchall()
        return {
            **dict(job),
            "receipt_ids": [r["id"] for r in receipt_rows],
            "receipts_summary": [
                {"id": r["id"], "store": r["store"], "grand_total": r["grand_total"]}
                for r in receipt_rows
            ],
        }


@router.get("/{receipt_id}", response_model=ExtractedReceipt)
async def get_receipt(
    receipt_id: int,
    current_user: dict = Depends(get_current_user),
):
    """
    Get details of a single receipt by ID, ensuring it belongs to the active user.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT * FROM receipts WHERE id = ? AND user_id = ?", (receipt_id, current_user["id"]))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, f"Receipt with ID {receipt_id} not found in this tenant")

        flags = json.loads(row["validation_flags"]) if row["validation_flags"] else []
        receipt = ExtractedReceipt(
            id=row["id"],
            store=row["store"],
            store_address=row["store_address"],
            tax_number=row["tax_number"],
            invoice_number=row["invoice_number"],
            date=row["date"],
            time=row["time"],
            currency=row["currency"],
            payment_method=row["payment_method"],
            cashier=row["cashier"],
            customer=row["customer"],
            subtotal=row["subtotal"],
            tax=row["tax"],
            discount=row["discount"],
            grand_total=row["grand_total"],
            ocr_confidence=row["ocr_confidence"],
            extraction_confidence=row["extraction_confidence"],
            validation_flags=flags,
            items=[],
        )

        cursor.execute("SELECT * FROM receipt_items WHERE receipt_id = ?", (receipt_id,))
        item_rows = cursor.fetchall()
        receipt.items = [
            ReceiptItem(
                name=ir["name"],
                quantity=ir["quantity"],
                unit_price=ir["unit_price"],
                total=ir["total"],
            )
            for ir in item_rows
        ]
    return receipt


@router.delete("/{receipt_id}")
async def delete_receipt(
    receipt_id: int,
    current_user: dict = Depends(get_current_user),
):
    """
    Delete a specific receipt and its items, ensuring it belongs to the active user.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM receipts WHERE id = ? AND user_id = ?", (receipt_id, current_user["id"]))
        if not cursor.fetchone():
            raise HTTPException(404, f"Receipt with ID {receipt_id} not found in this tenant")

        cursor.execute("DELETE FROM receipts WHERE id = ?", (receipt_id,))
        db.commit()
    return {"status": "deleted", "id": receipt_id}


@router.get("/health")
async def health():
    return {"status": "ok", "ocr_engine": settings.ocr_engine, "extractor": settings.extractor}

