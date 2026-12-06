import pytest

from abad.textfit import (
    LYRIC_MAX,
    PROMPTER_MAX_WIDTH_IN,
    ad_body_capacity_em,
    ad_title_capacity_em,
    ad_title_fits,
    estimate_em,
    fit_prompter_size,
    prompter_width_in,
)


def test_ad_body_capacities_match_the_spec():
    # Spec: about 22 Korean syllables per line at 37 pt, about 17 next to a QR code.
    assert ad_body_capacity_em(37, qr=False) == pytest.approx(22.0, abs=0.05)
    assert ad_body_capacity_em(37, qr=True) == pytest.approx(17.0, abs=0.05)
    assert ad_body_capacity_em(32, qr=False) > ad_body_capacity_em(37, qr=False)


def test_estimate_em_counts_hangul_as_full_width():
    assert estimate_em("가나다") == 3.0
    assert estimate_em("가 나") == pytest.approx(2.3)
    assert estimate_em("abc") < 3.0


def test_title_fit():
    assert ad_title_capacity_em() == pytest.approx(19.1, abs=0.05)
    assert ad_title_fits("새가족 환영")
    assert not ad_title_fits("가" * 25)


def test_prompter_size_keeps_every_line_inside_the_safe_width():
    short = ["짧은 줄", "두 번째"]
    assert fit_prompter_size(short, LYRIC_MAX) == LYRIC_MAX
    long_line = ["넓은 들판 위로 바람 불어올 때 나의 노래도 함께 흐르네 영원히 영원히"]
    size = fit_prompter_size(long_line, LYRIC_MAX)
    assert size < LYRIC_MAX
    assert prompter_width_in(long_line[0], size) <= PROMPTER_MAX_WIDTH_IN + 1e-6
    assert round(size, 2) == size  # 0.01 pt steps
