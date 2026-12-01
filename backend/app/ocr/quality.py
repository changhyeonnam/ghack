"""Deterministic page-quality measures: blur, low light, fading, glare, skew.

Thermal receipts fade, crumple and get photographed at an angle in poor light. These cheap numpy measures (no model
call) give every page a 0-1 score. Pages below the threshold are "hard": they are enhanced before Document AI reads
them, and a disagreement on such a page triggers a Gemini re-read at high media resolution with more thinking.
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ..schemas import PageQuality


def _gray(img_bytes: bytes, width: int = 800) -> np.ndarray:
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = ImageOps.exif_transpose(im).convert("L")
        if im.width > width:
            im = im.resize((width, max(1, int(im.height * width / im.width))), Image.BILINEAR)
        return np.asarray(im, dtype=np.float32)


def _laplacian_var(g: np.ndarray) -> float:
    k = g[1:-1, 1:-1] * -4 + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(k.var())


def _skew(g: np.ndarray) -> float:
    """Angle (degrees) that maximises the variance of the horizontal projection of dark pixels."""
    small = Image.fromarray(g.astype(np.uint8))
    if small.width > 400:
        small = small.resize((400, max(1, int(small.height * 400 / small.width))))
    thr = np.asarray(small, dtype=np.float32)
    ink = (thr < min(160.0, float(np.median(thr)) - 25)).astype(np.uint8) * 255
    if ink.sum() < 255 * 200:
        return 0.0
    base = Image.fromarray(ink)
    best, best_a = -1.0, 0.0
    for a in np.arange(-10, 10.5, 1.0):
        rot = np.asarray(base.rotate(float(a), resample=Image.NEAREST, expand=False), dtype=np.float32)
        v = float(rot.sum(axis=1).var())
        if v > best:
            best, best_a = v, float(a)
    return -best_a


def measure(img_bytes: bytes, page: int) -> PageQuality:
    g = _gray(img_bytes)
    sharp = _laplacian_var(g)
    bright = float(g.mean() / 255)
    contrast = float(g.std() / 255)
    photo_like = float(np.median(g)) < 215  # paper scans are mostly white; photos have darker surroundings
    glare = float((g >= 250).mean()) if photo_like else 0.0
    skew = _skew(g)
    issues: list[str] = []
    s_sharp = min(1.0, sharp / 250.0)
    if s_sharp < 0.35:
        issues.append("blurry")
    s_light = 1.0 - min(1.0, max(0.0, (0.35 - bright) / 0.25)) - min(1.0, max(0.0, (bright - 0.96) / 0.04)) * 0.5
    if bright < 0.35:
        issues.append("low_light")
    s_con = min(1.0, contrast / 0.18)
    if contrast < 0.10:
        issues.append("faded")
    s_glare = 1.0 - min(1.0, glare / 0.15)
    if glare > 0.06:
        issues.append("glare")
    s_skew = 1.0 - min(1.0, max(0.0, abs(skew) - 2) / 8)
    if abs(skew) > 3:
        issues.append("skewed")
    score = max(0.0, min(1.0, 0.35 * s_sharp + 0.2 * s_light + 0.2 * s_con + 0.1 * s_glare + 0.15 * s_skew))
    return PageQuality(page=page, score=round(score, 3), sharpness=round(sharp, 1), brightness=round(bright, 3), contrast=round(contrast, 3),
                       glare=round(glare, 4), skew_deg=round(skew, 1), issues=issues)


def enhance(img_bytes: bytes, q: PageQuality) -> tuple[bytes, float]:
    """Preprocessing for the second reader on hard pages: deskew, autocontrast (fading / low light), unsharp (blur).
    Returns (jpeg, rotation applied in degrees, counter-clockwise) so reader boxes can be mapped back to the original."""
    angle = 0.0
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if abs(q.skew_deg) > 3:
            angle = -q.skew_deg
            im = im.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(255, 255, 255))
        if "faded" in q.issues or "low_light" in q.issues:
            im = ImageOps.autocontrast(im, cutoff=1)
        if "blurry" in q.issues:
            im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=3))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=90)
        return buf.getvalue(), angle


def unrotate_box(box: tuple[float, float, float, float], angle_deg: float, w: float, h: float) -> tuple[float, float, float, float]:
    """Map an (x0, y0, x1, y1) pixel box found on an image rotated by angle_deg (PIL convention: counter-clockwise about
    the centre) back to the unrotated image."""
    if not angle_deg:
        return box
    import math

    t = math.radians(angle_deg)
    cx, cy = w / 2, h / 2
    pts = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
    out = []
    for x, y in pts:
        dx, dy = x - cx, y - cy
        # inverse of PIL's counter-clockwise rotation in image coordinates (y down)
        out.append((cx + dx * math.cos(t) - dy * math.sin(t), cy + dx * math.sin(t) + dy * math.cos(t)))
    xs, ys = [p[0] for p in out], [p[1] for p in out]
    return min(xs), min(ys), max(xs), max(ys)
