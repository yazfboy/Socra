"""Tiền xử lý ảnh bài giải viết tay trước khi gửi tới Vision LLM."""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

BLUR_THRESHOLD: float = 147.0
BLUR_LONG_SIDE: int = 1024
MAX_DESKEW_ANGLE: float = 15.0


@dataclass
class PreprocessResult:
    """Kết quả tiền xử lý một ảnh bài giải."""

    image: np.ndarray
    blur_score: float
    is_blurry: bool
    rotation_angle: float
    flags: list[str] = field(default_factory=list)


def _resize_long_side(img: np.ndarray, target_long_side: int) -> np.ndarray:
    """Thay đổi kích thước ảnh sao cho cạnh dài bằng target_long_side, giữ nguyên tỉ lệ."""
    h, w = img.shape[:2]
    long_side = max(h, w)
    if long_side == 0 or long_side == target_long_side:
        return img
    scale = target_long_side / float(long_side)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    return cv2.resize(img, (new_w, new_h), interpolation=interp)


def _to_gray(img: np.ndarray) -> np.ndarray:
    """Chuyển ảnh BGR/BGRA hoặc ảnh xám về ảnh xám 2D."""
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def load_image(path: str | Path) -> np.ndarray:
    """Đọc ảnh từ đường dẫn, áp dụng EXIF orientation và trả về mảng BGR."""
    img_path = Path(path)
    if not img_path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file ảnh: {img_path}")

    try:
        with Image.open(img_path) as pil_img:
            transposed = ImageOps.exif_transpose(pil_img)
            rgb_img = transposed.convert("RGB")
            rgb_arr = np.asarray(rgb_img)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError(f"Không thể đọc file ảnh '{img_path}': {exc}") from exc

    if rgb_arr.size == 0:
        raise ValueError(f"File ảnh rỗng: {img_path}")

    return cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)


def _projection_score(binary: np.ndarray, angle: float) -> float:
    """Tính phương sai tổng pixel theo hàng sau khi xoay ảnh nhị phân một góc."""
    h, w = binary.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        binary,
        matrix,
        (w, h),
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    row_sums = rotated.sum(axis=1, dtype=np.float64)
    return float(np.var(row_sums))


def deskew(img: np.ndarray) -> tuple[np.ndarray, float]:
    """Ước lượng và chỉnh nghiêng trong khoảng ±15°.

    Trả về (ảnh sau xoay, góc đã xoay theo độ; dương = ngược chiều kim đồng hồ).
    Nếu không ước lượng được hoặc góc quá nhỏ thì giữ nguyên ảnh và trả góc 0.0.
    """
    if img.size == 0:
        return img, 0.0

    gray = _to_gray(img)
    small = _resize_long_side(gray, 512) if max(gray.shape[:2]) > 512 else gray

    blurred = cv2.GaussianBlur(small, (3, 3), 0)
    binary = cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        10,
    )

    fg_ratio = float(np.count_nonzero(binary)) / float(binary.size)
    if fg_ratio < 0.002 or fg_ratio > 0.85:
        return img, 0.0

    # Tìm thô với bước 0.5° trong [-15°, +15°]
    coarse_angles = np.arange(-MAX_DESKEW_ANGLE, MAX_DESKEW_ANGLE + 0.01, 0.5)
    coarse_scores = [_projection_score(binary, float(a)) for a in coarse_angles]
    best_idx = int(np.argmax(coarse_scores))
    best_angle = float(coarse_angles[best_idx])

    median_score = float(np.median(coarse_scores))
    if median_score <= 0 or coarse_scores[best_idx] < median_score * 1.05:
        return img, 0.0

    # Tinh chỉnh quanh góc tốt nhất với bước 0.1°
    fine_start = max(-MAX_DESKEW_ANGLE, best_angle - 0.5)
    fine_end = min(MAX_DESKEW_ANGLE, best_angle + 0.5)
    fine_angles = np.arange(fine_start, fine_end + 0.01, 0.1)
    fine_scores = [_projection_score(binary, float(a)) for a in fine_angles]
    best_angle = float(fine_angles[int(np.argmax(fine_scores))])

    if abs(best_angle) < 0.3:
        return img, 0.0

    h, w = img.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), best_angle, 1.0)
    rotated = cv2.warpAffine(
        img,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, round(best_angle, 2)


def enhance(img: np.ndarray) -> np.ndarray:
    """Tăng tương phản cục bộ bằng CLAHE và làm nét nhẹ bằng unsharp mask."""
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

    if img.ndim == 2:
        contrasted = clahe.apply(img)
    else:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        l_enhanced = clahe.apply(l_ch)
        merged = cv2.merge((l_enhanced, a_ch, b_ch))
        contrasted = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    blurred = cv2.GaussianBlur(contrasted, (0, 0), sigmaX=1.0)
    sharpened = cv2.addWeighted(contrasted, 1.3, blurred, -0.3, 0)
    return sharpened


def blur_score(img: np.ndarray) -> float:
    """Tính phương sai Laplacian trên ảnh xám sau khi resize cạnh dài về 1024px."""
    gray = _to_gray(img)
    resized = _resize_long_side(gray, BLUR_LONG_SIDE)
    laplacian = cv2.Laplacian(resized, cv2.CV_64F)
    return float(laplacian.var())


def is_too_blurry(score: float, threshold: float = BLUR_THRESHOLD) -> bool:
    """Kiểm tra ảnh có quá mờ so với ngưỡng hay không."""
    return bool(score < threshold)


def to_base64(img: np.ndarray, max_side: int = 2000) -> str:
    """Resize ảnh nếu cạnh dài vượt max_side rồi mã hóa JPEG sang chuỗi base64."""
    h, w = img.shape[:2]
    processed = _resize_long_side(img, max_side) if max(h, w) > max_side else img
    ok, buffer = cv2.imencode(".jpg", processed, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("Không thể mã hóa ảnh sang định dạng JPEG.")
    return base64.b64encode(buffer.tobytes()).decode("ascii")


def preprocess(path: str | Path) -> PreprocessResult:
    """Chạy toàn bộ pipeline tiền xử lý cho một ảnh bài giải."""
    raw = load_image(path)
    deskewed, angle = deskew(raw)
    score = blur_score(deskewed)
    blurry = is_too_blurry(score)
    enhanced = enhance(deskewed)

    flags: list[str] = []
    if abs(angle) > 0.0:
        flags.append("deskewed")
    if blurry:
        flags.append("too_blurry")

    return PreprocessResult(
        image=enhanced,
        blur_score=score,
        is_blurry=blurry,
        rotation_angle=angle,
        flags=flags,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tiền xử lý ảnh bài giải viết tay và lưu ảnh kết quả."
    )
    parser.add_argument("image", help="Đường dẫn tới ảnh đầu vào")
    parser.add_argument(
        "--out",
        required=True,
        help="Thư mục lưu ảnh sau khi tiền xử lý",
    )
    return parser


def main() -> None:
    """Điểm vào CLI cho module tiền xử lý."""
    parser = _build_parser()
    args = parser.parse_args()

    result = preprocess(args.image)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    src_path = Path(args.image)
    out_path = out_dir / f"{src_path.stem}_preprocessed.jpg"
    cv2.imwrite(str(out_path), result.image)

    print(f"blur_score: {result.blur_score:.2f}")
    print(f"rotation_angle: {result.rotation_angle:.2f}")
    print(f"is_blurry: {result.is_blurry}")
    print(f"saved: {out_path}")


if __name__ == "__main__":
    main()
