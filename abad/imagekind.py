"""Is an attached picture a QR code or a poster? Read from the pixels, for when the caption doesn't say.

A QR code has a finder pattern in three corners: a dark square ring, a light ring and a dark centre,
which a straight line through it crosses as dark, light, dark, light, dark in widths 1:1:3:1:1. A poster
or photo is mostly colour. Everything here is plain Pillow: a few hundredths of a second for a typical
picture, and under a second even for a 24-megapixel PNG, whose decoding takes most of that time.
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
            im.thumbnail((SIDE, SIDE))  # any other format: shrink before making any copy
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


MIN_SPAN = 0.4  # the code of a QR code picture spans at least this share of the picture's shorter side
FRAME_SPAN = 0.55  # on a coloured frame, the code (the darkest pixels) spans this share of the picture
BOX_SPAN = 0.5  # in a white box on a coloured card, the code spans this share of the box's shorter side,
BOX_LEAST = 0.35  # MIN_SPAN of the box's longer side, and this share of the whole picture's shorter side


def has_finder_patterns(gray: Image.Image) -> bool:
    """Whether at least two of the top-left, top-right and bottom-left corners of the dark area hold
    a QR finder pattern, and that area is most of the picture (not a small code printed on a poster).

    A square picture is tried twice more, for a code on a coloured frame or card: with the darkest pixels
    alone (the frame counts as light), and inside the largest light region (the code's quiet zone) when
    that region is at least half the picture. There the code must fill most of that region and still be a
    good part of the picture (BOX_SPAN, BOX_LEAST), so a poster whose white panel holds its details and a
    sign-up code stays a poster."""
    hist = gray.histogram()
    threshold = _otsu(hist)
    if _finders_below(gray, threshold):
        return True
    if abs(gray.width - gray.height) > 0.04 * max(gray.size):
        return False
    darker = _otsu(hist[:threshold] + [0] * (256 - threshold))  # the dark class split again
    if darker < threshold and _finders_below(gray, darker, span=FRAME_SPAN):  # a frame round a code, not a poster
        return True
    box = _largest_light_box(gray, threshold)
    if box is None or box == (0, 0, gray.width, gray.height):
        return False
    if min(box[2] - box[0], box[3] - box[1]) < 0.5 * min(gray.size):
        return False
    crop = gray.crop(box)
    least = BOX_LEAST * min(gray.size)
    return _finders_below(crop, _otsu(crop.histogram()), span=BOX_SPAN, fill=True, least=least)


def _largest_light_box(gray: Image.Image, threshold: int, side: int = 128) -> tuple[int, int, int, int] | None:
    """The bounding box of the largest 4-connected region of light pixels: found at a reduced size, then
    trimmed to the light pixels at full size within one reduced pixel around it."""
    small = gray.copy()
    small.thumbnail((side, side))
    w, h = small.size
    light = [v >= threshold for v in small.tobytes()]
    seen = bytearray(w * h)
    best, best_box = 0, None
    for start in range(w * h):
        if not light[start] or seen[start]:
            continue
        seen[start] = 1
        stack, count = [start], 0
        x0, y0, x1, y1 = w, h, -1, -1
        while stack:
            i = stack.pop()
            count += 1
            x, y = i % w, i // w
            x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
            for j in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, i - w, i + w):
                if 0 <= j < w * h and light[j] and not seen[j]:
                    seen[j] = 1
                    stack.append(j)
        if count > best:
            best, best_box = count, (x0, y0, x1 + 1, y1 + 1)
    if best_box is None:
        return None
    sx, sy = gray.width / w, gray.height / h  # back at full size
    x0, y0, x1, y1 = best_box
    region = (max(0, int((x0 - 1) * sx)), max(0, int((y0 - 1) * sy)),
              min(gray.width, int((x1 + 1) * sx) + 1), min(gray.height, int((y1 + 1) * sy) + 1))
    inner = gray.crop(region).point(lambda v: 255 if v >= threshold else 0).getbbox()
    if inner is None:
        return None
    return (region[0] + inner[0], region[1] + inner[1], region[0] + inner[2], region[1] + inner[3])


def _finders_below(gray: Image.Image, threshold: int, span: float = MIN_SPAN, fill: bool = False,
                   least: float = 0.0) -> bool:
    """Whether the pixels darker than `threshold` hold a QR code spanning at least `span` of the picture's
    shorter side, and at least `least` pixels. With `fill` the picture is the code's light box, so the code
    must also span MIN_SPAN of its longer side: a sign-up sheet with a heading over its code passes, a
    half-page panel of details with a code under them does not."""
    dark = gray.point(lambda v: 255 if v < threshold else 0)  # dark pixels become 255
    box = dark.getbbox()
    if box is None:
        return False
    need_w = need_h = max(21, least, span * min(gray.size))
    if fill:
        need_w, need_h = max(need_w, MIN_SPAN * gray.width), max(need_h, MIN_SPAN * gray.height)

    def big(b: tuple[int, int, int, int]) -> bool:
        return b[2] - b[0] >= need_w and b[3] - b[1] >= need_h

    if not big(box):  # too small for a QR code picture
        return False
    data = dark.tobytes()
    boxes = [box]
    main = _main_block(data, dark.width, box, max(3, dark.height // 50))
    if main != box and big(main):
        boxes.append(main)  # a heading, caption or status bar beside the code moves the corners
    for b in boxes:
        if sum(1 for corner in ("tl", "tr", "bl") if _finder_at(data, dark.width, dark.height, b, corner)) >= 2:
            return True
    return False


def _main_block(data: bytes, width: int, box: tuple[int, int, int, int], gap: int) -> tuple[int, int, int, int]:
    """The tallest band of rows with dark pixels (bands are split by `gap` blank rows), narrowed to its widest
    band of columns: the code itself when text sits above, below or beside it."""
    x0, y0, x1, y1 = box
    rows = [any(data[y * width + x0 : y * width + x1]) for y in range(y0, y1)]
    ya, yb = _longest_run(rows, gap)
    cols = [any(data[y * width + x] for y in range(y0 + ya, y0 + yb)) for x in range(x0, x1)]
    xa, xb = _longest_run(cols, gap)
    return x0 + xa, y0 + ya, x0 + xb, y0 + yb


def _longest_run(marks: list[bool], gap: int) -> tuple[int, int]:
    """The longest stretch from a marked index to a marked index with no `gap` unmarked ones in between."""
    best, start, last, blank = (0, len(marks)), None, None, 0
    best_len = -1
    for i, m in enumerate(marks + [False] * (gap + 1)):
        if m:
            if start is None:
                start = i
            last, blank = i, 0
        elif start is not None:
            blank += 1
            if blank >= gap:
                if last + 1 - start > best_len:
                    best, best_len = (start, last + 1), last + 1 - start
                start, blank = None, 0
    return best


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
