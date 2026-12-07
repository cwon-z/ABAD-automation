"""abad.imagekind: telling a QR code from a poster by its pixels. Every picture here is drawn by the test."""

import io
import math
import random

import pytest
from conftest import make_attachment, poster_image, qr_image
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from abad.ads import AdImageLayout, build_ads
from abad.config import ASSETS_DIR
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


# -- a sign-up card with a smaller code: in a white box, under a header band or inside a frame -------------------
# The size rule leaves these codes alone (they fill too little of their box or of the card): the card's layout and
# its plain ground decide.
def _font(size):
    return ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Pretendard-Bold.otf"), size)


def _say(draw, top, text, size, fill, left=None, middle=540):
    """A line of text centred on `middle` (the card's middle), or set flush left at `left`."""
    if left is None:
        draw.text((middle, top), text, font=_font(size), fill=fill, anchor="ma")
    else:
        draw.text((left, top), text, font=_font(size), fill=fill)


def _code_size(share):
    """The qr_image size (two modules of margin) whose dark code is `share` of a 1080 card's side."""
    return round(share * 1080 * 29 / 25)


def _box_card(ground, share, lines_under=1, seed=41, title="white", second=None):
    """A title on a coloured ground (in `title`'s colour, its second word in `second`'s), and a white box holding a
    heading, the code and a line or two under it."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    if second:
        _two_tone(draw, 60, "청년부 ", "겨울수련회", 92, title, second)
    else:
        _say(draw, 60, "청년부 겨울수련회", 92, title)
    draw.rounded_rectangle([220, 190, 860, 190 + code + 190 + 60 * lines_under], radius=40, fill="white")
    _say(draw, 230, "참가 신청", 64, (25, 25, 25))
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, 320))
    for k, line in enumerate(["QR코드를 스캔해 주세요", "마감 12월 10일(주일)"][:lines_under]):
        _say(draw, 340 + code + 60 * k, line, 38, (60, 60, 60))
    return card


def _header_card(share, footer=False, seed=42):
    """A navy header band holding the title, and a white body holding the code and two lines under it; with
    `footer`, the second line is in a navy band at the bottom instead, and the body is 1.6 times as wide as tall."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), "white")
    draw = ImageDraw.Draw(card)
    draw.rectangle([0, 0, 1079, 260], fill=(30, 50, 120))
    _say(draw, 70, "청년부 겨울수련회", 90, "white")
    _say(draw, 175, "참가 신청 안내", 48, (230, 230, 230))
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, 300))
    _say(draw, 320 + code, "QR코드를 스캔해 신청해 주세요", 40, (40, 40, 40))
    if footer:
        draw.rectangle([0, 930, 1079, 1079], fill=(30, 50, 120))
        _say(draw, 975, "마감 12월 10일(주일)", 48, "white")
    else:
        _say(draw, 380 + code, "마감 12월 10일(주일)", 40, (40, 40, 40))
    return card


