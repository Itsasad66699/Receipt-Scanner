"""
Turns raw, messy OCR text into structured, validated receipt data.

Three components — all wired together by HybridExtractor (the default):

- RuleBasedExtractor: zero-cost, zero-network regex/heuristic parser.
  Runs first on every receipt. If it is confident, no API call is made.

- OpenAIExtractor: GPT-4o Vision fallback. Called only when rule-based
  extraction_confidence falls below CONFIDENCE_THRESHOLD. Set OPENAI_API_KEY
  to enable. Without a key, the hybrid path returns a 'needs_review' flag
  so the mobile app can prompt the user to verify the scan manually.

- HybridExtractor (default): orchestrates the two above. This is the only
  extractor that should be used in production.

All three implement the same Extractor interface, so app/api/routes.py
doesn't care which one is active.
"""
from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod

from app.models.schemas import ExtractedReceipt, ReceiptItem

EXTRACTION_SYSTEM_PROMPT = """You are a receipt-parsing engine. You will be given raw OCR text \
from a retail receipt, which may contain OCR noise, misread characters, or line-break artifacts.

Extract the data into this exact JSON schema and return ONLY valid JSON, no prose, no markdown \
fences:

{
  "store": string or null,
  "store_address": string or null,
  "tax_number": string or null,
  "invoice_number": string or null,
  "date": string or null (ISO 8601 YYYY-MM-DD if determinable),
  "time": string or null (HH:MM 24h if determinable),
  "currency": string (ISO 4217 code, default "USD" if ambiguous),
  "payment_method": string or null,
  "cashier": string or null,
  "customer": string or null,
  "items": [{"name": string, "quantity": number, "unit_price": number, "total": number}],
  "subtotal": number or null,
  "tax": number or null,
  "discount": number or null,
  "grand_total": number or null,
  "validation_flags": [string]  // e.g. "subtotal_mismatch", "total_mismatch", "low_ocr_confidence"
}

Validation rules to check yourself before returning:
- sum(item.total for item in items) should approximately equal subtotal. If not, add "subtotal_mismatch".
- subtotal - discount + tax should approximately equal grand_total. If not, add "total_mismatch".
- If you had to guess a field with low certainty, do not fabricate — use null instead.

Return ONLY the JSON object."""


class Extractor(ABC):
    @abstractmethod
    def extract(
        self,
        ocr_text: str | None = None,
        ocr_confidence: float = 0.0,
        image_bytes: bytes | None = None,
    ) -> ExtractedReceipt:
        ...


class OpenAIExtractor(Extractor):
    """GPT-4o extractor. Requires OPENAI_API_KEY.

    Two modes:
    - use_vision=False: sends OCR text to gpt-4o (cheaper, less accurate).
    - use_vision=True:  sends the raw image to gpt-4o (best accuracy, set OCR_ENGINE=none).
    """

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        use_vision: bool = True,
        api_key: str | None = None,
    ):
        try:
            from openai import OpenAI  # noqa: F401
        except ImportError as e:
            raise ImportError("pip install openai  # required for OpenAIExtractor") from e
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.model = model
        self.use_vision = use_vision

    def extract(
        self,
        ocr_text: str | None = None,
        ocr_confidence: float = 0.0,
        image_bytes: bytes | None = None,
    ) -> ExtractedReceipt:
        from openai import OpenAI, RateLimitError
        import time

        client = OpenAI(api_key=self._api_key)

        if self.use_vision and image_bytes:
            import base64

            media_type = self._detect_media_type(image_bytes)
            image_b64 = base64.b64encode(image_bytes).decode("utf-8")
            messages = [
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{media_type};base64,{image_b64}",
                                "detail": "low",
                            },
                        },
                        {
                            "type": "text",
                            "text": "Extract structured data from this receipt image.",
                        },
                    ],
                },
            ]
        else:
            messages = [
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": f"OCR TEXT:\n{ocr_text or ''}"},
            ]

        max_retries = 3
        base_delay = 2.0
        response = None
        
        for attempt in range(max_retries):
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    max_tokens=1500,
                    response_format={"type": "json_object"},
                    messages=messages,
                )
                break
            except RateLimitError:
                if attempt == max_retries - 1:
                    raise
                time.sleep(base_delay * (2 ** attempt))

        if not response:
            raise RuntimeError("Failed to get response from OpenAI API")

        text = response.choices[0].message.content or ""
        text = re.sub(r"^```json\s*|\s*```$", "", text.strip())
        data = json.loads(text)
        data["items"] = [ReceiptItem(**item) for item in data.get("items", [])]
        data["ocr_confidence"] = ocr_confidence
        data["extraction_confidence"] = 95.0 if not data.get("validation_flags") else 65.0
        return ExtractedReceipt(**data)

    @staticmethod
    def _detect_media_type(image_bytes: bytes) -> str:
        if image_bytes.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if b"WEBP" in image_bytes[:16]:
            return "image/webp"
        return "image/jpeg"


