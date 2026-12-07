"""Unit test cho module tiền xử lý ảnh src.ocr.preprocess."""

from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.ocr.preprocess import blur_score, deskew, load_image, to_base64


def _make_text_image(width: int = 800, height: int = 600) -> np.ndarray:
    """Tạo ảnh nền trắng có nhiều dòng chữ rõ nét để kiểm thử."""
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    lines = [
        "Integral of x^2 dx = x^3 / 3 + C",
        "det(A) = a*d - b*c != 0",
        "lim_{x -> 0} sin(x)/x = 1",
        "x_1 = 2, x_2 = -3",
        "dy/dx = 2x + 3y",
    ]
    for idx, text in enumerate(lines):
        y = 100 + idx * 90
        cv2.putText(
            img,
            text,
            (60, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (20, 20, 20),
            2,
            cv2.LINE_AA,
        )
    return img


def test_blur_score_sharp_higher_than_blurred() -> None:
    """Ảnh nét phải có blur_score cao hơn rõ rệt so với ảnh sau GaussianBlur mạnh."""
    sharp = _make_text_image()
    blurred = cv2.GaussianBlur(sharp, (25, 25), sigmaX=8.0)

    sharp_score = blur_score(sharp)
    blurred_score = blur_score(blurred)

    assert sharp_score > blurred_score * 3.0


def test_load_image_nonexistent_raises(tmp_path: Path) -> None:
    """load_image phải báo lỗi rõ ràng khi file không tồn tại."""
    missing_path = tmp_path / "khong_ton_tai.jpg"
    with pytest.raises(FileNotFoundError):
        load_image(missing_path)


def test_deskew_synthetic_5_degrees() -> None:
    """deskew ước lượng góc xoay sai lệch <= 2° trên ảnh nhiều dòng chữ xoay 5°."""
    base_img = _make_text_image(width=900, height=700)
    h, w = base_img.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 5.0, 1.0)
    tilted = cv2.warpAffine(
        base_img,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )

    _, applied_angle = deskew(tilted)
    # Ảnh bị xoay +5°, nên góc xoay lại để cân bằng xấp xỉ -5°
    assert abs(abs(applied_angle) - 5.0) <= 2.0
    assert applied_angle < 0.0


def test_to_base64_resizes_large_image() -> None:
    """Ảnh lớn qua to_base64 phải có cạnh dài sau resize <= max_side."""
    large_img = np.full((3200, 2400, 3), 240, dtype=np.uint8)
    max_side = 1200

    encoded = to_base64(large_img, max_side=max_side)
    raw_bytes = base64.b64decode(encoded)
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)

    assert decoded is not None
    assert max(decoded.shape[:2]) <= max_side
