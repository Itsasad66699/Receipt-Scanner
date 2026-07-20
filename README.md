<img width="1349" height="641" alt="Setting Tab" src="https://github.com/user-attachments/assets/5a1a63b5-9bd8-43be-aa7c-27ead1c63350" />
<img width="1350" height="637" alt="Receipt Tab" src="https://github.com/user-attachments/assets/f9af2472-a3aa-4acb-9e0e-18b9b542ebf8" />
<img width="1349" height="645" alt="Dashboard" src="https://github.com/user-attachments/assets/5ca55a52-3362-4b73-aff9-64153f6ea8d3" />
# AI Receipt Scanner

Upload a receipt image → get structured JSON back.

## How it works

The pipeline uses a **Hybrid** approach:

1. **Rule-Based OCR** (Tesseract + regex) — runs on every receipt for free.
2. If extraction confidence is low → **GPT-4o Vision** (OpenAI) is called automatically.
3. If no API key is set → returns result with a `needs_review` flag for manual correction.

## Setup

```bash
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt

# Tesseract must be installed separately:
# Windows: https://github.com/UB-Mannheim/tesseract/wiki
```

## Running the server

```bash
# Offline-only (free, flags uncertain receipts with needs_review)
uvicorn app.main:app --reload

# With GPT-4o Vision fallback (recommended for production)
$env:OPENAI_API_KEY="sk-..."
$env:FALLBACK_EXTRACTOR="openai_vision"
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs and try `POST /api/v1/receipts/scan` with any receipt image.

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | Your OpenAI key. Set this to enable GPT-4o Vision fallback. |
| `EXTRACTOR` | `hybrid` | Extractor mode. Keep as `hybrid`. |
| `FALLBACK_EXTRACTOR` | `none` | Set to `openai_vision` when API key is available. |
| `CONFIDENCE_THRESHOLD` | `70` | Rule-based confidence below this triggers the GPT-4o fallback. |
| `OCR_ENGINE` | `tesseract` | Set to `none` only if using `openai_vision` for every receipt. |
| `MAX_UPLOAD_MB` | `15` | Maximum upload file size. |

## Understanding the response

Every response includes a `validation_flags` array:

| Flag | Meaning | Action in mobile app |
|---|---|---|
| `source:rule_based` | Parsed cleanly for free | Accept silently |
| `needs_review` | Low confidence, no API key set | Prompt user to verify fields |
| `source:openai_vision` | GPT-4o was used | Accept silently |
| `subtotal_mismatch` | Item totals don't add up | Highlight totals section |
| `total_mismatch` | Tax math inconsistency | Highlight totals section |
| `low_ocr_confidence` | Poor image quality | Ask user to retake photo |

## Running tests

```bash
pytest tests/ -v
```

## Project structure

```
app/
  main.py                     # FastAPI entrypoint
  core/config.py              # Settings (env vars)
  api/routes.py               # HTTP endpoints
  services/
    preprocessing.py          # Deskew / denoise / contrast / binarize
    ocr_engine.py             # Tesseract + BypassEngine
    llm_extractor.py          # RuleBasedExtractor + OpenAIExtractor + HybridExtractor
  models/schemas.py           # ExtractedReceipt, ReceiptItem
sample_data/                  # Synthetic test receipts
tests/test_pipeline.py        # End-to-end pipeline tests
```

## Roadmap

See [PROJECT_ROADMAP.md](./PROJECT_ROADMAP.md) — next step is Stage 2 (database persistence).

This is for checking...
