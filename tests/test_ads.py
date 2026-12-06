import random
import time

import pytest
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
    display_request,
    is_image_request,
    parse_ads,
    shorten_title,
    split_long_paras,
    wrap_para,
    wrap_text,
)
from abad.model import Attachment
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


# -- review fixes ---------------------------------------------------------------------------------------
def _img(name, width, height, caption=""):
    return Attachment(kind="image", name=name, block_id=name, caption=caption, path=f"assets/{name}",
                      width=width, height=height, status="downloaded")


def _text(slide):
    return " ".join(line for para in slide.paragraphs for line in para)


@pytest.mark.parametrize("line,asks", [
    ("첨부한 이미지 띄워주세요", True),
    ("(이미지를 띄워주세요)", True),
    ("- 첨부된 이미지 띄워주세요.", True),
    ("포스터 첨부했습니다. 화면에 띄워주세요.", True),
    ("- 첨부 파일 띄워주세요", True),
    ("포스터 화면에 띄워 주시기 바랍니다", True),
    ("포토존에서 찍은 사진을 보여주시면 간식을 드립니다.", False),
    ("프로필 사진을 사용해 명찰을 만들어 드립니다.", False),
    ("자세한 내용은 첨부된 사진을 참고해 주세요.", False),
    ("찍은 사진은 다음 주 화면에 띄워 드립니다.", False),
    ("포스터 이미지를 화면에 띄워 주시면 감사하겠습니다", True),
    ("첨부한 포스터 띄워 주실 수 있을까요?", True),
    ("포스터 띄워 주시고 광고 부탁드립니다", True),
    ("포스터 띄워 주시길 바랍니다", True),
    ("첨부 이미지 띄워주실래요?", True),
    ("포스터 화면에 띄워 주기 바랍니다", True),
    ("포스터를 화면에 띄워줬으면 좋겠습니다", True),
    ("포스터를 화면에 띄워 놓아 주세요", True),
    ("포스터 화면에 띄워 줄 수 있나요?", True),
    ("화면에 띄워 주시는 안내를 보고 신청해 주세요.", False),  # describes a noun; not a request
    ("포스터 띄워 줄 분을 찾습니다", False),
    ("인증 사진을 찍어 단톡방에 띄워 주세요.", False),  # sent to the group chat, not the screen
    ("행사 사진은 인스타에 띄워 주세요", False),
])
def test_only_display_instructions_are_image_requests(line, asks):
    assert is_image_request(line) is asks


@pytest.mark.parametrize("line,kind", [
    ("QR코드를 화면에 띄워 주세요", "qr"),
    ("(큐알 띄워주세요)", "qr"),
    ("첨부한 이미지 띄워주세요", "image"),
    ("화면에 띄워 주시는 QR코드로 신청해 주세요.", ""),
    ("신청 링크 https://forms.gle/AbQrSt 를 단톡방에 띄워 주세요", ""),
    ("아래 QR코드로 신청해 주세요.", ""),
])
def test_display_requests(line, kind):
    assert display_request(line) == kind


