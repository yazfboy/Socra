"""Image preprocessing for handwritten math solutions (Calculus 1 & Linear Algebra).

Handles:
- Safe Unicode path loading on Windows/Linux
- EXIF auto-orientation
- Blur detection (Laplacian variance + Tenengrad gradient energy)
- Low-contrast / blank / dark page detection
- Gentle deskewing (auto-straightening slightly rotated pages)
- Uneven lighting correction + CLAHE contrast enhancement for Vision LLMs
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps


# Default quality thresholds (tuned on normalized ~1200px wide page photos)
DEFAULT_BLUR_LAPLACIAN_THRESHOLD = 45.0
DEFAULT_BLUR_TENENGRAD_THRESHOLD = 18.0
DEFAULT_MIN_CONTRAST_STD = 12.0
DEFAULT_MAX_DESKEW_ANGLE = 15.0
DEFAULT_MAX_DIMENSION = 1800
ANALYSIS_WIDTH = 1000


@dataclass
class PreprocessResult:
    """Output of the image preprocessing pipeline."""

    image_bgr: np.ndarray
    original_size: Tuple[int, int]  # (width, height)
    processed_size: Tuple[int, int]  # (width, height)
    blur_score: float
    tenengrad_score: float
    is_blurry: bool
    deskew_angle: float
    contrast_std: float
    mean_brightness: float
    quality_flags: list[str] = field(default_factory=list)

    def to_png_bytes(self) -> bytes:
        """Encode the processed image to PNG bytes."""
        ok, buf = cv2.imencode(".png", self.image_bgr)
        if not ok:
            raise RuntimeError("Failed to encode preprocessed image to PNG.")
        return buf.tobytes()

    def to_jpeg_bytes(self, quality: int = 92) -> bytes:
        """Encode the processed image to JPEG bytes."""
        ok, buf = cv2.imencode(
            ".jpg", self.image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality]
        )
        if not ok:
            raise RuntimeError("Failed to encode preprocessed image to JPEG.")
        return buf.tobytes()

    def to_base64_jpeg(self, quality: int = 92) -> str:
        """Encode the processed image as a base64 JPEG string."""
        return base64.b64encode(self.to_jpeg_bytes(quality=quality)).decode("ascii")


def load_image_safe(image_path: str | Path) -> np.ndarray:
    """Load an image as BGR numpy array, respecting EXIF orientation and Unicode paths."""
    path = Path(image_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")

    try:
        with Image.open(path) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img)
            if pil_img.mode == "RGBA":
                # Composite transparent background onto white paper
                background = Image.new("RGB", pil_img.size, (255, 255, 255))
                background.paste(pil_img, mask=pil_img.split()[3])
                rgb = np.array(background)
            else:
                rgb = np.array(pil_img.convert("RGB"))
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Exception as exc:
        # Fallback to numpy fromfile + cv2.imdecode for edge formats
        raw = np.fromfile(str(path), dtype=np.uint8)
        bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError(f"Unable to decode image '{path}': {exc}") from exc
        return bgr


def _resize_for_analysis(gray: np.ndarray, target_width: int = ANALYSIS_WIDTH) -> np.ndarray:
    """Resize grayscale image to a standard width so blur thresholds are resolution-invariant."""
    h, w = gray.shape[:2]
    if w == 0 or h == 0:
        return gray
    scale = target_width / float(w)
    if abs(scale - 1.0) < 0.05:
        return gray
    new_h = max(1, int(round(h * scale)))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    return cv2.resize(gray, (target_width, new_h), interpolation=interp)


def detect_blur(
    image_bgr: np.ndarray,
    laplacian_threshold: float = DEFAULT_BLUR_LAPLACIAN_THRESHOLD,
    tenengrad_threshold: float = DEFAULT_BLUR_TENENGRAD_THRESHOLD,
) -> Tuple[bool, float, float]:
    """Detect whether an image is too blurry for reliable math OCR.

    Uses both:
    1. Variance of Laplacian (sensitive to sharp ink strokes)
    2. Tenengrad gradient energy (robust against sparse text on large blank paper)

    Returns:
        (is_blurry, laplacian_var, tenengrad_score)
    """
    if image_bgr is None or image_bgr.size == 0:
        return True, 0.0, 0.0

    gray = (
        cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        if image_bgr.ndim == 3
        else image_bgr
    )
    norm_gray = _resize_for_analysis(gray, target_width=ANALYSIS_WIDTH)

    # Focus blur measurement on ink-bearing regions if present, so large blank margins
    # don't artificially drag down the variance of a crisp handwritten page.
    edges = cv2.Canny(norm_gray, 50, 150)
    lap = cv2.Laplacian(norm_gray, cv2.CV_64F)
    lap_var_global = float(lap.var())

    # Sobel gradient magnitude (Tenengrad)
    gx = cv2.Sobel(norm_gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(norm_gray, cv2.CV_64F, 0, 1, ksize=3)
    grad_mag = np.sqrt(gx * gx + gy * gy)
    tenengrad_global = float(np.mean(grad_mag))

    # If there are ink strokes, also inspect the top 15% highest-gradient pixels
    # (captures ink sharpness independent of whitespace ratio).
    top_k_thresh = float(np.percentile(grad_mag, 85))
    ink_mask = grad_mag >= max(top_k_thresh, 1.0)
    if int(np.sum(ink_mask)) > 100 and int(np.count_nonzero(edges)) > 50:
        lap_var_ink = float(np.var(lap[ink_mask]))
        tenengrad_ink = float(np.mean(grad_mag[ink_mask]))
        # Use a conservative blend that doesn't falsely flag sparse, sharp notes
        lap_score = max(lap_var_global, 0.35 * lap_var_ink)
        ten_score = max(tenengrad_global, 0.40 * tenengrad_ink)
    else:
        lap_score = lap_var_global
        ten_score = tenengrad_global

    is_blurry = (lap_score < laplacian_threshold) and (ten_score < tenengrad_threshold)
    # Also flag if Laplacian variance is extremely low regardless of lighting gradients
    if lap_score < laplacian_threshold * 0.45:
        is_blurry = True

    return is_blurry, round(lap_score, 2), round(ten_score, 2)


def estimate_skew_angle(
    image_bgr: np.ndarray,
    max_angle: float = DEFAULT_MAX_DESKEW_ANGLE,
) -> float:
    """Estimate small page rotation angle (in degrees) for deskewing.

    Positive angle means counter-clockwise rotation needed to straighten text lines.
    Returns 0.0 if skew is negligible or cannot be reliably estimated.
    """
    gray = (
        cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        if image_bgr.ndim == 3
        else image_bgr
    )
    small = _resize_for_analysis(gray, target_width=800)

    # Adaptive threshold to isolate handwritten strokes / ruled lines
    binary = cv2.adaptiveThreshold(
        small,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        15,
    )

    # Connect nearby strokes horizontally to form text lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(binary, kernel, iterations=1)

    edges = cv2.Canny(dilated, 50, 150)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 360.0,
        threshold=80,
        minLineLength=max(60, small.shape[1] // 8),
        maxLineGap=20,
    )

    if lines is None or len(lines) < 3:
        return 0.0

    angles: list[float] = []
    weights: list[float] = []
    for line in lines.reshape(-1, 4):
        x1, y1, x2, y2 = line
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0:
            continue
        angle = float(np.degrees(np.arctan2(dy, dx)))
        if abs(angle) <= max_angle:
            length = float(np.hypot(dx, dy))
            angles.append(angle)
            weights.append(length)

    if len(angles) < 3:
        return 0.0

    # Weighted median is robust against diagonal fraction bars / matrix brackets
    order = np.argsort(angles)
    sorted_angles = np.array(angles)[order]
    sorted_weights = np.array(weights)[order]
    cum_w = np.cumsum(sorted_weights)
    median_idx = int(np.searchsorted(cum_w, 0.5 * cum_w[-1]))
    median_angle = float(sorted_angles[min(median_idx, len(sorted_angles) - 1)])

    # Ignore tiny jitter (< 0.8 degrees) to avoid unnecessary interpolation blur
    if abs(median_angle) < 0.8:
        return 0.0
    return round(median_angle, 2)


def rotate_image(image_bgr: np.ndarray, angle_degrees: float) -> np.ndarray:
    """Rotate image by angle_degrees around its center, filling borders with white."""
    if abs(angle_degrees) < 1e-3:
        return image_bgr

    h, w = image_bgr.shape[:2]
    center = (w / 2.0, h / 2.0)
    rot_mat = cv2.getRotationMatrix2D(center, angle_degrees, 1.0)

    cos = abs(rot_mat[0, 0])
    sin = abs(rot_mat[0, 1])
    new_w = int(round((h * sin) + (w * cos)))
    new_h = int(round((h * cos) + (w * sin)))

    rot_mat[0, 2] += (new_w / 2.0) - center[0]
    rot_mat[1, 2] += (new_h / 2.0) - center[1]

    return cv2.warpAffine(
        image_bgr,
        rot_mat,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def enhance_contrast(image_bgr: np.ndarray) -> np.ndarray:
    """Normalize uneven paper illumination and boost ink contrast for Vision LLMs.

    Unlike harsh binary thresholding (which breaks thin minus signs, dots, and
    superscripts), this keeps smooth grayscale/color detail while cleaning shadows.
    """
    # Work in LAB color space so ink colors (blue/black/red pen) stay readable
    lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)

    # Estimate smooth paper illumination background via large morphological closing
    kernel_size = max(21, (min(image_bgr.shape[:2]) // 25) | 1)
    kernel_size = min(kernel_size, 61)
    bg_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    background = cv2.morphologyEx(l_chan, cv2.MORPH_CLOSE, bg_kernel)
    background = cv2.GaussianBlur(background, (0, 0), sigmaX=7)

    # Normalize illumination: divide lightness by background (clamped to avoid div/0)
    bg_safe = np.maximum(background.astype(np.float32), 1.0)
    normalized_l = np.clip((l_chan.astype(np.float32) / bg_safe) * 245.0, 0, 255).astype(
        np.uint8
    )

    # Apply gentle CLAHE to bring out faint pencil/pen strokes
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced_l = clahe.apply(normalized_l)

    # Blend normalized and CLAHE lightness to keep background clean
    blended_l = cv2.addWeighted(normalized_l, 0.45, enhanced_l, 0.55, 0)

    merged = cv2.merge((blended_l, a_chan, b_chan))
    enhanced_bgr = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    # Mild unsharp mask to crisp up slightly soft handwriting strokes
    blurred = cv2.GaussianBlur(enhanced_bgr, (0, 0), sigmaX=1.2)
    sharpened = cv2.addWeighted(enhanced_bgr, 1.25, blurred, -0.25, 0)
    return sharpened


def resize_max_dimension(
    image_bgr: np.ndarray, max_dim: int = DEFAULT_MAX_DIMENSION
) -> np.ndarray:
    """Resize image if its longest side exceeds max_dim, preserving aspect ratio."""
    h, w = image_bgr.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return image_bgr
    scale = max_dim / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(image_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)


def preprocess_image(
    image_path: str | Path,
    *,
    auto_deskew: bool = True,
    enhance: bool = True,
    max_dimension: int = DEFAULT_MAX_DIMENSION,
    blur_laplacian_threshold: float = DEFAULT_BLUR_LAPLACIAN_THRESHOLD,
    blur_tenengrad_threshold: float = DEFAULT_BLUR_TENENGRAD_THRESHOLD,
    save_debug_path: Optional[str | Path] = None,
) -> PreprocessResult:
    """Run full preprocessing pipeline on a handwritten math photo.

    Steps:
        1. Load image safely with EXIF orientation fix
        2. Measure raw image quality (blur, brightness, contrast)
        3. Resize to optimal resolution for Vision LLM
        4. Deskew slightly tilted page
        5. Enhance contrast & normalize shadows

    Args:
        image_path: Path to input image file.
        auto_deskew: Whether to auto-correct small page rotation.
        enhance: Whether to apply lighting normalization & contrast enhancement.
        max_dimension: Maximum width/height in pixels after resizing.
        blur_laplacian_threshold: Laplacian variance threshold for blur flag.
        blur_tenengrad_threshold: Tenengrad gradient threshold for blur flag.
        save_debug_path: Optional path to save the preprocessed image for inspection.

    Returns:
        PreprocessResult containing the processed image and quality metrics.
    """
    bgr = load_image_safe(image_path)
    orig_h, orig_w = bgr.shape[:2]

    # Measure quality on raw image before sharpening (sharpening masks true blur)
    gray_raw = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    mean_brightness = float(np.mean(gray_raw))
    contrast_std = float(np.std(gray_raw))
    is_blurry, blur_score, tenengrad_score = detect_blur(
        bgr,
        laplacian_threshold=blur_laplacian_threshold,
        tenengrad_threshold=blur_tenengrad_threshold,
    )

    quality_flags: list[str] = []
    if is_blurry:
        quality_flags.append("BLURRY_IMAGE")
    if contrast_std < DEFAULT_MIN_CONTRAST_STD:
        quality_flags.append("LOW_CONTRAST")
    if mean_brightness < 45.0:
        quality_flags.append("TOO_DARK")
    elif mean_brightness > 248.0 and contrast_std < 8.0:
        quality_flags.append("BLANK_OR_OVEREXPOSED")
    if min(orig_w, orig_h) < 200:
        quality_flags.append("LOW_RESOLUTION")

    processed = resize_max_dimension(bgr, max_dim=max_dimension)

    deskew_angle = 0.0
    if auto_deskew:
        deskew_angle = estimate_skew_angle(processed)
        if abs(deskew_angle) >= 0.8:
            processed = rotate_image(processed, deskew_angle)

    if enhance:
        processed = enhance_contrast(processed)

    proc_h, proc_w = processed.shape[:2]

    if save_debug_path is not None:
        out_path = Path(save_debug_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        ok, buf = cv2.imencode(out_path.suffix or ".png", processed)
        if ok:
            buf.tofile(str(out_path))

    return PreprocessResult(
        image_bgr=processed,
        original_size=(orig_w, orig_h),
        processed_size=(proc_w, proc_h),
        blur_score=blur_score,
        tenengrad_score=tenengrad_score,
        is_blurry=is_blurry,
        deskew_angle=deskew_angle,
        contrast_std=round(contrast_std, 2),
        mean_brightness=round(mean_brightness, 2),
        quality_flags=quality_flags,
    )
