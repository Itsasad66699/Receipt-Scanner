"""
Pluggable OCR layer.

Active engine: Tesseract (local, free, no API key required).
BypassEngine maps to OCR_ENGINE=none — used when OpenAI Vision reads the
raw image directly and Tesseract is not needed.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
import shutil

import numpy as np
import pytesseract


@dataclass
class OCRResult:
    raw_text: str
    mean_confidence: float  # 0-100
    word_count: int


class OCREngine(ABC):
    @abstractmethod
    def extract_text(self, image: np.ndarray) -> OCRResult:
        ...


def _resolve_tesseract_cmd() -> str | None:
    for candidate in (
        os.environ.get("TESSERACT_CMD"),
        os.environ.get("TESSERACT_PATH"),
        shutil.which("tesseract"),
    ):
        if candidate and os.path.exists(candidate):
            return candidate

    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"D:\tesseract\tesseract.exe",
    ):
        if os.path.exists(candidate):
            return candidate

    return None


class TesseractEngine(OCREngine):
    """Default engine — free, local, no API key required."""

    def __init__(self, lang: str = "eng"):
        self.lang = lang
        self.config = "--oem 3 --psm 6"
        tesseract_cmd = _resolve_tesseract_cmd()
        if tesseract_cmd:
            os.environ["TESSERACT_CMD"] = tesseract_cmd
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    def extract_text(self, image: np.ndarray) -> OCRResult:
        configs = ["--oem 3 --psm 6", "--oem 3 --psm 4"]
        best_result = None

        for idx, cfg in enumerate(configs):
            data = pytesseract.image_to_data(
                image, lang=self.lang, config=cfg, output_type=pytesseract.Output.DICT
            )
            words, confidences = [], []
            for text, conf in zip(data["text"], data["conf"]):
                text = text.strip()
                conf = float(conf)
                if text and conf >= 0:
                    words.append(text)
                    confidences.append(conf)

            raw_text = pytesseract.image_to_string(image, lang=self.lang, config=cfg)
            mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
            res = OCRResult(
                raw_text=raw_text,
                mean_confidence=round(mean_conf, 1),
                word_count=len(words)
            )

            # If we get a highly confident extraction on the first run, accept it immediately
            if idx == 0:
                if res.word_count >= 15 and res.mean_confidence >= 65.0:
                    return res
                best_result = res
            else:
                # Choose the engine configuration that yielded more words
                if best_result is None or res.word_count > best_result.word_count:
                    best_result = res

        return best_result or OCRResult(raw_text="", mean_confidence=0.0, word_count=0)


class BypassEngine(OCREngine):
    """Maps to OCR_ENGINE=none. Skips Tesseract when OpenAI Vision reads the raw image."""

    def extract_text(self, image: np.ndarray) -> OCRResult:
        return OCRResult(raw_text="", mean_confidence=100.0, word_count=0)


def get_ocr_engine(name: str = "tesseract") -> OCREngine:
    """Factory — set via OCR_ENGINE env var.

    Options:
      tesseract  — local free OCR (default)
      none       — bypass OCR (use with EXTRACTOR=openai_vision)
    """
    engines = {
        "tesseract": TesseractEngine,
        "none": BypassEngine,
    }
    if name not in engines:
        raise ValueError(f"Unknown OCR engine '{name}'. Options: {list(engines)}")
    return engines[name]()
