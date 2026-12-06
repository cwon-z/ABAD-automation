"""Compare two decks slide by slide: text, font sizes, notes and pictures.

    python -m abad compare reference.pptx built.pptx

Useful to check a built deck against a hand-made (or previously approved) one. The pictures on a
slide are paired by where they sit, then compared by position, size and content. Content is read
from a 16 × 16 grey thumbnail: which cells are lighter or darker than the picture's mean (an average
hash), how far each cell sits from that mean, and the mean itself. The same picture saved again (JPEG
or PNG, recompressed, resized) still matches; another poster or QR code does not, even one in a wide
white margin or on a light card. A small edit inside a picture, such as one changed date or another
QR code under half the picture's width, may not show.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.picture import Picture

EMU_PER_IN = 914400
HASH_SIDE = 16  # the average hash has 16 × 16 cells
HASH_MARGIN = 6  # grey levels: a cell this close to its picture's mean can't flip the comparison
MAX_HASH_DISTANCE = 10  # cells (of 256) on opposite sides of the mean before two pictures differ
CELL_MARGIN = 32  # grey levels a cell may shift relative to its picture's mean (saving again shifts it less)
MAX_CHANGED_CELLS = 8  # cells (of 256) shifted further than CELL_MARGIN before two pictures differ
MAX_MEAN_DIFFERENCE = 32  # grey levels: the hash alone can't tell a plain light picture from a dark one
BOX_TOLERANCE = 91440  # EMU (0.1 in) a picture may move or change size before it counts


@dataclass
class PictureInfo:
    label: str  # the picture's description, else its shape name
    box: tuple[int, int, int, int]  # left, top, width, height (EMU)
    digest: str = ""  # sha256 of the embedded file
    cells: bytes = b""  # HASH_SIDE² grey levels of the picture on the black slide; empty if unreadable


@dataclass
class SlideInfo:
    text: list[str] = field(default_factory=list)  # one entry per paragraph, line breaks as " / "
    sizes: list[float] = field(default_factory=list)  # font size of every run, in pt
    notes: str = ""
    pictures: list[PictureInfo] = field(default_factory=list)


@dataclass
class Comparison:
    slides: tuple[int, int]
    text: list[str] = field(default_factory=list)
    sizes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    pictures: list[str] = field(default_factory=list)

    @property
    def same(self) -> bool:
        return self.slides[0] == self.slides[1] and not (self.text or self.sizes or self.notes or self.pictures)

    def lines(self) -> list[str]:
        out = [f"slides: {self.slides[0]} vs {self.slides[1]}"]
        for title, items in (("text", self.text), ("font sizes", self.sizes), ("notes", self.notes),
                             ("pictures", self.pictures)):
            out.append(f"{title}: {len(items)} difference(s)")
            out.extend(f"  {x}" for x in items)
        return out


# -- pictures ------------------------------------------------------------------------------------
def picture_cells(blob: bytes) -> bytes:
    """The picture as HASH_SIDE × HASH_SIDE grey levels, drawn on black like the slide behind it.

    Empty if the file is not a picture Pillow can read (EMF, SVG, a broken file).
    """
    try:
        with Image.open(io.BytesIO(blob)) as im:
            rgba = _eight_bit(ImageOps.exif_transpose(im)).convert("RGBA")
        flat = Image.alpha_composite(Image.new("RGBA", rgba.size, (0, 0, 0, 255)), rgba)
        return flat.convert("L").resize((HASH_SIDE, HASH_SIDE), Image.Resampling.BOX).tobytes()
    except Exception:  # noqa: BLE001 - such a picture is compared by its bytes only
        return b""


def _eight_bit(im: Image.Image) -> Image.Image:
    """16-bit grey (a 16-bit PNG or TIFF) scaled to 8 bits, as .convert() would clip it at 255 and turn
    all but the darkest greys white. 32-bit grey ("I", "F") is scaled only if it goes past 255."""
    if im.mode.startswith("I;16") or (im.mode in ("I", "F") and im.getextrema()[1] > 255):
        return im.convert("I").point(lambda v: v / 256)
    return im


def hash_distance(a: bytes, b: bytes) -> int:
    """Cells that are lighter than the mean in one picture and darker in the other (average hash).

    A cell within HASH_MARGIN of the mean in both pictures doesn't count, so the small changes from
    saving a picture again can't flip it.
    """
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    return sum(
        1 for x, y in zip(a, b)
        if (x > mean_a) != (y > mean_b) and max(abs(x - mean_a), abs(y - mean_b)) > HASH_MARGIN
    )


def changed_cells(a: bytes, b: bytes) -> int:
    """Cells whose grey level, measured from the picture's mean, differs by more than CELL_MARGIN.

    The average hash misses another QR code in a wide white margin or on a light card: the white lifts
    the mean, so most of the code's cells are darker than it in both pictures, however they differ.
    """
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    return sum(1 for x, y in zip(a, b) if abs((x - mean_a) - (y - mean_b)) > CELL_MARGIN)


def content_difference(a: PictureInfo, b: PictureInfo) -> str:
    """Why two pictures show different images, or "" if they show the same one."""
    if a.digest == b.digest:
        return ""
    if not a.cells or not b.cells:
        return "a different file (not a bitmap that can be compared)"
    distance = hash_distance(a.cells, b.cells)
    if distance > MAX_HASH_DISTANCE:
        return f"a different image ({distance} of {len(a.cells)} hash cells differ)"
    changed = changed_cells(a.cells, b.cells)
    if changed > MAX_CHANGED_CELLS:
        return f"a different image ({changed} of {len(a.cells)} cells differ by over {CELL_MARGIN} grey levels)"
    mean_a, mean_b = sum(a.cells) / len(a.cells), sum(b.cells) / len(b.cells)
    if abs(mean_a - mean_b) > MAX_MEAN_DIFFERENCE:
        return f"a different image (mean grey {mean_a:.0f} vs {mean_b:.0f})"
    return ""


def _where(box: tuple[int, int, int, int]) -> str:
    x, y, w, h = (v / EMU_PER_IN for v in box)
    return f"{w:.2f}×{h:.2f} in at ({x:.2f}, {y:.2f})"


def _pairs(xs: list[PictureInfo], ys: list[PictureInfo]) -> list[tuple[PictureInfo, PictureInfo]]:
    """Pairs each picture with the nearest unpaired one on the other slide (by position and size),
    so the order the pictures were added in doesn't matter."""
    options = sorted((sum(abs(p - q) for p, q in zip(x.box, y.box)), i, j)
                     for i, x in enumerate(xs) for j, y in enumerate(ys))
    used_x: set[int] = set()
    used_y: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _, i, j in options:
        if i not in used_x and j not in used_y:
            used_x.add(i)
            used_y.add(j)
            pairs.append((i, j))
    return [(xs[i], ys[j]) for i, j in sorted(pairs)]


