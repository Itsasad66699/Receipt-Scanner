"""
Tests for the preprocessing -> OCR -> extraction pipeline.

These run against the synthetic sample receipts in sample_data/ and require
no network access and no API key (they use the rule_based extractor).
Run with: pytest tests/ -v
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from app.services.preprocessing import ReceiptPreprocessor
from app.services.ocr_engine import get_ocr_engine
from app.services.llm_extractor import get_extractor

SAMPLE_DIR = os.path.join(os.path.dirname(__file__), "..", "sample_data")


def run_pipeline(filename: str):
    with open(os.path.join(SAMPLE_DIR, filename), "rb") as f:
        image_bytes = f.read()
    processed = ReceiptPreprocessor().process(image_bytes)
    ocr_result = get_ocr_engine("tesseract").extract_text(processed)
    structured = get_extractor("rule_based").extract(
        ocr_text=ocr_result.raw_text,
        ocr_confidence=ocr_result.mean_confidence,
        image_bytes=image_bytes,
    )
    return ocr_result, structured


class TestCleanReceipt:
    @pytest.fixture(scope="class")
    def result(self):
        return run_pipeline("sample_receipt_clean.png")

    def test_ocr_confidence_is_high(self, result):
        ocr_result, _ = result
        assert ocr_result.mean_confidence > 80

    def test_store_name_extracted(self, result):
        _, structured = result
        assert structured.store == "GREENLEAF GROCERY"

    def test_invoice_number_extracted(self, result):
        _, structured = result
        assert structured.invoice_number == "INV-20260715-0042"

    def test_all_five_line_items_found(self, result):
        _, structured = result
        assert len(structured.items) == 5

    def test_totals_are_internally_consistent(self, result):
        _, structured = result
        assert structured.grand_total == 27.54
        assert structured.validation_flags == []

    def test_item_math_is_correct(self, result):
        _, structured = result
        eggs = next(i for i in structured.items if "Eggs" in i.name)
        assert eggs.quantity == 2
        assert eggs.unit_price == 5.0
        assert eggs.total == 10.0


class TestRotatedNoisyReceipt:
    """Same receipt, rotated 2.5deg with gaussian noise added — tests that
    the deskew/denoise stage of preprocessing is actually doing work."""

    @pytest.fixture(scope="class")
    def result(self):
        return run_pipeline("sample_receipt_rotated_noisy.png")

    def test_still_extracts_store_name_after_deskew(self, result):
        _, structured = result
        assert structured.store == "GREENLEAF GROCERY"

    def test_still_extracts_all_items(self, result):
        _, structured = result
        assert len(structured.items) == 5

    def test_ocr_confidence_reasonable_despite_noise(self, result):
        ocr_result, _ = result
        assert ocr_result.mean_confidence > 60