def _scan_me_card(seed=43):
    """A title on red, a white box half the card wide holding the code and SCAN ME, and a date under the box."""
    card = Image.new("RGB", (1080, 1080), (200, 30, 60))
    draw = ImageDraw.Draw(card)
    _say(draw, 76, "수련회 신청", 108, "white")
    draw.rounded_rectangle([270, 259, 810, 864], radius=30, fill="white")
    card.paste(qr_image(378, seed=seed, quiet=2), (540 - 378 // 2, 259 + (540 - 378) // 2))  # dark code: 0.30
    _say(draw, 788, "SCAN ME", 43, (20, 20, 20))
    _say(draw, 889, "12월 10일까지", 54, "white")
    return card


def _framed_card(share, frame=80, seed=44):
    """A white card inside a purple frame: a heading, the code and a line under it."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), (100, 50, 160))
    draw = ImageDraw.Draw(card)
    draw.rectangle([frame, frame, 1079 - frame, 1079 - frame], fill="white")
    _say(draw, frame + 65, "겨울수련회 참가 신청", 64, (20, 20, 20))
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, frame + 170))
    _say(draw, frame + 200 + code, "QR코드로 신청해 주세요", 43, (50, 50, 50))
    return card


@pytest.mark.parametrize("share", [0.26, 0.30, 0.33])
@pytest.mark.parametrize("ground", [(0, 110, 120), (30, 50, 120), (190, 30, 60)])
def test_a_sign_up_card_with_its_code_in_a_white_box_is_recognised(tmp_path, ground, share):
    """The code is only a quarter to a third of the card, but alone and centred in its box: a card."""
    assert picture_kind(_saved(tmp_path, _box_card(ground, share))) == "qr"


@pytest.mark.parametrize("make", [
    lambda: _box_card((0, 110, 120), 0.30, lines_under=2),  # a heading above the code, two lines under it
    lambda: _header_card(0.35),
    lambda: _header_card(0.34, footer=True),
    lambda: _scan_me_card(),
    lambda: _framed_card(0.38),
    lambda: _framed_card(0.42, frame=70),
], ids=["box-two-lines-under", "header-band", "header-and-footer-bands", "scan-me-box", "frame-80", "frame-70"])
def test_a_sign_up_card_under_a_header_band_in_a_scan_me_box_or_in_a_frame_is_recognised(tmp_path, make):
    assert picture_kind(_saved(tmp_path, make())) == "qr"


def test_a_sign_up_card_saved_as_a_jpeg_is_recognised(tmp_path):
    card = _box_card((30, 50, 120), 0.30)
    assert picture_kind(_saved(tmp_path, card, "card.jpg", quality=80)) == "qr"


@pytest.mark.parametrize("ground,share,title,second,name", [
    ((30, 50, 120), 0.30, (255, 210, 0), None, "yellow.png"),
    ((30, 50, 120), 0.30, (255, 210, 0), None, "yellow.jpg"),
    ((0, 110, 120), 0.26, (255, 210, 0), None, "yellow-teal.png"),
    ((190, 30, 60), 0.33, (235, 190, 70), None, "gold.png"),
    ((100, 50, 160), 0.30, (255, 150, 30), None, "orange.png"),
    ((20, 90, 60), 0.30, "white", (255, 210, 0), "yellow-second-word.png"),
])
def test_a_sign_up_card_whose_title_is_in_an_accent_colour_is_recognised(tmp_path, ground, share, title, second,
                                                                          name):
    """Lettering is lettering in any colour: a yellow, gold or orange title on the coloured ground is a line of
    text, not artwork."""
    card = _box_card(ground, share, title=title, second=second)
    kw = {"quality": 80} if name.endswith(".jpg") else {}
    assert picture_kind(_saved(tmp_path, card, name, **kw)) == "qr"


def _logo_card(ground, share, where, seed=61):
    """The box card with a small round logo at its top left, its top right or the middle of its bottom edge."""
    card = _box_card(ground, share, seed=seed)
    draw = ImageDraw.Draw(card)
    x, y = {"top-left": (75, 75), "top-right": (1005, 75), "bottom": (540, 1030)}[where]
    draw.ellipse([x - 32, y - 32, x + 32, y + 32], fill=(255, 200, 40))
    draw.rectangle([x - 5, y - 21, x + 5, y + 21], fill=(30, 30, 30))
    draw.rectangle([x - 16, y - 11, x + 16, y - 3], fill=(30, 30, 30))
    return card


@pytest.mark.parametrize("ground,share,where", [
    ((30, 50, 120), 0.30, "top-left"), ((190, 30, 60), 0.26, "top-right"), ((0, 110, 120), 0.33, "bottom"),
])
def test_a_sign_up_card_with_a_small_logo_is_recognised(tmp_path, ground, share, where):
    """One small mark at the card's top or bottom edge, beside the lettering, is a logo, not artwork."""
    assert picture_kind(_saved(tmp_path, _logo_card(ground, share, where))) == "qr"


def _decorated_card(ground, share, border=None, corners=False, seed=62):
    """The box card with a thin border round it (inset, width, colour), or a small star in each of its corners."""
    card = _box_card(ground, share, seed=seed)
    draw = ImageDraw.Draw(card)
    if border:
        inset, width, colour = border
        draw.rectangle([inset, inset, 1079 - inset, 1079 - inset], outline=colour, width=width)
    if corners:
        for x, y in ((60, 60), (1020, 60), (60, 1020), (1020, 1020)):
            _star(draw, x, y, 22)
    return card


@pytest.mark.parametrize("make", [
    lambda: _decorated_card((30, 50, 120), 0.30, border=(20, 4, "white")),
    lambda: _decorated_card((190, 30, 60), 0.26, border=(36, 6, (235, 190, 70))),
    lambda: _decorated_card((0, 110, 120), 0.33, border=(50, 3, "white")),
    lambda: _decorated_card((30, 50, 120), 0.30, corners=True),
], ids=["white-border", "gold-border", "thin-border", "corner-stars"])
def test_a_sign_up_card_with_a_border_or_ornaments_in_its_corners_is_recognised(tmp_path, make):
    """A line round the card and small ornaments in its corners frame the card; they are not artwork round its box."""
    assert picture_kind(_saved(tmp_path, make())) == "qr"


def _flush_left_card(ground, share, line_left=False, seed=58):
    """A white box whose heading (and with `line_left` the line under the code) is set flush left at the box's
    padding, well left of the code's own column; the code is centred."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _say(draw, 45, "청년부 겨울수련회", 84, "white")
    width = max(code + 140, 600)
    left = 540 - width // 2
    draw.rounded_rectangle([left, 170, left + width, 402 + code], radius=30, fill="white")
    _say(draw, 210, "참가 신청", 54, (25, 25, 25), left=left + 50)
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, 290))
    _say(draw, 310 + code, "QR코드를 스캔해 주세요", 36, (60, 60, 60), left=left + 50 if line_left else None)
    return card


def _framed_flush_left_card(colour, frame, share, seed=59):
    """A white card inside a coloured frame: a heading of two lines set flush left, the code centred under it and
    a centred line under the code."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), colour)
    draw = ImageDraw.Draw(card)
    draw.rectangle([frame, frame, 1079 - frame, 1079 - frame], fill="white")
    _say(draw, frame + 50, "겨울수련회", 64, (25, 25, 25), left=frame + 60)
    _say(draw, frame + 140, "참가 신청", 46, (60, 60, 60), left=frame + 60)
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, frame + 220))
    _say(draw, frame + 245 + code, "QR코드로 신청해 주세요", 38, (60, 60, 60))
    return card


@pytest.mark.parametrize("make,name", [
    (lambda: _flush_left_card((30, 50, 120), 0.28), "box.png"),
    (lambda: _flush_left_card((30, 50, 120), 0.28), "box.jpg"),
    (lambda: _flush_left_card((0, 110, 120), 0.32), "box-teal.png"),
    (lambda: _flush_left_card((190, 30, 60), 0.30, line_left=True), "box-line-flush-left-too.png"),
    (lambda: _framed_flush_left_card((30, 50, 120), 70, 0.36), "frame-70.png"),
    (lambda: _framed_flush_left_card((0, 110, 120), 100, 0.40), "frame-100.png"),
])
def test_a_sign_up_card_whose_heading_is_set_flush_left_is_recognised(tmp_path, make, name):
    """A box or framed card no wider than tall may set its heading, and the line under its code, flush left."""
    kw = {"quality": 85} if name.endswith(".jpg") else {}
    assert picture_kind(_saved(tmp_path, make(), name, **kw)) == "qr"


def test_a_plain_poster_whose_square_panel_lists_three_details_flush_left_stays_a_poster(tmp_path):
    """Three lines set flush left over the code are a list of details, not a card's heading, however square the
    panel and plain the ground."""
    code = _code_size(0.30)
    poster = Image.new("RGB", (1080, 1080), (90, 40, 140))
    draw = ImageDraw.Draw(poster)
    _say(draw, 40, "성탄 찬양 축제", 100, "white")
    draw.rounded_rectangle([170, 190, 910, 930], radius=24, fill="white")
    top = 230
    for line in ["일시: 12월 24일(목) 저녁 7시", "장소: 본당", "대상: 청년부 누구나"]:
        _say(draw, top, line, 34, (30, 30, 30), left=220)
        top += 54
    poster.paste(qr_image(code, seed=60, quiet=2), (540 - code // 2, top + 16))
    _say(draw, top + 30 + code, "QR코드로 신청해 주세요", 32, (70, 70, 70))
    assert picture_kind(_saved(tmp_path, poster)) == "picture"


def _graded_card(top, bottom, share, seed=53):
    """A box card whose ground is graded from one colour at its top to another at its bottom."""
    shade = Image.linear_gradient("L").resize((1080, 1080))
    card = Image.composite(Image.new("RGB", (1080, 1080), bottom), Image.new("RGB", (1080, 1080), top), shade)
    draw = ImageDraw.Draw(card)
    code = _code_size(share)
    _say(draw, 60, "청년부 겨울수련회", 92, "white")
    draw.rounded_rectangle([220, 190, 860, 190 + code + 250], radius=40, fill="white")
    _say(draw, 230, "참가 신청", 64, (25, 25, 25))
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, 320))
    _say(draw, 340 + code, "QR코드를 스캔해 주세요", 38, (60, 60, 60))
    return card