class RuleBasedExtractor(Extractor):
    """Free offline extractor: regex + heuristics. No API key, no network.

    Runs first in hybrid mode. Returns the result immediately if confident.
    Struggles with unusual layouts — that is exactly when the OpenAI fallback kicks in.
    """

    MONEY = r"-?\$?\d{1,5}(?:[.,\s]\d{2})"
    DATE_PATTERNS = [
        r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})",     # 15.07.2026, 07/15/26, 07-15-2026
        r"(\d{4}-\d{2}-\d{2})",                     # 2026-07-15
        r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4})",     # 15 Jul 2026, 15 July 26
        r"([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{2,4})",   # July 15, 2026
    ]
    TIME_PATTERN = r"(\d{1,2}:\d{2}(?::\d{2})?\s?(?:AM|PM|am|pm)?)"

    def extract(
        self,
        ocr_text: str | None = None,
        ocr_confidence: float = 0.0,
        image_bytes: bytes | None = None,
    ) -> ExtractedReceipt:
        ocr_text = ocr_text or ""
        lines = [l.strip() for l in ocr_text.splitlines() if l.strip()]
        flags: list[str] = []

        # Robust store name: scan first 5 lines, skip headers / phone / address / price lines
        store = None
        for line in lines[:5]:
            if len(line) < 3:
                continue
            if re.search(r"\d{3}[-\s]?\d{3}[-\s]?\d{4}", line):
                continue
            if re.search(
                r"\b(receipt|invoice|cash receipt|tax invoice|welcome|sale|date|time|tel|phone"
                r"|address|adress|street|st|road|rd|drive|dr|avenue|ave|blvd|lane|ln|way)\b",
                line,
                re.I,
            ):
                continue
            if re.search(r"\b\d+[.,]\d{2}(?:\s+[A-Za-z*]+)?$", line):
                continue
            if len(re.findall(r"[A-Za-z]", line)) < 3:
                continue
            store = line
            break
        if store:
            store = re.sub(r"^[^A-Za-z0-9]+", "", store).strip()
        if not store and lines:
            store = re.sub(r"^[^A-Za-z0-9]+", "", lines[0]).strip()

        # Robust address: look for street keywords or state+zip in first 10 lines
        addr_lines = []
        for line in lines[:10]:
            if re.search(
                r"\b(street|st|road|rd|drive|dr|avenue|ave|blvd|lane|ln|way"
                r"|adress|address|suite|ste|apt|building|bldg)\b",
                line,
                re.I,
            ) or re.search(r"\b[A-Z]{2}\s+\d{5}(-\d{4})?\b", line):
                addr_lines.append(line)
        address = ", ".join(addr_lines) if addr_lines else (
            lines[1] if len(lines) > 1 and not self._looks_like_field(lines[1]) else None
        )

        date = None
        for pat in self.DATE_PATTERNS:
            date = self._search(pat, ocr_text)
            if date:
                break

        time = self._search(self.TIME_PATTERN, ocr_text)
        invoice_number = self._search(r"(?:Invoice|Receipt|Inv)\s*#?:?\s*([A-Za-z0-9-]+)", ocr_text)
        tax_number = self._search(r"Tax\s*ID:?\s*([A-Za-z0-9-]+)", ocr_text)
        cashier = self._search(r"Cashier:?\s*([A-Za-z .]+)", ocr_text)
        payment = self._search(r"Payment:?\s*([A-Za-z0-9* ]+)", ocr_text)

        subtotal = self._money_after_label(ocr_text, r"\bSub[-_\s]?total\b")
        discount = self._money_after_label(ocr_text, r"\b(?:Discount|Savings?|Less)\b")
        tax = self._money_after_label(
            ocr_text,
            r"\b(?:Sales\s+)?Tax(?!\s*ID)(?:\s*\d+)?(?:\s*\(\d+%\))?|\b(?:GST|VAT)\b",
        )
        grand_total = (
            self._money_after_label(ocr_text, r"\b(?:GRAND\s+)?TOTAL\b")
            or self._money_after_label(ocr_text, r"\bTotal\s+Due\b")
            or self._money_after_label(ocr_text, r"\bBalance\b")
        )

        items = self._extract_items(lines)

        if items and subtotal is not None:
            items_sum = round(sum(i.total for i in items), 2)
            if abs(items_sum - subtotal) > 0.05:
                flags.append("subtotal_mismatch")

        if subtotal is not None and tax is not None and grand_total is not None:
            expected = round(subtotal + (discount or 0) + tax, 2)
            if abs(expected - grand_total) > 0.05:
                flags.append("total_mismatch")

        if ocr_confidence and ocr_confidence < 60:
            flags.append("low_ocr_confidence")

        if grand_total is None:
            flags.append("missing_total")
            
        if date is None:
            flags.append("missing_date")

        return ExtractedReceipt(
            store=store,
            store_address=address,
            tax_number=tax_number,
            invoice_number=invoice_number,
            date=date,
            time=time,
            payment_method=payment,
            cashier=cashier,
            items=items,
            subtotal=subtotal,
            tax=tax,
            discount=discount,
            grand_total=grand_total,
            ocr_confidence=ocr_confidence,
            extraction_confidence=70.0 if not flags else 40.0,
            validation_flags=flags,
        )

    @staticmethod
    def _looks_like_field(line: str) -> bool:
        return bool(re.match(r"^(Date|Time|Invoice|Cashier|Tax|Payment)", line, re.I))

    @staticmethod
    def _search(pattern: str, text: str) -> str | None:
        m = re.search(pattern, text)
        return m.group(1).strip() if m else None

    @classmethod
    def _clean_money_token(cls, token: str) -> float | None:
        token = token.strip()
        # Strip leading currency characters or letters that look like currency ($, S, s, etc.) if followed by digits
        token = re.sub(r"^[^\d-]+", "", token)
        # Translate common OCR typos
        trans = str.maketrans({
            "o": "0", "O": "0",
            "i": "1", "I": "1", "|": "1"
        })
        cleaned = token.translate(trans)
        # Keep only digits, minus, periods, commas, and spaces
        cleaned = re.sub(r"[^\d.,\s-]", "", cleaned)
        # Normalize spaces or commas as decimal separators
        if "," in cleaned and "." not in cleaned:
            cleaned = cleaned.replace(",", ".")
        elif " " in cleaned and "." not in cleaned:
            cleaned = re.sub(r"\s+(\d{2})$", r".\1", cleaned)

        cleaned = cleaned.replace(" ", "")
        m = re.search(r"(-?\d{1,5}\.\d{2})", cleaned)
        if m:
            return float(m.group(1))
        # Support integers
        m = re.search(r"(-?\d{1,5})", cleaned)
        if m:
            return float(m.group(1))
        return None

    @classmethod
    def _money_after_label(cls, text: str, label: str) -> float | None:
        for line in text.splitlines():
            # Match the label, skip intermediate text (like percentages), and grab the price token at the end
            m_lbl = re.search(rf"(?:{label})\b.*?\s*([-+]?\d{{1,5}}[.,\s][\dOoIi|sS]{{2}})\s*$", line, re.I)
            if not m_lbl:
                m_lbl = re.search(rf"(?:{label})\b.*?\s*([-+]?\d{{1,5}})\s*$", line, re.I)
            if m_lbl:
                val = cls._clean_money_token(m_lbl.group(1))
                if val is not None:
                    return val
        return None

    @staticmethod
    def _normalize_quantity(token: str) -> float:
        token = token.strip().lower()
        replacements = str.maketrans({"o": "0", "i": "1", "l": "1", "s": "5", "b": "8", "g": "9", "q": "9"})
        normalized = token.translate(replacements)
        if re.fullmatch(r"\d+", normalized):
            return float(normalized)
        m = re.search(r"(\d+)", normalized)
        if m:
            return float(m.group(1))
        return 1.0

    @staticmethod
    def _is_blacklist(line: str) -> bool:
        blacklist = (
            r"\b(subtotal|sub-total|sub_total|total|tax|discount|change|items\s+sold"
            r"|visa|debit|payment|cash|balance|card|tendered|approval|trans|validation"
            r"|terminal|customer|thank\s+you|welcome|date|time|invoice|receipt|coupon"
            r"|ref\s+#|tc#)\b"
        )
        return bool(re.search(blacklist, line, re.I))

    @classmethod
    def _extract_items(cls, lines: list[str]) -> list[ReceiptItem]:
        items = []
        for line in lines:
            clean_line = line.strip()
            if not clean_line or cls._is_blacklist(clean_line):
                continue

            # Strip trailing tax-category flags (X, O, N, F, *) and trailing symbols
            stripped = re.sub(r"\s+[A-Za-z*#]$", "", clean_line).strip()

            # Find total price at end of line
            m_price = re.search(r"^(.*?)\s+([-+]?\d{1,5}[.,\s]\d{2})\s*$", stripped)
            if not m_price:
                # Try to find price with letters/typos
                m_price = re.search(r"^(.*?)\s+([-+]?\d{1,5}[.,\s][\dOo]{2})\s*$", stripped)

            if not m_price:
                continue

            left_part, total_str = m_price.groups()
            total_f = cls._clean_money_token(total_str)
            if total_f is None:
                continue

            # 1. Name + Qty + UnitPrice (three columns)
            m3 = re.match(r"^(.*?)\s+([A-Za-z0-9.]+)\s+([-+]?\d{1,5}[., ]\d{2})$", left_part.strip())
            if m3:
                name, qty_token, unit_price_str = m3.groups()
                qty_f = cls._normalize_quantity(qty_token)
                unit_price_f = cls._clean_money_token(unit_price_str) or total_f
                items.append(ReceiptItem(name=name.strip(), quantity=qty_f, unit_price=unit_price_f, total=total_f))
            else:
                # 2. Name + Qty/Barcode (must contain a digit to avoid matching words like "Sit")
                m2 = re.match(r"^(.*?)\s+([A-Za-z0-9.]+)$", left_part.strip())
                if m2 and re.search(r"\d", m2.group(2)):
                    name, qty_token = m2.groups()
                    if len(qty_token) > 4 or (qty_token.isdigit() and len(qty_token) > 4):
                        qty_f, unit_price_f = 1.0, total_f
                    else:
                        qty_f = cls._normalize_quantity(qty_token)
                        unit_price_f = round(total_f / qty_f, 2) if qty_f else total_f
                    items.append(ReceiptItem(name=name.strip(), quantity=qty_f, unit_price=unit_price_f, total=total_f))
                else:
                    # 3. Simple Name + Total Price (two-column layout)
                    items.append(ReceiptItem(name=left_part.strip(), quantity=1.0, unit_price=total_f, total=total_f))
        return items