def picture_differences(xs: list[PictureInfo], ys: list[PictureInfo], box_tolerance: int = BOX_TOLERANCE) -> str:
    """What differs between the pictures of two slides ("" if nothing)."""
    if len(xs) != len(ys):
        return f"{len(xs)} vs {len(ys)} picture(s): {[p.label for p in xs]} vs {[p.label for p in ys]}"
    problems = []
    for a, b in _pairs(xs, ys):
        name = repr(a.label) if a.label == b.label else f"{a.label!r} vs {b.label!r}"
        why = content_difference(a, b)
        if why:
            problems.append(f"{name}: {why}")
        if any(abs(p - q) > box_tolerance for p, q in zip(a.box, b.box)):
            problems.append(f"{name}: {_where(a.box)} vs {_where(b.box)}")
    return "; ".join(problems)


# -- decks ---------------------------------------------------------------------------------------
def _picture(shape: Picture, cache: dict[str, bytes]) -> PictureInfo:
    """Where a picture sits and what it shows; cache holds the cells of pictures already read."""
    c_nv_pr = shape._element.nvPicPr.cNvPr
    info = PictureInfo(label=c_nv_pr.get("descr", "") or c_nv_pr.get("name", ""),
                       box=(shape.left or 0, shape.top or 0, shape.width or 0, shape.height or 0))
    try:
        blob = shape.image.blob
    except (AttributeError, KeyError, ValueError):  # a linked picture: no file in the deck to compare
        return info
    info.digest = hashlib.sha256(blob).hexdigest()
    if info.digest not in cache:  # e.g. the 광고 background, on every 광고 slide
        cache[info.digest] = picture_cells(blob)
    info.cells = cache[info.digest]
    return info


def read_slides(path: Path) -> list[SlideInfo]:
    slides = []
    cells: dict[str, bytes] = {}
    for slide in Presentation(str(path)).slides:
        info = SlideInfo()
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                info.pictures.append(_picture(shape, cells))
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                if para.text.strip():
                    info.text.append(para.text.replace("\x0b", " / "))
                info.sizes.extend(run.font.size.pt for run in para.runs if run.font.size is not None)
        if slide.has_notes_slide:
            info.notes = slide.notes_slide.notes_text_frame.text
        slides.append(info)
    return slides


def compare_decks(
    expected: Path, actual: Path, size_tolerance: float = 0.5, box_tolerance: int = BOX_TOLERANCE
) -> Comparison:
    a, b = read_slides(expected), read_slides(actual)
    result = Comparison(slides=(len(a), len(b)))
    for i, (x, y) in enumerate(zip(a, b), 1):
        if x.text != y.text:
            result.text.append(f"slide {i}: {x.text} vs {y.text}")
        if len(x.sizes) != len(y.sizes) or any(abs(p - q) > size_tolerance for p, q in zip(x.sizes, y.sizes)):
            result.sizes.append(f"slide {i}: {sorted(set(x.sizes))} vs {sorted(set(y.sizes))}")
        if x.notes.strip() != y.notes.strip():
            result.notes.append(f"slide {i}: {x.notes.strip()[:80]!r} vs {y.notes.strip()[:80]!r}")
        pictures = picture_differences(x.pictures, y.pictures, box_tolerance)
        if pictures:
            result.pictures.append(f"slide {i}: {pictures}")
    return result


__all__ = [
    "Comparison",
    "PictureInfo",
    "changed_cells",
    "compare_decks",
    "hash_distance",
    "picture_cells",
    "read_slides",
]