@pytest.mark.parametrize("top,bottom,share", [
    ((120, 60, 200), (40, 120, 230), 0.30),  # purple to blue
    ((10, 20, 60), (60, 90, 160), 0.26),  # dark to lighter blue
])
def test_a_sign_up_card_on_a_smoothly_graded_ground_is_recognised(tmp_path, top, bottom, share):
    """A graded ground is as plain as a flat one: each part of it is one colour with white lettering on it."""
    assert picture_kind(_saved(tmp_path, _graded_card(top, bottom, share))) == "qr"


def _sheet_photo(share, table=(70, 55, 45), seed=45):
    """A photo of a printed A4 sign-up sheet on a table: its title and last line set flush left, the code centred."""
    code = _code_size(share)
    photo = Image.new("RGB", (1080, 1080), table)
    draw = ImageDraw.Draw(photo)
    draw.rectangle([240, 115, 840, 965], fill=(248, 247, 243))  # an A4 sheet, 600 by 850
    _say(draw, 155, "겨울수련회 참가 신청서", 40, (20, 20, 20), left=280)
    _say(draw, 210, "청년부", 28, (60, 60, 60), left=280)
    photo.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, 275))
    _say(draw, 295 + code, "신청 마감: 12월 10일", 28, (60, 60, 60), left=280)
    return photo


@pytest.mark.parametrize("share", [0.30, 0.37])
@pytest.mark.parametrize("table", [(70, 55, 45), (45, 40, 38)])
def test_a_photo_of_a_printed_sign_up_sheet_with_its_title_set_flush_left_is_recognised(tmp_path, share, table):
    """The sheet is taller than wide, so its lines need not be centred: a printed form sets them flush left."""
    assert picture_kind(_saved(tmp_path, _sheet_photo(share, table), "sheet.jpg", quality=85)) == "qr"


def test_a_poster_whose_white_half_holds_a_centred_code_stays_a_poster(tmp_path):
    """Half the poster is not a card's box, even with its code centred and alone in it."""
    poster = Image.new("RGB", (1080, 1080), (0, 90, 160))
    draw = ImageDraw.Draw(poster)
    _letters(draw, 40, 80, 500, 100, "white")  # the title, on the coloured half
    _letters(draw, 40, 220, 420, 100, "white")
    draw.rectangle([540, 0, 1079, 1079], fill="white")
    draw.text((810, 260), "참가 신청", font=_font(56), fill=(25, 25, 25), anchor="ma")
    poster.paste(qr_image(301, seed=46, quiet=2), (810 - 150, 380))
    draw.text((810, 700), "QR코드로 신청해 주세요", font=_font(36), fill=(60, 60, 60), anchor="ma")
    assert picture_kind(_saved(tmp_path, poster)) != "qr"


def _festival_poster(code, centred=False):
    """A title on navy, and a white panel holding four lines of details set flush left and the code under them."""
    poster = Image.new("RGB", (1080, 1080), (20, 60, 130))
    draw = ImageDraw.Draw(poster)
    _say(draw, 50, "성탄 찬양 축제", 110, "white")
    draw.rectangle([40, 220, 1040, 1040], fill="white")
    for k, line in enumerate(["일시: 12월 24일(목) 저녁 7시", "장소: 본당", "대상: 청년부 누구나", "문의: 청년부 간사"]):
        _say(draw, 255 + 58 * k, line, 38, (30, 30, 30), left=80)
    x = 540 - code // 2 if centred else 1040 - code - 40
    poster.paste(qr_image(code, seed=3, modules=29, quiet=1), (x, 1040 - code - 40))
    return poster


@pytest.mark.parametrize("code,centred", [(380, False), (380, True), (420, True)])
def test_a_poster_whose_white_panel_lists_its_details_over_its_code_stays_a_poster(tmp_path, code, centred):
    """Its panel lists four lines of details set flush left: not a card's heading, wherever the code sits.
    (A code big enough to fill most of the panel goes by its size alone, and is read as a QR code.)"""
    assert picture_kind(_saved(tmp_path, _festival_poster(code, centred))) != "qr"


