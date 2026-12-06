"""Text measurement.

Prompter text is measured with the real Pretendard Bold advance widths (the font file
ships with the package), which is what the reference deck was fitted with. The 광고
fonts (GimpoGothic, Paperlogy) are not redistributable here, so they use per-character
estimates calibrated to the spec (37 pt body: ~22 Korean syllables per full line).
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from .config import ASSETS_DIR

PROMPTER_MAX_WIDTH_IN = 11.6
SECTION_SIZE = 53.33
PRAYER_START_SIZE = 72.0
SONG_TITLE_MAX = 60.0
LYRIC_MAX = 69.33

AD_TITLE_SIZE = 45.5
AD_TITLE_WIDTH_IN = 12.611
AD_BODY_WIDTH_IN = 12.611
AD_BODY_QR_WIDTH_IN = 9.61
AD_BODY_LEFT_INSET_IN = 0.4
AD_BODY_RIGHT_INSET_IN = 0.4
AD_BODY_QR_RIGHT_INSET_IN = 0.1
# Estimated widths keep some spare room. 0.957 makes a 37 pt line hold 22.0 em at full width and
# 17.0 em next to a QR code, the two capacities the spec gives ("about 22 / about 17 syllables").
AD_SAFETY = 0.957


def is_hangul(ch: str) -> bool:
    o = ord(ch)
    return 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F


def is_wide(ch: str) -> bool:
    return is_hangul(ch) or unicodedata.east_asian_width(ch) in ("W", "F")


# -- Pretendard (prompter) ---------------------------------------------------------------
@lru_cache(maxsize=1)
def _pretendard():
    try:
        from PIL import ImageFont

        return ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Pretendard-Bold.otf"), 1000)
    except Exception:  # noqa: BLE001 - fall back to the spec's estimate
        return None


def pretendard_em(text: str) -> float:
    """Width of `text` in em (multiples of the font size) in Pretendard Bold."""
    font = _pretendard()
    if font is not None:
        return font.getlength(text) / 1000.0
    return _gpt_units(text) * 0.01184 * 72  # spec formula: width_in = size * units * 0.01184


def _gpt_units(text: str) -> float:
    units = 0.0
    for ch in text:
        if is_hangul(ch):
            units += 1.0
        elif ch == " ":
            units += 0.23
        else:
            units += 0.68
    return units


def prompter_width_in(text: str, size_pt: float) -> float:
    return pretendard_em(text) * size_pt / 72.0


def fit_prompter_size(lines: list[str], max_pt: float) -> float:
    """Largest size (<= max_pt, 0.01 pt steps) at which every line is <= 11.6 in wide."""
    widest = max((pretendard_em(line) for line in lines if line.strip()), default=0.0)
    if widest <= 0:
        return max_pt
    size = min(max_pt, PROMPTER_MAX_WIDTH_IN * 72.0 / widest)
    return math.floor(size * 100 + 1e-6) / 100.0


# -- 광고 fonts (estimated) --------------------------------------------------------------
@dataclass(frozen=True)
class Profile:
    space: float
    digit: float
    upper: float
    lower: float
    narrow: float  # . , : ; ' " ! | `
    bracket: float  # ( ) [ ] { } < >
    other: float


GIMPO = Profile(space=0.30, digit=0.58, upper=0.66, lower=0.55, narrow=0.30, bracket=0.40, other=0.55)
PAPERLOGY = Profile(space=0.28, digit=0.62, upper=0.72, lower=0.60, narrow=0.32, bracket=0.40, other=0.60)
NARROW_PUNCT = set(".,:;'\"!|`’‘“”·")
BRACKETS = set("()[]{}<>「」『』")


def estimate_em(text: str, profile: Profile = GIMPO) -> float:
    units = _units_table(profile)
    return sum(units.get(ch) or _units(ch, profile) for ch in text) / 100


def em_prefix(text: str, profile: Profile = GIMPO) -> list[int]:
    """Running widths in hundredths of an em: estimate_em(text[a:b]) == (p[b] - p[a]) / 100, exactly."""
    units = _units_table(profile)
    out = [0]
    total = 0
    for ch in text:
        total += units.get(ch) or _units(ch, profile)
        out.append(total)
    return out


@lru_cache(maxsize=None)
def _units_table(profile: Profile) -> dict[str, int]:
    return {}


def _units(ch: str, profile: Profile) -> int:
    """One character's width in hundredths of an em. Whole numbers keep sums exact, whatever the order."""
    if is_wide(ch):
        em = 1.0
    elif ch == " ":
        em = profile.space
    elif ch.isdigit():
        em = profile.digit
    elif ch.isalpha():
        em = profile.upper if ch.isupper() else profile.lower
    elif ch in NARROW_PUNCT:
        em = profile.narrow
    elif ch in BRACKETS:
        em = profile.bracket
    else:
        em = profile.other
    units = _units_table(profile)[ch] = round(em * 100)
    return units


def ad_body_capacity_em(size_pt: float, qr: bool) -> float:
    """Usable line width of the 광고 body, in em of the given size."""
    if qr:
        width = AD_BODY_QR_WIDTH_IN - AD_BODY_LEFT_INSET_IN - AD_BODY_QR_RIGHT_INSET_IN
    else:
        width = AD_BODY_WIDTH_IN - AD_BODY_LEFT_INSET_IN - AD_BODY_RIGHT_INSET_IN
    return width * 72.0 / size_pt * AD_SAFETY


def ad_title_capacity_em(size_pt: float = AD_TITLE_SIZE) -> float:
    return AD_TITLE_WIDTH_IN * 72.0 / size_pt * AD_SAFETY


def ad_title_fits(title: str, size_pt: float = AD_TITLE_SIZE) -> bool:
    return estimate_em(title, PAPERLOGY) <= ad_title_capacity_em(size_pt)
