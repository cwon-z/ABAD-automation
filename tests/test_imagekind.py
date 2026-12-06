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


# -- a code on a frame or card, a heading above it, a small code on a light poster ------------------------
def _letters(draw, left, top, right, height, fill, gap=20, width=70):
    """A line of 'letters': blocks across the width, like a heading."""
    for x in range(left, right - width, width + gap):
        draw.rectangle([x, top, x + width, top + height], fill=fill)


@pytest.mark.parametrize("ground,lettering", [
    ((220, 240, 255), (255, 255, 255)),  # pale blue, white title
    ((220, 240, 255), (255, 120, 60)),  # pale blue, orange title
    ((255, 214, 0), (255, 255, 255)),  # yellow, white title
    ((190, 240, 220), (255, 255, 255)),  # mint, white title
])
def test_a_small_qr_code_printed_on_a_light_poster_does_not_make_it_a_qr_code(tmp_path, ground, lettering):
    """On a light poster with light lettering the printed code is the only dark thing: still a poster."""
    w, h = 1080, 1350
    poster = Image.new("RGB", (w, h), ground)
    draw = ImageDraw.Draw(poster)
    draw.ellipse([15, 220, 490, 695], fill=(235, 195, 250))
    _letters(draw, 86, 94, 900, 100, lettering)
    _letters(draw, 86, 214, 800, 100, lettering)
    _letters(draw, 86, 540, 700, 50, (255, 120, 60), width=40)
    poster.paste(qr_image(216, seed=12, quiet=2), (w - 216 - 75, h - 216 - 81))
    assert picture_kind(_saved(tmp_path, poster)) != "qr"


@pytest.mark.parametrize("colour", [(0, 128, 128), (200, 30, 30), (20, 30, 90), (255, 214, 0)])
def test_a_qr_code_on_a_coloured_frame_is_recognised(tmp_path, colour):
    code = qr_image(600, seed=14, quiet=2)
    framed = Image.new("RGB", (720, 720), colour)
    framed.paste(code, (60, 60))
    assert picture_kind(_saved(tmp_path, framed)) == "qr"


@pytest.mark.parametrize("ground", [(0, 128, 128), (200, 30, 30), (20, 30, 90)])
def test_a_qr_code_in_a_white_box_on_a_coloured_card_is_recognised(tmp_path, ground):
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _letters(draw, 140, 90, 960, 100, "white", gap=40, width=95)  # the card's title
    draw.rectangle([210, 230, 870, 890], fill="white")
    card.paste(qr_image(600, seed=15, quiet=2), (240, 260))
    assert picture_kind(_saved(tmp_path, card)) == "qr"


def test_a_square_card_with_a_white_panel_of_text_is_not_a_qr_code(tmp_path):
    card = Image.new("RGB", (1080, 1080), (0, 128, 128))
    draw = ImageDraw.Draw(card)
    draw.rectangle([150, 150, 930, 930], fill="white")
    rng = random.Random(5)
    for top in range(200, 880, 60):
        x = 200
        while x < 860:
            word = rng.randrange(40, 140)
            draw.rectangle([x, top, min(x + word, 880), top + 30], fill="black")
            x += word + rng.randrange(15, 35)
    assert picture_kind(_saved(tmp_path, card)) != "qr"


@pytest.mark.parametrize("heading,below", [(True, True), (True, False), (False, True)])
def test_a_qr_card_with_a_heading_or_a_line_under_the_code_is_recognised(tmp_path, heading, below):
    card = Image.new("RGB", (1080, 1350), "white")
    draw = ImageDraw.Draw(card)
    if heading:
        _letters(draw, 150, 120, 930, 72, (20, 20, 20))
    card.paste(qr_image(648, seed=16, quiet=1), (216, 270))
    if below:
        _letters(draw, 280, 960, 800, 56, (20, 20, 20), width=50)
    assert picture_kind(_saved(tmp_path, card)) == "qr"


def test_a_phone_screenshot_of_a_qr_code_is_recognised(tmp_path):
    screen = Image.new("RGB", (1170, 2532), "white")
    draw = ImageDraw.Draw(screen)
    _letters(draw, 60, 40, 200, 48, "black", width=30, gap=8)  # the clock
    draw.rectangle([1010, 55, 1110, 95], outline="black", width=4)  # the battery
    _letters(draw, 60, 200, 300, 48, (0, 100, 255), width=40)  # "< back"
    _letters(draw, 60, 400, 700, 80, "black")  # the page's title
    screen.paste(qr_image(800, seed=17, quiet=2), (185, 800))
    _letters(draw, 60, 1800, 1000, 48, (90, 90, 90), width=40)  # "scan with the camera"
    assert picture_kind(_saved(tmp_path, screen)) == "qr"


# -- a sign-up code in a square poster's white details panel ---------------------------------------------
def _panel_poster(ground, panel, code, at, lines, title_right=520):
    """A square poster: a title on its coloured part, and a white panel holding lines of details and a code."""
    poster = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(poster)
    _letters(draw, 40, 60, title_right, 100, "white")
    x0, y0, x1, y1 = panel
    draw.rectangle(panel, fill="white")
    for k in range(lines):
        top = y0 + 40 + 60 * k
        right = x1 - 40 if top + 34 < at[1] - 20 else at[0] - 30  # lines beside the code stop short of it
        _letters(draw, x0 + 40, top, right, 34, (30, 30, 30), width=50)
    poster.paste(qr_image(code, seed=21, quiet=1), at)
    return poster


@pytest.mark.parametrize("ground,panel,code,at,lines", [
    ((0, 90, 160), (540, 0, 1080, 1080), 356, (684, 684), 4),  # a white right half, the code under the lines
    ((0, 128, 128), (40, 520, 1040, 1060), 356, (644, 664), 4),  # a white lower half, the code at its right
    ((200, 30, 30), (86, 216, 994, 1026), 378, (586, 618), 5),  # a white panel under the title
    ((40, 40, 40), (86, 216, 994, 1026), 378, (586, 618), 5),  # the same on a dark grey poster
])
def test_a_square_poster_whose_white_panel_holds_details_and_a_code_stays_a_poster(tmp_path, ground, panel, code,
                                                                                   at, lines):
    """The panel is not the code's quiet zone: the code fills only part of it, beside or under the details."""
    assert picture_kind(_saved(tmp_path, _panel_poster(ground, panel, code, at, lines))) != "qr"


@pytest.mark.parametrize("ground", [(0, 128, 128), (200, 30, 30), (20, 30, 90)])
def test_a_qr_code_in_a_white_box_with_a_line_under_it_is_recognised(tmp_path, ground):
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _letters(draw, 140, 60, 960, 90, "white", gap=40, width=95)  # the card's title
    draw.rectangle([210, 190, 870, 960], fill="white")
    card.paste(qr_image(600, seed=22, quiet=2), (240, 210))
    _letters(draw, 300, 860, 800, 50, (30, 30, 30), width=50)  # "scan to sign up" under the code, in the box
    assert picture_kind(_saved(tmp_path, card)) == "qr"
