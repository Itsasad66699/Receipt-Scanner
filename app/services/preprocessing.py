"""
Image preprocessing pipeline for receipt scans.

Handles the realities of phone/CCTV-captured receipts: skew, noise,
uneven lighting, and low contrast — all of which tank OCR accuracy
if left uncorrected.
"""
from __future__ import annotations

import cv2
import numpy as np


class ReceiptPreprocessor:
    """Deterministic image-cleanup pipeline, independent of any OCR engine."""

    def __init__(self, target_width: int = 1200):
        self.target_width = target_width

    def process(self, image_bytes: bytes) -> np.ndarray:
        img = self._decode(image_bytes)
        img = self._resize(img)
        img = self._deskew(img)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = self._denoise(gray)
        gray = self._enhance_contrast(gray)
        binary = self._binarize(gray)
        return binary

    @staticmethod
    def _decode(image_bytes: bytes) -> np.ndarray:
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Could not decode image — unsupported or corrupt file")
        return img

    def _resize(self, img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        if w == 0:
            return img
        scale = self.target_width / w
        return cv2.resize(img, (self.target_width, int(h * scale)), interpolation=cv2.INTER_CUBIC)

    @staticmethod
    def _deskew(img: np.ndarray) -> np.ndarray:
        """Estimate and correct rotation using minAreaRect on text contours."""
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
        coords = np.column_stack(np.where(thresh > 0))
        if coords.shape[0] < 20:
            return img  # not enough signal, skip

        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle

        # Skip near-zero corrections (avoid introducing blur on already-straight scans)
        if abs(angle) < 0.3:
            return img

        (h, w) = img.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(
            img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )

    @staticmethod
    def _denoise(gray: np.ndarray) -> np.ndarray:
        # Bilateral filter preserves sharp text edges while smoothing background noise
        return cv2.bilateralFilter(gray, d=9, sigmaColor=75, sigmaSpace=75)

    @staticmethod
    def _enhance_contrast(gray: np.ndarray) -> np.ndarray:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(gray)

    @staticmethod
    def _binarize(gray: np.ndarray) -> np.ndarray:
        # Tuned constant subtraction from 15 to 10 to make characters thicker and prevent split lines
        return cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10
        )