@pytest.mark.parametrize("size", range(603, 613))
def test_a_code_whose_edge_turns_grey_when_the_card_is_shrunk_is_recognised(tmp_path, size):
    """Shrinking the card greys the code's outer column: a few of its pixels fall just under the threshold
    and set the edge of the dark area, and most rows of the finder patterns then start one pixel later.
    A pixel more or less in the code's size must not decide whether the sign-up slide shows it."""
    card = Image.new("RGB", (1080, 1350), "white")
    draw = ImageDraw.Draw(card)
    _say(draw, 80, "겨울수련회 참가 신청", 80, (20, 20, 20))
    card.paste(qr_image(size, seed=1, quiet=2), (540 - size // 2, 220))
    _say(draw, 240 + size, "QR코드를 스캔해 주세요", 44, (60, 60, 60))
    assert picture_kind(_saved(tmp_path, card)) == "qr"


# -- bigger codes and more lines in a card's box; posters whose white panel is laid out much like a card's -----
TEAL, NAVY, RED, PURPLE = (0, 110, 120), (30, 50, 120), (190, 30, 60), (100, 50, 160)
AMBER, SKY, PINK = (255, 175, 0), (90, 185, 255), (255, 120, 170)
UP3 = ["2027 청년부", "겨울수련회", "참가 신청"]
DOWN3 = ["QR코드를 스캔해 주세요", "신청 마감: 12월 10일(주일)", "회비: 8만 원"]
SCAN = ["QR코드를 스캔해 주세요"]
DETAILS = ["12월 24일(목) 저녁 7시", "본당 · 청년부 누구나", "회비 없음 · 간식 제공"]


def _lines_card(ground, share, above, under, title=True, divider=False, code_dx=0.0, seed=47):
    """A white rounded box on a coloured card holding centred lines, the code (moved `code_dx` of the box's width
    off centre, as a hand-placed code is) and centred lines under it; the card's title above the box."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    if title:
        _say(draw, 45, "청년부 겨울수련회", 84, "white")
    width = max(code + 140, 600)
    height = 100 + 62 * (len(above) + len(under)) + 8 * bool(above) + 24 * divider + code
    draw.rounded_rectangle([540 - width // 2, 170, 540 + width // 2, min(1060, 170 + height)], radius=30, fill="white")
    top = 210
    for k, line in enumerate(above):
        _say(draw, top, line, 54 if k == 0 else 40, (25, 25, 25))
        top += 70 if k == 0 else 62
    if divider:
        draw.rectangle([420, top, 660, top + 4], fill=(120, 120, 120))
        top += 24
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2 + round(code_dx * width), top + 10))
    top += code + 30
    for line in under:
        _say(draw, top, line, 36, (60, 60, 60))
        top += 62
    return card


def _sticker_card(ground, share, margin=30, radius=60):
    """A rounded white square hugging the code, so that the ground beyond its corners shares rows with the code's
    top and bottom, the title above it and SCAN ME under it on the coloured ground. Drawn three times as big and
    reduced, so its edges are smooth, as a design tool exports them."""
    code, k = _code_size(share), 3
    card = Image.new("RGB", (1080 * k, 1080 * k), ground)
    draw = ImageDraw.Draw(card)
    draw.text((540 * k, 40 * k), "수련회 신청", font=_font(90 * k), fill="white", anchor="ma")
    box = code + 2 * margin
    draw.rounded_rectangle([(540 - box // 2) * k, 170 * k, (540 + box // 2) * k, (170 + box) * k], radius=radius * k,
                           fill="white")
    card.paste(qr_image(code * k, seed=48, quiet=2), ((540 - code // 2) * k, (170 + margin) * k))
    draw.text((540 * k, (195 + box) * k), "SCAN ME", font=_font(56 * k), fill="white", anchor="ma")
    return card.resize((1080, 1080), Image.LANCZOS)


def _two_tone(draw, top, first, second, size, dark, accent):
    """A centred line: `first` in a dark colour, then `second` in a lighter accent colour."""
    font = _font(size)
    left = 540 - (font.getlength(first) + font.getlength(second)) / 2
    draw.text((left, top), first, font=font, fill=dark)
    draw.text((left + font.getlength(first), top), second, font=font, fill=accent)


def _accent_card(ground, share, accent, where):
    """A box card whose heading, or line under the code, has its last words in a light accent colour."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _say(draw, 45, "청년부 겨울수련회", 84, "white")
    width = max(code + 140, 640)
    draw.rounded_rectangle([540 - width // 2, 175, 540 + width // 2, 405 + code], radius=30, fill="white")
    if where == "heading":
        _two_tone(draw, 205, "참가 ", "신청하기", 58, (25, 25, 25), accent)
    else:
        _say(draw, 205, "참가 신청", 58, (25, 25, 25))
    card.paste(qr_image(code, seed=49, quiet=2), (540 - code // 2, 295))
    if where == "line":
        _two_tone(draw, 313 + code, "신청 마감 ", "12월 10일(주일)", 40, (40, 40, 40), accent)
    else:
        _say(draw, 313 + code, "QR코드를 스캔해 주세요", 40, (40, 40, 40))
    return card


def _framed_lines_card(colour, frame, share, above, under):
    """A white card inside a coloured frame: centred lines, the code and centred lines, the block centred."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), colour)
    draw = ImageDraw.Draw(card)
    draw.rectangle([frame, frame, 1079 - frame, 1079 - frame], fill="white")
    used = round(46 * 1.55 * len(above) + code + 38 * 1.55 * len(under) + 40)
    top = frame + max(30, (1080 - 2 * frame - used) // 2)
    for k, line in enumerate(above):
        size = 60 if k < len(above) - 1 else 46
        _say(draw, top, line, size, (25, 25, 25))
        top += round(size * 1.55)
    card.paste(qr_image(code, seed=50, quiet=2), (540 - code // 2, top + 10))
    top += code + 30
    for line in under:
        _say(draw, top, line, 38, (60, 60, 60))
        top += 59
    return card


def _photo_header_card(share, header=500):
    """A dark header band holding the title over some shapes, and a white body holding the code and a line."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), "white")
    draw = ImageDraw.Draw(card)
    draw.rectangle([0, 0, 1079, header], fill=(40, 45, 70))
    for k in range(6):
        draw.ellipse([80 + 160 * k, header // 2, 160 + 160 * k, header // 2 + 80], fill=(70, 80, 120))
    _say(draw, header // 4, "청년부 겨울수련회", 90, "white")
    top = header + (1080 - header - code - 60) // 2
    card.paste(qr_image(code, seed=51, quiet=2), (540 - code // 2, top))
    _say(draw, top + code + 5, "QR코드로 신청해 주세요", 36, (50, 50, 50))
    return card


def _left_heading_card(ground, share, under=1):
    """A white box whose heading and lines start at the code's left edge: a block of text set flush left with it."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _say(draw, 45, "청년부 겨울수련회", 84, "white")
    width = max(code + 160, 600)
    draw.rounded_rectangle([540 - width // 2, 170, 540 + width // 2, 340 + code + 56 * under], radius=30,
                           fill="white")
    left = 540 - code // 2 + round(code * 2 / 29)  # the dark code's left edge, after two modules of margin
    _say(draw, 210, "참가 신청", 54, (25, 25, 25), left=left)
    card.paste(qr_image(code, seed=52, quiet=2), (540 - code // 2, 290))
    for k in range(under):
        _say(draw, 310 + code + 56 * k, ["QR코드를 스캔해 주세요", "마감 12월 10일(주일)"][k], 36, (60, 60, 60),
             left=left)
    return card


@pytest.mark.parametrize("make", [
    lambda: _lines_card(TEAL, 0.38, UP3, SCAN, title=False),
    lambda: _lines_card(NAVY, 0.40, UP3, SCAN, title=False),
    lambda: _lines_card(RED, 0.38, ["참가 신청"], DOWN3),
    lambda: _lines_card(TEAL, 0.44, ["참가 신청"], DOWN3),
    lambda: _lines_card(NAVY, 0.40, ["참가 신청", "1월 15일(금) ~ 17일(주일)"], SCAN, divider=True),
    lambda: _lines_card(RED, 0.40, ["참가 신청"], SCAN, code_dx=0.06),
    lambda: _sticker_card(TEAL, 0.40),
    lambda: _sticker_card(RED, 0.42),
    lambda: _sticker_card(NAVY, 0.40, radius=90),
    lambda: _sticker_card(TEAL, 0.44, margin=40, radius=90),
    lambda: _framed_lines_card((0, 120, 110), 70, 0.44, UP3, SCAN),
    lambda: _framed_lines_card(NAVY, 90, 0.44, ["겨울수련회 참가 신청"], DOWN3),
], ids=["three-above-0.38", "three-above-0.40", "three-under-0.38", "three-under-0.44", "two-above-and-a-divider",
        "code-6pct-off-centre", "sticker-0.40", "sticker-0.42", "sticker-round-corners-0.40",
        "sticker-round-corners-0.44", "frame-three-above", "frame-three-under"])
def test_a_sign_up_card_whose_big_code_has_up_to_three_lines_or_a_sticker_box_is_recognised(tmp_path, make):
    """A big code with up to three centred lines above or under it, a divider, a code placed a little off centre, or
    a rounded box hugging the code: each is a sign-up card, whatever share of its box the code fills."""
    assert picture_kind(_saved(tmp_path, make())) == "qr"


@pytest.mark.parametrize("make,name", [
    (lambda: _lines_card(TEAL, 0.30, UP3, SCAN, title=False), "three-above.png"),
    (lambda: _lines_card(PURPLE, 0.34, UP3, SCAN, title=False), "three-above.jpg"),
    (lambda: _lines_card(NAVY, 0.31, ["참가 신청"], DOWN3), "three-under.png"),
    (lambda: _lines_card(RED, 0.31, ["참가 신청"], SCAN, code_dx=0.06), "code-off-centre.png"),
    (lambda: _accent_card(TEAL, 0.30, AMBER, "heading"), "amber-heading.png"),
    (lambda: _accent_card(NAVY, 0.26, SKY, "line"), "sky-line.png"),
    (lambda: _accent_card(PURPLE, 0.34, PINK, "line"), "pink-line.png"),
    (lambda: _framed_lines_card(PURPLE, 70, 0.38, UP3, SCAN), "frame-three-above.png"),
    (lambda: _framed_lines_card(NAVY, 50, 0.40, ["겨울수련회 참가 신청"], DOWN3), "frame-three-under.png"),
    (lambda: _photo_header_card(0.36), "tall-header.png"),
    (lambda: _left_heading_card(NAVY, 0.30), "left-heading.png"),
    (lambda: _left_heading_card(RED, 0.34, under=2), "left-heading-two-lines.png"),
])
def test_a_sign_up_card_with_three_lines_an_accent_colour_or_a_tall_header_is_recognised(tmp_path, make, name):
    """A heading or line with words in a light accent colour is measured whole, a heading set flush with the code's
    left edge belongs to it, and a body under a tall header band is wider than a box (the band's shapes, in its own
    shades, are not artwork): all sign-up cards."""
    kw = {"quality": 85} if name.endswith(".jpg") else {}
    assert picture_kind(_saved(tmp_path, make(), name, **kw)) == "qr"


def _pasted_card(ground, share, quiet=1, seed=55):
    """A code image cut with a narrow white margin of its own, pasted in the middle of a coloured card: the title
    above it and a line under it on the coloured ground."""
    code = round(share * 1080 * (25 + 2 * quiet) / 25)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    top = (1080 - code) // 2 + 30
    _say(draw, top - 130, "청년부 겨울수련회", 80, "white")
    card.paste(qr_image(code, seed=seed, quiet=quiet), (540 - code // 2, top))
    _say(draw, top + code + 20, "QR코드로 신청해 주세요", 44, "white")
    return card


def _inset_body_card(ground, share, header, margin, seed=56):
    """A card whose top is a header band holding the title, over a white body inset by `margin` in the band's colour,
    holding the code and a line under it."""
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    _say(draw, round(header * 0.35), "청년부 겨울수련회", 84, "white")
    draw.rounded_rectangle([margin, header, 1080 - margin, 1080 - margin], radius=24, fill="white")
    code = _code_size(share)
    top = header + (1080 - margin - header - code - 56) // 2
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2, top))
    _say(draw, top + code + 8, "QR코드를 스캔해 주세요", 36, (50, 50, 50))
    return card


def _four_lines_card(ground, share, code_dx=0.0, seed=57):
    """A tall white box on a coloured card: a heading, the code (moved `code_dx` of the box's width off centre) and
    four lines under it."""
    code = _code_size(share)
    card = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(card)
    width = max(code + 140, 600)
    draw.rounded_rectangle([540 - width // 2, 30, 540 + width // 2, 1050], radius=30, fill="white")
    _say(draw, 60, "참가 신청", 54, (25, 25, 25))
    card.paste(qr_image(code, seed=seed, quiet=2), (540 - code // 2 + round(code_dx * width), 140))
    for k, line in enumerate(["QR코드를 스캔해 주세요", "신청 마감: 12월 10일(목)", "회비: 8만 원", "문의: 청년부 간사"]):
        _say(draw, 160 + code + 56 * k, line, 36, (60, 60, 60))
    return card


@pytest.mark.parametrize("make", [
    lambda: _pasted_card(TEAL, 0.50),
    lambda: _pasted_card(NAVY, 0.48),
    lambda: _inset_body_card(RED, 0.44, 380, 40),
    lambda: _four_lines_card(TEAL, 0.44),
    lambda: _four_lines_card(NAVY, 0.44, code_dx=0.09),
], ids=["pasted-0.50", "pasted-0.48", "inset-body-under-a-tall-header", "four-lines-under", "code-9pct-off-centre"])
def test_a_big_code_on_a_sign_up_card_goes_by_its_size_whatever_the_card_s_layout(tmp_path, make):
    """A code that fills most of its white box and is a good part of the card is a QR code by its size alone: a
    margin no wider than the code's own, a body under a tall header band, four lines under the code or a code placed
    off centre do not take that away."""
    assert picture_kind(_saved(tmp_path, make())) == "qr"


def _toned_photo(ground, rng):
    """A soft photo-like ground: blurred blobs of light and shade, toned in the ground's own hue."""
    shade = Image.new("L", (270, 270), 128)
    blobs = ImageDraw.Draw(shade)
    for _ in range(60):
        x, y, r = rng.uniform(0, 270), rng.uniform(0, 270), rng.uniform(4, 30)
        blobs.ellipse([x - r, y - r, x + r, y + r], fill=rng.randrange(30, 230))
    shade = shade.filter(ImageFilter.GaussianBlur(3)).resize((1080, 1080), Image.Resampling.BICUBIC)
    return ImageOps.colorize(shade, tuple(round(v * 0.4) for v in ground), tuple(round(v + (255 - v) * 0.6)
                                                                                  for v in ground))


def _star(draw, x, y, r):
    """A yellow five-pointed star."""
    points = [(x + (r if k % 2 == 0 else 0.45 * r) * math.cos(-math.pi / 2 + k * math.pi / 5),
               y + (r if k % 2 == 0 else 0.45 * r) * math.sin(-math.pi / 2 + k * math.pi / 5)) for k in range(10)]
    draw.polygon(points, fill=(255, 220, 80))


def _lower_panel_poster(ground, share, panel=(40, 410, 1040, 1040), lines=1, art=True, seed=1):
    """A square event poster: the title and artwork on its coloured part, and a white lower panel holding centred
    details, the sign-up code and a line under it, all centred. The artwork (`art`) is yellow stars (True), white
    snowflakes ("snow"), "cream" or "grey" dots, dots in a "tint" of the ground, a "row" of small stars between
    the title and the panel, a "photo" toned in the ground's hue, or none (False); scattered artwork reaches from
    under the title to the panel's top edge."""
    rng = random.Random(seed)
    poster = _toned_photo(ground, rng) if art == "photo" else Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(poster)
    x0, y0, x1, y1 = panel
    if art == "row":
        for k in range(9):
            _star(draw, 100 + 110 * k + rng.uniform(-15, 15), (150 + y0) / 2 + rng.uniform(-6, 6), rng.uniform(10, 18))
    elif art and art != "photo":
        for _ in range(14):
            x, y, r = rng.uniform(40, 1040), rng.uniform(150, max(160, y0 - 30)), rng.uniform(12, 40)
            if art == "snow":
                for k in range(6):
                    end = (x + r * math.cos(k * math.pi / 3), y + r * math.sin(k * math.pi / 3))
                    draw.line([(x, y), end], fill="white", width=max(3, round(r / 5)))
                continue
            if art == "cream":
                colour = (255, 244, 214)
            elif art == "grey":
                colour = (rng.randrange(120, 230),) * 3
            elif art == "tint":
                colour = tuple(round(v + (255 - v) * rng.uniform(0.35, 0.7)) for v in ground)
            else:
                colour = (rng.randrange(200, 256), rng.randrange(150, 230), 60)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=colour)
    _say(draw, 40, "성탄 찬양 축제", 100, "white")
    draw.rounded_rectangle(panel, radius=24, fill="white")
    middle, top = (x0 + x1) // 2, y0 + 36
    for line in ["12월 24일(목) 저녁 7시 · 본당"] if lines == 1 else DETAILS[:lines]:
        draw.text((middle, top), line, font=_font(36), fill=(30, 30, 30), anchor="ma")
        top += 56
    code = _code_size(share)
    poster.paste(qr_image(code, seed=seed + 50, quiet=2), (middle - code // 2, top + 10))
    draw.text((middle, top + 22 + code), "QR코드로 신청해 주세요", font=_font(32), fill=(70, 70, 70), anchor="ma")
    return poster


@pytest.mark.parametrize("share", [0.28, 0.31, 0.33])
@pytest.mark.parametrize("ground,lines,art", [
    ((20, 60, 130), 1, True), ((170, 30, 40), 2, True), ((20, 90, 60), 1, False), ((90, 40, 140), 2, False),
])
def test_a_poster_whose_wide_lower_panel_holds_a_centred_code_stays_a_poster(tmp_path, ground, lines, art, share):
    """A panel half as wide again as it is tall is the lower part of a poster, not a card's box, though its code
    is centred under a line or two of details; stars touching the panel's top do not make it look taller."""
    assert picture_kind(_saved(tmp_path, _lower_panel_poster(ground, share, lines=lines, art=art))) == "picture"


@pytest.mark.parametrize("panel,lines,seed", [((60, 380, 1020, 1040), 1, 4), ((40, 440, 1040, 1040), 2, 7)])
def test_a_poster_whose_lower_panel_has_other_proportions_stays_a_poster(tmp_path, panel, lines, seed):
    """A narrower panel set higher, or a wider one set lower: still the lower part of the poster."""
    poster = _lower_panel_poster((90, 40, 140), 0.31, panel=panel, lines=lines, seed=seed)
    assert picture_kind(_saved(tmp_path, poster)) == "picture"


@pytest.mark.parametrize("ground,share,panel,lines", [
    (NAVY, 0.30, (40, 340, 1040, 1040), 2),  # set higher: no wider than a card's box
    ((20, 90, 60), 0.30, (100, 420, 980, 1040), 1),  # inset further
    (RED, 0.30, (130, 380, 950, 1040), 2),  # narrower
    (TEAL, 0.26, (70, 380, 1010, 1040), 3),
    (NAVY, 0.30, (0, 410, 1080, 1080), 2),  # running edge to edge, like the body under a header band
], ids=["higher", "inset", "narrower", "three-lines", "edge-to-edge"])
def test_a_poster_with_artwork_round_a_panel_laid_out_like_a_card_s_box_stays_a_poster(tmp_path, ground, share, panel,
                                                                                       lines):
    """Shaped like a card's box or body, with a line or two over a centred code: the stars round the panel are
    what tell the poster from a sign-up card, whose ground is plain."""
    poster = _lower_panel_poster(ground, share, panel=panel, lines=lines, seed=sum(panel))
    assert picture_kind(_saved(tmp_path, poster)) == "picture"


@pytest.mark.parametrize("ground,art,share,panel,lines,name", [
    ((20, 60, 130), "snow", 0.30, (40, 340, 1040, 1040), 2, "snow.png"),
    ((20, 60, 130), "snow", 0.30, (40, 340, 1040, 1040), 2, "snow.jpg"),
    ((20, 60, 130), "cream", 0.30, (40, 340, 1040, 1040), 2, "cream.png"),
    ((90, 40, 140), "tint", 0.30, (100, 410, 980, 1040), 2, "tint.png"),
    ((170, 30, 40), "tint", 0.30, (130, 380, 950, 1040), 2, "tint-red.png"),
    ((20, 90, 60), "grey", 0.30, (100, 420, 980, 1040), 1, "grey.png"),
    ((20, 60, 130), "snow", 0.30, (0, 410, 1080, 1080), 2, "snow-edge-to-edge.png"),
    ((0, 110, 120), "photo", 0.26, (70, 380, 1010, 1040), 3, "toned-photo.png"),
    ((20, 60, 130), "row", 0.30, (40, 340, 1040, 1040), 2, "row-of-stars.png"),
])
def test_a_poster_with_white_or_tinted_artwork_round_a_card_like_panel_stays_a_poster(tmp_path, ground, art, share,
                                                                                       panel, lines, name):
    """Artwork is told from lettering by its shapes and places, not its colour: white snowflakes, cream, grey or
    tinted dots, a photo toned in the ground's hue, or a row of stars clear of the title are not lines of text."""
    poster = _lower_panel_poster(ground, share, panel=panel, lines=lines, art=art, seed=sum(panel))
    kw = {"quality": 85} if name.endswith(".jpg") else {}
    assert picture_kind(_saved(tmp_path, poster, name, **kw)) == "picture"


LISTED = ["일시: 12월 24일(목) 저녁 7시", "장소: 본당", "대상: 청년부 누구나", "회비: 없음", "문의: 청년부 간사"]


def _details_poster(ground, share, panel, lines, size, lead, left=False, seed=54):
    """A plain poster, with no artwork: the title on its coloured part, and a white panel listing the details (centred,
    or flush left with `left`) over a centred code and a line under it."""
    poster = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(poster)
    x0, y0, x1, y1 = panel
    _say(draw, 40, "성탄 찬양 축제", 100, "white")
    draw.rounded_rectangle(panel, radius=24, fill="white")
    middle, top = (x0 + x1) // 2, y0 + 40
    for line in LISTED[:lines]:
        _say(draw, top, line, size, (30, 30, 30), left=x0 + 50 if left else None, middle=middle)
        top += round(size * lead)
    code = _code_size(share)
    poster.paste(qr_image(code, seed=seed, quiet=2), (middle - code // 2, top + 16))
    _say(draw, top + 30 + code, "QR코드로 신청해 주세요", size - 4, (70, 70, 70), middle=middle)
    return poster


@pytest.mark.parametrize("make", [
    lambda: _details_poster(PURPLE, 0.30, (40, 280, 1040, 1040), 4, 32, 1.4),
    lambda: _details_poster(NAVY, 0.32, (190, 160, 890, 1060), 4, 30, 1.15, left=True),
    lambda: _details_poster((20, 90, 60), 0.28, (140, 150, 940, 1050), 5, 30, 1.15),
], ids=["four-centred", "four-tight-flush-left", "five-tight"])
def test_a_plain_poster_whose_panel_lists_four_or_more_details_over_a_centred_code_stays_a_poster(tmp_path, make):
    """No artwork to go by, but a card holds at most three lines over its code: the details count line by line,
    even when set so tightly that only a row or two of white parts them."""
    assert picture_kind(_saved(tmp_path, make())) == "picture"


def _two_column_poster(ground, share, width, lines=3, inset=0, seed=65):
    """A poster in two columns: the title over shapes on the coloured left, and a white right column (`inset` from
    the edges) listing details flush left over a code centred in the column."""
    rng = random.Random(seed)
    poster = Image.new("RGB", (1080, 1080), ground)
    draw = ImageDraw.Draw(poster)
    left = 1080 - width
    for _ in range(8):
        x, y, r = rng.uniform(30, left - 30), rng.uniform(300, 1020), rng.uniform(10, 30)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(rng.randrange(200, 256), rng.randrange(150, 230), 60))
    for k, word in enumerate(["성탄", "찬양", "축제"]):
        draw.text((left // 2, 60 + 110 * k), word, font=_font(96), fill="white", anchor="ma")
    draw.rounded_rectangle([left, inset, 1080 - inset, 1080 - inset], radius=24 if inset else 0, fill="white")
    middle, top = (left + 1080 - inset) // 2, inset + 60
    for line in ["일시: 12월 24일(목) 저녁 7시", "장소: 본당", "대상: 청년부 누구나", "문의: 청년부 간사"][:lines]:
        _say(draw, top, line, 34, (30, 30, 30), left=left + 50)
        top += 54
    code = _code_size(share)
    poster.paste(qr_image(code, seed=seed, quiet=2), (middle - code // 2, top + 30))
    draw.text((middle, top + 50 + code), "QR코드로 신청해 주세요", font=_font(32), fill=(70, 70, 70), anchor="ma")
    return poster


@pytest.mark.parametrize("width,inset", [(640, 0), (700, 0), (760, 0), (700, 40)])
@pytest.mark.parametrize("ground", [(30, 50, 120), (20, 90, 60)])
def test_a_two_column_poster_whose_white_column_holds_details_and_a_code_stays_a_poster(tmp_path, ground, width,
                                                                                         inset):
    """The white column is taller than wide like a printed sheet, but it is one side of the poster, not in the
    middle of it: its flush-left details are a poster's."""
    assert picture_kind(_saved(tmp_path, _two_column_poster(ground, 0.30, width, inset=inset))) == "picture"


@pytest.mark.parametrize("code", [360, 400])
def test_a_poster_with_a_square_white_panel_in_its_corner_stays_a_poster(tmp_path, code):
    """A white square in the poster's corner, its heading flush left, is not a box in the middle of a card."""
    poster = Image.new("RGB", (1080, 1080), (0, 100, 90))
    draw = ImageDraw.Draw(poster)
    _say(draw, 50, "성탄 찬양 축제", 110, "white")
    draw.rectangle([480, 480, 1060, 1060], fill="white")
    _say(draw, 515, "신청하기", 38, (30, 30, 30), left=520)
    poster.paste(qr_image(code, seed=3, modules=29, quiet=1), (770 - code // 2, 1030 - code))
    assert picture_kind(_saved(tmp_path, poster)) == "picture"


FESTIVAL = "● 성탄 찬양 축제\n12월 24일(목) 저녁 7시, 본당\n첨부한 포스터 띄워 주세요\n"
SIGN_UP = "● 청년부 겨울수련회 신청\n아래 QR코드로 12월 10일까지 신청해 주세요.\n"


def _shown(res):
    return [("IMG", s.title, s.image.name) if isinstance(s, AdImageLayout) else ("TXT", s.title, s.qr and s.qr.name)
            for s in res.slides]


def test_an_uncaptioned_box_card_goes_on_the_sign_up_item_s_text_slide(tmp_path):
    """The card's code is a third of it, in a white box: its pixels call it a QR code, and the item whose text
    points at a QR code shows it."""
    card = make_attachment(tmp_path, "image.png", _box_card((0, 110, 120), 0.30))
    res = build_ads(SIGN_UP + "● 새가족 환영\n이번 주 새로 오신 분들을 환영합니다.", [card], base_dir=tmp_path)
    assert _shown(res) == [("TXT", "청년부 겨울수련회 신청", "image.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == []


RECITAL = "● 성탄 발표회\n12월 24일(목) 저녁 7시, 본당\n첨부한 포스터 띄워 주세요\n"


@pytest.mark.parametrize("make", [
    lambda: _box_card((0, 110, 120), 0.33),
    lambda: _box_card((30, 50, 120), 0.30, title=(255, 210, 0)),
    lambda: _lines_card(RED, 0.38, ["참가 신청"], DOWN3),
], ids=["box-card", "yellow-title", "big-code-three-lines-under"])
@pytest.mark.parametrize("order", [1, -1])
def test_an_uncaptioned_sign_up_card_goes_on_the_sign_up_slide_and_the_poster_on_its_item(tmp_path, order, make):
    card = make_attachment(tmp_path, "제목 없는 디자인 (3).png", make())
    poster = make_attachment(tmp_path, "제목 없는 디자인 (4).png", poster_image((1080, 1350), seed=9))
    res = build_ads(RECITAL + SIGN_UP, [card, poster][::order], base_dir=tmp_path)
    assert _shown(res) == [("IMG", "성탄 발표회", poster.name), ("TXT", "청년부 겨울수련회 신청", card.name)]
    assert res.issues == []


def test_an_uncaptioned_sign_up_card_alone_is_not_shown_as_another_item_s_poster(tmp_path):
    """The item that asks for a poster gets none, and says so; the card goes where its code is pointed at."""
    card = make_attachment(tmp_path, "제목 없는 디자인 (5).png", _box_card((30, 50, 120), 0.30, title=(255, 210, 0)))
    res = build_ads(RECITAL + SIGN_UP, [card], base_dir=tmp_path)
    assert _shown(res) == [("TXT", "성탄 발표회", None), ("TXT", "청년부 겨울수련회 신청", card.name)]
    assert len(res.issues) == 1 and "성탄 발표회" in res.issues[0] and card.name in res.issues[0]


@pytest.mark.parametrize("art", [True, "snow"], ids=["stars", "white-snowflakes"])
@pytest.mark.parametrize("order", [1, -1])
def test_an_uncaptioned_poster_with_a_centred_code_in_its_lower_panel_goes_on_its_item(tmp_path, order, art):
    poster = make_attachment(tmp_path, "제목 없는 디자인 (1).png",
                             _lower_panel_poster((20, 60, 130), 0.30, panel=(40, 340, 1040, 1040), lines=2, art=art))
    code = make_attachment(tmp_path, "제목 없는 디자인 (2).png", qr_image(600, seed=77))
    res = build_ads(FESTIVAL + SIGN_UP, [poster, code][::order], base_dir=tmp_path)
    assert _shown(res) == [("IMG", "성탄 찬양 축제", poster.name), ("TXT", "청년부 겨울수련회 신청", code.name)]
    assert res.issues == []


def test_a_poster_captioned_with_its_item_s_name_goes_full_screen_though_its_panel_holds_a_centred_code(tmp_path):
    poster = make_attachment(tmp_path, "poster.png", _lower_panel_poster((20, 60, 130), 0.30, lines=2),
                             caption="성탄 찬양 축제")
    res = build_ads(FESTIVAL, [poster], base_dir=tmp_path)
    assert _shown(res) == [("IMG", "성탄 찬양 축제", "poster.png")]
    assert res.issues == []


def _band_poster(kind, ground, share, seed=1, band=True):
    """A square event poster laid out like a sign-up card (title on the coloured ground; a centred white panel
    with a line of details, the sign-up code and a line under it) with one band of artwork along its bottom
    edge: snowy mountains, waves, a skyline or roofs. Drawn three times larger and reduced, as design tools
    export. With band=False the ground is plain, which makes it a sign-up card."""
    k = 3
    rng = random.Random(seed)
    im = Image.new("RGB", (1080 * k, 1080 * k), ground)
    draw = ImageDraw.Draw(im)
    white, tint = (255, 255, 255), tuple(round(v + (255 - v) * 0.45) for v in ground)

    def poly(points, fill):
        draw.polygon([(x * k, y * k) for x, y in points], fill=fill)

    if band and kind == "mountains":
        points, x = [(0, 1080), (0, 990)], 0
        while x < 1080:
            x += rng.uniform(80, 150)
            points.append((min(x, 1080), 950 if len(points) % 2 else 1010))
        poly(points + [(1080, 1080)], tint)
        for px, py in points[2:-1]:
            if py == 950:
                poly([(px - 22, py + 25), (px, py), (px + 22, py + 25)], white)
    elif band and kind == "waves":
        for n, colour in enumerate((tint, white, tint)):
            base = 960 + 35 * n
            poly([(0, 1080)] + [(x, base + 14 * math.sin(x / 60 + 1.7 * n)) for x in range(0, 1081, 10)]
                 + [(1080, 1080)], colour)
    elif band and kind == "skyline":
        x = 0
        while x < 1080:
            w, h = rng.uniform(45, 110), rng.uniform(50, 120)
            draw.rectangle([x * k, (1080 - h) * k, (x + w) * k, 1080 * k], fill=white)
            x += w + rng.uniform(0, 8)
    elif band and kind == "roofs":
        x = 0
        while x < 1080:
            w, h = rng.uniform(60, 110), rng.uniform(40, 70)
            draw.rectangle([x * k, (1080 - h) * k, (x + w) * k, 1080 * k], fill=white)
            poly([(x - 6, 1080 - h), (x + w / 2, 1080 - h - 35), (x + w + 6, 1080 - h)], white)
            x += w + rng.uniform(4, 14)
    draw.text((540 * k, 40 * k), "성탄 찬양 축제", font=_font(100 * k), fill="white", anchor="ma")
    side = round(share * 1080 * 33 / 29)
    bottom = 175 + 36 + 56 + 10 + side + 22 + 50 + 20
    draw.rounded_rectangle([220 * k, 175 * k, 860 * k, bottom * k], radius=24 * k, fill="white")
    draw.text((540 * k, 211 * k), "12월 24일(목) 저녁 7시", font=_font(36 * k), fill=(30, 30, 30), anchor="ma")
    im.paste(qr_image(side * k, seed=seed + 50, modules=29, quiet=2), ((540 - side // 2) * k, 277 * k))
    draw.text((540 * k, (289 + side) * k), "QR코드로 신청해 주세요", font=_font(32 * k), fill=(70, 70, 70), anchor="ma")
    return im.resize((1080, 1080), Image.Resampling.LANCZOS)


@pytest.mark.parametrize("kind,ground,share,name", [
    ("mountains", NAVY, 0.30, "mountains.png"),
    ("mountains", NAVY, 0.30, "mountains.jpg"),
    ("waves", TEAL, 0.31, "waves.png"),
    ("skyline", PURPLE, 0.30, "skyline.png"),
    ("roofs", RED, 0.33, "roofs.png"),
])
def test_a_poster_with_a_band_of_artwork_along_its_edge_stays_a_poster(tmp_path, kind, ground, share, name):
    """A band of hills, waves, a skyline or roofs right across the ground is artwork, not a line of lettering,
    though it is centred, wide and densely inked: the poster stays a poster although its panel is laid out like
    a card's box."""
    kw = {"quality": 85} if name.endswith(".jpg") else {}
    assert picture_kind(_saved(tmp_path, _band_poster(kind, ground, share), name, **kw)) == "picture"


@pytest.mark.parametrize("ground,share", [(NAVY, 0.30), (TEAL, 0.31)])
def test_the_same_layout_on_a_plain_ground_is_a_sign_up_card(tmp_path, ground, share):
    """Without the band the same picture is a sign-up card: it is the band that makes it a poster."""
    assert picture_kind(_saved(tmp_path, _band_poster("mountains", ground, share, band=False))) == "qr"
