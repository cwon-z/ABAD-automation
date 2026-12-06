"""Comparing two decks: pictures are paired by place and compared by position, size and content."""

import hashlib
import io
import random

import pytest
from PIL import Image, ImageDraw
from pptx import Presentation

from abad.compare import (
    MAX_HASH_DISTANCE,
    PictureInfo,
    changed_cells,
    compare_decks,
    content_difference,
    hash_distance,
    picture_cells,
)

SLIDE_W, SLIDE_H = 12192000, 6858000
FULL = (0, 0, SLIDE_W, SLIDE_H)
QR_BOX = (9301277, 2776576, 2194560, 2194560)  # 2.4 in square, as on a 광고 slide
INCH = 914400


def poster(seed: int, size: tuple[int, int] = (1600, 900)) -> Image.Image:
    """An invented poster: a coloured background with a few blocks, different for every seed."""
    rng = random.Random(seed)
    im = Image.new("RGB", size, tuple(rng.randrange(256) for _ in range(3)))
    draw = ImageDraw.Draw(im)
    w, h = size
    for _ in range(6):
        x, y = rng.randrange(w), rng.randrange(h)
        draw.rectangle([x, y, x + rng.randrange(w // 8, w // 2), y + rng.randrange(h // 8, h // 2)],
                       fill=tuple(rng.randrange(256) for _ in range(3)))
    return im


def qr(seed: int, size: int = 330, modules: int = 25, quiet: int = 4) -> Image.Image:
    """A QR-code-like symbol: finder patterns in three corners, timing patterns and random data
    modules, in a white margin (quiet zone) `quiet` modules wide."""
    rng = random.Random(seed)
    n = modules
    dark = [[rng.random() < 0.5 for _ in range(n)] for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # 7 × 7 finder patterns, each with a light border
        for r in range(max(r0 - 1, 0), min(r0 + 8, n)):
            for c in range(max(c0 - 1, 0), min(c0 + 8, n)):
                dark[r][c] = max(abs(r - r0 - 3), abs(c - c0 - 3)) in (0, 1, 3)
    for k in range(8, n - 8):  # timing patterns between them
        dark[6][k] = dark[k][6] = k % 2 == 0
    im = Image.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(im)
    step = size / (n + 2 * quiet)
    for r in range(n):
        for c in range(n):
            if dark[r][c]:
                x, y = (c + quiet) * step, (r + quiet) * step
                draw.rectangle([x, y, x + step - 1, y + step - 1], fill="black")
    return im


def framed_qr(seed: int, framing: str) -> Image.Image:
    """A QR code in an 8-module white margin, or 70% as wide as a white card with a caption under it."""
    if framing == "margin":
        return qr(seed, 600, quiet=8)
    im = Image.new("RGB", (800, 800), "white")
    im.paste(qr(seed, 560), (120, 50))
    ImageDraw.Draw(im).rectangle([160, 690, 640, 740], fill=(40, 40, 40))  # the caption
    return im


def encoded(image: Image.Image, fmt: str = "PNG", quality: int = 80) -> bytes:
    buf = io.BytesIO()
    if fmt == "JPEG":
        image.convert("RGB").save(buf, "JPEG", quality=quality)
    else:
        image.save(buf, fmt)
    return buf.getvalue()


def info(blob: bytes) -> PictureInfo:
    """A picture as compare_decks reads it, in the place of a 광고 QR code."""
    return PictureInfo("QR", QR_BOX, hashlib.sha256(blob).hexdigest(), picture_cells(blob))


def deck(path, slides):
    """A deck with one blank slide per entry; each entry lists (image, box, format) per picture."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
    for pictures in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for image, box, fmt in pictures:
            slide.shapes.add_picture(io.BytesIO(encoded(image, fmt)), *box)
    prs.save(str(path))
    return path


def test_the_same_pictures_saved_again_still_match(tmp_path):
    a = deck(tmp_path / "a.pptx", [[(poster(1), FULL, "PNG")], [(poster(2), FULL, "PNG"), (qr(1), QR_BOX, "PNG")]])
    smaller = poster(1).resize((1120, 630), Image.Resampling.LANCZOS)  # resized and saved as JPEG
    b = deck(tmp_path / "b.pptx", [[(smaller, FULL, "JPEG")], [(poster(2), FULL, "JPEG"), (qr(1), QR_BOX, "JPEG")]])
    cmp = compare_decks(a, b)
    assert cmp.pictures == [] and cmp.same
    assert "pictures: 0 difference(s)" in cmp.lines()


def test_another_poster_or_qr_code_is_reported(tmp_path):
    a = deck(tmp_path / "a.pptx", [[(poster(1), FULL, "PNG")], [(poster(2), FULL, "PNG"), (qr(1), QR_BOX, "PNG")]])
    b = deck(tmp_path / "b.pptx", [[(poster(3), FULL, "PNG")], [(poster(2), FULL, "PNG"), (qr(2), QR_BOX, "PNG")]])
    cmp = compare_decks(a, b)
    assert [p.split(":")[0] for p in cmp.pictures] == ["slide 1", "slide 2"], cmp.pictures
    assert all("a different image" in p for p in cmp.pictures)
    assert cmp.pictures[1].count("a different image") == 1  # only the QR code on slide 2
    assert "pictures: 2 difference(s)" in cmp.lines() and not cmp.same


def test_pictures_are_paired_by_place_not_by_the_order_they_were_added(tmp_path):
    a = deck(tmp_path / "a.pptx", [[(poster(2), FULL, "PNG"), (qr(1), QR_BOX, "PNG")]])
    b = deck(tmp_path / "b.pptx", [[(qr(1), QR_BOX, "PNG"), (poster(2), FULL, "PNG")]])
    assert compare_decks(a, b).pictures == []


def test_a_moved_or_resized_picture_is_reported(tmp_path):
    x, y, w, h = QR_BOX
    a = deck(tmp_path / "a.pptx", [[(qr(1), QR_BOX, "PNG")], [(qr(1), QR_BOX, "PNG")], [(poster(1), FULL, "PNG")]])
    nudged = (x + INCH // 20, y, w, h)  # 0.05 in: within the tolerance
    moved = (x - 5 * INCH, y, w, h)
    letterboxed = (INCH * 4 // 3, 0, SLIDE_W - INCH * 8 // 3, SLIDE_H)
    b = deck(tmp_path / "b.pptx", [[(qr(1), nudged, "PNG")], [(qr(1), moved, "PNG")],
                                   [(poster(1), letterboxed, "PNG")]])
    cmp = compare_decks(a, b)
    assert [p.split(":")[0] for p in cmp.pictures] == ["slide 2", "slide 3"], cmp.pictures
    assert "2.40×2.40 in at (10.17, 3.04) vs 2.40×2.40 in at (5.17, 3.04)" in cmp.pictures[0]
    assert "a different image" not in " ".join(cmp.pictures)


def test_a_missing_or_extra_picture_is_reported(tmp_path):
    a = deck(tmp_path / "a.pptx", [[(poster(2), FULL, "PNG"), (qr(1), QR_BOX, "PNG")]])
    b = deck(tmp_path / "b.pptx", [[(poster(2), FULL, "PNG")]])
    cmp = compare_decks(a, b)
    assert len(cmp.pictures) == 1 and cmp.pictures[0].startswith("slide 1: 2 vs 1 picture(s)")


def test_plain_pictures_of_different_brightness_differ(tmp_path):
    white, black = Image.new("RGB", (160, 90), (250, 250, 250)), Image.new("RGB", (160, 90), (5, 5, 5))
    cmp = compare_decks(deck(tmp_path / "a.pptx", [[(white, FULL, "PNG")]]),
                        deck(tmp_path / "b.pptx", [[(black, FULL, "PNG")]]))
    assert len(cmp.pictures) == 1 and "mean grey" in cmp.pictures[0]


@pytest.mark.parametrize("framing", ["margin", "card"])
def test_another_qr_code_in_a_wide_margin_or_on_a_card_is_reported(framing):
    a, b = info(encoded(framed_qr(1, framing))), info(encoded(framed_qr(2, framing)))
    # The white lifts the mean, so most cells are darker than it in both codes: the hash alone misses it.
    assert hash_distance(a.cells, b.cells) <= MAX_HASH_DISTANCE
    assert "cells differ by over 32 grey levels" in content_difference(a, b)


@pytest.mark.parametrize("framing", ["margin", "card"])
def test_the_same_qr_code_resized_and_saved_as_jpeg_still_matches(framing):
    code = framed_qr(1, framing)
    for scale, quality in ((1, 85), (0.5, 60), (0.25, 40)):
        smaller = code.resize((int(code.width * scale), int(code.height * scale)), Image.Resampling.LANCZOS)
        assert content_difference(info(encoded(code)), info(encoded(smaller, "JPEG", quality))) == ""


@pytest.mark.parametrize("mode,fmt,step", [("I;16", "PNG", 257), ("I", "TIFF", 257), ("F", "TIFF", 257),
                                           ("I", "TIFF", 1)])
def test_a_picture_with_more_than_8_bits_of_grey_matches_its_8_bit_copy(mode, fmt, step):
    """16-bit grey is scaled to 8 bits, not clipped at 255; 8-bit values in a wider mode stay as they are."""
    deep, flat = Image.new(mode, (256, 64)), Image.new("L", (256, 64))
    deep.putdata([x * step for _ in range(64) for x in range(256)])  # a dark-to-light gradient
    flat.putdata([x for _ in range(64) for x in range(256)])
    a, b = info(encoded(deep, fmt)), info(encoded(flat))
    assert content_difference(a, b) == "" and max(abs(x - y) for x, y in zip(a.cells, b.cells)) <= 1


def test_noise_on_a_plain_picture_does_not_count():
    plain = Image.new("L", (200, 120), 128)
    rng = random.Random(3)
    noisy = Image.new("L", (200, 120))
    noisy.putdata([128 + rng.choice((-3, -1, 0, 1, 3)) for _ in range(200 * 120)])
    a, b = picture_cells(encoded(plain)), picture_cells(encoded(noisy))
    assert hash_distance(a, b) == 0 and changed_cells(a, b) == 0


def test_transparent_parts_are_compared_as_shown_on_the_black_slide():
    logo = Image.new("RGBA", (300, 300), (255, 255, 255, 0))  # transparent white around…
    ImageDraw.Draw(logo).ellipse([60, 60, 240, 240], fill=(255, 220, 0, 255))  # …a yellow disc
    shown = Image.new("RGB", (300, 300), "black")
    shown.paste(logo, mask=logo)
    a, b = picture_cells(encoded(logo)), picture_cells(encoded(shown, "JPEG"))
    assert hash_distance(a, b) == 0 and changed_cells(a, b) == 0 and abs(sum(a) - sum(b)) / len(a) < 4


def test_a_picture_that_cannot_be_read_is_compared_by_its_bytes():
    assert picture_cells(b"not a picture") == b""
    one = PictureInfo("logo.emf", FULL, digest="1" * 64)
    assert content_difference(one, PictureInfo("logo.emf", FULL, digest="1" * 64)) == ""
    assert "different file" in content_difference(one, PictureInfo("logo.emf", FULL, digest="2" * 64))