class HybridExtractor(Extractor):
    """Production extractor — the only one you need.

    Flow:
    1. Run RuleBasedExtractor (free, always).
    2. If confidence >= threshold AND no math errors → return immediately.
    3. If confidence is low:
       a. OPENAI_API_KEY set → call GPT-4o Vision (pays only for hard receipts).
       b. No key → return with 'needs_review' flag (mobile app prompts user).
    """

    def __init__(self, confidence_threshold: float = 70.0, fallback_name: str = "none"):
        self._rule_based = RuleBasedExtractor()
        self._threshold = confidence_threshold
        self._fallback: Extractor | None = None
        if fallback_name and fallback_name != "none":
            try:
                self._fallback = get_extractor(fallback_name)
            except Exception:
                self._fallback = None

    def extract(
        self,
        ocr_text: str | None = None,
        ocr_confidence: float = 0.0,
        image_bytes: bytes | None = None,
    ) -> ExtractedReceipt:
        result = self._rule_based.extract(
            ocr_text=ocr_text, ocr_confidence=ocr_confidence, image_bytes=image_bytes
        )

        critical_flags = {"subtotal_mismatch", "total_mismatch"}
        has_critical_flag = bool(set(result.validation_flags) & critical_flags)
        confidence_ok = (
            result.extraction_confidence is not None
            and result.extraction_confidence >= self._threshold
        )

        if confidence_ok and not has_critical_flag:
            result.validation_flags = list(result.validation_flags) + ["source:rule_based"]
            return result

        if self._fallback is not None:
            try:
                fallback_result = self._fallback.extract(
                    ocr_text=ocr_text, ocr_confidence=ocr_confidence, image_bytes=image_bytes
                )
                fallback_result.validation_flags = list(fallback_result.validation_flags) + ["source:openai_vision"]
                return fallback_result
            except Exception as e:
                result.validation_flags = list(result.validation_flags) + [f"fallback_failed:{type(e).__name__}"]

        result.validation_flags = list(result.validation_flags) + ["needs_review"]
        return result


def get_extractor(name: str = "hybrid") -> Extractor:
    """Factory — configure via EXTRACTOR env var.

    Options:
      hybrid         — rule-based first, GPT-4o Vision fallback (default, recommended)
      rule_based     — offline only, no API cost (useful for testing)
      openai_vision  — GPT-4o Vision on raw image for every receipt
      openai         — GPT-4o on OCR text (cheaper, slightly less accurate)
    """
    if name == "hybrid":
        from app.core.config import settings as _s
        return HybridExtractor(
            confidence_threshold=_s.confidence_threshold,
            fallback_name=_s.fallback_extractor,
        )
    if name == "openai_vision":
        return OpenAIExtractor(use_vision=True)
    if name == "openai":
        return OpenAIExtractor(use_vision=False)
    if name == "rule_based":
        return RuleBasedExtractor()
    raise ValueError(
        f"Unknown extractor '{name}'. Options: hybrid, openai_vision, openai, rule_based"
    )
