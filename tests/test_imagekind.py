"""abad.imagekind: telling a QR code from a poster by its pixels. Every picture here is drawn by the test."""

import io
import random

import pytest
from conftest import poster_image, qr_image
from PIL import Image, ImageDraw

from abad.imagekind import has_finder_patterns, picture_kind


def _saved(tmp_path, im, name="x.png", **kw):
    path = tmp_path / name
    im.save(path, **kw)
    return path


def _on_card(code: Image.Image, width: int, frac: float) -> Image.Image:
    """A QR code `frac` of a white card's width, with a dark caption bar under it."""
    side = int(width * frac)
    card = Image.new("RGB", (width, width + width // 4), "white")
    card.paste(code.resize((side, side)), ((width - side) // 2, width // 20))
    bar_top = width // 20 + side + width // 30
    ImageDraw.Draw(card).rectangle([(width - side) // 2 + side // 5, bar_top, (width + side) // 2 - side // 5,
                                    bar_top + width // 25], fill=(40, 40, 40))
    return card


@pytest.mark.parametrize("make,name,kw", [
    (lambda: qr_image(330), "small.png", {}),
    (lambda: qr_image(120, seed=2, quiet=2), "tiny.png", {}),
    (lambda: qr_image(900, seed=3, quiet=10), "big margin.png", {}),
    (lambda: qr_image(600, seed=4, modules=37), "denser.png", {}),
    (lambda: qr_image(400, seed=5, dark=(20, 30, 90)), "navy.png", {}),
    (lambda: qr_image(500, seed=6).convert("L"), "grey.png", {}),
    (lambda: qr_image(500, seed=7).convert("P", palette=Image.Palette.ADAPTIVE, colors=2), "palette.png", {}),
    (lambda: qr_image(600, seed=8), "photo.jpg", {"quality": 40}),
    (lambda: qr_image(600, seed=9).rotate(90), "turned.png", {}),
    (lambda: _on_card(qr_image(600, seed=10), 800, 0.7), "card.png", {}),
])
def test_qr_codes_are_recognised(tmp_path, make, name, kw):
    assert picture_kind(_saved(tmp_path, make(), name, **kw)) == "qr"


def test_a_qr_code_on_a_transparent_background_is_recognised(tmp_path):
    code = qr_image(400, seed=11)
    rgba = Image.new("RGBA", code.size, (0, 0, 0, 0))
    rgba.paste((0, 0, 0, 255), mask=code.convert("L").point(lambda v: 255 if v < 128 else 0))
    assert picture_kind(_saved(tmp_path, rgba)) == "qr"


@pytest.mark.parametrize("size", [(1080, 1080), (1080, 1350), (1600, 900), (300, 300)])
def test_posters_are_pictures(tmp_path, size):
    assert picture_kind(_saved(tmp_path, poster_image(size, seed=sum(size)))) == "picture"


def test_a_poster_with_a_qr_code_printed_on_it_is_a_poster(tmp_path):
    poster = poster_image((1080, 1350), seed=4)
    poster.paste(qr_image(200, seed=12), (820, 1100))
    assert picture_kind(_saved(tmp_path, poster)) == "picture"


@pytest.mark.parametrize("seed", range(12))
def test_noise_and_plain_pictures_are_not_taken_for_qr_codes(tmp_path, seed):
    rng = random.Random(seed)
    w, h = rng.choice([(400, 400), (600, 600), (800, 500)])
    cell = rng.choice([4, 8, 13, 20])
    noise = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(noise)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if rng.random() < 0.5:
                draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=rng.choice([0, 60, 120]))
    assert picture_kind(_saved(tmp_path, noise)) is None
    assert not has_finder_patterns(noise)


@pytest.mark.parametrize("im", [
    Image.new("RGB", (500, 500), "white"),
    Image.new("RGB", (500, 500), "black"),
    Image.new("RGB", (10, 10), "white"),
])
def test_plain_pictures_say_nothing(tmp_path, im):
    assert picture_kind(_saved(tmp_path, im)) is None


def test_text_lines_are_not_a_qr_code(tmp_path):
    page = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(page)
    rng = random.Random(3)
    for top in range(40, 560, 48):
        x = 40
        while x < 740:
            word = rng.randrange(30, 120)
            draw.rectangle([x, top, min(x + word, 760), top + 24], fill="black")
            x += word + rng.randrange(12, 30)
    assert picture_kind(_saved(tmp_path, page)) is None


def test_a_file_that_is_not_a_picture_says_nothing(tmp_path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"not really a picture" * 10)
    assert picture_kind(path) is None
    assert picture_kind(tmp_path / "missing.png") is None


def test_a_jpeg_is_read_at_a_reduced_size(tmp_path):
    buf = io.BytesIO()
    qr_image(2400, seed=13).save(buf, "JPEG", quality=85)
    path = tmp_path / "large.jpg"
    path.write_bytes(buf.getvalue())
    assert picture_kind(path) == "qr"
