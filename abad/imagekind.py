"""Is an attached picture a QR code or a poster? Read from the pixels, for when the caption doesn't say.

A QR code has a finder pattern in three corners: a dark square ring, a light ring and a dark centre,
which a straight line through it crosses as dark, light, dark, light, dark in widths 1:1:3:1:1. A picture
is a QR code when its code is most of it, when the code spans most of a coloured frame, or when the code
fills most of a white box on a coloured card and is a good part of the card: these go by size alone. A
smaller code in a white box makes a sign-up card when the box is laid out as a card's and the ground round
it holds nothing but lettering: the box sits in the middle of the card, under a header band or inside a
frame, and holds the code centred with at most three short lines above and under it (centred, or one or
two set flush left), on a flat or smoothly graded ground whose marks are centred lines of text in any
colour, perhaps with a logo, ornaments in its corners or a border round it. A poster or photo is mostly
colour, and a poster whose white details panel holds such a smaller code stays a poster: its panel lists
more lines, sets three or more flush left or puts them beside the code, is the poster's wide lower part or
one of its sides, or the poster has artwork round it (shapes, a band of hills, waves or roofs across it, or a
photo, in colours of their own, white or a tint of the ground). The size rule does not look at the layout, so a poster whose white panel is mostly
filled by a big code is read as a QR code. Artwork the ground check cannot tell from lettering (a
tone-on-tone pattern, specks, or a dense row of baubles set out like a line of text) leaves a poster laid
out like a card read as one; and a card on a photo, with drawings round its box, with its title on a strip
from edge to edge or with its title set flush left on the ground is read as one only when its code is big. Everything here is plain Pillow: a few
hundredths of a second for a typical picture, and under a second even for a 24-megapixel PNG, whose
decoding takes most of that time.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageOps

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
    if has_finder_patterns(rgb.convert("L"), rgb):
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
# A smaller code in the box is a sign-up card's when the box and its lines are laid out as a card's:
BOX_CENTRE = 0.10  # the box is centred across the picture to within this share of its width,
CARD_SHAPE = 1.8  # is at most this much longer than wide (a half-page panel: 2),
BODY_SHAPE = 2.0  # or this much wider than tall when it spans the picture's width (the body under a header band),
CARD_WIDE = 1.45  # and when inset, at most this much wider than its light rows are tall (a poster's lower panel: 1.5)
CARD_LINES = 3  # the box holds at most this many lines of text above its code, and as many under it,
CARD_CENTRE = 0.12  # each centred, like the code, to within this share of the box's width,
CARD_COLUMN = 0.03  # or within the code's own column to this share (a heading set flush with the code's edge);
FLUSH_LINES = 2  # this many above the code, and as many under it, may be set anywhere (flush left) on a box no
SHEET_SHAPE = 1.1  # wider than this times its height, and all of them on one this much taller than wide (a sheet)
INK_CONTRAST = 30  # a line's lighter coloured words are this much darker than the box's paper, at least
SPAN_EDGE = 0.02  # a box this close to both sides of the picture spans its width
LINE_GAP = 1  # lines of text in the box are told apart by this many blank rows
# ... and the coloured ground round the box holds nothing but lettering (_plain_ground):
ART_SIDE = 160  # the ground is looked at this size at most,
ART_CELL = 20  # in squares this big, each square's ground being the most common colour (cut to 4 bits) round it;
ART_LEAST = 60  # a pixel this much lighter or darker than its ground in any channel is a mark, unless it is
ART_EDGE = 0.02  # this close to the box (a share of the picture: the box's edge or shadow), in a speck of
ART_SPECK = 4  # this many pixels or fewer, or in a line no thicker than ART_EDGE reaching across this share of
ART_ACROSS = 0.8  # the picture (a border round it, or a rule).
LETTER_JOIN = 2.5  # Marks side by side are one line when no further apart than this many times its height;
LETTER_CENTRE = 0.10  # a line of lettering is centred across the picture to within this share of its width,
LETTER_WIDE = 2.0  # at least this many times as wide as tall,
LETTER_TALL = 0.16  # at most this share of the picture tall (a line no taller than LETTER_THIN is a rule, let be),
LETTER_THIN = 0.015
LETTER_SPAN = 0.6  # and, when wider than this share of the picture, inked over at least LETTER_FILL of its box as
LETTER_FILL = 0.3  # text is (a row of scattered stars is not).
LOGO_SIZE = 0.006  # Any other mark is a logo or ornament: at most this share of the picture, at most twice as long
LOGO_CORNER = 0.15  # as wide, within this share of its top or bottom edge and of a side (or one, centred there).


def has_finder_patterns(gray: Image.Image, colour: Image.Image | None = None) -> bool:
    """Whether at least two of the top-left, top-right and bottom-left corners of the dark area hold
    a QR finder pattern, and that area is most of the picture (not a small code printed on a poster).

    A square picture is tried twice more, for a code on a coloured frame or card: with the darkest pixels
    alone (the frame counts as light), and inside the largest light region (the code's quiet zone) when
    that region is at least half the picture. There the code must fill most of that region and still be a
    good part of the picture (BOX_SPAN, BOX_LEAST). This size rule does not look at the layout, so a poster
    whose white panel is mostly a big code passes it too. A smaller code there still makes a sign-up card
    (_sign_up_card) when the region is centred across the picture, the code spans MIN_SPAN of it, it is laid
    out as a card's box and the ground round it holds nothing but lettering. So a sign-up card whose code
    sits in a white box, under a header band or inside a coloured frame is a QR code, and a poster whose
    white panel holds its details and a smaller sign-up code, or which has artwork round the panel, stays a
    poster. `colour` is the picture in colour, in which a mark on the ground is seen by any channel; without
    it the grey picture is used, in which a mark of the ground's own lightness is missed."""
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
    crop_threshold = _otsu(crop.histogram())
    least = BOX_LEAST * min(gray.size)
    if _finders_below(crop, crop_threshold, span=BOX_SPAN, fill=True, least=least):
        return True
    return _sign_up_card(gray if colour is None else colour, threshold, box, crop, crop_threshold)


def _sign_up_card(picture: Image.Image, light: int, box: tuple[int, int, int, int], crop: Image.Image,
                  threshold: int) -> bool:
    """Whether a light box whose code is too small for the size rule is still a sign-up card's: the box is
    centred across the picture (BOX_CENTRE; a poster's white column or corner panel is not), the code spans
    MIN_SPAN of the box's shorter side, the box is laid out as a card's (_card_layout), and the coloured
    ground round it holds nothing but lettering (_plain_ground). `light` is the grey level from which the
    picture's pixels are light, `threshold` the one that splits the box's own."""
    if abs(box[0] + box[2] - picture.width) > 2 * BOX_CENTRE * picture.width:  # one column or corner of a poster
        return False
    if not _finders_below(crop, threshold, margin=_side(crop.width)):
        return False
    edge = SPAN_EDGE * picture.width
    if not _card_layout(crop, threshold, spans=box[0] <= edge and box[2] >= picture.width - edge):
        return False
    return _plain_ground(picture, light, box)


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
                   least: float = 0.0, margin: int = 0) -> bool:
    """Whether the pixels darker than `threshold` hold a QR code spanning at least `span` of the picture's
    shorter side, and at least `least` pixels. With `fill` the picture is the code's light box, so the code
    must also span MIN_SPAN of its longer side: a sign-up sheet with a heading over its code passes, a
    half-page panel of details with a code under them does not. With a `margin`, the code's rows are also
    looked for that far in from the sides: in a light box, the coloured ground beyond its rounded corners
    shares rows with the code's top and bottom."""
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
    gap = max(3, dark.height // 50)
    inner = (max(box[0], margin), box[1], min(box[2], dark.width - margin), box[3])
    boxes = [box]
    for around in (box, inner) if inner != box and inner[0] < inner[2] else (box,):
        main = _main_block(data, dark.width, around, gap)
        if main not in boxes and big(main):
            boxes.append(main)  # a heading, caption or status bar beside the code moves the corners
    for b in boxes:
        if sum(1 for corner in ("tl", "tr", "bl") if _finder_at(data, dark.width, dark.height, b, corner)) >= 2:
            return True
    return False


def _card_layout(gray: Image.Image, threshold: int, spans: bool = False) -> bool:
    """Whether a light box holds its code as a sign-up card does. The box is not much longer than wide
    (CARD_SHAPE), or, when it `spans` the picture's width (the body under a header band), not much wider
    than tall (BODY_SHAPE); an inset box is no more than CARD_WIDE times as wide as its mostly light rows
    are tall, so light artwork touching the top of a poster's lower panel does not make the panel look
    taller. The code (the tallest band of dark rows) is centred in the box, with at most CARD_LINES lines
    above it (a heading) and as many under it, each centred too (CARD_CENTRE) or set within the code's
    column (CARD_COLUMN). On a box no wider than tall (SHEET_SHAPE) up to FLUSH_LINES above and as many
    under may be set anywhere, as a heading set flush left is, and on a box taller than wide all of them
    (a printed sheet). A poster's details panel is wider, or holds more lines, or lists three or more flush
    left. Lines are told apart by a single blank row (LINE_GAP), so tightly set details count one by one.
    Dark rows at the box's top or bottom edge are its rounded corners, and marks at its sides are its
    corners or noise: neither is a line of text. A line's width counts its words in a lighter accent colour
    too (anything INK_CONTRAST darker than the box's paper), not only its dark ones."""
    w, h = gray.size
    if max(w, h) > (BODY_SHAPE if spans and w > h else CARD_SHAPE) * min(w, h):
        return False
    dark = gray.point(lambda v: 255 if v < threshold else 0)  # dark pixels become 255
    box = dark.getbbox()
    if box is None:
        return False
    data = dark.tobytes()
    light_rows = sum(1 for y in range(h) if data[y * w : (y + 1) * w].count(255) <= w / 2)
    if not spans and w > CARD_WIDE * light_rows:
        return False
    gap = max(3, h // 50)
    side = _side(w)
    if box[0] >= w - side or box[2] <= side:
        return False
    x0, y0, x1, y1 = _main_block(data, w, (max(box[0], side), box[1], min(box[2], w - side), box[3]), gap)
    hist, paper, brighter = gray.histogram(), 255, 0
    while brighter + hist[paper] < w * h / 2:  # the box's middle grey: its paper
        brighter += hist[paper]
        paper -= 1
    ink = max(threshold, paper - INK_CONTRAST)
    inked = gray.point(lambda v: 255 if v < ink else 0)

    def centred(left: int, right: int) -> bool:
        return abs(left + right - w) <= 2 * CARD_CENTRE * w

    if not centred(x0, x1):
        return False
    loose = CARD_LINES if h > SHEET_SHAPE * w else FLUSH_LINES if w <= SHEET_SHAPE * h else 0
    column = CARD_COLUMN * w
    above, below = [0, 0], [0, 0]  # lines, and those of them set neither centred nor in the code's column
    marks = [any(data[y * w + side : (y + 1) * w - side]) for y in range(h)]
    for ya, yb in _bands(marks, LINE_GAP):
        if ya == 0 or yb == h or (ya < y1 and yb > y0):
            continue  # the box's rounded corners, or the code itself
        line = inked.crop((side, ya, w - side, yb)).getbbox()  # (the band's rows have dark pixels there)
        left, right = side + line[0], side + line[2]
        count = above if yb <= y0 else below
        count[0] += 1
        count[1] += not (centred(left, right) or (left >= x0 - column and right <= x1 + column))
    return all(lines <= CARD_LINES and flush <= loose for lines, flush in (above, below))


def _plain_ground(picture: Image.Image, light: int, box: tuple[int, int, int, int]) -> bool:
    """Whether the coloured ground round the light box holds nothing but lettering, as a sign-up card's does: a
    title and a line or two, centred, perhaps with a logo, ornaments in its corners or a border round it. A
    poster has artwork there: dots, stars, snowflakes, baubles or a photo, in white, in a tint of the ground or
    in colours of their own. The picture is looked at ART_SIDE. A pixel is a mark when it is ART_LEAST lighter
    or darker, in some channel, than the ground round it: the most common colour, cut to 4 bits, of its square
    of ART_CELL and the squares next to it, leaving out the box, so that a ground graded smoothly from one
    colour to another is plain. The box (less any light marks that touch it, _box_core) and ART_EDGE round it
    are left out, and so are specks (ART_SPECK) and thin lines of marks reaching across the picture
    (ART_ACROSS: a border or a rule). What is left must be lettering (_lettering). What this does not see:
    shapes within ART_LEAST of the ground (a tone-on-tone pattern), specks, and artwork set out like a line of
    lettering, such as a dense row of baubles across the ground clear of the title."""
    core = _box_core(picture.convert("L"), light, box)
    small = picture.convert("RGB")
    small.thumbnail((ART_SIDE, ART_SIDE))
    w, h = small.size
    sx, sy, edge = w / picture.width, h / picture.height, ART_EDGE * max(w, h)
    left_out = (max(0, int(core[0] * sx - edge)), max(0, int(core[1] * sy - edge)),
                min(w, int(core[2] * sx + edge) + 1), min(h, int(core[3] * sy + edge) + 1))
    cut = ImageOps.posterize(small, 4)
    cut.paste(_NOT_GROUND, left_out)
    ground = Image.new("RGB", (w, h))
    for y in range(0, h, ART_CELL):
        for x in range(0, w, ART_CELL):
            near = cut.crop((max(0, x - ART_CELL), max(0, y - ART_CELL), min(w, x + 2 * ART_CELL),
                             min(h, y + 2 * ART_CELL)))
            colours = [c for c in near.getcolors(near.width * near.height) if c[1] != _NOT_GROUND]
            if colours:
                square = (x, y, min(w, x + ART_CELL), min(h, y + ART_CELL))
                ground.paste(tuple(v + 8 for v in max(colours)[1]), square)  # the middle of its 4-bit cut
    r, g, b = ImageChops.difference(small, ground).split()
    off = ImageChops.lighter(ImageChops.lighter(r, g), b)
    off.paste(0, left_out)
    marks = off.point(lambda v: 255 if v > ART_LEAST else 0)
    rows, cols = marks.tobytes(), marks.transpose(Image.Transpose.TRANSPOSE).tobytes()
    across = [rows.count(255, y * w, (y + 1) * w) >= ART_ACROSS * w for y in range(h)]
    for top, bottom in _bands(across, 1):
        if bottom - top <= edge:  # a thin line right across: a border round the picture, or a rule
            marks.paste(0, (0, top, w, bottom))
    down = [cols.count(255, x * h, (x + 1) * h) >= ART_ACROSS * h for x in range(w)]
    for left, right in _bands(down, 1):
        if right - left <= edge:
            marks.paste(0, (left, 0, right, h))
    return _lettering(_blobs(marks), w, h)


_NOT_GROUND = (1, 1, 1)  # stands for the box among colours cut to 4 bits, which it never is


def _box_core(gray: Image.Image, light: int, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """The light box without light marks that touch it (white stars hanging on a poster's panel): its rows, then
    its columns, trimmed from each side until one is at least half light."""
    lit = gray.crop(box).point(lambda v: 255 if v >= light else 0)
    w, h = lit.size
    rows = lit.tobytes()
    top, bottom = 0, h
    while top < bottom - 1 and 2 * rows.count(255, top * w, (top + 1) * w) < w:
        top += 1
    while bottom - 1 > top and 2 * rows.count(255, (bottom - 1) * w, bottom * w) < w:
        bottom -= 1
    n = bottom - top
    cols = lit.crop((0, top, w, bottom)).transpose(Image.Transpose.TRANSPOSE).tobytes()  # its columns, as rows
    left, right = 0, w
    while left < right - 1 and 2 * cols.count(255, left * n, (left + 1) * n) < n:
        left += 1
    while right - 1 > left and 2 * cols.count(255, (right - 1) * n, right * n) < n:
        right -= 1
    return box[0] + left, box[1] + top, box[0] + right, box[1] + bottom


def _blobs(marks: Image.Image) -> list[tuple[int, int, int, int, int]]:
    """The groups of touching marked (255) pixels, specks left out: each one's bounding box and size."""
    w, h = marks.size
    pw = w + 2  # a blank border round the marks, so that no neighbour falls outside
    padded = Image.new("L", (pw, h + 2))
    padded.paste(marks, (1, 1))
    data = bytearray(padded.tobytes())
    steps = (-pw - 1, -pw, -pw + 1, -1, 1, pw - 1, pw, pw + 1)
    blobs = []
    start = data.find(255)
    while start >= 0:
        data[start] = 0
        stack, size = [start], 0
        x0, y0, x1, y1 = pw, h + 2, 0, 0
        while stack:
            i = stack.pop()
            size += 1
            x, y = i % pw - 1, i // pw - 1
            x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + 1), max(y1, y + 1)
            for step in steps:
                if data[i + step] == 255:
                    data[i + step] = 0
                    stack.append(i + step)
        if size > ART_SPECK:
            blobs.append((x0, y0, x1, y1, size))
        start = data.find(255, start + 1)
    return blobs


def _lettering(blobs: list[tuple[int, int, int, int, int]], w: int, h: int) -> bool:
    """Whether marks on a w by h ground are lettering, as _plain_ground asks. They are grouped into rows (a mark
    belongs to a row whose middle it holds, or which holds its middle when it is small); rows no taller than
    LETTER_THIN are rules, let be; and each row is split into lines of marks no further apart than LETTER_JOIN
    times its height. The marks are lettering when no mark sits right over a mark of a row it touches (lines
    of text have ground between them; stars hanging from a title do not), and each line is centred
    (LETTER_CENTRE), wide (LETTER_WIDE), not tall (LETTER_TALL) and, when wide, inked as densely as text
    (LETTER_SPAN, LETTER_FILL), or else is a logo or ornament: small (LOGO_SIZE), compact, at the top or bottom
    edge and near a side (LOGO_CORNER), or centred there (one at most). Artwork fails these: scattered dots make
    lines too short, off centre or too sparse, a photo makes marks too tall, and a band of hills, waves or a skyline
    across the ground is one wide mark that is not solid, or a run of marks from one side edge to the other."""
    rows: list[list] = []  # top, bottom, and the marks in the row
    for blob in sorted(blobs, key=lambda b: (b[3] - b[1], b[2] - b[0]), reverse=True):
        middle = (blob[1] + blob[3]) / 2
        for row in rows:
            small = 2 * (blob[3] - blob[1]) <= row[1] - row[0]
            if row[0] <= middle < row[1] and (small or blob[1] <= (row[0] + row[1]) / 2 < blob[3]):
                row[2].append(blob)
                break
        else:
            rows.append([blob[1], blob[3], [blob]])
    rows = [row for row in rows if row[1] - row[0] > LETTER_THIN * h]
    for k, (top, bottom, marks) in enumerate(rows):
        for top2, bottom2, marks2 in rows[k + 1:]:
            if top <= bottom2 and top2 <= bottom and any(a[0] < b[2] and b[0] < a[2] for a in marks for b in marks2):
                return False  # rows touching, a mark of one over a mark of the other: stars hanging from a title
    logos = 0
    for top, bottom, members in rows:
        tall = bottom - top
        lines: list[list[int]] = []  # left, right, inked pixels
        for blob in sorted(members):
            if blob[2] - blob[0] > 0.5 * w and blob[4] < 0.9 * (blob[2] - blob[0]) * (blob[3] - blob[1]):
                return False  # one mark over half the ground's width, not solid: a band of hills, waves or roofs
            if lines and blob[0] - lines[-1][1] <= LETTER_JOIN * tall:
                lines[-1][1] = max(lines[-1][1], blob[2])
                lines[-1][2] += blob[4]
            else:
                lines.append([blob[0], blob[2], blob[4]])
        for left, right, ink in lines:
            if left <= 0 and right >= w:
                return False  # marks from one side edge to the other: a band of artwork; a line of text has margins
            wide = right - left
            centred = abs(left + right - w) <= 2 * LETTER_CENTRE * w
            if (centred and tall <= LETTER_TALL * h and wide >= LETTER_WIDE * tall
                    and (wide <= LETTER_SPAN * w or ink >= LETTER_FILL * wide * tall)):
                continue  # a line of lettering
            placed = ((right <= LOGO_CORNER * w or left >= (1 - LOGO_CORNER) * w or centred)
                      and (bottom <= LOGO_CORNER * h or top >= (1 - LOGO_CORNER) * h))
            if not placed or wide * tall > LOGO_SIZE * w * h or max(wide, tall) > 2 * min(wide, tall):
                return False
            logos += centred
            if logos > 1:
                return False  # more than one mark in the middle of the top or bottom edge
    return True


def _side(width: int) -> int:
    """The margin at either side of a light box that holds its rounded corners and specks, not its code or text."""
    return max(1, width // 25)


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
    """The longest of the _bands (the first of equals), or all the indices when none is marked."""
    return max(_bands(marks, gap), key=lambda band: band[1] - band[0], default=(0, len(marks)))


def _bands(marks: list[bool], gap: int) -> list[tuple[int, int]]:
    """The stretches from a marked index to a marked index with no `gap` unmarked ones in between."""
    bands, start, last, blank = [], None, None, 0
    for i, m in enumerate(marks + [False] * (gap + 1)):
        if m:
            if start is None:
                start = i
            last, blank = i, 0
        elif start is not None:
            blank += 1
            if blank >= gap:
                bands.append((start, last + 1))
                start, blank = None, 0
    return bands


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
    """The first five runs (dark, light, dark, light, dark) from `start`, or from the next pixel when the one
    at `start` is light; None when both are light. A code's anti-aliased edge is a column (or row) of grey
    pixels, a few just darker than the threshold and the rest just lighter: the few set the box's edge, where
    most rows then start light."""
    if row[start] != 255:
        start, limit = start + step, limit - 1
        if not 0 <= start < len(row) or row[start] != 255:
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
