"""Is an attached picture a QR code or a poster? Read from the pixels, for when the caption doesn't say.

A QR code has a finder pattern in three corners: a dark square ring, a light ring and a dark centre,
which a straight line through it crosses as dark, light, dark, light, dark in widths 1:1:3:1:1. A poster
or photo is mostly colour. Everything here is plain Pillow and runs in a few milliseconds per picture.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

SIDE = 512  # pictures are looked at this size at most
COLOUR_SHARE = 0.2  # a picture with more saturated pixels than this is a poster or photo


def picture_kind(path: Path) -> str | None:
    """"qr", "picture", or None when the file can't be read or the pixels don't tell."""
    try:
        with Image.open(path) as im:
            im.draft("RGB", (SIDE, SIDE))  # JPEG: decode at a reduced size, much faster
            im = ImageOps.exif_transpose(im)
            rgb = _on_white(im)
    except Exception:  # noqa: BLE001 - an unreadable picture says nothing
        return None
    rgb.thumbnail((SIDE, SIDE))
    if has_finder_patterns(rgb.convert("L")):
        return "qr"
    if colour_share(rgb) > COLOUR_SHARE:
        return "picture"
    return None


def _on_white(im: Image.Image) -> Image.Image:
    """The picture as RGB, transparent parts on white (where a QR code's light modules usually are)."""
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        out = Image.new("RGB", rgba.size, (255, 255, 255))
        out.paste(rgba, mask=rgba.getchannel("A"))
        return out
    return im.convert("RGB")


def colour_share(rgb: Image.Image) -> float:
    """The share of pixels that are clearly coloured (saturated and not dark)."""
    hsv = rgb.convert("HSV")
    sat, val = hsv.getchannel("S").tobytes(), hsv.getchannel("V").tobytes()
    coloured = sum(1 for s, v in zip(sat, val) if s > 90 and v > 60)
    return coloured / max(1, len(sat))


def has_finder_patterns(gray: Image.Image) -> bool:
    """Whether at least two of the top-left, top-right and bottom-left corners of the dark area hold
    a QR finder pattern."""
    threshold = _otsu(gray.histogram())
    dark = gray.point(lambda v: 255 if v < threshold else 0)  # dark pixels become 255
    box = dark.getbbox()
    if box is None:
        return False
    x0, y0, x1, y1 = box
    if min(x1 - x0, y1 - y0) < 21:  # smaller than the smallest QR code at one pixel per module
        return False
    data = dark.tobytes()
    found = sum(1 for corner in ("tl", "tr", "bl") if _finder_at(data, dark.width, dark.height, box, corner))
    return found >= 2


def _finder_at(data: bytes, width: int, height: int, box: tuple[int, int, int, int], corner: str) -> bool:
    """Whether a finder pattern sits in this corner of the box: rows two to five modules in read
    dark, light, dark, light, dark in widths 1:1:3:1:1, and so does the column through its centre."""
    x0, y0, x1, y1 = box
    xs, xstep = (x0, 1) if corner in ("tl", "bl") else (x1 - 1, -1)
    ys, ystep = (y0, 1) if corner in ("tl", "tr") else (y1 - 1, -1)
    reach_x, reach_y = (x1 - x0) * 4 // 10, (y1 - y0) * 4 // 10
    units = []
    for k in range((y1 - y0) * 3 // 10):
        y = ys + ystep * k
        unit = _pattern_unit(_runs(data[y * width : (y + 1) * width], xs, xstep, reach_x))
        if unit and 1.5 * unit <= k + 0.5 <= 5.5 * unit:  # one of the pattern's middle rows
            units.append(unit)
    if len(units) < 2:
        return False
    unit = sorted(units)[len(units) // 2]
    if len(units) < 0.8 * unit:  # the middle rows span about three modules
        return False
    cx = xs + xstep * int(3.5 * unit)
    if not 0 <= cx < width:
        return False
    column = bytes(data[y * width + cx] for y in range(ys, ys + ystep * reach_y, ystep) if 0 <= y < height)
    across = _pattern_unit(_runs(column, 0, 1, len(column)))
    return bool(across) and abs(across - unit) <= 0.4 * unit


def _pattern_unit(runs: list[int] | None) -> float:
    """The module width if the runs are 1:1:3:1:1, else 0."""
    if runs is None:
        return 0.0
    unit = sum(runs) / 7
    if unit < 1:
        return 0.0
    ok = all(abs(r - e * unit) <= max(0.5 * unit, 1.0) for r, e in zip(runs, (1, 1, 3, 1, 1)))
    return unit if ok else 0.0


def _runs(row: bytes, start: int, step: int, limit: int) -> list[int] | None:
    """The first five runs (dark, light, dark, light, dark) from `start`, or None if the row starts light."""
    if row[start] != 255:
        return None
    runs, colour, length, x = [], 255, 0, start
    for _ in range(limit):
        if not 0 <= x < len(row):
            break
        if row[x] == colour:
            length += 1
        else:
            runs.append(length)
            if len(runs) == 5:
                return runs
            colour, length = row[x], 1
        x += step
    return None


def _otsu(hist: list[int]) -> int:
    """The grey level that best splits the histogram in two (Otsu's method)."""
    total = sum(hist)
    if not total:
        return 128
    sum_all = sum(i * h for i, h in enumerate(hist))
    best, best_t, w_b, sum_b = -1.0, 128, 0, 0
    for t, h in enumerate(hist):
        w_b += h
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * h
        m_b, m_f = sum_b / w_b, (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best:
            best, best_t = between, t + 1
    return best_t


__all__ = ["colour_share", "has_finder_patterns", "picture_kind"]
