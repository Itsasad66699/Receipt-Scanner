import os
from dataclasses import dataclass
from pathlib import Path

# Load .env file automatically — set your secrets there once, never again in the terminal
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
except ImportError:
    pass  # python-dotenv not installed — rely on actual env vars



@dataclass
class Settings:
    # OCR engine: "tesseract" (default) or "none" (bypass for vision-only mode)
    ocr_engine: str = os.environ.get("OCR_ENGINE", "tesseract")

    # Extractor: always "hybrid" in production.
    # Hybrid runs rule-based first (free); falls back to openai_vision if confidence is low.
    extractor: str = os.environ.get("EXTRACTOR", "hybrid")

    # OpenAI API key — required for the GPT-4o Vision fallback
    openai_api_key: str | None = os.environ.get("OPENAI_API_KEY")

    # Upload limits
    max_upload_mb: int = int(os.environ.get("MAX_UPLOAD_MB", "15"))
    allowed_extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp", ".pdf")

    # Hybrid mode: if rule-based extraction_confidence < this, route to fallback
    confidence_threshold: float = float(os.environ.get("CONFIDENCE_THRESHOLD", "70"))
    # Set to "openai_vision" when OPENAI_API_KEY is available; "none" for offline-only
    fallback_extractor: str = os.environ.get("FALLBACK_EXTRACTOR", "none")

    # Local SQLite database path (using standard library sqlite3 for zero-dependency offline design)
    database_path: str = os.environ.get("DATABASE_PATH", "receipts.db")


settings = Settings()