def test_a_request_to_show_the_qr_keeps_the_text_slide_and_puts_the_qr_on_it():
    code = ("● 겨울 수련회\n- 일시: 2031년 1월 15일(수) 오후 7시\n- 장소: 본당 2층\n"
            "● 겨울 수련회\n1월 10일까지 꼭 등록해 주세요.\nQR코드를 화면에 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600)])
    details, signup = res.slides
    assert type(signup).__name__ == "AdSlideLayout" and signup.qr is not None and details.qr is None
    assert "띄워" not in _text(signup) and "10일까지" in _text(signup)
    assert res.issues == ["캡션 없는 QR 이미지 'qr.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]
    missing = build_ads(code, [])
    assert missing.issues == ["광고 '겨울 수련회': 본문에 QR 언급이 있지만 QR 이미지가 없습니다."]


def test_a_sentence_about_photos_stays_text_and_the_poster_goes_to_the_item_that_asks():
    code = ("● 겨울 찬양 축제\n- 일시: 12월 20일(주일) 오후 1:30\n포토존에서 찍은 사진을 보여주시면 간식을 드립니다.\n"
            "● 성탄 발표회\n- 첨부한 이미지 띄워주세요.")
    res = build_ads(code, [_img("poster.png", 1080, 1350)])
    assert [(type(s).__name__, s.title) for s in res.slides] == [
        ("AdSlideLayout", "겨울 찬양 축제"), ("AdImageLayout", "성탄 발표회")]
    assert res.slides[1].image.name == "poster.png"
    assert "12월 20일(주일)" in _text(res.slides[0]) and "포토존" in _text(res.slides[0])
    assert res.issues == []


SPLIT_CAMP = ("● 겨울 수련회\n- 일시: 2031년 1월 15일(수) 오후 7시\n- 장소: 본당 2층\n- 회비: 80,000원\n"
              "● 겨울 수련회\n아래 QR코드로 1월 10일까지 신청해 주세요.")


@pytest.mark.parametrize("caption", ["수련회 신청", ""])
def test_the_qr_goes_to_the_part_of_a_split_item_that_asks_for_it(caption):
    res = build_ads(SPLIT_CAMP, [_img("qr.png", 600, 600, caption)])
    details, signup = res.slides
    assert details.qr is None and signup.qr is not None and signup.qr.name == "qr.png"
    assert details.paragraphs[0] == ["- 일시: 2031년 1월 15일(수) 오후 7시"]  # full width: one line
    assert not any("QR 이미지가 없습니다" in i or "찾지 못해" in i for i in res.issues), res.issues


def test_a_form_link_is_not_a_qr_mention():
    res = build_ads("● 설문\n설문은 https://forms.gle/abcQrStuv 에서 해 주세요.", [])
    assert not any("QR" in issue for issue in res.issues), res.issues


def test_dotted_dates_are_not_sentence_ends_and_stay_on_one_line():
    items, _ = parse_ads("● 축제\n겨울 찬양 축제가 2031. 12. 20.(토) 오후 1:30에 본당에서 열립니다.")
    assert len(items[0].paras) == 1
    for qr in (False, True):
        lines = wrap_para(AdPara("list", ["- 일시: 1. 15.(금) 오후 7시 ~ 1. 17.(주일) 오후 2시"]), 37.0, qr)
        assert lines == ["- 일시: 1. 15.(금) 오후 7시", "~ 1. 17.(주일) 오후 2시"]


@pytest.mark.parametrize("text,qr,expected", [
    ("겨울 수련회 사전 모임이 12/20(토) 오후 2시에 본당에서 있습니다", True,
     ["겨울 수련회 사전 모임이", "12/20(토) 오후 2시에 본당에서", "있습니다"]),
    ("겨울 수련회 사전 모임이 12.20(토) 오후 2시에 본당에서 있습니다", True,
     ["겨울 수련회 사전 모임이", "12.20(토) 오후 2시에 본당에서", "있습니다"]),
    ("- 기간: 2027년 1월 15일(금)~17일(주일) 2박 3일", False, ["- 기간: 2027년 1월 15일(금)", "~17일(주일) 2박 3일"]),
    ("- 기간: 2027년 1월 15일(금)~17일(주일) 2박 3일, 수양관", False,
     ["- 기간: 2027년 1월 15일(금)~17일(주일)", "2박 3일, 수양관"]),
])
def test_short_date_forms_and_ranges_are_kept_whole(text, qr, expected):
    assert wrap_text(text, ad_body_capacity_em(37, qr)) == expected


@pytest.mark.parametrize("body,paras", [
    ("처음 오신 분들을 환영합니다\n예배 후 로비에서 등록을 도와드립니다",
     [["처음 오신 분들을 환영합니다"], ["예배 후 로비에서 등록을 도와드립니다"]]),
    ("각 부서 발표 준비 바랍니다\n문의는 청년부 사무실로 해주세요",
     [["각 부서 발표 준비 바랍니다"], ["문의는 청년부 사무실로 해주세요"]]),
    # lines that stop mid-sentence carry on; sentences then end at their periods
    ("주차장이 좁아 가까운 공영주차장(시청, 도서관)을\n이용해 주시기 바랍니다. 차량을 가지고 오실 때\n"
     "쓸 수 있는 주차권이 안내 데스크에 있으니\n필요하신 분은 받아 가세요.",
     [["주차장이 좁아 가까운 공영주차장(시청, 도서관)을", "이용해 주시기 바랍니다."],
      ["차량을 가지고 오실 때", "쓸 수 있는 주차권이 안내 데스크에 있으니", "필요하신 분은 받아 가세요."]]),
    ("참여 방법\n로비에서 신청서를 받으세요.", [["참여 방법"], ["로비에서 신청서를 받으세요."]]),
    ("이번 주 금요일\n저녁 7시에 모입니다.", [["이번 주 금요일", "저녁 7시에 모입니다."]]),
])
def test_prose_paragraphs_end_where_a_statement_ends(body, paras):
    items, _ = parse_ads("● 안내\n" + body)
    assert [p.lines for p in items[0].paras] == paras
    assert all(p.kind == "prose" for p in items[0].paras)


def test_a_detail_line_without_a_space_after_the_dash_is_a_list_line():
    items, _ = parse_ads("● 금요집회\n-일시: 12월 11일(금) 오후 8시\n-장소: 본당")
    assert [(p.kind, p.lines) for p in items[0].paras] == [
        ("list", ["-일시: 12월 11일(금) 오후 8시"]), ("list", ["-장소: 본당"])]
    items, _ = parse_ads("● 날짜\n2031. 12. 20.(토) 오후에 모입니다.")
    assert items[0].paras[0].kind == "prose"  # a dotted date is not a numbered list


LONG = ("올해 겨울 수련회는 모든 지체가 함께 모여 말씀과 기도로 새해를 준비하는 귀한 시간이 될 것이며 "
        "이번에는 외부 강사님을 모시고 세 번의 집회와 소그룹 나눔 그리고 레크리에이션까지 알차게 준비하고 있으니 "
        "아직 신청하지 않으신 분들은 아래 QR코드로 신청하시고 많은 기도 부탁드립니다")


def test_a_paragraph_too_long_for_one_slide_is_cut_at_37pt_and_the_rest_laid_out_as_usual():
    code = "● 겨울 수련회\n" + LONG + "\n- 일시: 1월 15일(금)\n- 장소: 수양관\n- 회비: 8만원"
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회")])
    assert all(s.size == 37 and s.line_count <= 5 for s in res.slides)
    for s in res.slides:
        cap = ad_body_capacity_em(s.size, s.qr is not None)
        assert all(estimate_em(line) <= cap for para in s.paragraphs for line in para)
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(with_qr) == 1 and "QR코드로 신청" in _text(with_qr[0])
    assert res.slides[-1].paragraphs == [["- 일시: 1월 15일(금)"], ["- 장소: 수양관"], ["- 회비: 8만원"]]
    prose = "".join(_text(s) for s in res.slides[:-1])
    assert prose.replace(" ", "") == LONG.replace(" ", "")  # nothing lost or reordered
    assert any("여러 장으로 나눴습니다" in i for i in res.issues)
    paras = parse_ads("● x\n" + LONG)[0][0].paras
    assert split_long_paras(paras) == paras  # fits on one full-width slide at 32 pt: left alone
    pieces = split_long_paras(paras, qr_para=0)  # but not beside a QR code: cut in two
    assert len(pieces) == 2 and all(_fit_group([p], True) is not None for p in pieces)


def test_a_square_poster_for_an_image_item_is_not_taken_for_a_qr_code():
    res = build_ads("● 성탄 발표회\n- 첨부한 이미지 띄워주세요.", [_img("poster.png", 1080, 1080, "성탄 발표회")])
    assert isinstance(res.slides[0], AdImageLayout) and res.slides[0].image.name == "poster.png"
    assert res.issues == []
    # Uncaptioned, and no text item asks for a QR code: still the image item's picture, flagged for a check.
    res = build_ads("● 성탄 발표회\n- 첨부한 이미지 띄워주세요.", [_img("poster.png", 1080, 1080)])
    assert isinstance(res.slides[0], AdImageLayout) and res.slides[0].image.name == "poster.png"
    assert any("정사각형" in i for i in res.issues)


RUN_ON = ("이번 겨울 수련회는 2031년 1월 15일(수)부터 17일(금)까지 수양관에서 열리며 첫째 날에는 개회 예배와 조별 모임이 "
          "있고 둘째 날에는 오전 특강과 오후 체육 대회와 저녁 찬양 집회가 이어지며 마지막 날에는 파송 예배로 모든 일정을 "
          "마무리하게 되니 청년부 모든 지체들의 많은 관심과 참여와 기도를 부탁드립니다")


def test_a_sentence_too_long_for_one_slide_is_cut_where_a_reader_pauses():
    from abad.ads import AdPara

    pieces = split_long_paras([AdPara("prose", [RUN_ON])], qr_para=0)  # at QR width it can't fit one slide
    texts = [p.text for p in pieces]
    assert " ".join(texts) == RUN_ON
    assert [t.split()[-1] for t in texts[:-1]] == ["열리며", "이어지며"]  # not "…오후 체육" | "대회와 …"
    assert all(len(wrap_para(p, 37, True)) <= 5 for p in pieces)


def test_a_day_and_its_weekday_stay_on_one_line():
    for size in (37, 34, 33, 32):
        for qr in (False, True):
            lines = wrap_text(RUN_ON, ad_body_capacity_em(size, qr))
            assert not any(line.endswith(("15일", "17일")) for line in lines), (size, qr, lines)
