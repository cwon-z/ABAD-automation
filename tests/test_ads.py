import random
import time

from conftest import LONG_TITLE, SHORT_TITLE, make_service

from abad.ads import (
    QR_HINT,
    AdImageLayout,
    AdPara,
    AdSlideLayout,
    _fit_group,
    _qr_para,
    best_grouping,
    build_ads,
    parse_ads,
    shorten_title,
    wrap_text,
)
from abad.textfit import GIMPO, ad_body_capacity_em, ad_title_fits, estimate_em


def test_parse_ads_items_lists_and_image_requests():
    items, stray = parse_ads("머리말\n● 하나\n- 가\n- 나\n본문입니다.\n● 둘\n포스터 사진을 띄워 주세요")
    assert stray == ["머리말"]
    assert [it.title for it in items] == ["하나", "둘"]
    assert [(p.kind, p.lines) for p in items[0].paras] == [("list", ["- 가"]), ("list", ["- 나"]), ("prose", ["본문입니다."])]
    assert not items[0].image_request
    assert items[1].image_request


def test_build_ads_lays_out_text_qr_and_image_slides(tmp_path):
    svc = make_service(tmp_path)
    res = build_ads(svc.ads.code_text, svc.ads.images)
    kinds = [(type(s).__name__, s.title) for s in res.slides]
    assert kinds == [
        ("AdSlideLayout", "새가족 환영"),
        ("AdSlideLayout", "겨울 수련회 신청"),
        ("AdSlideLayout", "겨울 수련회 신청"),
        ("AdImageLayout", "청년부 사진 공모전"),
        ("AdSlideLayout", LONG_TITLE),
    ]
    camp = [s for s in res.slides if isinstance(s, AdSlideLayout) and s.title == "겨울 수련회 신청"]
    # The QR code goes on the slide whose text asks people to sign up, not on the list.
    assert camp[0].qr is None and camp[1].qr is not None and camp[1].qr.name == "qr_camp.png"
    assert camp[0].paragraphs == [["- 일시 : 2030년 1월 15일(화) 오후 7시 30분"], ["- 장소 : 본당 2층"], ["- 회비 : 80,000원"]]
    image = next(s for s in res.slides if isinstance(s, AdImageLayout))
    assert image.image is not None and image.image.name == "poster.png"
    for s in res.slides:
        if isinstance(s, AdSlideLayout):
            assert s.size == 37.0
            cap = ad_body_capacity_em(s.size, s.qr is not None)
            assert all(estimate_em(line) <= cap for p in s.paragraphs for line in p)
            assert s.line_count <= 5
    assert res.qr_used == [("겨울 수련회 신청", "qr_camp.png")]


def test_long_title_is_reported_without_ai(tmp_path):
    svc = make_service(tmp_path)
    res = build_ads(svc.ads.code_text, svc.ads.images)
    assert res.shortened_titles == []
    assert any(LONG_TITLE in issue and "직접 줄여" in issue for issue in res.issues)


def test_long_title_is_shortened_by_the_ai_hook(tmp_path):
    svc = make_service(tmp_path)
    asked = []

    def shortener(title, capacity):
        asked.append((title, capacity))
        return SHORT_TITLE

    res = build_ads(svc.ads.code_text, svc.ads.images, ai_shortener=shortener)
    assert [t for t, _ in asked] == [LONG_TITLE]
    assert res.shortened_titles == [(LONG_TITLE, SHORT_TITLE)]
    assert res.slides[-1].title == SHORT_TITLE
    assert not any("직접 줄여" in issue for issue in res.issues)


def test_ai_answer_that_still_does_not_fit_is_ignored(tmp_path):
    svc = make_service(tmp_path)
    res = build_ads(svc.ads.code_text, svc.ads.images, ai_shortener=lambda title, cap: "가" * 40)
    assert res.shortened_titles == []
    assert any("직접 줄여" in issue for issue in res.issues)


def test_rule_based_title_shortening():
    title = "청년부 겨울 수련회 사전 모임 일정 및 장소 안내"
    assert not ad_title_fits(title)
    short = shorten_title(title)
    assert short == "겨울 수련회 사전 모임 일정 및 장소 안내"
    assert ad_title_fits(short)
    assert shorten_title("새가족 환영") == "새가족 환영"


def test_wrap_text_never_splits_a_date_or_time():
    text = "올해 겨울 수련회가 2030년 1월 15일(화) 오후 7시 30분부터 본당에서 열립니다."
    for capacity in (17.0, 22.0):
        lines = wrap_text(text, capacity)
        assert all(estimate_em(line) <= capacity for line in lines)
        joined = "\n".join(lines)
        assert "1월 15일(화)" in joined
        assert "오후 7시 30분" in joined


def test_wrap_text_keeps_phone_numbers_and_amounts_whole():
    text = "회비는 80,000원이며 문의는 010-1234-5678 번호로 연락해 주시고, 신청은 아래 링크(모바일 신청서)에서 해 주세요."
    lines = wrap_text(text, 17.0)
    assert any("80,000원" in line for line in lines)
    assert any("010-1234-5678" in line for line in lines)
    assert "".join(lines).replace(" ", "") == text.replace(" ", "")  # nothing lost or reordered


def test_image_request_without_an_image_falls_back_to_text(tmp_path):
    res = build_ads("● 포스터\n첨부한 이미지 띄워주세요", [])
    assert any("띄울 이미지가 카드에 없습니다" in issue for issue in res.issues)
    assert isinstance(res.slides[0], AdSlideLayout)


def test_no_items():
    res = build_ads("이번 주 광고 없음", [])
    assert res.slides == []
    assert any("광고 항목" in issue for issue in res.issues)


# -- the grouping search --------------------------------------------------------------------------
_WORDS = ["수련회", "신청은", "이번 주", "금요일까지", "청년부실에서", "받습니다", "회비는", "3만 원이며", "문의는",
          "010-1234-5678로", "해 주세요", "QR 코드로", "접수할 수", "있습니다", "모두 함께", "참여해 주세요"]


def _brute_force(paras, qr):
    """The original search over every split, kept as a reference for best_grouping."""
    n = len(paras)
    best = None
    for mask in range(1 << (n - 1)):
        groups, cur, cuts = [], [0], 0
        for i in range(1, n):
            if mask >> (i - 1) & 1:
                groups.append(cur)
                cur = [i]
                cuts += 3 if paras[i - 1].kind == paras[i].kind else 0
            else:
                cur.append(i)
        groups.append(cur)
        qr_slot = next((gi for gi, g in enumerate(groups) if any(QR_HINT.search(paras[k].text) for k in g)), 0) \
            if qr else -1
        fitted = []
        for gi, g in enumerate(groups):
            f = _fit_group([paras[k] for k in g], qr=gi == qr_slot)
            if f is None:
                break
            fitted.append(f)
        else:
            shrink = sum(37.0 - size for size, _ in fitted)
            lines = [sum(len(x) for x in w) for _, w in fitted]
            score = 10 * len(groups) + 15 * shrink + cuts + 0.1 * (max(lines) - min(lines))
            if best is None or score < best[0]:
                best = (score, [(g[0], g[-1] + 1, *f) for g, f in zip(groups, fitted, strict=True)])
    return best[1] if best else None


def _random_paras(rng):
    paras = []
    for _ in range(rng.randint(1, 9)):
        kind = rng.choice(["prose", "prose", "list"])
        count = rng.randint(1, 4) if kind == "list" else 1
        lines = [" ".join(rng.choice(_WORDS) for _ in range(rng.randint(1, 9))) for _ in range(count)]
        paras.append(AdPara(kind=kind, lines=lines))
    return paras


def test_grouping_matches_trying_every_split():
    rng = random.Random(20301206)
    for _ in range(150):
        paras = _random_paras(rng)
        qr = rng.random() < 0.5
        expected = _brute_force(paras, qr)
        got = best_grouping(paras, _qr_para(paras) if qr else -1)
        assert got == expected, [p.text for p in paras]


def test_grouping_of_a_long_item_is_fast():
    paras = [AdPara(kind="prose", lines=[f"{i}번째 안내 문장입니다. 자세한 내용은 청년부실에 문의해 주세요."]) for i in range(60)]
    started = time.perf_counter()
    groups = best_grouping(paras)
    assert time.perf_counter() - started < 5
    assert groups is not None and [g[0] for g in groups][0] == 0 and groups[-1][1] == 60
    assert all(a[1] == b[0] for a, b in zip(groups, groups[1:]))  # every paragraph, in order, once


def test_a_long_url_gets_a_size_where_it_fits():
    url = "https://forms.example.org/winter-retreat-xx"  # about 22.9 em: too wide at 37–36 pt, fits at 35
    assert ad_body_capacity_em(36, False) < estimate_em(url, GIMPO) <= ad_body_capacity_em(35, False)
    paras = [AdPara(kind="prose", lines=["신청은 아래 주소에서 해 주세요."]), AdPara(kind="list", lines=[url])]
    (start, end, size, wrapped), = best_grouping(paras)
    assert size == 35 and wrapped[1] == [url]
    # A word too wide at every size still gets a slide, at the size where it overflows least.
    huge = AdPara(kind="list", lines=["https://example.org/" + "x" * 60])
    (_, _, size, _), = best_grouping([huge])
    assert size == 32
