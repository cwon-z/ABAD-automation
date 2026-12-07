import random
import time

import pytest
from conftest import LONG_TITLE, SHORT_TITLE, make_service

from abad.ads import (
    BODY_SIZES,
    AdImageLayout,
    AdPara,
    AdSlideLayout,
    _fit_group,
    _qr_para,
    best_grouping,
    build_ads,
    display_request,
    image_kind,
    is_image_request,
    parse_ads,
    shorten_title,
    split_long_paras,
    strip_notes,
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


def _brute_force(paras, qr_para):
    """The original search over every split, kept as a reference for best_grouping. The QR code goes
    on the slide of paragraph qr_para (-1: no QR code)."""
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
        qr_slot = next((gi for gi, g in enumerate(groups) if qr_para in g), -1)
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
        qr_para = _qr_para(paras) if qr else -1
        expected = _brute_force(paras, qr_para)
        got = best_grouping(paras, qr_para)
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
    ("매일 읽은 뒤 인증 사진을 찍어 청년부 단체방에 띄워 주세요.", False),
    ("공지방에 포스터 띄워 주세요.", False),
    ("다음 주에 사진을 화면에 띄워 줄 거예요.", False),  # says what will happen; asks nothing
    ("화면에 띄워 주시는 수요예배 순서를 참고해 주세요.", False),
    ("풍선을 하늘에 띄워 주세요.", False),
    # the place before 띄워 decides, not a word elsewhere in the line
    ("밴드 모집 포스터 화면에 띄워 주세요.", True),
    ("SNS 홍보 이미지 띄워주세요", True),
    ("카톡으로 보내드린 이미지 띄워주세요", True),
    ("인스타 홍보용 포스터 화면에 띄워 주세요", True),
    ("단톡방에 올린 포스터 띄워 주세요", True),
    # other ways of asking
    ("포스터 띄워 줄래요?", True),
    ("포스터 띄워 준다면 감사하겠습니다.", True),
    ("포스터를 띄워서 광고해 주세요.", True),
    ("포스터 띄우고 광고는 짧게 해 주세요.", True),
    ("포스터 띄우기 부탁드립니다.", True),
    ("이미지 띄워 부탁드립니다.", True),
    ("포스터를 띄워 주시는 것이 좋겠습니다.", True),
    # other words for the picture
    ("웹자보 띄워주세요", True),
    ("배너 띄워 주세요", True),
    ("홍보물 화면에 띄워 주세요", True),
    ("카드뉴스 띄워주세요", True),
    ("QR코드가 들어간 포스터를 띄워 주세요", True),
    ("포스터 첨부했습니다. 띄워주세요.", True),  # the request names nothing: the sentence before does
    ("띄워 주세요. 포스터 첨부했습니다.", True),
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
    ("화면에 띄워 주시는 수련회 안내 QR코드로 1월 10일까지 신청해 주세요.", ""),
    ("휴대폰에 QR코드를 띄워 주세요.", ""),
    ("QRcode 화면에 띄워 주세요", "qr"),
    ("qr코드 띄워주세요", "qr"),
    ("QR 이미지 띄워 주세요", "qr"),  # the QR code's own picture
    ("아래 QR코드로 신청해 주세요. 꼭 띄워 주세요.", "qr"),
])
def test_display_requests(line, kind):
    assert display_request(line) == kind


@pytest.mark.parametrize("line,text,kinds", [
    ("1월 10일까지 아래 QR코드로 신청해 주세요. (QR코드 화면에 띄워 주세요)", "1월 10일까지 아래 QR코드로 신청해 주세요.", {"qr"}),
    ("1월 10일까지 아래 QR코드로 신청해 주세요. QR코드 화면에 띄워 주세요.", "1월 10일까지 아래 QR코드로 신청해 주세요.", {"qr"}),
    ("회비는 3만 원입니다. 첨부한 포스터 띄워 주세요!", "회비는 3만 원입니다.", {"image"}),
    ("(첨부한 포스터 띄워 주세요) 많은 참여 바랍니다.", "많은 참여 바랍니다.", {"image"}),
    ("포스터 첨부했습니다. 화면에 띄워주세요.", "", {"image"}),
    ("첨부한 포스터와 QR코드를 화면에 띄워 주세요", "", {"image", "qr"}),
    ("아래 QR코드로 신청해 주세요.", "아래 QR코드로 신청해 주세요.", set()),
    ("사진은 행사 후에 올려 드립니다. (QR코드 띄워 주세요)", "사진은 행사 후에 올려 드립니다.", {"qr"}),  # a promise stays
    ("포스터 보내 드렸습니다. 띄워 주세요", "", {"image"}),
])
def test_only_the_note_is_taken_out_of_its_line(line, text, kinds):
    assert strip_notes(line) == (text, kinds)


def test_notes_on_their_own_lines_and_after_the_title():
    items, _ = parse_ads("● 성경 읽기표 (이미지를 띄워주세요)\n"
                         "● 성탄 발표회 - 2부 - 포스터 띄워주세요\n"
                         "● 겨울 수련회\n1월 10일까지 신청해 주세요.\nQR코드 첨부했습니다.\n화면에 띄워 주세요.\n"
                         "● 바자회\n포스터 첨부합니다.\n띄워 주세요.")
    assert [(it.title, it.image_request, it.qr_request) for it in items] == [
        ("성경 읽기표", True, False), ("성탄 발표회 - 2부", True, False), ("겨울 수련회", False, True),
        ("바자회", True, False)]
    assert [p.lines for p in items[2].paras] == [["1월 10일까지 신청해 주세요."]]  # the notes to the operators are gone
    assert items[3].paras == []


def test_a_request_to_show_the_qr_keeps_the_text_slide_and_puts_the_qr_on_it():
    code = ("● 겨울 수련회\n- 일시: 2031년 1월 15일(수) 오후 7시\n- 장소: 본당 2층\n"
            "● 겨울 수련회\n1월 10일까지 꼭 등록해 주세요.\nQR코드를 화면에 띄워 주세요")
    res = build_ads(code, [_img("image.png", 600, 600)])
    details, signup = res.slides
    assert type(signup).__name__ == "AdSlideLayout" and signup.qr is not None and details.qr is None
    assert "띄워" not in _text(signup) and "10일까지" in _text(signup)
    # a square without a caption could be a poster: placed, and said so
    assert res.issues == ["캡션 없는 QR 이미지 'image.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]
    # its file name says it is a QR code, and only this item asks for one
    assert build_ads(code, [_img("qr.png", 600, 600)]).issues == []
    missing = build_ads(code, [])
    assert missing.issues == ["광고 '겨울 수련회': QR 코드를 띄워 달라고 했지만 QR 이미지가 없습니다."]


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
    assert [t.split()[-1] for t in texts[:-1]] == ["있고"]  # not "…오후 체육" | "대회와 …"
    # The QR code goes beside one piece only: the others fit at the full width, so two slides do, not three.
    beside = _qr_para(pieces)
    assert all(len(wrap_para(p, 37, k == beside)) <= 5 for k, p in enumerate(pieces))


def test_a_day_and_its_weekday_stay_on_one_line():
    for size in (37, 34, 33, 32):
        for qr in (False, True):
            lines = wrap_text(RUN_ON, ad_body_capacity_em(size, qr))
            assert not any(line.endswith(("15일", "17일")) for line in lines), (size, qr, lines)


def test_a_note_sharing_a_line_with_the_sign_up_keeps_the_sign_up():
    res = build_ads("● 겨울 수련회\n1월 10일까지 아래 QR코드로 신청해 주세요. (QR코드 화면에 띄워 주세요)",
                    [_img("qr.png", 600, 600)])
    (slide,) = res.slides
    assert slide.qr is not None and _text(slide) == "1월 10일까지 아래 QR코드로 신청해 주세요."


def test_the_qr_goes_to_the_part_that_names_it_not_the_part_with_the_note():
    code = ("● 겨울 수련회\n- 일시: 2031년 1월 15일(수) 오후 7시\n(QR코드 띄워 주세요)\n"
            "● 겨울 수련회\n아래 QR코드로 1월 10일까지 신청해 주세요.")
    details, signup = build_ads(code, [_img("qr.png", 600, 600, "수련회")]).slides
    assert details.qr is None and signup.qr is not None


def test_a_captioned_qr_for_a_text_item_is_not_taken_for_a_poster():
    code = ("● 성탄 축제\n첨부한 이미지 띄워주세요\n"
            "● 성탄 축제 봉사자 모집\n아래 QR코드로 신청해 주세요.")
    images = [_img("qr.png", 600, 600, "성탄 축제 봉사자 모집"), _img("poster.png", 1080, 1350)]
    res = build_ads(code, images)
    poster, signup = res.slides
    assert isinstance(poster, AdImageLayout) and poster.image.name == "poster.png"
    assert signup.qr is not None and signup.qr.name == "qr.png"
    assert res.issues == []


def test_an_uncaptioned_qr_goes_to_the_item_whose_note_asks_for_it():
    code = ("● 찬양팀 모집\n지원은 이번 주까지 받습니다.\n(QR코드 띄워 주세요)\n"
            "● 바자회\n물품 신청은 사무실에서 받습니다.")
    res = build_ads(code, [_img("qr.png", 600, 600)])
    assert res.slides[0].qr is not None and res.slides[1].qr is None
    two = build_ads("● 찬양팀 모집\n지원해 주세요. (QR코드 띄워 주세요)\n● 성가대 모집\n지원해 주세요. (QR코드 띄워 주세요)",
                    [_img("qr.png", 600, 600)])
    assert all(s.qr is None for s in two.slides)
    assert any("정하지 못했습니다" in i and "'찬양팀 모집'" in i and "'성가대 모집'" in i for i in two.issues), two.issues


def test_a_qr_for_an_item_shown_as_its_picture_is_reported():
    code = "● 성탄 축제\n첨부한 포스터와 QR코드를 화면에 띄워 주세요"
    res = build_ads(code, [_img("poster.png", 1080, 1350, "성탄 축제"), _img("qr.png", 600, 600, "성탄 축제 QR")])
    (slide,) = res.slides
    assert isinstance(slide, AdImageLayout) and slide.image.name == "poster.png"
    assert res.issues == ["QR 이미지 'qr.png' 는 이미지로 띄우는 '성탄 축제' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]
    res = build_ads(code, [_img("poster.png", 1080, 1350)])
    assert res.issues == ["광고 '성탄 축제': QR 코드도 띄워 달라고 했지만 QR 이미지가 없습니다."]


CLAUSES = [
    "새해를 준비하는 시간으로 2027년 1월 15일(금)~17일(주일) 2박 3일 동안 수양관에서 진행되는데",
    "외부 강사님을 모시고 말씀과 기도에 집중하는 시간을 가질 예정이며",
    "12월 25일(금) 오후 2시~5시 본당에서 이어지는데",
    "회비는 1인당 8만원(청년부 지원금 포함)이며",
    "현장 결제는 어려우니 미리 입금해 주시고",
    "조별 모임과 레크리에이션이 준비되어 있으며",
    "저녁에는 찬양 집회가 이어지고",
    "마지막 날에는 파송 예배로 모든 일정을 마무리하니",
    "참가비는 3만 원(식사 포함)이고",
    "오전 10시 ~ 오후 4시 사이에 등록 데스크를 운영하며",
]


@pytest.mark.parametrize("tilde", ["~", "～"])
def test_a_slide_never_ends_inside_a_range_or_before_brackets(tilde):
    rng = random.Random(7)
    clauses = [c.replace("~", tilde) for c in CLAUSES]
    for _ in range(40):
        sentence = " ".join(rng.sample(clauses, 8)) + " 많은 관심과 참여를 부탁드립니다"
        for qr in (-1, 0):
            pieces = [p.text for p in split_long_paras([AdPara("prose", [sentence])], qr_para=qr)]
            assert " ".join(pieces) == sentence
            for a, b in zip(pieces, pieces[1:]):
                assert not b.startswith((tilde, "(")) and not a.endswith((tilde, "-")), (a, b)


SCHEDULE = ("이번 청년부 겨울 수련회 주요 일정은 첫날 점심 식사(수양관 식당) 오후 개회 예배(본당) 둘째 날 새벽 경건회(자율 참석) "
            "오전 주제 강의(외부 강사 초청) 오후 조별 활동과 레크리에이션(체육관) 저녁 은혜의 밤 집회(성찬식 포함) 셋째 날 오전 "
            "파송 예배(전체) 점심 식사 후 단체 사진 촬영(정문 앞) 순서로 진행될 예정입니다")


def test_a_slide_ends_after_a_bracketed_phrase_when_a_sentence_has_no_other_pause():
    res = build_ads("● 청년부 겨울 수련회\n" + SCHEDULE, [_img("qr.png", 600, 600, "겨울 수련회")])
    first, second = ([line for para in s.paragraphs for line in para] for s in res.slides)
    assert first[-1].endswith(")") and second[0].startswith("오후 조별 활동과"), (first, second)
    assert res.slides[0].qr is not None and len(first) <= 5 and len(second) <= 5


@pytest.mark.parametrize("body,qr,first_ends_with", [
    ("이번 추수감사 바자회에서는 지역 농가에서 직접 보내 주신 사과, 단감, 대추, 고구마까지 청년부가 함께 준비한 장난감, 양말, "
     "중고 도서, 문구류를 올해 처음으로 선보이는 떡, 묵, 수정과, 약밥, 식혜, 김밥, 순대, 김치, 만두를 주일학교 아이들이 직접 "
     "만든 비누, 머그컵, 엽서, 책갈피, 팔찌, 쿠키, 잼, 양초와 함께 판매하고 남은 물품은 지역 복지관에 기증할 예정이오니 "
     "가정에서 쓰지 않는 물건도 사무실로 가져다주시기 바랍니다", False, "김치,"),
    ("11월 22일(주일) 점심시간에 교회 마당에서 열리는 사랑 나눔 바자회에서는 붕어빵, 강정, 순대, 핫도그, 김치, 도넛, 식혜, "
     "떡볶이, 전, 김밥, 어묵, 호떡, 약밥, 대추차와 함께 청년부가 준비한 문구류, 화분, 이불, 수건, 모자, 그릇, 목도리 등을 "
     "판매하며 수익금 전액은 지역 아동센터에 전달될 예정이오니 많은 관심과 참여 부탁드립니다", True, "약밥,"),
])
def test_a_long_list_is_cut_late_in_a_line_when_that_saves_a_slide(body, qr, first_ends_with):
    """A line of a long list holds many equally good commas; the one that saves a slide may be its last."""
    res = build_ads("● 바자회\n" + body, [_img("qr.png", 600, 600, "바자회 QR")] if qr else [])
    assert len(res.slides) == 2 and {s.size for s in res.slides} == {37}
    assert _text(res.slides[0]).endswith(first_ends_with)
    assert " ".join(_text(s) for s in res.slides) == body


@pytest.mark.parametrize("tilde", ["~", "～", "〜"])
@pytest.mark.parametrize("sentence", [
    "청년부 겨울 수련회는 1월 15일(금) {} 17일(주일) 2박 3일 동안 양평 수양관에서 열립니다",
    "성경학교 등록 데스크는 오전 10시 {} 오후 4시 사이에 교육관 1층 로비에서 운영됩니다",
    "청년부 수련회 신청 기간은 12월 1일(화) {} 12월 20일(주일)이며 회비는 8만 원입니다",
    "올해 겨울 성경학교는 2027. 1. 15.(금) {} 1. 17.(주일) 교육관에서 열립니다",
    "성탄 칸타타 연습은 12월 5일(토) 오후 2시 {} 5시 본당에서 진행되오니 성가대원은 모두 참석해 주세요",
])
def test_a_range_breaks_before_its_tilde_whichever_tilde_it_is(sentence, tilde):
    text = sentence.format(tilde)
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert not any(line.endswith(tilde) for line in lines), lines
            assert " ".join(lines) == text


def test_a_long_list_in_one_sentence_is_cut_quickly():
    body = "판매 품목은 " + ", ".join("떡빵귤차꿀"[k % 5] for k in range(150)) + " 입니다"
    start = time.perf_counter()
    res = build_ads("● 바자회\n" + body, [])
    assert time.perf_counter() - start < 3.0
    assert " ".join(_text(s) for s in res.slides) == body


def test_cutting_a_long_sentence_wraps_only_the_pieces_it_keeps(monkeypatch):
    from abad import ads

    wraps = []
    wrap_para = ads.wrap_para
    monkeypatch.setattr(ads, "wrap_para", lambda *args: wraps.append(args) or wrap_para(*args))
    body = "판매 품목은 " + ", ".join("떡빵귤차꿀"[k % 5] for k in range(150)) + " 입니다"
    res, _ = _cut("바자회", body, [_img("qr.png", 600, 600, "바자회")])
    assert len(res.slides) == 3 and res.slides[0].qr is not None
    # The lines of each piece it tries are counted from the whole sentence's own break points, and only the pieces
    # it keeps are wrapped afresh: wrapping every piece it tried, at both widths beside a QR code, took thousands of
    # wraps and most of the time.
    assert len(wraps) < 200


def test_the_lines_counted_for_part_of_a_sentence_are_those_its_wrap_takes():
    from abad.ads import _break_nodes, _measure, _part_path, _PartLines

    kept = ("청년부 새벽 기도회는 이번 주 월요~ 금요 새벽 5시 30분에 본당에서 모이고 송구영신 예배는 12월 31일(목) 오후 2시에 "
            "교육관 3층 세미나실에서 드리며 참가 대상은 만 19세 ~ 만 39세 청년이고 기타 교실은 초보자 ~ 중급자 누구나 "
            "함께하니 많이 와 주세요~ 감사합니다")
    for text in (RUN_ON, SCHEDULE, " ".join(CLAUSES), kept):
        nodes = _break_nodes(text, set())
        measured = _measure(text, nodes)
        for qr in (False, True):
            cap = ad_body_capacity_em(BODY_SIZES[0], qr)
            lines = _PartLines(measured, nodes, cap)
            for a in range(len(nodes)):
                for b in range(a + 1, min(a + 40, len(nodes))):
                    path = _part_path(measured, nodes, a, b, cap)
                    assert lines(a, b) == (len(path) - 1 if path else 1), (text[nodes[a].start : nodes[b].end], qr)


@pytest.mark.parametrize("amount", ["3만 원", "1만 5천 원", "2억 원", "30,000원"])
def test_amounts_in_words_stay_on_one_line(amount):
    text = f"이번 수련회 회비는 1인당 학생 {amount}, 청년 {amount}, 장년 {amount}이며 현장 등록도 가능합니다"
    for cap in (15.0, 16.0, 17.0, 18.0, 19.0, 20.0, 22.0):
        lines = wrap_text(text, cap)
        assert sum(line.count(amount) for line in lines) == 3, (cap, lines)


def _squeezed(text):
    return "".join(text.split())


def _cut(title, body, images=()):
    """The ads built from one card, and each slide's text; no word lost or moved."""
    res = build_ads(f"● {title}\n{body}", list(images))
    texts = [_text(s) for s in res.slides]
    assert _squeezed("".join(texts)) == _squeezed(body)
    return res, texts


def _on_one_slide(texts, phrase):
    """Whether one slide holds the whole phrase (a line may still break inside it)."""
    return any(_squeezed(phrase) in _squeezed(t) for t in texts)


def test_a_date_in_brackets_stays_on_the_slide_of_its_time():
    body = ("올해 예배 후에는 온 성도가 함께하는 애찬이 준비되어 있고 올해도 청년부와 주일학교가 함께 준비한 특별 순서가 이어질 "
            "예정이며 송구영신 예배일(12월 31일) 오전 11시에 본당에서 성탄 축하 예배를 드리고 새가족 여러분도 부담 없이 오셔서 "
            "함께 기뻐하는 시간이 되기를 바라며 많은 관심과 기도 부탁드립니다")
    _, texts = _cut("송구영신 예배", body, [_img("qr.png", 600, 600, "송구영신 예배")])
    assert _on_one_slide(texts, "예배일(12월 31일) 오전 11시에"), texts  # not "…예배일(12월 31일)" | "오전 11시에…"


def test_a_slide_does_not_end_on_brackets_that_belong_to_the_words_after_them():
    body = ("이번 여름 성경학교는 회비는 7월 25일까지 청년부 계좌로 입금해 주시고 올해는 외부 강사님을 모시고 세 번의 집회를 "
            "준비하고 있으며 교사로 섬기실 분들은 7월 첫 주까지 교육부에 알려 주시고 문의는 교육부 사무실(031-123-4567)로 해 "
            "주시고 성경학교(유치부·초등부) 교사 지원자는 7월 20일까지 교육부로 신청해 주시고 8월 2일(주일) 오후 2시에 본당에서 "
            "개회 예배로 시작하고 많은 관심과 기도 부탁드립니다")
    res, texts = _cut("여름 성경학교", body, [_img("qr.png", 600, 600, "여름 성경학교")])
    assert _on_one_slide(texts, "성경학교(유치부·초등부) 교사 지원자는"), texts
    assert not any(t.endswith(")") for t in texts[:-1]), texts
    assert len(res.slides) == 3 and all(len([ln for p in s.paragraphs for ln in p]) <= 5 for s in res.slides)


def test_a_place_ending_in_eseo_is_not_a_pause_to_end_a_slide_on():
    body = ("예배 후에는 온 성도가 함께하는 애찬이 준비되어 있으니 올해 성탄 예배는 찬양팀과 성가대와 주일학교 어린이들과 청년부 "
            "중창단이 함께 준비한 순서와 함께 성탄의 기쁨을 나누는 시간으로 12월 25일(금) 오전 11시에 본당에서 드리며 새가족 "
            "여러분도 부담 없이 오셔서 함께해 주시고 많은 관심과 기도 부탁드립니다")
    _, texts = _cut("성탄 예배", body)
    # Before its own verb a place is mid-phrase: not "…오전 11시에 본당에서" | "드리며 새가족 여러분도 …", though
    # that takes one slide less.
    assert [t.split()[-1] for t in texts[:-1]] == ["있으니", "드리며"], texts


# Two words a line may split but a reader takes as one phrase, so no slide ends between them, though that takes
# one more slide: a group acting as subject and what it does, a role and what it does, ~고 and its auxiliary verb.
ONE_PHRASE = {
    "새가족부에서 | 정성껏": (
        "신년 감사 예배",
        "올해 신년 감사 예배는 1월 3일(주일) 오후 7시에 본당에서 드리며 찬양팀의 특별 찬양과 청년부 중창단의 순서와 장년부 "
        "성가대의 찬양과 주일학교 어린이들의 율동이 차례로 이어지고 예배를 마친 뒤에는 새가족부에서 정성껏 준비한 떡과 음료를 "
        "예배에 오신 모든 분들께 나누어 드리는 시간이 준비되어 있으니 새가족 여러분도 부담 없이 오셔서 함께해 주시고 올 한 "
        "해도 청년부와 새가족부를 위한 많은 관심과 기도 부탁드립니다",
        ["이어지고", "있으니"],
    ),
    "교사로서 | 섬기실": (
        "여름 성경학교",
        "올해 여름 성경학교는 7월 마지막 주 금요일부터 주일까지 교육관에서 진행되니 유치부와 초등부와 중등부 각 반에서 "
        "아이들과 말씀과 찬양을 함께 나눌 귀한 성경학교에 교사로서 섬기실 분들은 7월 첫 주까지 청년부실로 신청해 주시고 교사 "
        "교육은 토요일 오후 2시에 교육관에서 진행되니 빠짐없이 참석해 주시고 많은 관심과 기도 부탁드립니다",
        ["진행되니", "주시고"],
    ),
    "모집하고 | 있으니": (
        "교사 모집",
        "올해 여름 성경학교는 7월 마지막 주 금요일부터 주일까지 교육관에서 진행되며 작년보다 많은 아이들이 등록할 것으로 "
        "보여 유치부와 초등부 아이들과 함께할 교사를 모집하고 있으니 청년들은 7월 첫 주까지 청년부실로 신청해 주시고 교사 "
        "교육은 토요일 오후 2시에 빠짐없이 참석해 주시고 많은 관심과 기도 부탁드립니다",
        ["있으니"],
    ),
    "드리고 | 난 후": (
        "성탄 축제",
        "올해 청년부 성탄 축제는 12월 20일(주일) 오후 2시에 본당에서 열리며 예배를 드리고 난 후 바로 교육관으로 이동해 "
        "성탄 축제 리허설을 하니 유치부와 초등부 어린이들의 성탄 발표와 중등부의 연극이 차례로 이어지고 작년보다 많은 분들이 "
        "함께할 것으로 보여 자리가 부족할 수 있으니 참석하실 분들은 12월 13일까지 아래 QR코드로 신청해 주시고 많은 관심과 "
        "기도 부탁드립니다",
        ["하니", "있으니"],
    ),
    "섬기고 | 계셨던": (
        "성탄 축제",
        "올해 청년부 성탄 축제는 12월 20일(주일) 오후 2시에 본당에서 열리며 그동안 주일학교 교사로 섬기고 계셨던 분들께 "
        "작은 감사 선물을 드리니 유치부와 초등부 어린이들의 성탄 발표와 중등부의 연극이 차례로 이어지고 작년보다 많은 분들이 "
        "함께할 것으로 보여 자리가 부족할 수 있으니 참석하실 분들은 12월 13일까지 아래 QR코드로 신청해 주시고 많은 관심과 "
        "기도 부탁드립니다",
        ["드리니", "있으니"],
    ),
    "찬양대에서 | 새로": (
        "성탄 축제",
        "올해 청년부 성탄 축제는 12월 20일(주일) 오후 2시에 본당에서 열리며 유치부와 초등부 어린이들의 성탄 발표와 중등부의 "
        "연극이 차례로 이어지고 찬양대에서 새로 준비한 성탄 찬양을 예배 시작 전에 다 같이 부르니 작년보다 많은 분들이 함께할 "
        "것으로 보여 자리가 부족할 수 있으니 예배 후에는 온 성도가 함께하는 애찬이 교육관 지하 식당에 준비되어 있으니 신청은 "
        "아래 QR코드로 해 주시면 됩니다",
        ["이어지고", "있으니"],
    ),
    "학생회에서 | 정성껏": (
        "성탄 축제",
        "올해 청년부 성탄 축제는 12월 20일(주일) 오후 2시에 본당에서 열리며 유치부와 초등부 어린이들의 성탄 발표와 중등부의 "
        "연극이 차례로 이어지고 학생회에서 정성껏 준비한 성탄 선물을 예배 후에 나누어 드리니 작년보다 많은 분들이 함께할 "
        "것으로 보여 자리가 부족할 수 있으니 예배 후에는 온 성도가 함께하는 애찬이 교육관 지하 식당에 준비되어 있으니 신청은 "
        "아래 QR코드로 해 주시면 됩니다",
        ["이어지고", "있으니"],
    ),
}


@pytest.mark.parametrize("phrase", ONE_PHRASE)
def test_a_slide_does_not_end_inside_what_a_reader_takes_as_one_phrase(phrase):
    title, body, cuts = ONE_PHRASE[phrase]
    _, texts = _cut(title, body)
    assert [t.split()[-1] for t in texts[:-1]] == cuts, texts


def test_a_slide_does_not_end_between_a_verb_and_the_auxiliary_after_it_even_beside_a_qr_code():
    body = ("올해 성탄절에는 청년부가 교회 근처에 홀로 계신 어르신들을 찾아가 따뜻한 도시락과 작은 선물을 전해 드리려고 하는데 "
            "작은 정성을 모아 이웃을 돕고 싶은 분들은 12월 13일까지 아래 QR코드로 신청해 주시고 도시락 포장은 12월 24일(목) "
            "오전 10시에 교육관에서 함께하니 시간 되시는 분들은 꼭 와 주세요")
    _, texts = _cut("성탄 나눔", body, [_img("qr.png", 600, 600, "성탄 나눔 신청")])
    assert [t.split()[-1] for t in texts[:-1]] == ["하는데", "주시고"], texts  # not "…이웃을 돕고" | "싶은 분들은 …"


@pytest.mark.parametrize("word, after, one", [
    ("모집하고", "있으니", True), ("돕고", "싶은", True), ("기도하고", "계시니", True), ("끝나고", "나서는", True),
    ("섬기고", "계셨던", True), ("기다리고", "계세요", True), ("마치고", "난", True), ("끝나고", "났을", True),
    ("나누려고", "합니다", True), ("드리려고", "하는데", True), ("모이려고", "할", True),  # ~려고 and 하다
    ("신청하고", "회비는", False), ("기도하고", "계획을", False), ("있고", "둘째", False),  # a new clause after ~고
    ("마치고", "난방은", False), ("기도하고", "말씀을", False), ("드리려고", "한복을", False),
    ("교사로서", "섬기실", True), ("새가족부에서", "정성껏", True), ("찬양팀에서", "준비한", True),
    ("찬양대에서", "새로", True), ("임원회에서", "결정한", True), ("목장에서", "준비한", True), ("3교구에서", "준비한", True),
    ("학생회에서", "정성껏", True), ("임원단에서", "결정한", True), ("운영진에서", "준비한", True),
    ("소그룹에서", "준비한", True), ("셀에서", "준비한", True),
    ("수련회에서", "받은", False), ("청년부실에서", "3개", False),  # an event or a room is a place, not a group
    ("학생회관에서", "3개", False), ("강단에서", "말씀을", False),
    ("본당에서", "드리며", True), ("청년부실에서", "모이니", True), ("본당에서", "교육관까지", True),
    ("교육관에서", "3개", False),  # a place before a clause of its own
])
def test_which_two_words_a_reader_takes_as_one_phrase(word, after, one):
    from abad.ads import _one_phrase

    assert _one_phrase(word, after) is one


@pytest.mark.parametrize("title, body, first_ends_with", [
    ("신년 감사 예배", "신년 감사 예배는 1월 3일(주일) 오후 7시에 본당에서 드리며 찬양팀의 특별 찬양과 청년부 중창단의 순서가 "
     "이어지고 새가족부에서 정성껏 준비한 떡과 음료를 예배에 오신 모든 분들께 나누어 드리니 참석하실 분들은 12월 27일까지 "
     "아래 QR코드로 신청해 주시고 많은 관심과 기도 부탁드립니다", "나누어 드리니"),
    ("성탄 예배", "작년보다 많은 분들이 함께할 것으로 보여 자리가 부족할 수 있으니 예배 후에는 교육관에서 따뜻한 차와 간식을 "
     "나누니 올해 성탄 예배는 12월 25일(금) 오전 11시에 본당에서 드리며 참석하실 분들은 12월 18일까지 아래 QR코드로 신청해 "
     "주시고 많은 관심과 기도 부탁드립니다", "본당에서 드리며"),
])
def test_a_piece_away_from_the_qr_code_is_cut_for_the_full_width(title, body, first_ends_with):
    # Measured beside the code, the first piece would have to end mid-phrase to fit two slides ("…새가족부에서" |
    # "정성껏 준비한 …", "…본당에서" | "드리며 …"); it will have the full width, where it ends at a pause.
    res, texts = _cut(title, body, [_img("qr.png", 600, 600, "신청")])
    assert len(texts) == 2 and texts[0].endswith(first_ends_with), texts
    assert [s.qr is not None for s in res.slides] == [False, True] and {s.size for s in res.slides} == {37.0}


QR_PARA = ("올해 청년부 성탄 축제는 12월 20일(주일) 오후 2시에 본당에서 열리며 아이들과 함께할 교사를 모집하고 있으니 올해 처음 "
           "오신 새가족 여러분도 부담 없이 오셔서 함께해 주시고 자세한 순서는 단톡방을 확인해 주시고 관심 있는 분들은 아래 "
           "QR코드로 신청해 주세요")


@pytest.mark.parametrize("short", ["- 일시: 12월 20일(주일) 오후 2시", "- 장소: 교육관 3층 세미나실", "많은 관심과 기도 부탁드립니다"])
def test_a_short_paragraph_before_a_cut_one_shares_the_slide_of_its_first_piece(short):
    # Filled to five lines at the full width, the first piece would leave the short paragraph a slide of its own, one
    # more than the sentence alone takes.
    alone, _ = _cut("성탄 축제", QR_PARA, [_img("qr.png", 600, 600, "신청")])
    res, texts = _cut("성탄 축제", f"{short}\n{QR_PARA}", [_img("qr.png", 600, 600, "신청")])
    assert len(res.slides) == len(alone.slides) == 2, texts
    assert res.slides[0].paragraphs[0] == [short] and res.slides[1].qr is not None
    assert texts[0].endswith("모집하고 있으니"), texts  # still at a pause


def test_a_short_paragraph_after_a_cut_one_shares_the_slide_of_its_last_piece():
    body = ("새가족부에서 정성껏 준비한 선물을 나누어 드리고 작년보다 많은 분들이 함께할 것으로 보여 자리가 부족할 수 있으니 회비는 "
            "1인당 2만 원이며 현장 결제는 어려우니 미리 입금해 주시고 올해 처음 오신 새가족 여러분도 부담 없이 오셔서 함께해 "
            "주시고 관심 있는 분들은 아래 QR코드로 신청해 주세요\n- 장소: 교육관 3층 세미나실")
    res, texts = _cut("성탄 축제", body, [_img("qr.png", 600, 600, "신청")])
    assert len(res.slides) == 2 and res.slides[1].qr is not None, texts
    assert res.slides[1].paragraphs[-1] == ["- 장소: 교육관 3층 세미나실"]
    assert texts[0].endswith("입금해 주시고"), texts


@pytest.mark.parametrize("before, after, head, tail", [
    (["- 장소: 교육관 3층 세미나실"], [], (1, 1), None),
    (["- 장소: 교육관 3층 세미나실", "- 회비: 2만 원"], [], (2, 2), None),  # alone, both take a slide
    ([], ["많은 관심과 기도 부탁드립니다"], None, (1, 1)),
    (["- 장소: 교육관 3층 세미나실"], ["많은 관심과 기도 부탁드립니다"], (1, 1), (1, 1)),
    # The short line shares the slide of the four lines before it already: no room is asked for.
    (["그동안 주일학교 교사로 섬기고 계셨던 분들께 작은 선물을 드리니 올해 처음 오신 새가족 여러분도 부담 없이 오셔서 함께해 "
      "주시고 자세한 순서는 단톡방을 확인해 주세요", "- 회비: 2만 원"], [], None, None),
    ([], [], None, None),
])
def test_only_paragraphs_that_would_take_a_slide_of_their_own_ask_a_cut_one_for_room(before, after, head, tail):
    from abad.ads import _room_beside

    paras = [AdPara("list" if t.startswith("-") else "prose", [t]) for t in before] + [AdPara("prose", [QR_PARA])]
    paras += [AdPara("prose", [t]) for t in after]
    k = len(before)
    whole = [_fit_group([p], j == k) is not None for j, p in enumerate(paras)]
    assert not whole[k]
    assert (_room_beside(paras, whole, k, k, -1), _room_beside(paras, whole, k, k, 1)) == (head, tail)


def test_after_seo_a_slide_ends_at_the_next_clause_instead():
    # ~서 leads into the verb after it: "…오셔서" | "함께해 주시고 …" reads worse than a cut after ~고.
    body = ("찬양팀으로서 성탄 예배를 섬기실 분들은 이번 주 토요일 연습에 꼭 와 주시고 올해 처음 오신 새가족 여러분도 부담 없이 "
            "오셔서 함께해 주시고 예배 후에는 온 성도가 함께하는 애찬이 준비되어 있으니 관심 있는 분들은 아래 QR코드로 신청해 주세요")
    _, texts = _cut("성탄 예배", body, [_img("qr.png", 600, 600, "성탄 예배 신청")])
    assert len(texts) == 2 and texts[0].endswith("오셔서 함께해 주시고"), texts


@pytest.mark.parametrize("tilde", ["~", "～", "〜"])
def test_a_tilde_after_a_sentence_end_is_its_tone_not_a_range(tilde):
    body = f"다음 주는 맛있는 떡국을 준비할 예정이에요{tilde} 많이 기대해 주세요{tilde} 새가족 여러분도 꼭 함께해요{tilde}"
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(body, ad_body_capacity_em(size, qr))
            assert " ".join(lines) == body and not any(line.startswith(tilde) for line in lines), lines
    # A list line ending in one is a sentence of its own: the sentence after it is its own paragraph.
    res, _ = _cut("성탄 트리 장식", f"- 일시: 12월 13일(토) 오후 2시\n- 장소: 본당 로비\n- 간식도 넉넉히 준비해 둘게요{tilde}\n"
                                "함께 장식할 분들은 청년부실로 오세요.")
    assert [" ".join(p) for p in res.slides[0].paragraphs][-2:] == [f"- 간식도 넉넉히 준비해 둘게요{tilde}",
                                                                    "함께 장식할 분들은 청년부실로 오세요."]
    # A tilde after a time, a number or any word that does not end a sentence is still a range.
    text = f"성경학교 등록 데스크는 오전 10시{tilde} 오후 4시 사이에 교육관 1층 로비에서 운영됩니다"
    for size in BODY_SIZES:
        assert not any(line.endswith(tilde) for line in wrap_text(text, ad_body_capacity_em(size, False)))


@pytest.mark.parametrize("tail", ["관심 있는 분들은 아래 QR코드로 신청해 주세요", "참석하실 분들은 아래 QR코드로 미리 신청해 주세요"])
def test_a_slide_ends_after_a_place_not_inside_its_name(tail):
    body = ("이번 주 수요일 저녁에는 교육관 3층 세미나실에서 성탄 음악회를 위한 마지막 리허설이 있으니 순서를 맡은 분들은 "
            "늦지 않게 와 주시고 올해 성탄절 오후에는 가평 들꽃하우스 본관에서 3개 교구 청년들과 새가족들이 함께 모여 "
            "성탄의 기쁨을 함께 나누는 작은 음악회가 올해도 어김없이 준비되어 있으니 " + tail)
    res, texts = _cut("성탄 음악회", body, [_img("qr.png", 600, 600, "음악회 신청")])
    # Not "…가평 들꽃하우스" | "본관에서…", nor one more slide cut at "성탄의 | 기쁨을".
    assert len(res.slides) == 2 and texts[0].endswith("가평 들꽃하우스 본관에서"), texts


@pytest.mark.parametrize("end", ["~", "～", " ~", "~^^", " ^^", " ♡", " !!"])
def test_no_line_holds_only_marks(end):
    for text in ("- 일시: 12월 20일(주일) 청년부실에서 오전 10시", "- 일시: 2026년 12월 20일(주일) 오후 2시",
                 "이번 주 금요일 청년부 모임에 맛있는 간식이 준비되어 있으니 많이 와 주세요",
                 "새가족 환영회에 오신 모든 분들 정말 감사합니다"):
        for size in BODY_SIZES:
            for qr in (False, True):
                lines = wrap_text(text + end, ad_body_capacity_em(size, qr))
                assert all(any(ch.isalnum() for ch in line) for line in lines), (size, qr, lines)
    # An open-ended start time ("오전 10시~", from 10 on) keeps its tilde; the line breaks after the place.
    res, _ = _cut("성탄 찬양 연습", "- 일시: 12월 20일(주일) 청년부실에서 오전 10시~\n- 대상: 성탄 찬양에 함께할 청년 누구나\n"
                               "- 준비물: 개인 악보와 필기도구")
    assert res.slides[0].paragraphs[0] == ["- 일시: 12월 20일(주일) 청년부실에서", "오전 10시~"]


@pytest.mark.parametrize("tone", ["~^^", "~♡", " ~", "~~", "~!", "～"])
def test_a_tone_tilde_stays_with_its_words_whatever_marks_it(tone):
    for text in (f"이번 주 금요일 청년부 모임에 맛있는 간식이 준비되어 있으니 많이 와 주세요{tone} 새가족 여러분도 환영합니다",
                 f"성탄 축제 준비로 다들 수고 많으셨어요 이번 주일 축제도 많이 참여해 주세용{tone} 자세한 내용은 단톡방을 확인해 주세요",
                 f"새가족 환영회에 오신 모든 분들 정말 감사합니당{tone} 다음 주에도 꼭 함께해요",
                 f"올해도 한 해 동안 청년부를 위해 섬겨 주신 모든 분들 수고 많았어 축하해{tone} 다음 주에도 꼭 함께해요",
                 # With a time after it, still its tone: no range starts with "…주세요" or "…예요".
                 f"성탄 축제 준비로 다들 수고 많으셨어요 이번 주일 축제도 많이 기대해 주세요{tone} 오후 2시에 본당에서 시작합니다",
                 f"새가족 등록은 오후 2시까지예요{tone} 3시부터는 환영회가 바로 시작되니 늦지 않게 와 주세요"):
        for size in BODY_SIZES:
            for qr in (False, True):
                lines = wrap_text(text, ad_body_capacity_em(size, qr))
                assert " ".join(lines) == text and not any(line[0] in "~～^♡!" for line in lines), (size, qr, lines)


@pytest.mark.parametrize("text", ["성경학교 등록 데스크는 오전 10시 ~ 오후 4시 사이에 교육관 1층 로비에서 운영되니 참고해 주세요",
                                  "청년부 겨울 수련회는 1월 15일(금)~17일(주일) 2박 3일 동안 양평 수양관에서 열립니다",
                                  "청년부 겨울 수련회 등록은 1월 15일(금) ~ 17일(주일) 교육관 1층 로비에서 받습니다",
                                  "점심 식사는 주일 예배 후~ 오후 2시까지 교육관 지하 식당에서 드실 수 있습니다",
                                  "올해 성탄 바자회는 오전~ 오후 내내 본당 앞마당에서 열리니 많이 들러 주세요",
                                  "이번 주 토요일 청년부 대청소는 10시~ 정오까지 교육관 전체에서 진행됩니다",
                                  # The end of a range after a word that leads it, or a word ending in 까지 close by.
                                  "- 일시: 12월 31일(목) 밤 10시 30분 ~ 익일 새벽 1시",
                                  "청년부 겨울 수련회 참가 대상은 만 19세 ~ 만 39세 청년이며 새가족도 누구나 함께할 수 있습니다",
                                  "송구영신 예배 후 떡국 나눔은 12월 31일(목) 밤 11시 ~ 다음 날 오전 1시까지 교육관에서 진행됩니다",
                                  "성탄 트리 장식은 12월 20일(주일) ~ 성탄절 전날까지 본당에 전시되니 오가며 많이 구경해 주시고 "
                                  "마음에 드는 장식에 투표해 주세요",
                                  "성탄 칸타타 연습은 12월 20일(주일) 오후 7시 ~ 예배 끝날 때까지 본당에서 진행되니 성가대원은 "
                                  "모두 참석해 주세요",
                                  # 유아 is a noun, not a word drawn out like 주세요오: a range.
                                  "여름 성경학교 등록은 유아 ~ 초등부 어린이 누구나 할 수 있으니 교육관에서 신청해 주세요",
                                  # An end led by 새해 or 내년, a school year, a word in 까지 four words on.
                                  "송구영신 기도회는 12월 31일(목) 밤 11시 ~ 새해 1월 1일(금) 새벽 1시 본당에서 드리니 많이 "
                                  "참석해 주세요",
                                  "청년부 겨울 방학 특별 새벽기도회는 12월 28일(월) ~ 내년 1월 2일(토) 매일 새벽 5시 30분에 본당에서 "
                                  "드립니다",
                                  "청년부 겨울 수련회 참가 대상은 중1 ~ 고3 학생과 청년이며 새가족도 누구나 함께할 수 있으니 신청해 "
                                  "주세요",
                                  "성탄 칸타타 연습은 12월 20일(주일) 오후 7시 ~ 모든 순서가 끝날 때까지 본당 성가대석에서 진행되니 "
                                  "모두 참석해 주세요",
                                  # A day told by the word before it, or an end led by 이튿날, 다음 주, 첫 or a feast.
                                  "성탄 트리 장식은 12월 20일(주일) ~ 성탄절 당일 본당 로비에서 진행되니 많은 참여 부탁드립니다",
                                  "바자회 물품은 12월 13일(주일) ~ 바자회 전날 교육관 1층 로비에서 받으니 많은 협조 부탁드립니다",
                                  "청년부 수련회는 12월 26일(금) 오후 ~ 이튿날 오전 수양관에서 열리며 자세한 일정은 단톡방을 "
                                  "확인해 주세요",
                                  "교사 신청 기간은 12월 6일(주일) ~ 다음 주 토요일이며 신청하신 분들은 교사 교육에 꼭 참석해 "
                                  "주세요",
                                  "새해 특별 새벽기도회는 1월 4일(월) ~ 첫 주일 새벽 본당에서 드리니 많은 참여 부탁드립니다",
                                  "성탄 축제 리허설은 12월 24일(목) 오후 ~ 성탄절 아침 본당에서 진행되니 찬양팀은 미리 모여 "
                                  "주세요"])
def test_a_range_tilde_never_ends_a_line(text):
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            # It may start a line, before the end of its range ("~ 오후 4시"), but never end one.
            assert _squeezed("".join(lines)) == _squeezed(text), lines
            assert not any(line.endswith("~") for line in lines), (size, qr, lines)


@pytest.mark.parametrize("day, time", [("31일(목)", "오후 2시"), ("12월 31일(목),", "오후 2시"), ("12월 31일 목요일", "오후 2시"),
                                       ("[12월 31일]", "오후 2시"), ("12월 31일（목）", "오후 2시"), ("(12월 31일, 목)", "오후 2시"),
                                       ("12월 20일 주일", "오후 2시"), ("12월 20일(주일)", "점심 12시"),
                                       ("12월 20일(주일)", "정오")])
def test_a_day_stays_on_the_line_of_its_time_in_any_form(day, time, monkeypatch):
    import re

    from abad import ads

    texts = (f"청년부 새해 첫 모임이 송구영신 예배일 {day} {time}에 교육관 3층 세미나실에서 있습니다",
             f"성탄 칸타타 리허설은 {day} {time}에 본당에서 진행되니 성가대원은 모두 참석해 주세요")
    caps = [ad_body_capacity_em(size, qr) for size in BODY_SIZES for qr in (False, True)]
    wraps = [(text, cap, wrap_text(text, cap)) for text in texts for cap in caps]
    # Split only where together they would take one more line: forced together, they do.
    monkeypatch.setattr(ads, "PROTECTED", [*ads.PROTECTED, re.compile(re.escape(day) + r"\s+" + re.escape(time))])
    for text, cap, lines in wraps:
        if any(a.endswith(day) and b.startswith(time) for a, b in zip(lines, lines[1:])):
            assert len(wrap_text(text, cap)) > len(lines), lines


def test_tone_tildes_do_not_slow_a_long_card():
    body = " ".join(("이번 주에도 맛있는 간식 준비했어요~", "많이 와 주세요~^^", "새가족 여러분도 환영해용~", "같이 찬양해요 ~",
                     "기대해 주세요~♡", "오후 2시~ 4시 본당이에요~")[k % 6] for k in range(120))
    start = time.perf_counter()
    _cut("청년부 소식", body, [_img("qr.png", 600, 600, "신청")])
    assert time.perf_counter() - start < 3.0  # about 0.2 s; generous for a slow machine


@pytest.mark.parametrize("day", ["31일(목) 오후 2시에", "12월 31일 목요일 오후 2시에", "[12월 31일] 오전 11시에",
                                 "12월 31일(목), 오후 2시에"])
def test_a_day_kept_with_its_time_never_shrinks_the_text(day):
    body = (f"청년부 송구영신 예배는 이번 달 {day} 본당 2층 대예배실에서 드리며 예배 후에는 다 같이 교육관 1층 로비에서 "
            "떡국을 함께 나누니 새가족 여러분도 부담 없이 오셔서 함께해 주시고 많은 관심과 기도 부탁드립니다")
    res, texts = _cut("송구영신 예배", body)
    # Together, the day and its time would take a sixth line at 37 pt and the text a smaller size: they split.
    assert [s.size for s in res.slides] == [37.0], texts


def test_words_kept_together_never_take_a_line(monkeypatch):
    texts = [f"{start} {middle} {end}"
             for start in ("청년부 송구영신 예배는 이번 달", "성탄 칸타타 마지막 리허설은")
             for middle in ("31일(목) 오후 2시에", "12월 31일 목요일 오후 2시에", "[12월 31일] 오전 11시에",
                            "12월 31일(목), 오후 2시에", "(12월 31일, 목) 오전 11시에", "이번 주 월요~ 금요 새벽 5시에",
                            "12월 20일 주일 오후 2시에")
             for end in ("본당 2층 대예배실에서 드리니 많이 참석해 주세요",
                         "교육관 3층 세미나실에서 있으니 순서를 맡은 분들은 늦지 않게 와 주세요")]
    caps = [ad_body_capacity_em(size, qr) for size in BODY_SIZES for qr in (False, True)]
    kept = [wrap_text(text, cap) for text in texts for cap in caps]
    monkeypatch.setattr("abad.ads._KEEP_TOGETHER", [])  # no day kept with its time, no weekday range kept whole
    free = [wrap_text(text, cap) for text in texts for cap in caps]
    assert all(len(k) <= len(f) for k, f in zip(kept, free))
    assert kept != free  # and it does keep some together


def test_an_open_ended_time_breaks_before_its_place_in_brackets():
    text = "- 일시: 12월 20일(주일) 오후 2시~(교육관 3층 세미나실)"
    for qr in (False, True):
        assert wrap_text(text, ad_body_capacity_em(37.0, qr)) == ["- 일시: 12월 20일(주일) 오후 2시~", "(교육관 3층 세미나실)"]
    res, _ = _cut("성탄 찬양 연습", f"{text}\n- 대상: 성탄 찬양에 함께할 청년 누구나\n- 준비물: 개인 악보와 필기도구",
                  [_img("qr.png", 600, 600, "찬양 연습 신청")])
    assert len(res.slides) == 1 and res.slides[0].size == 37.0
    # A run of tildes stays whole: never "오후 2시~" | "~4시".
    text = "성탄 찬양 연습은 12월 20일(주일) 오후 2시~~4시 교육관 3층 세미나실에서 모이니 늦지 않게 와 주세요"
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert not any(line.endswith("~") for line in lines), (size, qr, lines)


@pytest.mark.parametrize("text", [
    "성탄 축제 준비하느라 다들 정말 고마워~ 12월 20일(주일) 오후 2시 본당에서 만나요",
    "이번 주일에는 오랜만에 다 같이 모여~ 12월 20일(주일) 오후 2시 본당에서 성탄 축제가 열립니다",
    "새가족 환영회에 맛있는 간식 많이 준비했어~ 3시부터는 환영회가 바로 시작되니 늦지 않게 와 주세요",
    "올해 성탄 축제는 정말 좋아~ 2시부터 본당에서 시작하니 새가족 친구들도 꼭 데려와 주세요",
    "예배 끝나고 다 같이 떡볶이 먹으러 갈래~ 4시에 교육관 1층 로비에서 기다릴게요",
    "다들 성탄 축제 준비하느라 정말 수고 많았지~ 12월 20일(주일) 오후 2시에 본당에서 꼭 만나요",
    "새가족 환영회에 친구들도 꼭 데려와줘~ 12월 20일(주일) 오후 2시 교육관 3층 세미나실이에요",
    "이번 주일에는 오랜만에 다 같이 모여~ ^^ 오후 2시에 본당에서 성탄 축제가 시작합니다",
    # 자 ends nouns too (초보자 ~ 중급자), but with no space before the tilde it is this casual ending, and with one
    # it is too when the word is plainly "let's" or a time comes next, which no person ranges to.
    "예배 끝나고 다 같이 떡볶이 먹으러 가자~ 4시에 교육관에서 기다릴게요 늦지 않게 와 주세요",
    "이번 겨울에도 다 같이 수련회 가자 ~ 신청은 1월 5일까지 아래 QR코드로 하시면 됩니다",
    "이번 주 토요일에는 청년부 다 같이 모이자 ~ 오후 2시에 청년부실에서 성탄 축제 마지막 준비를 합니다",
    "올해 마지막 청년부 모임이니 다 같이 만나자 ~ 12월 27일(주일) 오후 2시에 본당 앞마당에서 기다릴게요",
    "이번 주일 예배 후에 청년부 다 같이 모이자 ~ 맛있는 간식과 작은 선물을 준비했으니 새가족 친구들도 꼭 데려와 주세요",
    "새해에도 기쁜 마음으로 찬양을 부르자 ~ 찬양팀은 토요일 연습에 늦지 않게 와 주시고 많은 기도 부탁드립니다",
    "이번 수련회에서 마음껏 즐기자 ~ 회비는 1인당 2만 원이며 신청은 아래 QR코드로 해 주시면 됩니다",
    "올해 겨울 수련회도 다 같이 힘차게 달려가자 ~ 신청은 아래 QR코드로 하시면 되고 회비는 현장에서 받습니다",
    # 네 ends no noun a range starts from, spaced or not.
    "성탄 칸타타 연습 정말 수고 많았네 ~ 다음 주 토요일 오후 3시에 교육관에서 마지막 리허설이 있어요",
    "벌써 올해도 한 해가 다 갔네 ~ 남은 한 주도 청년부 모두 건강하게 지내고 주일에 본당에서 만나요",
    # Drawn out, or a cheer.
    "새가족 환영회에 많이 와 주세요오~ 맛있는 간식과 작은 선물이 준비되어 있으니 부담 없이 오셔서 함께해 주세요",
    "이번 수련회 신청 마감이 얼마 안 남았어요 서둘러 주세요옹~ 1월 5일까지 아래 QR코드로 신청할 수 있습니다",
    "수련회 준비팀 모두 정말 수고 많으셨습니다 화이팅~ 다음 주에도 기쁜 마음으로 교육관에서 다 같이 만나요",
    "겨울 수련회 준비하느라 모두 고생 많았어요 파이팅~ 다음 주 토요일 오후 2시에 청년부실에서 마지막 점검을 해요",
    "성탄 축제 끝나고 다 같이 떡볶이 먹으러 가즈아~ 4시에 교육관에서 기다릴게요 늦지 않게 와 주세요",
    "올해도 청년부를 위해 기도해 주신 모든 분들께 감사드려요 할렐루야~ 다음 주에도 기쁜 마음으로 만나요",
    "올 한 해도 청년부와 함께해 주신 모든 분들께 감사드려요 아멘~ 다음 주일 오후 2시에 본당에서 다 같이 감사 예배를 드려요",
    "올 한 해도 청년부와 함께해 주셔서 감사합니다 메리 크리스마스~ 12월 25일(금) 오전 11시 성탄 예배에서 만나요",
    "올해 성탄 축제도 최고~ 다음 주 토요일 오후 3시에 교육관에서 마지막 리허설이 있으니 순서를 맡은 분들은 와 주세요",
    "새가족 여러분 환영~ 예배 후 교육관 1층 로비에서 작은 환영 모임이 있으니 다 같이 와 주세요",
    "이번 주 금요일 청년부 모임에 다 모여라~~ 맛있는 간식이 준비되어 있으니 많이 와 주세요",
    "수련회 준비하느라 다들 고생했어 진짜 대박~ 다음 주에도 기쁜 마음으로 본당에서 만나요",
    "성탄 칸타타 준비팀 모두 홧팅~ 다음 주 토요일 오후 3시에 교육관에서 마지막 리허설이 있어요",
    "올 한 해도 청년부를 위해 기도해 주신 모든 분들께 감사드려요 샬롬~ 다음 주일에 본당에서 다 같이 만나요",
    "청년부 새가족 여러분의 등록을 진심으로 축하~ 12월 20일(주일) 오후 2시에 교육관에서 환영회가 있어요",
    "이번 주 금요일 청년부 모임에 맛있는 간식이 준비되어 있으니 다 같이 고고~ 3시에 교육관 1층 로비에서 만나요",
    "성탄 축제 준비로 다들 수고 많으셨어요 이번 주도 렛츠고~ 12월 20일(주일) 오후 2시에 본당에서 모여요",
    "새가족 환영회가 이번 주일에 청년부실에서 열립니다 청년부 출동~ 2부 예배 후에 다 같이 모여 주세요",
    "드디어 겨울 수련회가 다가왔어요 얏호~ 1월 15일(금) 오후 2시에 교육관 앞에서 출발합니다",
    # More let's-forms, spaced from the tilde.
    "이번 주 금요일 저녁에도 청년부실에서 다 같이 힘내자 ~ 맛있는 간식도 넉넉히 준비했으니 친구들과 함께 와 주세요",
    "올해 마지막 모임이니 모두 끝까지 즐겁게 지내자 ~ 새가족 여러분도 부담 없이 오셔서 함께해 주세요",
    "이번 성탄 축제도 우리 손으로 직접 만들자 ~ 소품 준비는 청년부실에서 함께하니 많이 와 주세요",
])
def test_a_casual_ending_keeps_its_tone_tilde_even_before_a_time(text):
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert _squeezed("".join(lines)) == _squeezed(text), lines
            assert not any(line[0] in "~^" for line in lines), (size, qr, lines)


@pytest.mark.parametrize("text", ["청년부 신년 특별새벽기도회는 새해~ 1월 9일(금)까지 매일 새벽 5시 30분에 본당에서 드리니 많이 참석해 주세요",
                                  "청년부 송년 감사 편지는 올해~ 12월 27일(주일)까지 교육관 1층 로비의 우체통에 넣어 주시면 됩니다",
                                  "찬양팀 기타 교실은 매주 토요일 오후 2시에 교육관에서 열리며 기타를 처음 잡아 보는 초보자 ~ "
                                  "중급자 누구나 참여할 수 있습니다",
                                  "새가족 환영회는 새신자 ~ 등록 1년 차 성도 누구나 함께할 수 있으니 부담 없이 청년부실로 와 주세요",
                                  "주일학교 교사 모임은 봉사 첫해 ~ 3년 차 선생님들이 12월 27일(주일) 오후 2시에 교육관에서 "
                                  "함께하니 꼭 참석해 주세요"])
def test_a_noun_that_ends_like_a_casual_word_still_starts_a_range(text):
    # 새해, 올해 and 첫해 end like 축하해, and with a space before the tilde 초보자 and 새신자 like 가자, but a range
    # starts there: its tilde stays with the end of the range.
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert not any(line.endswith("~") for line in lines), (size, qr, lines)


@pytest.mark.parametrize("word, tone", [
    ("기도하자", True), ("모이자", True), ("만나자", True), ("나누자", True), ("드리자", True), ("즐기자", True),
    ("가자", True), ("달려가자", True), ("돌아오자", True), ("해보자", True), ("먹자", True),
    ("힘내자", True), ("보내자", True), ("지내자", True), ("만들자", True), ("뛰자", True), ("마시자", True),
    ("외우자", True), ("채우자", True), ("살자", True), ("말자", True), ("가보자", True), ("나가자", True),
    ("힘내보자", True), ("놀러가자", True),
    ("초보자", False), ("새신자", False), ("참가자", False), ("후보자", False), ("봉사자", False), ("기자", False),
    ("안내자", False), ("배우자", False),
])
def test_a_spaced_tilde_after_ja_is_a_tone_only_after_lets(word, tone):
    # With a space before the tilde and no time after it, 자 is "let's" only on a verb: after a person a range starts.
    from abad.ads import _scored

    assert ("~" not in _scored(f"이번 겨울 수련회 {word} ~ 자세한 내용은 단톡방을 확인해 주세요")) is tone


def test_a_slide_does_not_end_inside_a_range_between_two_nouns():
    body = ("찬양팀 기타 교실은 12월 5일(토)부터 매주 토요일 오후 2시에 교육관 3층 세미나실에서 열리며 기타를 처음 잡아 보는 "
            "초보자 ~ 중급자 누구나 참여할 수 있고 기타가 없는 분들께는 교회에서 연습용 기타를 빌려 드리니 관심 있는 분들은 "
            "아래 QR코드로 신청해 주시고 궁금한 점은 찬양팀 단톡방에 남겨 주세요")
    _, texts = _cut("찬양팀 기타 교실", body, [_img("qr.png", 600, 600, "기타 교실 신청")])
    assert len(texts) == 2
    assert texts[0].endswith("참여할 수 있고")  # not "…초보자 ~" | "중급자 누구나 …"


@pytest.mark.parametrize("days", ["월요~ 금요", "화요~ 목요", "월요일 ~ 금요일", "(월)~(금)", "월~금"])
def test_a_range_of_weekdays_stays_on_one_line_if_it_can(days, monkeypatch):
    import re

    from abad import ads

    texts = (f"청년부 새벽 기도회는 이번 주 {days} 새벽 5시 30분에 본당에서 모이니 많이 참석해 주시기 바랍니다",
             f"청년부 성경 통독반은 매주 {days} 저녁 8시에 교육관 3층 세미나실에서 모이니 많이 참석해 주세요")
    caps = [ad_body_capacity_em(size, qr) for size in BODY_SIZES for qr in (False, True)]
    wraps = [(text, cap, wrap_text(text, cap)) for text in texts for cap in caps]
    monkeypatch.setattr(ads, "PROTECTED", [*ads.PROTECTED, re.compile(re.escape(days))])
    for text, cap, lines in wraps:
        assert _squeezed("".join(lines)) == _squeezed(text), lines
        assert not any(line.endswith("~") for line in lines), lines
        if any(line.startswith("~") for line in lines):  # "~ 금요일" leads a line only if whole it takes one more
            assert len(wrap_text(text, cap)) > len(lines), lines


@pytest.mark.parametrize("text", ["성탄 찬양 연습은 12월 20일(주일) 본당에서 오전 10시~ 진행됩니다",
                                  "성탄 찬양 연습은 12월 20일(주일) 청년부실 오후 2시~ 모입니다",
                                  "성탄 찬양 연습은 12월 20일(주일) 본당 2층 저녁 7시~ 시작합니다",
                                  "성탄 찬양 연습은 12월 20일(주일) 오후 2시~ 교육관 3층 세미나실에서 있습니다",
                                  # 까지 ends the way from 본당, not a range from 10
                                  "성탄 찬양 연습은 12월 20일(주일) 오전 10시~ 본당에서 교육관까지 자리를 옮기며 진행됩니다",
                                  # nor, after a clause ends, how long it goes on
                                  "청년부 성탄 바자회는 12월 19일(토) 오전 10시~ 시작되며 오후까지 교육관 1층 로비에서 열리니 많이 "
                                  "들러 주세요",
                                  "청년부 대청소는 이번 주 토요일 오전 10시~ 진행하며 점심까지 함께 먹으니 많이 와 주세요",
                                  # 당일 after a clause ends, or in 당일치기, ends no range
                                  "청년부 성탄 바자회는 12월 19일(토) 오전 10시~ 시작되니 당일 교육관 1층 로비로 많이 들러 "
                                  "주세요",
                                  "청년부 가을 소풍은 이번 주 토요일 오전 9시~ 당일치기로 다녀오니 늦지 않게 교육관 앞으로 와 "
                                  "주세요"])
def test_an_open_ended_time_keeps_its_tilde_before_a_verb_or_a_place(text):
    # "오전 10시~" is from 10 on: no end of a range follows, so no line starts with its tilde.
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert _squeezed("".join(lines)) == _squeezed(text), lines
            assert not any(line.startswith("~") for line in lines), (size, qr, lines)


def test_a_range_between_two_words_may_still_break_before_its_tilde():
    # Not "유아~초등" moved whole to the next line, which takes one more.
    lines = wrap_text("이번 주 토요일 청년부 대청소는 유아~초등 3학년 교육관 전체에서 진행됩니다", ad_body_capacity_em(34.0, True))
    assert lines == ["이번 주 토요일 청년부 대청소는 유아", "~초등 3학년 교육관 전체에서 진행됩니다"]


@pytest.mark.parametrize("text, surely", [
    ("청년부 겨울 수련회 참가 대상은 만 19세 ~ 만 39세 청년입니다", True),  # the end of a range follows
    ("성탄 트리는 12월 20일(주일) ~ 성탄절 전날까지 본당에 전시됩니다", True),
    ("찬양팀 기타 교실은 초보자 ~ 중급자 누구나 함께합니다", True),  # apart from a word that is no time
    ("성탄 찬양 연습은 오전 10시 ~ 진행됩니다", False),  # from 10 on
    # A tone these rules do not know, stuck to its word with plain words after it.
    ("다음 주일은 청년부 새가족 환영 주일~ 예배 후 교육관에서 모입니다", False),
    ("이번 주 토요일 교육관 앞에서 수련회 출발~ 자세한 내용은 단톡방을 확인해 주세요", False),
])
def test_only_a_tilde_that_surely_joins_a_range_is_kept_from_the_end_of_a_line(text, surely):
    from abad.ads import _scored, _surely_a_range

    scored = _scored(text)
    assert _surely_a_range(scored, scored.index("~")) is surely


def test_a_tilde_these_rules_cannot_read_may_end_a_line():
    # Kept from a line's end like a range tilde, it would end the first line mid-phrase: "…환영 주일~ 예배 후" |
    # "교육관 1층 로비에서 …".
    text = "다음 주일은 청년부 새가족 환영 주일~ 예배 후 교육관 1층 로비에서 작은 환영 모임이 있으니 다 같이 와 주세요"
    assert wrap_text(text, ad_body_capacity_em(33.0, False)) == [
        "다음 주일은 청년부 새가족 환영 주일~", "예배 후 교육관 1층 로비에서 작은 환영 모임이 있으니", "다 같이 와 주세요"]


def test_a_long_run_of_tildes_is_quick():
    body = "~".join(str(k % 9 + 1) for k in range(3000))  # 5,999 characters and not one space
    start = time.perf_counter()
    _cut("안내", body)
    # About 0.7 s, in step with the text's length. Scanning back over the whole run at each tilde grew with its square.
    assert time.perf_counter() - start < 4.0


@pytest.mark.parametrize("text", ["이번 주일에는 오랜만에 다 같이 모이고~ ^^ 오후 2시에 본당에서 성탄 축제가 시작합니다",
                                  "성탄 축제 준비로 다들 수고 많으셨고 이번 주일 축제도 많이 기대되고~ ^^ 오후 2시에 본당에서 시작합니다",
                                  "새가족 환영회에 맛있는 간식도 많이 준비되어 있고~ ♡ 3시부터는 환영회가 바로 시작되니 늦지 않게 와 주세요"])
def test_marks_after_a_tilde_keep_it_with_its_words_after_any_ending(text):
    # "~ ^^" is a tone whatever the word before it: a range needs an end, not marks.
    for size in BODY_SIZES:
        for qr in (False, True):
            lines = wrap_text(text, ad_body_capacity_em(size, qr))
            assert _squeezed("".join(lines)) == _squeezed(text), lines
            assert not any(line[0] in "~^♡" for line in lines), (size, qr, lines)


# -- which picture goes where -----------------------------------------------------------------------------------
def _layout(res):
    """The slides as (kind, title, picture name) and the issues."""
    out = []
    for s in res.slides:
        if isinstance(s, AdImageLayout):
            out.append(("IMG", s.title, s.image.name if s.image else None))
        else:
            out.append(("TXT", s.title, s.qr.name if s.qr else None))
    return out


def test_a_square_poster_captioned_for_an_image_item_is_its_picture():
    code = ("● 겨울 수련회\n첨부한 포스터 띄워 주세요\n"
            "● 겨울 수련회 차량 신청\n차량 이용을 원하시는 분은 1월 5일까지 청년부실에서 신청해 주세요.")
    res = build_ads(code, [_img("poster.png", 1080, 1080, "겨울 수련회")])
    assert _layout(res) == [("IMG", "겨울 수련회", "poster.png"), ("TXT", "겨울 수련회 차량 신청", None)]
    assert res.issues == []


def test_the_part_whose_note_asks_for_the_qr_gets_it():
    code = ("● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원 (현장에서 카카오페이 QR 결제 가능)\n"
            "● 겨울 수련회\n신청은 12월 27일까지 아래 링크로 해 주세요. (QR코드 화면에 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회", "qr.png")]
    assert res.issues == [] and res.notes == ["'겨울 수련회': '(QR코드 화면에 띄워 주세요)'"]


def test_a_qr_code_on_the_congregations_phones_is_not_a_slide_qr():
    code = ("● 성탄 감사 콘서트\n12월 25일(금) 오후 3시 본당에서 열립니다.\n"
            "입장하실 때 문자로 받으신 QR코드를 휴대폰 화면에 띄워 주세요.\n"
            "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.")
    res = build_ads(code, [_img("image.png", 600, 600)])
    assert _layout(res) == [("TXT", "성탄 감사 콘서트", None), ("TXT", "겨울 수련회", "image.png")]
    assert "휴대폰 화면에 띄워 주세요" in _text(res.slides[0])
    assert res.issues == [
        "캡션 없는 QR 이미지 'image.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요.",
        "광고 '성탄 감사 콘서트': 본문에 QR 코드 이야기가 있습니다. 화면에 QR 코드가 필요하면 직접 넣어 주세요.",
    ]


def test_a_second_qr_for_an_item_is_reported_as_its_own():
    code = ("● 성탄 축제\n첨부한 포스터 띄워 주세요\n"
            "● 성탄 축제 봉사자 모집\n봉사자를 모집합니다.\n아래 QR코드로 신청하시고, 봉사자 단톡방에도 꼭 들어와 주세요.")
    res = build_ads(code, [_img("poster.png", 1080, 1350, "성탄 축제"),
                           _img("qr_signup.png", 600, 600, "성탄 축제 봉사자 모집 신청"),
                           _img("qr_chat.png", 600, 600, "성탄 축제 봉사자 단톡방")])
    assert _layout(res) == [("IMG", "성탄 축제", "poster.png"), ("TXT", "성탄 축제 봉사자 모집", "qr_signup.png")]
    assert res.issues == ["QR 이미지 'qr_chat.png' (캡션: '성탄 축제 봉사자 단톡방') 는 '성탄 축제 봉사자 모집' 의 것으로 "
                          "보이지만, 그 광고에는 이미 'qr_signup.png' 를 넣어서 넣지 못했습니다. 필요하면 직접 넣어 주세요."]


def test_pictures_with_the_same_file_name_are_told_apart():
    code = ("● 찬양팀 모집\n찬양팀원을 모집합니다. 아래 QR코드로 지원해 주세요.\n"
            "● 성가대 모집\n성가대원을 모집합니다. 아래 QR코드로 지원해 주세요.")
    res = build_ads(code, [_img("image.png", 600, 600), _img("image.png", 600, 600, "헌금 계좌 QR")])
    assert _layout(res) == [("TXT", "찬양팀 모집", None), ("TXT", "성가대 모집", None)]
    assert res.issues == [
        "캡션 없는 QR 이미지 'image.png' (카드의 1번째 이미지) 를 어느 광고에 넣을지 정하지 못했습니다 "
        "('찬양팀 모집', '성가대 모집' 중 하나로 보입니다). 직접 넣어 주세요.",
        "QR 이미지 'image.png' (카드의 2번째 이미지, 캡션: '헌금 계좌 QR') 에 맞는 광고를 찾지 못해 넣지 않았습니다.",
    ]


def test_the_qr_of_an_item_shown_as_its_picture_is_reported():
    code = "● 성탄 축제\n첨부한 포스터와 QR코드를 화면에 띄워 주세요"
    res = build_ads(code, [_img("poster.png", 1080, 1350), _img("image.png", 600, 600)])
    assert _layout(res) == [("IMG", "성탄 축제", "poster.png")]
    assert res.issues == ["QR 이미지 'image.png' 는 이미지로 띄우는 '성탄 축제' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]


def test_an_image_item_without_its_picture_keeps_its_text_and_qr():
    code = ("● 성탄 발표회\n12월 24일(목) 저녁 7시 본당에서 열립니다.\n참가 신청은 아래 QR코드로 해 주세요.\n"
            "(포스터 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600, "성탄 발표회 신청 QR")])
    assert _layout(res) == [("TXT", "성탄 발표회", "qr.png")]
    assert res.issues == ["광고 '성탄 발표회': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다."]


def test_a_poster_is_not_a_text_items_qr_code_nor_another_items_picture():
    res = build_ads("● 성탄 축제\n12월 24일(목) 저녁 7시 본당에서 열립니다.",
                    [_img("poster.png", 1080, 1080, "성탄 축제 포스터")])
    assert _layout(res) == [("TXT", "성탄 축제", None)]
    assert res.issues == ["광고 카드의 이미지 'poster.png' (캡션: '성탄 축제 포스터') 는 어떤 항목에도 쓰이지 않았습니다."]
    code = ("● 겨울 수련회\n1월 15일(금)부터 열립니다.\n장소 약도는 아래 이미지를 참고해 주세요.\n"
            "● 성탄 발표회\n12월 24일(목) 저녁 7시\n첨부한 포스터 띄워 주세요")
    res = build_ads(code, [_img("map.png", 1920, 1080, "수련회 수양관 약도")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "성탄 발표회", None)]
    assert res.issues == ["광고 카드의 이미지 'map.png' (캡션: '수련회 수양관 약도') 는 어떤 항목에도 쓰이지 않았습니다.",
                          "광고 '성탄 발표회': 띄울 이미지가 카드에 없습니다."]


def test_captions_are_matched_across_the_card_best_first_and_ties_are_reported():
    code = ("● 성탄 축제 봉사자 모집\n봉사자를 모집합니다. 아래 QR코드로 신청해 주세요.\n"
            "● 성탄 축제 참가 신청\n참가를 원하시는 분은 아래 QR코드로 신청해 주세요.")
    res = build_ads(code, [_img("qr_a.png", 600, 600, "성탄 축제"), _img("qr_b.png", 600, 600, "성탄 축제 봉사자")])
    assert _layout(res) == [("TXT", "성탄 축제 봉사자 모집", "qr_b.png"), ("TXT", "성탄 축제 참가 신청", "qr_a.png")]
    assert res.issues == []
    code = ("● 2027 찬양팀 모집\n찬양팀원을 모집합니다. 아래 QR코드로 지원해 주세요.\n"
            "● 2027 성가대 모집\n성가대원을 모집합니다. 아래 QR코드로 지원해 주세요.")
    res = build_ads(code, [_img("qr.png", 600, 600, "2027 모집 QR")])
    assert _layout(res) == [("TXT", "2027 찬양팀 모집", None), ("TXT", "2027 성가대 모집", None)]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '2027 모집 QR') 를 어느 광고에 넣을지 정하지 못했습니다 "
                          "('2027 찬양팀 모집', '2027 성가대 모집' 중 하나로 보입니다). 직접 넣어 주세요."]


def test_an_undecided_qr_is_reported_once():
    code = ("● 찬양팀 모집\n찬양팀원을 모집합니다.\n(QR코드 띄워 주세요)\n"
            "● 성가대 모집\n성가대원을 모집합니다.\n(QR코드 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600)])
    assert res.issues == ["캡션 없는 QR 이미지 'qr.png' 를 어느 광고에 넣을지 정하지 못했습니다 "
                          "('찬양팀 모집', '성가대 모집' 중 하나로 보입니다). 직접 넣어 주세요."]


def test_title_words_in_a_caption_say_whose_picture_it_is_not_what():
    code = "● 성탄 가족사진 공모전\n가족사진을 찍어 12월 20일까지 이메일로 보내주세요.\n(QR코드 띄워 주세요)"
    res = build_ads(code, [_img("image.png", 600, 600, "가족사진 공모전")])
    assert _layout(res) == [("TXT", "성탄 가족사진 공모전", "image.png")]
    assert res.issues == []


def test_a_file_name_stands_in_for_a_missing_caption():
    code = "● 겨울 수련회\n아래 QR코드로 신청해 주세요.\n● 찬양팀 모집\n아래 QR코드로 지원해 주세요."
    res = build_ads(code, [_img("찬양팀_QR.png", 600, 600), _img("수련회 신청.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", "수련회 신청.png"), ("TXT", "찬양팀 모집", "찬양팀_QR.png")]
    assert res.issues == []
    # numbers and Latin words in a file name (a camera's or a messenger's) name nothing
    res = build_ads("● 2027 신년 예배\n아래 QR코드로 신청해 주세요.", [_img("KakaoTalk_2027.png", 1080, 1350)])
    assert _layout(res) == [("TXT", "2027 신년 예배", None)]


def test_notes_not_to_show_something_are_followed():
    res = build_ads("● 겨울 수련회\n12월 27일까지 신청해 주세요.\n(QR은 안 띄워도 돼요)",
                    [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", None)]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '겨울 수련회 QR') 는 '겨울 수련회' 의 것으로 보이지만, QR 코드는 "
                          "띄우지 않아도 된다는 메모가 있어 넣지 않았습니다."]
    res = build_ads("● 성탄 발표회\n12월 24일(목) 저녁 7시에 열립니다.\n(포스터는 안 띄워도 되고 QR만 띄워 주세요)",
                    [_img("poster.png", 1080, 1350, "성탄 발표회"), _img("qr.png", 600, 600, "성탄 발표회 QR")])
    assert _layout(res) == [("TXT", "성탄 발표회", "qr.png")]
    res = build_ads("● 성탄 발표회\n12월 24일(목) 저녁 7시에 열립니다.\n(안 띄워도 됩니다)", [])
    assert _layout(res) == [("TXT", "성탄 발표회", None)] and "띄워" not in _text(res.slides[0])
    assert res.issues == ["광고 '성탄 발표회': 메모 '(안 띄워도 됩니다)' 는 슬라이드에서 뺐지만, 무엇을 띄우지 말라는 것인지 "
                          "몰라 광고는 평소대로 넣었습니다. 확인해 주세요."]


def test_a_note_asking_for_the_words_wins_over_one_asking_for_the_picture():
    code = "● 성탄 발표회\n12월 24일(목) 저녁 7시에 열립니다.\n포스터 띄워 주세요.\n아니면 텍스트로 띄워 주세요."
    res = build_ads(code, [_img("poster.png", 1080, 1350, "성탄 발표회")])
    assert _layout(res) == [("TXT", "성탄 발표회", None)]


def test_pictures_without_captions_are_told_apart_by_their_pixels(tmp_path):
    from conftest import make_attachment, poster_image, qr_image

    code = ("● 성탄 발표회\n첨부한 이미지 띄워 주세요\n"
            "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.")
    images = [make_attachment(tmp_path, "a.png", qr_image(600, seed=21)),
              make_attachment(tmp_path, "b.png", poster_image((1080, 1080), seed=22))]
    res = build_ads(code, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 발표회", "b.png"), ("TXT", "겨울 수련회", "a.png")]
    assert res.issues == []
    # without the run directory the pixels can't be read: both are undecided squares, and it says so
    res = build_ads(code, images)
    assert res.issues and all("맞는지 확인해 주세요" in i for i in res.issues)


def test_a_picture_path_outside_the_run_directory_is_not_read(tmp_path):
    from conftest import qr_image

    outside = tmp_path / "outside.png"
    qr_image(600).save(outside)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    att = Attachment(kind="image", name="x.png", block_id="x", path="../outside.png", width=600, height=600,
                     status="downloaded")
    assert image_kind(att, run_dir) == "square"
    att.path = str(outside)
    assert image_kind(att, run_dir) == "square"


# -- the fourth review: notes on whole cards -----------------------------------------------------------------------
def test_a_note_not_to_show_something_unnamed_is_reported_in_its_own_words():
    code = "● 성탄 축제\n12월 24일 저녁 7시에 성탄 축제가 열립니다.\n(이번 주는 안 띄워도 돼요)\n포스터 첨부했습니다."
    res = build_ads(code, [])
    assert _layout(res) == [("TXT", "성탄 축제", None)]
    assert res.slides[0].paragraphs == [["12월 24일 저녁 7시에 성탄 축제가 열립니다."]]
    # the words to the team about the attachment are gone too, but the report quotes only the refusal
    assert res.issues == ["광고 '성탄 축제': 메모 '(이번 주는 안 띄워도 돼요)' 는 슬라이드에서 뺐지만, 무엇을 띄우지 말라는 "
                          "것인지 몰라 광고는 평소대로 넣었습니다. 확인해 주세요."]


def test_a_request_naming_nothing_is_taken_out_and_reported():
    res = build_ads("● 성탄 축제\n12월 24일 저녁 7시에 성탄 축제가 열립니다.\n이거 띄워 주세요", [])
    assert res.slides[0].paragraphs == [["12월 24일 저녁 7시에 성탄 축제가 열립니다."]]
    assert res.issues == ["광고 '성탄 축제': 메모 '이거 띄워 주세요' 는 슬라이드에서 뺐지만, 무엇을 띄우라는 것인지 몰라 "
                          "광고는 평소대로 넣었습니다. 확인해 주세요."]


def test_a_sentence_cut_by_a_note_is_reported_only_when_its_words_are_shown():
    poster = build_ads("● 성탄 발표회\n12월 20일까지 신청해 주시고 포스터 띄워 주세요",
                       [_img("poster.png", 1080, 1350, "성탄 발표회")])
    assert _layout(poster) == [("IMG", "성탄 발표회", "poster.png")] and poster.issues == []
    qr = build_ads("● 성탄 발표회\n12월 20일까지 신청해 주시고 QR 띄워 주세요",
                   [_img("qr.png", 600, 600, "성탄 발표회 신청")])
    assert _layout(qr) == [("TXT", "성탄 발표회", "qr.png")]
    assert qr.issues == ["광고 '성탄 발표회': '12월 20일까지 신청해 주시고' 뒤의 운영 메모를 뺐습니다. "
                         "문장이 자연스러운지 확인해 주세요."]


def test_the_value_on_a_detail_line_stays_when_a_note_follows_it():
    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 양평 수양관에서 열립니다.\n- 회비: 8만 원\n"
            "- 신청 마감: 12월 20일 QR코드 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
    assert res.slides[0].paragraphs[-2:] == [["- 회비: 8만 원"], ["- 신청 마감: 12월 20일"]]
    assert res.issues == []


def test_a_title_with_numbers_in_it_still_gets_its_qr():
    res = build_ads("● 1:1 제자 양육 신청 QR 띄워 주세요\n1월 10일까지 신청해 주세요.",
                    [_img("qr.png", 600, 600, "제자 양육 신청")])
    assert _layout(res) == [("TXT", "1:1 제자 양육 신청", "qr.png")]
    assert res.issues == []


def test_what_a_note_shows_instead_of_is_left_out():
    code = "● 겨울 수련회\n1월 10일까지 아래 QR코드로 신청해 주세요.\n포스터 말고, QR코드만 띄워 주세요"
    res = build_ads(code, [_img("poster.png", 1080, 1350, "겨울 수련회 포스터"), _img("qr.png", 600, 600, "수련회 신청")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
    assert "포스터" not in _text(res.slides[0])
    assert res.issues == ["광고 카드의 이미지 'poster.png' (캡션: '겨울 수련회 포스터') 는 어떤 항목에도 쓰이지 않았습니다."]


def test_a_note_about_how_the_file_was_sent_to_the_team_goes_with_the_note():
    code = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\nQR코드는 미디어팀 단톡방에 올려 드렸어요. 화면에 띄워 주세요"
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
    assert res.slides[0].paragraphs == [["1월 10일까지 신청해 주세요."]]


def test_a_note_after_a_clause_about_the_file_is_followed():
    res = build_ads("● 성탄 발표회\n12월 24일(목) 저녁 7시에 열립니다.\n포스터 첨부했으니 띄워주세요",
                    [_img("poster.png", 1080, 1350)])
    assert _layout(res) == [("IMG", "성탄 발표회", "poster.png")] and res.issues == []
    res = build_ads("● 겨울 수련회\n12월 20일까지 신청해 주세요.\nQR코드는 맨 아래에 있으니 띄워 주세요",
                    [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
    assert res.slides[0].paragraphs == [["12월 20일까지 신청해 주세요."]] and res.issues == []


def test_a_note_to_the_team_under_a_label_leaves_nothing_on_the_slide():
    code = ("● 겨울 수련회 신청\n1월 15일(금)부터 2박 3일 동안 양평에서 진행됩니다.\n- 회비: 8만 원\n"
            "아래 QR코드로 1월 10일까지 신청해 주세요.\n미디어팀: 2부 예배 때 QR 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회 신청", "qr.png")] and res.issues == []
    assert "미디어팀" not in _text(res.slides[0]) and "예배 때" not in _text(res.slides[0])
    # after a detail's value, only the value stays
    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일 동안 양평에서 진행됩니다.\n- 장소: 양평 수양관 QR 띄워 주세요\n"
            "- 마감: 12월 20일 화면 오른쪽 아래에 QR 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")] and res.issues == []
    assert res.slides[0].paragraphs[-2:] == [["- 장소: 양평 수양관"], ["- 마감: 12월 20일"]]


def test_a_note_with_a_chat_in_its_time_is_followed():
    res = build_ads("● 성탄 발표회\n12월 24일(목) 저녁 7시에 열립니다.\n포스터는 찬양 밴드 순서 전에 띄워 주세요",
                    [_img("poster.png", 1080, 1350, "성탄 발표회 포스터")])
    assert _layout(res) == [("IMG", "성탄 발표회", "poster.png")] and res.issues == []


def test_a_congregation_sentence_broken_before_its_verb_stays_whole():
    code = ("● 성경 통독 챌린지\n12월 한 달 동안 매일 성경을 읽습니다.\n매일 읽은 뒤 인증 사진을 목장 단톡방에\n띄워 주세요.\n"
            "● 성탄 사진 공모전\n12월 20일까지 사진을 보내 주세요.")
    res = build_ads(code, [_img("photo.png", 1080, 1350)])
    assert _layout(res) == [("TXT", "성경 통독 챌린지", None), ("TXT", "성탄 사진 공모전", None)]
    assert res.slides[0].paragraphs[-1] == ["매일 읽은 뒤 인증 사진을 목장 단톡방에", "띄워 주세요."]
    assert res.issues == ["광고 카드의 캡션 없는 이미지 'photo.png' 는 어떤 항목에도 쓰이지 않았습니다."]
    res = build_ads("● 성탄 소원 풍선\n예배 후 마당에서 소원 풍선을 하늘 높이\n띄워 주세요!", [])
    assert res.slides[0].paragraphs == [["예배 후 마당에서 소원 풍선을 하늘 높이", "띄워 주세요!"]] and res.issues == []
    # a bare request after a line that is not half a sentence is still a note
    res = build_ads("● 겨울 수련회\n- 회비: 3만 원\n띄워 주세요", [])
    assert res.slides[0].paragraphs == [["- 회비: 3만 원"]]
    assert res.issues == ["광고 '겨울 수련회': 메모 '띄워 주세요' 는 슬라이드에서 뺐지만, 무엇을 띄우라는 것인지 몰라 광고는 "
                          "평소대로 넣었습니다. 확인해 주세요."]


def test_a_note_saying_what_happens_if_it_is_not_shown_asks_for_it():
    for note in ("QR 꼭 띄워 주세요. 띄워 주지 않으면 신청을 못 해요", "(QR 띄워 주지 않으시면 신청이 어려워요ㅠㅠ)"):
        res = build_ads(f"● 겨울 수련회\n12월 20일까지 신청해 주세요.\n{note}", [_img("qr.png", 600, 600, "겨울 수련회 QR")])
        assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
        assert res.slides[0].paragraphs == [["12월 20일까지 신청해 주세요."]] and res.issues == []


def test_thanks_to_the_congregation_stay_whole_next_to_a_note():
    res = build_ads("● 바자회\n바자회에 참여해 주셔서 감사합니다. (QR 띄워 주세요)", [_img("qr.png", 600, 600, "바자회 QR")])
    assert _layout(res) == [("TXT", "바자회", "qr.png")]
    assert res.slides[0].paragraphs == [["바자회에 참여해 주셔서 감사합니다."]] and res.issues == []


def test_a_note_to_show_it_without_its_qr_withholds_the_qr():
    for note in ("(QR 없이 텍스트로만 띄워 주세요)", "(QR코드 없이 글만 띄워 주세요)", "(QR 없이 띄워 주세요)"):
        res = build_ads(f"● 겨울 수련회\n12월 27일까지 청년부실에서 신청해 주세요.\n{note}",
                        [_img("qr.png", 600, 600, "겨울 수련회 QR")])
        assert _layout(res) == [("TXT", "겨울 수련회", None)]
        assert res.slides[0].paragraphs == [["12월 27일까지 청년부실에서 신청해 주세요."]]
        assert res.issues == ["QR 이미지 'qr.png' (캡션: '겨울 수련회 QR') 는 '겨울 수련회' 의 것으로 보이지만, QR 코드는 "
                              "띄우지 않아도 된다는 메모가 있어 넣지 않았습니다."]


def test_a_title_note_after_an_unspaced_mark_keeps_the_title_whole():
    res = build_ads("● 여름 VBS/QR 띄워 주세요\n7월 20일까지 교육부실에서 신청해 주세요.", [_img("qr.png", 600, 600, "여름 VBS QR")])
    assert _layout(res) == [("TXT", "여름 VBS", "qr.png")] and res.issues == []
    res = build_ads("● 성탄 발표회 12/24/QR 띄워주세요\n12월 20일까지 신청해 주세요.",
                    [_img("qr.png", 600, 600, "성탄 발표회 QR")])
    assert _layout(res) == [("TXT", "성탄 발표회 12/24", "qr.png")] and res.issues == []


def test_an_apology_or_a_promise_to_the_congregation_stays_next_to_a_note():
    res = build_ads("● 성탄 사진 공모전 결과\n결과 발표가 늦어져 죄송합니다. (QR 띄워 주세요)\n수상작은 아래 QR코드로 확인해 주세요.",
                    [_img("qr.png", 600, 600, "성탄 사진 공모전 QR")])
    assert _layout(res) == [("TXT", "성탄 사진 공모전 결과", "qr.png")] and res.issues == []
    assert res.slides[0].paragraphs[0] == ["결과 발표가 늦어져 죄송합니다."]
    code = ("● 겨울 수련회 신청\n아래 QR코드로 1월 10일까지 신청해 주세요.\n자세한 안내 링크는 신청하신 분들께 따로 보내 드립니다.\n"
            "(QR 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회 신청", "qr.png")] and res.issues == []
    assert res.slides[0].paragraphs[-1] == ["자세한 안내 링크는 신청하신 분들께", "따로 보내 드립니다."]


def test_a_detail_keeps_its_whole_value_in_front_of_a_note():
    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일 동안 진행됩니다.\n- 장소: 수양관 2층 세미나실 QR 띄워 주세요\n"
            "- 준비물: 성경, 필기도구 QR 띄워 주세요\n- 영상 제출: 12월 20일까지 QR 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")] and res.issues == []
    assert res.slides[0].paragraphs[1:] == [["- 장소: 수양관 2층 세미나실"], ["- 준비물: 성경, 필기도구"],
                                            ["- 영상 제출: 12월 20일까지"]]


def test_asking_leave_not_to_show_the_qr_withholds_it():
    res = build_ads("● 겨울 수련회\n12월 20일까지 청년부실에서 신청해 주세요.\nQR은 이번 주는 안 띄우면 안 될까요?",
                    [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", None)]
    assert res.slides[0].paragraphs == [["12월 20일까지 청년부실에서 신청해 주세요."]]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '겨울 수련회 QR') 는 '겨울 수련회' 의 것으로 보이지만, QR 코드는 "
                          "띄우지 않아도 된다는 메모가 있어 넣지 않았습니다."]


def test_what_goes_wrong_without_the_qr_asks_for_it_however_it_is_spelled():
    for code in ("● 겨울 수련회\n1월 10일까지 신청해 주세요.\nQR 띄우지 않을 경우 신청이 어려워요",
                 "● 겨울 수련회\n1월 10일까지 신청해 주세요.\nQR을 띄워 주지 않는다면 신청을 못 해요",
                 "● 겨울 수련회\n(QR 꼭 띄워 주세요. 띄워 주지 않으면 신청을 못 해요)\n1월 10일까지 신청해 주세요."):
        res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
        assert _layout(res) == [("TXT", "겨울 수련회", "qr.png")]
        assert res.slides[0].paragraphs == [["1월 10일까지 신청해 주세요."]] and res.issues == []


def test_a_note_saying_how_long_or_broken_over_two_lines_shows_the_poster():
    for note in ("포스터는 이번 주까지만 띄워 주세요", "포스터는 수정 없이 그대로\n띄워 주세요", "포스터 이번 주까지만\n띄워 주세요"):
        res = build_ads(f"● 겨울 수련회\n12월 20일까지 신청해 주세요.\n{note}", [_img("poster.png", 1080, 1350)])
        assert _layout(res) == [("IMG", "겨울 수련회", "poster.png")] and res.issues == []


def test_a_congregation_sentence_broken_before_a_word_of_how_stays_whole():
    for verb in ("꼭 띄워 주세요.", "바로 띄워 주세요!"):
        code = ("● 성경 통독 챌린지\n12월 한 달 동안 매일 성경을 읽습니다.\n매일 읽은 뒤 인증 사진을 목장 단톡방에\n"
                f"{verb}\n● 성탄 사진 공모전\n12월 20일까지 사진을 보내 주세요.")
        res = build_ads(code, [_img("photo.png", 1080, 1350)])
        assert _layout(res) == [("TXT", "성경 통독 챌린지", None), ("TXT", "성탄 사진 공모전", None)]
        assert res.slides[0].paragraphs[-1] == ["매일 읽은 뒤 인증 사진을 목장 단톡방에", verb]
        assert res.issues == ["광고 카드의 캡션 없는 이미지 'photo.png' 는 어떤 항목에도 쓰이지 않았습니다."]


def test_a_title_with_a_slash_between_its_words_stays_whole():
    code = ("● 청년부/대학부 연합 수련회 QR 띄워 주세요\n1월 15일(금)부터 2박 3일 동안 진행됩니다.\n"
            "아래 QR코드로 1월 10일까지 신청해 주세요.")
    res = build_ads(code, [_img("qr.png", 600, 600, "연합 수련회 QR")])
    assert _layout(res) == [("TXT", "청년부/대학부 연합 수련회", "qr.png")] and res.issues == []


# -- the fourth review: which picture goes where ------------------------------------------------------------------
CAMP = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.\n"
        "● 새가족 환영\n이번 주 새로 오신 분들을 환영합니다.")


@pytest.mark.parametrize("name", ["캡처.PNG", "화면 캡처 2026-12-01 151522.png", "스크린샷 2026-12-01 오후 3.15.22.png",
                                  "다운로드.png", "제목 없음.png"])
def test_a_qr_code_in_a_screenshot_or_download_is_still_a_qr_code(tmp_path, name):
    from conftest import make_attachment, qr_image

    res = build_ads(CAMP, [make_attachment(tmp_path, name, qr_image(600, seed=31))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == []


def test_file_name_words_name_an_item_only_where_they_begin_a_word_of_its_title(tmp_path):
    from conftest import make_attachment, qr_image

    # "가족사진" is in no title, and "가족" is inside "새가족": the QR goes to the item that points at one
    att = make_attachment(tmp_path, "가족사진 공모전.png", qr_image(600, seed=31))
    res = build_ads(CAMP, [att], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "가족사진 공모전.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["캡션 없는 QR 이미지 '가족사진 공모전.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]


@pytest.mark.parametrize("name", ["구글폼.png", "신청서 QR.png", "다운로드.png", "온라인헌금_QR.png"])
def test_a_file_name_naming_no_item_leaves_the_qr_to_the_item_that_wants_one(name):
    res = build_ads(CAMP, [_img(name, 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == [f"캡션 없는 QR 이미지 '{name}' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]


def test_the_time_in_a_screenshot_name_does_not_name_an_afternoon_service(tmp_path):
    from conftest import make_attachment, qr_image

    code = "● 주일 오후 찬양예배\n이번 주부터 오후 2시에 드립니다.\n● 겨울 수련회\n아래 QR코드로 12월 27일까지 신청해 주세요."
    name = "스크린샷 2026-12-01 오후 3.15.22.png"
    res = build_ads(code, [make_attachment(tmp_path, name, qr_image(600, seed=32))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "주일 오후 찬양예배", None), ("TXT", "겨울 수련회", name)]
    assert res.issues == []


def test_a_qr_code_its_item_said_not_to_show_is_not_moved_to_another_item():
    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다. 12월 27일까지 신청해 주세요.\n(QR은 안 띄워도 돼요)\n"
            "● 겨울 수련회 차량 신청\n차량 이용을 원하시는 분은 1월 5일까지 청년부실에서 신청해 주세요.")
    res = build_ads(code, [_img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회 차량 신청", None)]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '겨울 수련회 QR') 는 '겨울 수련회' 의 것으로 보이지만, QR 코드는 "
                          "띄우지 않아도 된다는 메모가 있어 넣지 않았습니다."]
    # nor to another part of the same item
    split = ("● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 장소: 양평 수양관\n- 회비: 8만 원\n"
             "● 겨울 수련회\n12월 27일까지 청년부실에서 신청해 주세요.\n(QR은 안 띄워도 돼요)")
    res = build_ads(split, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회", None)]
    assert len(res.issues) == 1 and "띄우지 않아도 된다는 메모" in res.issues[0]


def test_the_parts_of_a_split_image_item_take_their_pictures_in_order():
    code = "● 성탄 발표회\n(이미지 띄워 주세요)\n● 성탄 발표회\n(이미지 띄워 주세요)"
    res = build_ads(code, [_img("p1.png", 1080, 1350, "성탄 발표회 1"), _img("p2.png", 1080, 1350, "성탄 발표회 2")])
    assert _layout(res) == [("IMG", "성탄 발표회", "p1.png"), ("IMG", "성탄 발표회", "p2.png")]
    assert res.issues == []
    res = build_ads(code, [_img("p1.png", 1080, 1350, "성탄 발표회 포스터")])
    assert _layout(res) == [("IMG", "성탄 발표회", "p1.png"), ("TXT", "성탄 발표회", None)]
    assert "광고 '성탄 발표회': 띄울 이미지가 카드에 없습니다." in res.issues


@pytest.mark.parametrize("order", [1, -1])
def test_a_square_poster_goes_to_the_image_item_its_caption_names_more_of(order):
    code = "● 청년부 겨울 수련회\n첨부한 포스터 띄워 주세요\n● 겨울 수련회 신청\n아래 QR코드로 12월 27일까지 신청해 주세요."
    images = [_img("poster.png", 1080, 1080, "겨울 수련회"), _img("qr.png", 600, 600, "수련회 신청 QR")][::order]
    res = build_ads(code, images)
    assert _layout(res) == [("IMG", "청년부 겨울 수련회", "poster.png"), ("TXT", "겨울 수련회 신청", "qr.png")]
    assert res.issues == []


def test_a_caption_naming_two_items_equally_is_placed_with_a_warning():
    code = ("● 성탄 축제 봉사자 모집\n성탄 축제를 함께 섬길 봉사자를 모집합니다. 아래 QR코드로 신청해 주세요.\n"
            "● 주차 봉사자 모집\n주일 주차 안내를 도와주실 봉사자를 모집합니다. 아래 QR코드로 신청해 주세요.")
    res = build_ads(code, [_img("qr.png", 600, 600, "봉사자 모집 QR")])
    assert _layout(res) == [("TXT", "성탄 축제 봉사자 모집", None), ("TXT", "주차 봉사자 모집", "qr.png")]
    assert res.issues[0] == "QR 이미지 'qr.png' (캡션: '봉사자 모집 QR') 를 '주차 봉사자 모집' 에 넣었습니다. 맞는지 확인해 주세요."
    # a caption that is the whole title is no guess
    res = build_ads(code, [_img("qr.png", 600, 600, "주차 봉사자 모집 QR")])
    assert not any("맞는지" in i for i in res.issues)


def test_a_qr_code_an_image_item_asked_for_is_not_given_to_an_item_that_does_not_want_one():
    uncaptioned = ("● 성탄 축제\n첨부한 포스터와 QR코드를 화면에 띄워 주세요\n"
                   "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다. 신청은 청년부실에서 받습니다.")
    res = build_ads(uncaptioned, [_img("poster.png", 1080, 1350), _img("qr.png", 600, 600)])
    assert _layout(res) == [("IMG", "성탄 축제", "poster.png"), ("TXT", "겨울 수련회", None)]
    assert res.issues == ["QR 이미지 'qr.png' 는 이미지로 띄우는 '성탄 축제' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]
    captioned = ("● 겨울 수련회\n(포스터와 QR코드 띄워 주세요)\n"
                 "● 겨울 수련회 차량 안내\n버스는 1월 15일(금) 오전 9시에 교회 앞에서 출발합니다.")
    res = build_ads(captioned, [_img("poster.png", 1080, 1350, "겨울 수련회 포스터"),
                                _img("qr.png", 600, 600, "겨울 수련회 신청 QR")])
    assert _layout(res) == [("IMG", "겨울 수련회", "poster.png"), ("TXT", "겨울 수련회 차량 안내", None)]
    assert res.issues == ["QR 이미지 'qr.png' 는 이미지로 띄우는 '겨울 수련회' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]


@pytest.mark.parametrize("caption", ["수련회 신청", ""])
def test_the_qr_goes_to_the_part_whose_note_asks_for_it_over_one_that_mentions_another_qr(caption):
    code = ("● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원 (현장에서 카카오페이 QR로 결제 가능)\n"
            "● 겨울 수련회\n신청은 12월 27일까지 아래 링크로 해 주세요. (QR코드 화면에 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600, caption)])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회", "qr.png")]
    assert res.issues == []


def test_a_picture_captioned_as_something_else_is_shown_with_a_warning():
    code = ("● 겨울 수련회\n1월 15일(금)부터 열립니다.\n장소 약도는 아래 이미지를 참고해 주세요.\n"
            "● 성탄 발표회\n12월 24일(목) 저녁 7시\n첨부한 포스터 띄워 주세요")
    res = build_ads(code, [_img("map.png", 1920, 1080, "수양관 오시는 길 약도")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("IMG", "성탄 발표회", "map.png")]
    assert res.issues == ["이미지 'map.png' (캡션: '수양관 오시는 길 약도') 를 '성탄 발표회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]
    # without a caption, the one picture for the one image item is no guess
    res = build_ads(code, [_img("poster.png", 1080, 1350)])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("IMG", "성탄 발표회", "poster.png")]
    assert res.issues == []


# -- the fifth review: which picture goes where -------------------------------------------------------------------
def _sign_up_card(seed=21):
    """A square sign-up card: a heading, a QR code over half the card wide, and a line of text under it."""
    from conftest import qr_image
    from PIL import Image, ImageDraw

    card = Image.new("RGB", (1080, 1080), "white")
    draw = ImageDraw.Draw(card)
    for x in range(150, 860, 90):  # the heading
        draw.rectangle([x, 80, x + 70, 150], fill=(30, 60, 140))
    card.paste(qr_image(600, seed=seed, quiet=1), (240, 200))
    for x in range(190, 830, 60):  # a line of text under the code
        draw.rectangle([x, 870, x + 45, 905], fill=(40, 40, 40))
    return card


def test_a_file_name_word_of_three_letters_names_the_unspaced_title_it_is_in():
    code = ("● 찬양팀 모집\n새해 찬양팀원을 모집합니다. 아래 QR코드로 지원해 주세요.\n"
            "● 겨울수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n신청은 12월 27일까지 받습니다.")
    res = build_ads(code, [_img("수련회 QR.png", 600, 600), _img("qr.png", 600, 600)])
    assert _layout(res) == [("TXT", "찬양팀 모집", "qr.png"), ("TXT", "겨울수련회", "수련회 QR.png")]
    assert res.issues == []
    code = ("● 청년부수련회\n1월 15일(금)부터 2박 3일간 열립니다. 아래 QR코드로 신청해 주세요.\n"
            "● 성탄바자회\n아래 QR코드로 물품 기부를 신청해 주세요.")
    res = build_ads(code, [_img("수련회 QR.png", 600, 600), _img("바자회 QR.png", 600, 600)])
    assert _layout(res) == [("TXT", "청년부수련회", "수련회 QR.png"), ("TXT", "성탄바자회", "바자회 QR.png")]
    assert res.issues == []


def test_a_file_name_word_of_two_letters_inside_a_title_word_names_nothing(tmp_path):
    from conftest import make_attachment, qr_image

    # "가족" is inside "새가족": two letters inside a word are often part of another word
    res = build_ads(CAMP, [_img("가족 QR.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", "가족 QR.png"), ("TXT", "새가족 환영", None)]
    # a whole word still names its item
    res = build_ads(CAMP, [make_attachment(tmp_path, "새가족 환영.png", qr_image(600, seed=34))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "새가족 환영", "새가족 환영.png")]
    assert res.issues == ["광고 '겨울 수련회': 본문이 QR 코드를 가리키지만 QR 이미지가 없습니다."]


def test_a_time_of_day_is_cut_from_a_file_name_only_when_it_stands_alone():
    code = ("● 주일 오후예배 찬양팀 모집\n오후예배 찬양팀을 모집합니다. 아래 QR코드로 지원해 주세요.\n"
            "● 송구영신 예배\n12월 31일(목) 밤 10시 본당\n참석 신청은 아래 QR코드로 해 주세요.")
    res = build_ads(code, [_img("오후예배 QR.png", 600, 600)])
    assert _layout(res) == [("TXT", "주일 오후예배 찬양팀 모집", "오후예배 QR.png"), ("TXT", "송구영신 예배", None)]
    assert res.issues == ["광고 '송구영신 예배': 본문이 QR 코드를 가리키지만 QR 이미지가 없습니다."]
    # "캡처" is cut wherever it is: "수련회캡처" is "수련회"
    res = build_ads(CAMP, [_img("수련회캡처.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", "수련회캡처.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == []


@pytest.mark.parametrize("name", ["화면 캡처 2026-12-06 오후 3.12.png", "스크린샷 2026-12-06 오후 3.12.png",
                                  "KakaoTalk_20261206_101010.png", "다운로드 (1).png", "IMG_1234.jpg", "제목 없음.png",
                                  "제목 없는 디자인 (1).png"])
def test_a_file_name_made_of_made_up_words_names_no_item(tmp_path, name):
    from conftest import make_attachment, qr_image

    code = ("● 디자인팀 모집\n교회 디자인팀에서 함께 섬길 분을 찾습니다.\n"
            "● 오후예배 안내\n다음 주부터 오후예배는 2시에 드립니다.\n"
            "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.")
    res = build_ads(code, [make_attachment(tmp_path, name, qr_image(600, seed=33))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "디자인팀 모집", None), ("TXT", "오후예배 안내", None), ("TXT", "겨울 수련회", name)]
    assert res.issues == []


SIGN_UP = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n포스터 띄워 주세요\n"
           "● 새가족 환영\n처음 오신 분들을 환영합니다. 예배 후 새가족실로 안내해 드립니다.")


@pytest.mark.parametrize("name", ["포스터.png", "겨울수련회 포스터.png", "수련회 웹자보.jpg", "성탄 배너.png"])
def test_a_sign_up_card_its_file_name_calls_a_poster_is_the_poster(tmp_path, name):
    from conftest import make_attachment

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, name, _sign_up_card())], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == []


@pytest.mark.parametrize("name", ["image.png", "KakaoTalk_20261206_101010.jpg", "캡처.PNG", "겨울수련회.png"])
def test_a_sign_up_card_nothing_calls_a_qr_code_is_the_picture_of_the_image_item_without_one(tmp_path, name):
    from conftest import make_attachment

    from abad.report import is_missing

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, name, _sign_up_card())], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == [f"캡션 없는 QR 코드가 든 이미지 '{name}' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]
    assert not is_missing(res.issues[0])


def test_a_bare_qr_code_alone_on_a_card_whose_item_asks_for_a_poster_is_shown_with_a_warning(tmp_path):
    from conftest import make_attachment, qr_image

    # its pixels can't tell it from a sign-up card, and the item asks for a picture to show
    res = build_ads(SIGN_UP, [make_attachment(tmp_path, "image.png", qr_image(600, seed=35))], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["캡션 없는 QR 코드가 든 이미지 'image.png' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]


@pytest.mark.parametrize("order", [1, -1])
def test_a_bare_qr_code_next_to_a_poster_stays_a_qr_code(tmp_path, order):
    from conftest import make_attachment, poster_image, qr_image

    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n포스터 띄워 주세요\n"
            "● 성탄 축제 봉사자 모집\n성탄 축제를 함께 섬길 봉사자를 모집합니다. 아래 QR코드로 신청해 주세요.")
    images = [make_attachment(tmp_path, "image.png", poster_image((1080, 1350))),
              make_attachment(tmp_path, "image (1).png", qr_image(600, seed=36))][::order]
    res = build_ads(code, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "성탄 축제 봉사자 모집", "image (1).png")]
    assert res.issues == []


@pytest.mark.parametrize("name,caption", [("image.png", "수련회 신청 QR"), ("신청 QR.png", ""), ("image.png", "신청 링크"),
                                          ("수련회 포스터 QR.png", "")])
def test_a_sign_up_card_its_caption_or_file_name_calls_a_qr_code_is_not_taken_for_the_poster(tmp_path, name, caption):
    from conftest import make_attachment

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, name, _sign_up_card(), caption)], base_dir=tmp_path)
    assert ("IMG", "겨울 수련회", name) not in _layout(res)
    assert not any("화면 이미지로 넣었습니다" in i for i in res.issues)


def test_a_sign_up_card_named_for_an_image_item_is_its_poster_only_where_no_item_named_wants_a_qr_code(tmp_path):
    from conftest import make_attachment, poster_image

    card = make_attachment(tmp_path, "겨울수련회.png", _sign_up_card())
    # the item asks for its QR code too: the card goes on its text slide, said so
    res = build_ads(SIGN_UP.replace("포스터 띄워 주세요", "포스터랑 QR코드 같이 띄워 주세요"), [card], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "겨울수련회.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["광고 '겨울 수련회': 띄울 이미지를 찾지 못해 '겨울수련회.png' 를 QR 코드로 보고 글 슬라이드에 "
                          "넣었습니다. 포스터라면 직접 바꿔 주세요."]
    # it names an item that points at a QR code as well
    code = "● 겨울 수련회\n포스터 띄워 주세요\n● 겨울 수련회 신청\n아래 QR코드로 12월 27일까지 신청해 주세요."
    assert ("IMG", "겨울 수련회", "겨울수련회.png") not in _layout(build_ads(code, [card], base_dir=tmp_path))
    # the item has its poster: the card is the QR code of its text part
    code = "● 겨울 수련회\n(포스터 띄워 주세요)\n● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원"
    poster = make_attachment(tmp_path, "image.png", poster_image((1080, 1350)))
    res = build_ads(code, [poster, card], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "겨울 수련회", "겨울수련회.png")]
    assert res.issues == []
    # an item named as well that wants no QR code has no use for it
    code = "● 겨울 수련회\n포스터 띄워 주세요\n● 수련회 차량 안내\n버스는 1월 15일(금) 오전 9시에 교회 앞에서 출발합니다."
    res = build_ads(code, [make_attachment(tmp_path, "수련회.png", _sign_up_card())], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회.png"), ("TXT", "수련회 차량 안내", None)]
    assert res.issues == ["캡션 없는 QR 코드가 든 이미지 '수련회.png' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]


def test_an_unnamed_sign_up_card_is_kept_for_the_shown_item_that_asked_for_its_qr_code(tmp_path):
    from conftest import make_attachment, poster_image

    code = ("● 성탄 축제\n12월 24일(목) 저녁 7시 본당\n(포스터랑 QR 같이 띄워 주세요)\n"
            "● 겨울 수련회\n1월 15일(금)부터 열립니다.\n포스터 띄워 주세요")
    images = [make_attachment(tmp_path, "poster.png", poster_image((1080, 1350)), "성탄 축제"),
              make_attachment(tmp_path, "image.png", _sign_up_card())]
    res = build_ads(code, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 축제", "poster.png"), ("TXT", "겨울 수련회", None)]
    assert res.issues == ["QR 이미지 'image.png' 는 이미지로 띄우는 '성탄 축제' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요.",
                          "광고 '겨울 수련회': 띄울 이미지를 찾지 못했습니다. 캡션 없는 'image.png' 는 QR 코드로 보았습니다."]


def test_an_image_item_left_without_a_picture_names_the_picture_taken_for_a_qr_code(tmp_path):
    from conftest import make_attachment

    from abad.report import is_missing

    att = make_attachment(tmp_path, "image.png", _sign_up_card())
    # its own text points at a QR code: the card goes on its text slide, said so
    code = "● 겨울 수련회\n포스터 띄워 주세요\n신청은 아래 QR코드로 해 주세요.\n● 새가족 환영\n처음 오신 분들을 환영합니다."
    res = build_ads(code, [att], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "image.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["광고 '겨울 수련회': 띄울 이미지를 찾지 못해 'image.png' 를 QR 코드로 보고 글 슬라이드에 "
                          "넣었습니다. 포스터라면 직접 바꿔 주세요."]
    # another item's text points at it: that item gets it, and the report says where the card went
    code = ("● 성탄 발표회\n12월 24일(목) 저녁 7시 본당\n포스터 띄워 주세요\n"
            "● 겨울 수련회\n1월 15일(금)부터 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.")
    res = build_ads(code, [att], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "성탄 발표회", None), ("TXT", "겨울 수련회", "image.png")]
    assert res.issues == ["광고 '성탄 발표회': 띄울 이미지를 찾지 못했습니다. 캡션 없는 'image.png' 는 QR 코드로 보았습니다."]
    assert all(is_missing(i) for i in res.issues)


def test_the_text_part_of_a_split_item_shows_the_qr_code_named_for_the_item():
    code = ("● 겨울 수련회\n(포스터 띄워 주세요)\n"
            "● 겨울 수련회\n- 일시: 2027년 1월 15일(금)~17일(주일)\n- 장소: 수양관\n- 회비: 8만 원")
    res = build_ads(code, [_img("poster.png", 1080, 1350, "겨울 수련회 포스터"), _img("qr.png", 600, 600, "겨울 수련회 QR")])
    assert _layout(res) == [("IMG", "겨울 수련회", "poster.png"), ("TXT", "겨울 수련회", "qr.png")]
    assert res.issues == []


def test_the_text_part_of_a_split_item_shows_the_qr_code_its_poster_part_asked_for():
    code = ("● 겨울 수련회\n(포스터랑 QR코드 같이 띄워 주세요)\n"
            "● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원\n신청은 12월 27일까지 받습니다.")
    res = build_ads(code, [_img("poster.png", 1080, 1350), _img("qr.png", 600, 600)])
    assert _layout(res) == [("IMG", "겨울 수련회", "poster.png"), ("TXT", "겨울 수련회", "qr.png")]
    assert res.issues == []


def test_a_second_qr_code_goes_to_the_item_that_wants_one_when_the_poster_items_own_is_captioned():
    code = ("● 성탄 축제\n12월 24일(목) 저녁 7시 본당\n(포스터랑 QR 같이 띄워 주세요)\n"
            "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n온라인 신청은 12월 27일까지입니다.")
    images = [_img("poster.png", 1080, 1350, "성탄 축제"), _img("qr_a.png", 600, 600, "성탄 축제 QR"),
              _img("qr_b.png", 600, 600)]
    res = build_ads(code, images)
    assert _layout(res) == [("IMG", "성탄 축제", "poster.png"), ("TXT", "겨울 수련회", "qr_b.png")]
    assert res.issues == ["캡션 없는 QR 이미지 'qr_b.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요.",
                          "QR 이미지 'qr_a.png' 는 이미지로 띄우는 '성탄 축제' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]


@pytest.mark.parametrize("fee,sign_up", [
    ("- 회비: 8만 원 (현장에서 카카오페이 QR로 결제 가능)", "12월 27일까지 신청해 주세요. (QR코드 화면에 띄워 주세요)"),
    ("- 회비: 8만 원 (QR로 송금 가능)", "신청은 12월 27일까지 받습니다. (QR코드 띄워 주세요)"),
])
def test_paying_by_qr_does_not_draw_the_sign_up_qr_code_to_the_fee_part(fee, sign_up):
    code = f"● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n{fee}\n● 겨울 수련회\n{sign_up}"
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회", "qr.png")]
    assert res.issues == []


def test_the_qr_code_goes_on_the_slide_with_the_sign_up_sentence_not_the_fee_line():
    code = ("● 겨울 수련회\n- 일시: 2027년 1월 15일(금)~17일(주일) 2박 3일\n- 장소: 수양관\n"
            "- 회비: 8만 원 (현장에서 카카오페이 QR로 결제 가능)\n- 준비물: 성경, 필기도구, 세면도구, 개인 상비약\n"
            "- 차량: 1월 15일(금) 오전 9시 교회 앞 출발\n참가 신청은 12월 27일까지 아래 링크로 해 주세요.\n"
            "(QR코드 화면에 띄워 주세요)")
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(with_qr) == 1 and "아래 링크로" in _text(with_qr[0]) and "결제" not in _text(with_qr[0])
    assert res.issues == []


def test_the_paragraph_that_says_where_the_qr_code_is_gets_it_before_one_that_pays_by_qr():
    def paras(*texts):
        return [AdPara("list" if t.startswith("-") else "prose", [t]) for t in texts]

    assert _qr_para(paras("- 회비: 8만 원 (현장에서 카카오페이 QR로 결제 가능)", "참가 신청은 아래 링크로 해 주세요.")) == 1
    assert _qr_para(paras("- 회비: 8만 원 (QR로 송금 가능)", "신청은 12월 27일까지 받습니다.")) == 1
    assert _qr_para(paras("신청은 QR로 받습니다.", "자세한 일정은 아래 QR코드를 찍어 확인해 주세요.")) == 1
    # keep: saying where the code is counts whatever it is for, a paying line is still a QR line, the first wins
    assert _qr_para(paras("1월 15일(금)부터 열립니다.", "회비는 아래 QR로 송금해 주세요.")) == 1
    assert _qr_para(paras("1월 15일(금)부터 열립니다.", "- 회비: 8만 원 (카카오페이 QR로 결제)")) == 1
    assert _qr_para(paras("아래 QR코드로 신청해 주세요.", "QR코드를 찍어 주세요.")) == 0


def test_a_line_about_paying_by_qr_does_not_point_at_a_qr_code_to_show():
    pay = "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n- 회비: 8만 원 (현장에서 카카오페이 QR로 결제 가능)\n"
    # no QR code on the card: nothing is missing, the line only talks about one
    res = build_ads(pay, [])
    assert res.issues == ["광고 '겨울 수련회': 본문에 QR 코드 이야기가 있습니다. 화면에 QR 코드가 필요하면 직접 넣어 주세요."]
    # an unnamed QR code still goes there, the only item to mention one, but as a guess
    res = build_ads(pay + "● 새가족 환영\n처음 오신 분들을 환영합니다.", [_img("qr.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["캡션 없는 QR 이미지 'qr.png' 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]
    # and it is no likelier there than on an item that names its own QR code
    res = build_ads(pay + "● 성탄 축제\n입장 QR코드를 꼭 챙겨 오세요.", [_img("qr.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "성탄 축제", None)]
    assert res.issues[0].startswith("캡션 없는 QR 이미지 'qr.png' 를 어느 광고에 넣을지 정하지 못했습니다")
    # keep: a line that says where the code is points at it, whatever it is for
    res = build_ads("● 겨울 수련회\n1월 15일(금)부터 열립니다.\n- 회비: 8만 원 (아래 QR로 송금해 주세요)\n"
                    "● 성탄 축제\n12월 24일(목) 저녁 7시 본당\n참가 신청은 12월 20일까지 받습니다.", [_img("qr.png", 600, 600)])
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png"), ("TXT", "성탄 축제", None)]
    assert res.issues == []


def test_a_year_in_a_caption_counts_for_little_against_the_words_of_a_title():
    code = ("● 2027 찬양팀 모집\n찬양팀원을 모집합니다. 아래 QR코드로 지원해 주세요.\n"
            "● 신년 특별새벽기도회\n1월 4일(월)부터 새벽 5시 30분. 아래 QR코드로 신청해 주세요.")
    res = build_ads(code, [_img("qr.png", 600, 600, "2027 신년 특새 QR")])
    assert _layout(res) == [("TXT", "2027 찬양팀 모집", None), ("TXT", "신년 특별새벽기도회", "qr.png")]
    # the year alone still names the item that has it
    res = build_ads(code, [_img("qr.png", 600, 600, "2027 QR")])
    assert _layout(res) == [("TXT", "2027 찬양팀 모집", "qr.png"), ("TXT", "신년 특별새벽기도회", None)]


def test_the_parts_of_a_split_image_item_show_their_pictures_in_card_order():
    code = "● 성탄 발표회\n(이미지 띄워 주세요)\n● 성탄 발표회\n(이미지 띄워 주세요)"
    res = build_ads(code, [_img("p1.png", 1080, 1080, "성탄 발표회"), _img("p2.png", 1080, 1350, "성탄 발표회")])
    assert _layout(res) == [("IMG", "성탄 발표회", "p1.png"), ("IMG", "성탄 발표회", "p2.png")]
    assert res.issues == []


def test_a_square_named_for_an_item_that_wants_no_qr_code_is_placed_with_a_warning():
    res = build_ads(CAMP, [_img("새가족 환영.png", 1080, 1080)])
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "새가족 환영", "새가족 환영.png")]
    assert res.issues[0] == "캡션 없는 QR 이미지 '새가족 환영.png' 를 '새가족 환영' 에 넣었습니다. 맞는지 확인해 주세요."
    res = build_ads(CAMP, [_img("photo.png", 1080, 1080, "새가족 환영")])
    assert res.issues[0] == "QR 이미지 'photo.png' (캡션: '새가족 환영') 를 '새가족 환영' 에 넣었습니다. 맞는지 확인해 주세요."


SIGN_UP_LINE = "1월 15일(금)부터 2박 3일간 열립니다.\n참가 신청은 QR코드로 해 주세요."
OTHER_LINKS = ["- 회비: 8만 원\n자세한 일정은 아래 링크를 참고해 주세요.\nhttps://example.org/camp",
               "- 회비: 8만 원\n문의는 하단 링크의 오픈채팅방으로 해 주세요."]


@pytest.mark.parametrize("caption", ["수련회 신청 QR", ""])
@pytest.mark.parametrize("other", OTHER_LINKS)
@pytest.mark.parametrize("sign_up_first", [True, False])
def test_the_qr_code_goes_to_the_part_that_signs_up_with_it_not_one_pointing_at_another_link(caption, other,
                                                                                             sign_up_first):
    parts = [f"● 겨울 수련회\n{SIGN_UP_LINE}\n", f"● 겨울 수련회\n{other}\n"]
    res = build_ads("".join(parts if sign_up_first else parts[::-1]), [_img("qr.png", 600, 600, caption)])
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(with_qr) == 1 and "참가 신청은 QR코드로 해 주세요." in _text(with_qr[0])
    assert res.issues == []


@pytest.mark.parametrize("sign_up_first", [True, False])
def test_the_qr_code_goes_on_the_slide_that_signs_up_with_it_not_one_pointing_at_another_link(sign_up_first):
    details = ["- 일시: 2027년 1월 15일(금)~17일(주일) 2박 3일", "- 장소: 양평 수양관", "- 회비: 8만 원",
               "- 준비물: 성경, 필기도구, 세면도구, 개인 상비약", "- 차량: 1월 15일(금) 오전 9시 교회 앞 출발"]
    lines = ["참가 신청은 QR코드로 해 주세요.", *details, "자세한 일정은 아래 링크에서 볼 수 있습니다."]
    code = "● 겨울 수련회\n" + "\n".join(lines if sign_up_first else lines[::-1])
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(res.slides) > 1 and len(with_qr) == 1 and "참가 신청은 QR코드로 해 주세요." in _text(with_qr[0])


def test_of_two_lines_pointing_at_a_code_or_link_the_sign_up_one_gets_the_qr_code():
    def paras(*texts):
        return [AdPara("list" if t.startswith("-") else "prose", [t]) for t in texts]

    sign_up, details = "참가 신청은 QR코드로 해 주세요.", "자세한 일정은 아래 링크를 참고해 주세요."
    assert _qr_para(paras(sign_up, details)) == 0
    assert _qr_para(paras(details, sign_up)) == 1
    assert _qr_para(paras("문의는 하단 링크의 오픈채팅방으로 해 주세요.", "QR코드로 12월 27일까지 신청해 주세요.")) == 1
    assert _qr_para(paras("자세한 일정은 아래 링크로 확인해 주세요.", "신청은 아래 링크에서 해 주세요.")) == 1
    # keep: a link pointed at beats a line that only names a QR code; saying where the code is beats both
    assert _qr_para(paras("입장하실 때 QR코드를 보여 주세요.", details)) == 1
    assert _qr_para(paras(sign_up, "자세한 일정은 아래 QR코드를 찍어 확인해 주세요.")) == 1


@pytest.mark.parametrize("name", ["qrcode_수련회.png", "수련회_qrcode.png", "QRCode 수련회.png", "Qr_수련회.png"])
def test_a_file_name_that_spells_qr_in_latin_letters_says_it_is_a_qr_code(tmp_path, name):
    from conftest import make_attachment, qr_image

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, name, qr_image(600, seed=37))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == ["광고 '겨울 수련회': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다."]
    # without its pixels too
    assert image_kind(_img(name, 600, 600), titles=("겨울 수련회", "새가족 환영")) == "qr"


@pytest.mark.parametrize("name", ["qrcode.png", "QRCode.png"])
def test_a_qr_code_named_only_qrcode_is_not_taken_for_a_poster(tmp_path, name):
    from conftest import make_attachment, qr_image

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, name, qr_image(600, seed=37))], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "새가족 환영", None)]
    assert res.issues == [f"캡션 없는 QR 이미지 '{name}' 에 맞는 광고를 찾지 못해 넣지 않았습니다.",
                          "광고 '겨울 수련회': 띄울 이미지가 카드에 없습니다."]


@pytest.mark.parametrize("caption,said", [("겨울 수련회", False), ("겨울 수련회 신청", False), ("수련회 신청 링크", True),
                                          ("겨울 수련회 구글폼", True)])
@pytest.mark.parametrize("card", [False, True])
def test_a_captioned_picture_only_the_pixels_call_a_qr_code_stays_a_qr_code(tmp_path, caption, said, card):
    from conftest import make_attachment, qr_image

    from abad.report import is_missing

    image = _sign_up_card() if card else qr_image(600, seed=38)
    res = build_ads(SIGN_UP, [make_attachment(tmp_path, "image.png", image, caption)], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "image.png"), ("TXT", "새가족 환영", None)]
    if said:  # its caption calls it a link: the card had no poster
        assert res.issues == ["광고 '겨울 수련회': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다."]
    else:
        assert res.issues == ["광고 '겨울 수련회': 띄울 이미지를 찾지 못해 'image.png' 를 QR 코드로 보고 글 슬라이드에 "
                              "넣었습니다. 포스터라면 직접 바꿔 주세요."]
    assert is_missing(res.issues[0])


def test_an_uncaptioned_picture_its_file_name_calls_a_link_stays_a_qr_code(tmp_path):
    from conftest import make_attachment

    res = build_ads(SIGN_UP, [make_attachment(tmp_path, "수련회 신청 링크.png", _sign_up_card())], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "수련회 신청 링크.png"), ("TXT", "새가족 환영", None)]
    assert res.issues == ["광고 '겨울 수련회': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다."]


@pytest.mark.parametrize("line", ["신청은 12월 27일까지 받습니다.", "온라인 접수 중입니다.", "자세한 내용은 링크를 참고하세요."])
@pytest.mark.parametrize("name", ["image.png", "겨울수련회.png"])
def test_a_sign_up_card_is_the_poster_of_an_item_that_only_says_how_to_sign_up(tmp_path, line, name):
    from conftest import make_attachment

    code = SIGN_UP.replace("포스터 띄워 주세요", f"{line}\n포스터 띄워 주세요")
    res = build_ads(code, [make_attachment(tmp_path, name, _sign_up_card())], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "새가족 환영", None)]
    assert res.issues == [f"캡션 없는 QR 코드가 든 이미지 '{name}' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]


@pytest.mark.parametrize("name", ["image.png", "KakaoTalk_20261206_101010.jpg"])
def test_a_sign_up_card_is_not_given_to_another_item_only_for_its_sign_up_words(tmp_path, name):
    from conftest import make_attachment

    card = make_attachment(tmp_path, name, _sign_up_card())
    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n포스터 띄워 주세요\n"
            "● 새가족 등록\n새가족 등록 신청은 안내데스크에서 받습니다.")
    res = build_ads(code, [card], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "새가족 등록", None)]
    assert res.issues == [f"캡션 없는 QR 코드가 든 이미지 '{name}' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]
    # keep: with no item asking for a picture, the item with sign-up words takes it as its QR code, said so
    res = build_ads(code.replace("포스터 띄워 주세요\n", ""), [card], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "새가족 등록", name)]
    assert res.issues == [f"캡션 없는 QR 이미지 '{name}' 를 '새가족 등록' 에 넣었습니다. 맞는지 확인해 주세요."]


@pytest.mark.parametrize("name", ["겨울수련회.png", "image.png"])
def test_a_split_item_left_without_its_poster_names_the_picture_on_its_text_part(tmp_path, name):
    from conftest import make_attachment

    from abad.report import is_missing

    card = make_attachment(tmp_path, name, _sign_up_card())
    code = "● 겨울 수련회\n포스터 띄워 주세요\n● 겨울 수련회\n아래 QR코드로 12월 27일까지 신청해 주세요."
    res = build_ads(code, [card], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", None), ("TXT", "겨울 수련회", name)]
    missing = (f"광고 '겨울 수련회': 띄울 이미지를 찾지 못해 '{name}' 를 QR 코드로 보고 글 슬라이드에 넣었습니다. "
               "포스터라면 직접 바꿔 주세요.")
    assert missing in res.issues and is_missing(missing)
    assert not any("띄울 이미지가 카드에 없습니다" in i for i in res.issues)
    # a text part that only says how to sign up leaves the card to the poster part
    res = build_ads(code.replace("아래 QR코드로 12월 27일까지 신청해 주세요.", "신청은 12월 27일까지 받습니다."), [card],
                    base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "겨울 수련회", None)]
    assert res.issues == [f"캡션 없는 QR 코드가 든 이미지 '{name}' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요."]


def test_a_caption_word_two_titles_share_does_not_pick_the_title_with_a_year():
    code = ("● 성탄 축제 봉사자 모집\n성탄 축제를 함께 섬길 봉사자를 모집합니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.\n"
            "● 2027 찬양팀 모집\n2027년 찬양팀원을 모집합니다.")
    res = build_ads(code, [_img("qr.png", 600, 600, "모집 신청")])
    assert _layout(res) == [("TXT", "성탄 축제 봉사자 모집", None), ("TXT", "2027 찬양팀 모집", None)]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '모집 신청') 를 어느 광고에 넣을지 정하지 못했습니다 "
                          "('성탄 축제 봉사자 모집', '2027 찬양팀 모집' 중 하나로 보입니다). 직접 넣어 주세요."]
    code = code.replace("● 성탄 축제 봉사자 모집\n성탄 축제를 함께 섬길", "● 주차 봉사자 모집\n주일 주차 안내를 도와주실")
    res = build_ads(code, [_img("qr.png", 600, 600, "모집 신청")])
    assert _layout(res) == [("TXT", "주차 봉사자 모집", "qr.png"), ("TXT", "2027 찬양팀 모집", None)]
    assert res.issues == ["QR 이미지 'qr.png' (캡션: '모집 신청') 를 '주차 봉사자 모집' 에 넣었습니다. 맞는지 확인해 주세요."]


@pytest.mark.parametrize("name", ["qr.png", "수련회 QR.png", "신청 링크.png"])
def test_a_captioned_square_its_file_name_calls_a_qr_code_is_placed_without_a_check(name):
    code = "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다."
    res = build_ads(code, [_img(name, 600, 600, "겨울 수련회")])
    assert _layout(res) == [("TXT", "겨울 수련회", name)]
    assert res.issues == []
    # keep: a square nothing calls a QR code, for an item that wants none, may be a photo of it
    res = build_ads(code, [_img("photo.png", 600, 600, "겨울 수련회")])
    assert _layout(res) == [("TXT", "겨울 수련회", "photo.png")]
    assert res.issues == ["QR 이미지 'photo.png' (캡션: '겨울 수련회') 를 '겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요."]


def test_a_sign_up_card_is_kept_back_for_a_poster_only_while_an_image_item_can_still_take_it(tmp_path):
    from conftest import make_attachment, qr_image

    code = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 열립니다.\n포스터 띄워 주세요\n"
            "● 새가족 등록\n새가족 등록 신청은 12월 27일까지 받습니다.\n")
    card = make_attachment(tmp_path, "image.png", _sign_up_card())
    bare = make_attachment(tmp_path, "KakaoTalk_20261206_101010.jpg", qr_image(600))
    res = build_ads(code, [card, bare], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "새가족 등록", "KakaoTalk_20261206_101010.jpg")]
    # an image item showing its own QR code on its text slide takes no poster: the card goes to the sign-up item
    code = code.replace("포스터 띄워 주세요", "포스터랑 QR 같이 띄워 주세요")
    res = build_ads(code, [_img("qr.png", 600, 600, "수련회 신청 QR"), card], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "qr.png"), ("TXT", "새가족 등록", "image.png")]
    assert "캡션 없는 QR 이미지 'image.png' 를 '새가족 등록' 에 넣었습니다. 맞는지 확인해 주세요." in res.issues


# -- the sixth review: which picture goes where -------------------------------------------------------------------
def _plain_square_poster():
    """A square poster with little strong colour (a cream ground, a pale band, dark title blocks, grey lines): to
    the pixels neither a QR code nor a colourful picture, only a square."""
    from PIL import Image, ImageDraw

    poster = Image.new("RGB", (1080, 1080), (250, 246, 238))
    draw = ImageDraw.Draw(poster)
    draw.rectangle([60, 80, 1020, 300], fill=(245, 215, 210))
    for x in range(140, 920, 95):  # the title
        draw.rectangle([x, 150, x + 70, 230], fill=(60, 50, 50))
    for k in range(7):  # lines of text
        draw.rectangle([120, 380 + k * 75, 940 - (k % 3) * 80, 412 + k * 75], fill=(120, 120, 120))
    return poster


def _poster_and_code(tmp_path, code_name="image (1).png"):
    """A plain square poster 'image.png' and an uncaptioned bare QR code."""
    from conftest import make_attachment, qr_image

    poster = make_attachment(tmp_path, "image.png", _plain_square_poster())
    code = make_attachment(tmp_path, code_name, qr_image(600, seed=36))
    assert image_kind(poster, tmp_path) == "square" and image_kind(code, tmp_path) == "qr"
    return poster, code


POSTER_ONLY = "● 성탄 축제\n12월 24일(목) 저녁 7시 본당에서 열립니다.\n포스터 띄워 주세요"
SQUARE_SHOWN = "캡션 없는 정사각형 이미지 'image.png' 를 '{}' 의 화면 이미지로 넣었습니다. 맞는지 확인해 주세요."
CODE_LEFT = "캡션 없는 QR 이미지 'image (1).png' 에 맞는 광고를 찾지 못해 넣지 않았습니다."


@pytest.mark.parametrize("code_first", [False, True])
def test_a_plain_square_poster_is_shown_before_a_bare_qr_code_attached_with_it(tmp_path, code_first):
    poster, code = _poster_and_code(tmp_path)
    images = [code, poster] if code_first else [poster, code]
    res = build_ads(POSTER_ONLY, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 축제", "image.png")]
    assert res.issues == [SQUARE_SHOWN.format("성탄 축제"), CODE_LEFT]
    # beside an item that takes sign-ups, the code goes there
    two = POSTER_ONLY + "\n● 찬양팀 모집\n2027년 찬양팀원을 모집합니다. 신청은 12월 27일까지 받습니다."
    res = build_ads(two, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 축제", "image.png"), ("TXT", "찬양팀 모집", "image (1).png")]
    assert res.issues == ["캡션 없는 QR 이미지 'image (1).png' 를 '찬양팀 모집' 에 넣었습니다. 맞는지 확인해 주세요.",
                          SQUARE_SHOWN.format("성탄 축제")]
    # keep: with no square on the card, the bare code is the poster after all (a sign-up card is one too)
    res = build_ads(POSTER_ONLY, [code], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 축제", "image (1).png")]


@pytest.mark.parametrize("line", ["신청은 12월 27일까지 받습니다.", "아래 QR코드로 12월 27일까지 신청해 주세요."])
@pytest.mark.parametrize("code_first", [False, True])
def test_an_image_item_that_wants_a_qr_code_still_shows_its_plain_square_poster(tmp_path, line, code_first):
    poster, code = _poster_and_code(tmp_path)
    card = f"● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n{line}\n포스터 띄워 주세요"
    res = build_ads(card, [code, poster] if code_first else [poster, code], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png")]
    assert res.issues == [SQUARE_SHOWN.format("겨울 수련회"), CODE_LEFT]
    # keep: alone, the square is the code of an item whose text points at one (said so), else its poster
    res = build_ads(card, [poster], base_dir=tmp_path)
    assert _layout(res) == [("TXT" if "QR" in line else "IMG", "겨울 수련회", "image.png")]


@pytest.mark.parametrize("code_first", [False, True])
def test_an_item_asking_for_its_poster_and_qr_code_shows_the_plain_square_as_the_poster(tmp_path, code_first):
    poster, code = _poster_and_code(tmp_path)
    images = [code, poster] if code_first else [poster, code]
    card = "● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n(포스터랑 QR코드 같이 띄워 주세요)"
    res = build_ads(card, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png")]
    assert res.issues == [SQUARE_SHOWN.format("겨울 수련회"),
                          "QR 이미지 'image (1).png' 는 이미지로 띄우는 '겨울 수련회' 항목의 것으로 보여 넣지 않았습니다. "
                          "필요하면 직접 넣어 주세요."]
    # split in two, its text part shows the code
    split = "● 겨울 수련회\n(포스터랑 QR코드 같이 띄워 주세요)\n● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원"
    res = build_ads(split, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "겨울 수련회", "image (1).png")]


@pytest.mark.parametrize("code_first", [False, True])
def test_a_square_is_not_taken_from_another_image_item_still_without_a_picture(tmp_path, code_first):
    from conftest import make_attachment

    poster, code = _poster_and_code(tmp_path)
    card = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n아래 QR코드로 12월 27일까지 신청해 주세요.\n"
            "포스터 띄워 주세요\n" + POSTER_ONLY)
    res = build_ads(card, [code, poster] if code_first else [poster, code], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "image (1).png"), ("IMG", "성탄 축제", "image.png")]
    # with a square for each, both show one and the code is left over
    other = make_attachment(tmp_path, "image (2).png", _plain_square_poster())
    res = build_ads(card, [code, poster, other] if code_first else [poster, code, other], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("IMG", "성탄 축제", "image (2).png")]
    assert CODE_LEFT in res.issues


def test_a_left_over_square_nothing_calls_a_qr_code_is_not_called_one(tmp_path):
    from conftest import make_attachment

    poster, _ = _poster_and_code(tmp_path)
    other = make_attachment(tmp_path, "image (2).png", _plain_square_poster())
    card = POSTER_ONLY.replace("열립니다.", "열립니다.\n신청은 12월 20일까지 받습니다.")
    res = build_ads(card, [poster, other], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "성탄 축제", "image.png")]
    assert res.issues == [SQUARE_SHOWN.format("성탄 축제"),
                          "캡션 없는 정사각형 이미지 'image (2).png' 에 맞는 광고를 찾지 못해 넣지 않았습니다."]
    text = "● 성탄 축제\n12월 24일(목) 저녁 7시 본당에서 열립니다."
    res = build_ads(text, [_img("photo.png", 1080, 1080, "새가족 등록")])
    assert res.issues == ["정사각형 이미지 'photo.png' (캡션: '새가족 등록') 에 맞는 광고를 찾지 못해 넣지 않았습니다."]
    # keep: one its caption calls a QR code is one
    res = build_ads(text, [_img("photo.png", 1080, 1080, "새가족 등록 QR")])
    assert res.issues == ["QR 이미지 'photo.png' (캡션: '새가족 등록 QR') 에 맞는 광고를 찾지 못해 넣지 않았습니다."]


SPLIT_SIGN_UP = ("● 겨울 수련회\n(포스터 띄워 주세요)\n"
                 "● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원\n신청은 12월 27일까지 받습니다.")


@pytest.mark.parametrize("name", ["수련회 신청.png", "겨울수련회.png"])
@pytest.mark.parametrize("code_first", [False, True])
def test_a_named_bare_qr_code_goes_on_the_text_part_beside_a_plain_square_poster(tmp_path, name, code_first):
    poster, code = _poster_and_code(tmp_path, name)
    images = [code, poster] if code_first else [poster, code]
    res = build_ads(SPLIT_SIGN_UP, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "겨울 수련회", name)]
    assert res.issues == [SQUARE_SHOWN.format("겨울 수련회")]
    # keep: without a square, the named code is the picture of the poster part (a sign-up card)
    res = build_ads(SPLIT_SIGN_UP, [code], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "겨울 수련회", None)]
    # and so it is while another image item still without a picture needs the square
    res = build_ads(SPLIT_SIGN_UP + "\n" + POSTER_ONLY, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", name), ("TXT", "겨울 수련회", None), ("IMG", "성탄 축제", "image.png")]


def test_an_image_item_with_no_text_part_still_shows_a_named_sign_up_code(tmp_path):
    poster, code = _poster_and_code(tmp_path, "수련회 신청.png")
    card = ("● 겨울 수련회\n1월 15일(금)부터 2박 3일간 수양관에서 열립니다.\n신청은 12월 27일까지 받습니다.\n포스터 띄워 주세요\n"
            "● 새가족 환영\n처음 오신 분들을 환영합니다.")
    res = build_ads(card, [poster, code], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회 신청.png"), ("TXT", "새가족 환영", None)]
    assert res.issues[-1] == "캡션 없는 정사각형 이미지 'image.png' 에 맞는 광고를 찾지 못해 넣지 않았습니다."


SPLIT_DETAILS = "● 겨울 수련회\n(포스터 띄워 주세요)\n● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n- 회비: 8만 원"
CARD_SHOWN = "캡션 없는 QR 코드가 든 이미지 '수련회 신청.png' 를 '겨울 수련회' 의 화면 이미지로 넣었습니다. 맞는지 확인해 주세요."


@pytest.mark.parametrize("other", ["● 새가족 등록\n새가족 등록은 아래 QR코드로 해 주세요.",
                                   "● 새가족 등록\n새가족 등록 안내입니다.\n(QR 띄워 주세요)",
                                   "● 성탄 감사 콘서트\n입장 QR코드를 꼭 챙겨 오세요."])
@pytest.mark.parametrize("split", [SPLIT_SIGN_UP, SPLIT_DETAILS])
@pytest.mark.parametrize("code_first", [False, True])
def test_a_named_sign_up_card_stays_the_poster_while_another_item_takes_the_square_as_its_code(
        tmp_path, other, split, code_first):
    # the item that points at, asks for or names a QR code takes the square (step 4), so the card is the poster:
    # not a title-only poster part beside the card on the text part
    from conftest import make_attachment, qr_image

    poster, code = _poster_and_code(tmp_path, "수련회 신청.png")
    images = [code, poster] if code_first else [poster, code]
    title = other.splitlines()[0][2:]
    res = build_ads(split + "\n" + other, images, base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회 신청.png"), ("TXT", "겨울 수련회", None),
                            ("TXT", title, "image.png")]
    assert res.issues == [CARD_SHOWN, f"캡션 없는 QR 이미지 'image.png' 를 '{title}' 에 넣었습니다. 맞는지 확인해 주세요."]
    # keep: with a bare QR code for that item, the square is to spare again
    bare = make_attachment(tmp_path, "image (1).png", qr_image(600, seed=36))
    res = build_ads(split + "\n" + other, [bare, *images], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "겨울 수련회", "수련회 신청.png"),
                            ("TXT", title, "image (1).png")]
    # keep: an item with only sign-up words does not take the square from the poster
    res = build_ads(split + "\n● 찬양팀 모집\n2027년 찬양팀원을 모집합니다. 신청은 12월 27일까지 받습니다.", images,
                    base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "image.png"), ("TXT", "겨울 수련회", "수련회 신청.png"),
                            ("TXT", "찬양팀 모집", None)]


def test_a_sign_up_card_held_back_for_a_square_that_goes_elsewhere_is_the_poster_after_all(tmp_path):
    # two items point at a QR code and tie for the two bare codes, so every unnamed picture is left undecided, the
    # square too: the card held back for it is the poster after all
    from conftest import make_attachment, qr_image

    poster, code = _poster_and_code(tmp_path, "수련회 신청.png")
    bare = [make_attachment(tmp_path, f"image ({k}).png", qr_image(600, seed=35 + k)) for k in (1, 2)]
    card = (SPLIT_SIGN_UP + "\n● 새가족 등록\n새가족 등록은 아래 QR코드로 해 주세요.\n"
            "● 찬양팀 모집\n지원은 아래 QR코드로 해 주세요.")
    res = build_ads(card, [code, poster, *bare], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회 신청.png"), ("TXT", "겨울 수련회", None),
                            ("TXT", "새가족 등록", None), ("TXT", "찬양팀 모집", None)]
    assert res.issues[0] == CARD_SHOWN
    assert sum("어느 광고에 넣을지 정하지 못했습니다" in i for i in res.issues) == 3


RETREAT_PRAYER = "● 수련회 기도회\n수련회를 위해 함께 기도해요. 12월 30일(수) 저녁 8시 청년부실"
SQUARE_LEFT = "캡션 없는 정사각형 이미지 'image.png' 에 맞는 광고를 찾지 못해 넣지 않았습니다."


@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)])
def test_a_card_held_back_for_a_square_goes_on_no_other_items_text_part(tmp_path, order):
    # the item's captioned code takes its text part, so the card held back for the square has nowhere to go: not to
    # '수련회 기도회', which shares a word, but back to being the poster, and nothing lands on the prayer meeting
    poster, card = _poster_and_code(tmp_path, "수련회 신청.png")
    images = [card, _img("qr.png", 600, 600, "수련회 신청 QR"), poster]
    code = SPLIT_SIGN_UP + "\n" + RETREAT_PRAYER + "\n● 새가족 환영\n처음 오신 분들을 환영합니다."
    res = build_ads(code, [images[k] for k in order], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회 신청.png"), ("TXT", "겨울 수련회", "qr.png"),
                            ("TXT", "수련회 기도회", None), ("TXT", "새가족 환영", None)]
    assert res.issues == [CARD_SHOWN, SQUARE_LEFT]


@pytest.mark.parametrize("card_first", [False, True])
def test_a_card_held_back_for_a_square_stays_with_its_item_when_another_title_shares_its_word(tmp_path, card_first):
    # '수련회 신청.png' covers more of '수련회 기도회' than of '2027 겨울 수련회', but step 2 named the retreat; it names
    # both by the same word, so the card's place is said to be a guess
    poster, card = _poster_and_code(tmp_path, "수련회 신청.png")
    code = SPLIT_SIGN_UP.replace("겨울 수련회", "2027 겨울 수련회") + "\n" + RETREAT_PRAYER
    res = build_ads(code, [card, poster] if card_first else [poster, card], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "2027 겨울 수련회", "image.png"), ("TXT", "2027 겨울 수련회", "수련회 신청.png"),
                            ("TXT", "수련회 기도회", None)]
    assert res.issues == ["캡션 없는 QR 이미지 '수련회 신청.png' 를 '2027 겨울 수련회' 에 넣었습니다. 맞는지 확인해 주세요.",
                          SQUARE_SHOWN.format("2027 겨울 수련회")]
    # keep: a card that names its item alone goes there without a word (see SPLIT_SIGN_UP above)
    res = build_ads(SPLIT_SIGN_UP.replace("겨울 수련회", "2027 겨울 수련회"), [card, poster], base_dir=tmp_path)
    assert res.issues == [SQUARE_SHOWN.format("2027 겨울 수련회")]


@pytest.mark.parametrize("name,caption", [("qr.png", "신청 QR"), ("image (2).png", "QR코드"), ("QR_수련회.png", ""),
                                          ("수련회 QR.png", "")])
@pytest.mark.parametrize("code_first", [False, True])
def test_a_code_that_says_it_is_a_qr_code_takes_the_text_part_before_a_held_back_card(tmp_path, name, caption,
                                                                                       code_first):
    # its caption or file name says it is the QR code, so it goes on the text part, and the card is the poster as it
    # would be without the square: not the card in the QR box and the clean code left over
    poster, card = _poster_and_code(tmp_path, "수련회 신청.png")
    code = _img(name, 600, 600, caption)
    res = build_ads(SPLIT_SIGN_UP, [code, card, poster] if code_first else [card, code, poster], base_dir=tmp_path)
    assert _layout(res) == [("IMG", "겨울 수련회", "수련회 신청.png"), ("TXT", "겨울 수련회", name)]
    assert res.issues[0] == CARD_SHOWN and res.issues[-1] == SQUARE_LEFT
    assert not any(name in i and "넣지 않았습니다" in i for i in res.issues)


def _paras(*texts):
    return [AdPara("list" if t.startswith("-") else "prose", [t]) for t in texts]


@pytest.mark.parametrize("fee", [
    "- 회비: 8만 원 (현장에서 QR 찍고 결제)", "- 회비: 8만 원 (QR코드 스캔 후 결제)", "- 회비: 8만 원 (QR 찍어서 송금해 주세요)",
    "- 회비: 8만 원 (QR코드를 찍은 뒤 입금)", "- 회비: 7만 원 (QR코드 스캔 후에 결제)", "회비는 QR 찍은 다음에 송금해 주세요.",
    "- 회비: 8만 원 (QR 찍고 나서 결제)", "- 회비: 7만 원 (QR 찍고 회비 입금)", "회비 결제는 현장에서 QR 찍어서 해 주세요.",
    "- 회비: 7만 원 (QR 찍고 카카오페이로 결제)", "회비는 QR 찍어서 계좌로 송금 부탁드려요.", "회비는 QR코드 스캔해서 계좌이체 해 주세요.",
    "- 회비: 8만 원 (QR 스캔 → 결제)", "- 회비: 7만 원 (결제할 때 QR 스캔)", "회비는 QR 찍고, 결제해 주세요.",
    "- 회비: 7만 원 (QR코드 스캔 후에 회비 입금)",
    # a sign-up done before the code is scanned, or a fee, does not make it the sign-up code
    "- 회비: 8만 원 (신청 후 QR 찍고 결제)", "- 회비: 7만 원 (QR코드 스캔 후 결제, 신청비 포함)",
    "- 회비: 8만 원 (신청 후에 QR 찍고 결제)",
    # nor does a desk or a moment a sign-up word names, where one pays another way
    "- 회비: 8만 원 (현장 접수처에서 QR 찍고 결제)", "- 회비: 8만 원 (등록 데스크에서 QR 찍고 결제)",
    "- 회비: 8만 원 (현장 등록 시 QR 찍고 결제)", "- 회비: 8만 원 (접수대에서 QR코드 스캔 후 결제)",
    "- 회비: 8만 원 (접수 창구에서 QR 찍고 결제)", "- 회비: 7만 원 (현장 등록할 때 QR 찍고 결제)",
])
def test_scanning_a_qr_code_to_pay_is_about_another_code(fee):
    sign_up = "참가 신청은 QR코드로 12월 27일까지 해 주세요."
    assert _qr_para(_paras(sign_up, fee)) == 0
    assert _qr_para(_paras(fee, sign_up)) == 1
    parts = [f"● 겨울 수련회\n{sign_up}\n", f"● 겨울 수련회\n- 일시: 1월 15일(금)~17일(주일)\n{fee}\n"]
    for card in ("".join(parts), "".join(parts[::-1])):
        res = build_ads(card, [_img("qr.png", 600, 600, "수련회 신청 QR")])
        with_qr = [s for s in res.slides if s.qr is not None]
        assert len(with_qr) == 1 and sign_up in _text(with_qr[0])
        assert res.issues == []


def test_a_scan_line_still_takes_the_code_unless_it_only_pays_with_another():
    # scanning to do something else, or paying later in the line, still says what to do with the code
    assert _qr_para(_paras("신청은 QR로 받습니다.", "QR코드 찍고 바로 신청해 주세요.")) == 1
    assert _qr_para(_paras("신청은 QR로 받습니다.", "QR코드를 찍어 신청하고, 회비는 현장에서 결제해 주세요.")) == 1
    # and a line that says where the code is points at it, whatever it is for
    assert _qr_para(_paras("참가 신청은 QR코드로 12월 27일까지 해 주세요.", "회비는 아래 QR 찍고 송금해 주세요.")) == 1
    # a line that scans to check in, then pays, is a check-in line
    assert _qr_para(_paras("신청은 QR로 받습니다.", "QR 찍고 입장 후 결제해 주세요.")) == 1
    assert _qr_para(_paras("신청은 QR로 받습니다.", "도착하면 QR 찍어 출석 체크 후 회비 납부해 주세요.")) == 1
    assert _qr_para(_paras("신청은 QR로 받습니다.", "입금 확인 후 QR 찍고 입장해 주세요.")) == 1
    # so does one that scans the code shown, then pays the fee another way in a clause of its own
    assert _qr_para(_paras("신청은 QR로 받습니다.", "QR코드 스캔하시고 회비는 현장에서 납부해 주세요.")) == 1
    assert _qr_para(_paras("신청은 QR로 받습니다.", "QR 찍어 주시고, 회비는 당일 납부입니다.")) == 1


@pytest.mark.parametrize("line", ["QR코드 스캔하시고 회비는 현장에서 납부해 주세요.", "QR 찍어 주시고, 회비는 당일 납부입니다."])
def test_an_item_that_scans_the_code_and_pays_the_fee_another_way_points_at_the_code(tmp_path, line):
    # it takes a bare code before an item that only pays by QR, and its own code stays on its slide
    from conftest import make_attachment, qr_image

    bare = make_attachment(tmp_path, "image (1).png", qr_image(600, seed=41))
    code = f"● 겨울 수련회\n{line}\n- 일시: 1월 15일(금)~17일(주일)\n● 성탄 바자회\n12월 20일(주일) 교육관\n카카오페이 QR로 결제 가능합니다."
    res = build_ads(code, [bare], base_dir=tmp_path)
    assert _layout(res) == [("TXT", "겨울 수련회", "image (1).png"), ("TXT", "성탄 바자회", None)]
    card = (f"● 겨울 수련회\n{line}\n- 일시: 2027년 1월 15일(금)~17일(주일) 2박 3일\n- 장소: 수양관\n- 회비: 8만 원\n"
            "- 준비물: 성경, 필기도구, 세면도구, 개인 상비약\n- 차량: 1월 15일(금) 오전 9시 교회 앞 출발\n"
            "차량 이용하실 분은 출발 전에 QR코드로 탑승 등록해 주세요.")
    res = build_ads(card, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(res.slides) == 2 and len(with_qr) == 1 and line in _text(with_qr[0])


@pytest.mark.parametrize("sign_up", [
    "QR코드 스캔 후 결제하시면 신청이 완료됩니다.", "신청은 QR 찍고 결제까지 하셔야 완료돼요!", "QR 찍고 바로 결제하면 신청 끝!",
    "QR 찍어서 입금하시면 접수됩니다.", "QR 찍고 신청 후 입금해 주세요.", "QR 찍고 결제하시면 등록 완료입니다.",
    # or says that settles taking part, or first come first served
    "QR 찍고 결제하시면 참가 확정!", "QR코드 스캔 후 결제하시면 예약이 완료됩니다.", "QR 찍고 회비 입금하시면 참가 완료!",
    "QR코드 스캔 후 결제까지 하셔야 참석이 확정됩니다.", "QR 찍고 결제하시면 예매 완료!", "선착순 30명, QR 찍고 바로 결제하세요.",
])
def test_a_line_that_signs_up_by_scanning_and_paying_keeps_the_sign_up_code(sign_up):
    # not another code: the scanning is how one signs up, so the line says what to do with the code shown
    other = "차량 이용하실 분은 출발 전에 QR코드로 탑승 등록해 주세요."
    assert _qr_para(_paras(sign_up, other)) == 0
    assert _qr_para(_paras(other, sign_up)) == 1
    card = (f"● 겨울 수련회\n{sign_up}\n- 일시: 2027년 1월 15일(금)~17일(주일) 2박 3일\n- 장소: 수양관\n- 회비: 8만 원\n"
            f"- 준비물: 성경, 필기도구, 세면도구, 개인 상비약\n- 차량: 1월 15일(금) 오전 9시 교회 앞 출발\n{other}")
    res = build_ads(card, [_img("qr.png", 600, 600, "수련회 신청 QR")])
    with_qr = [s for s in res.slides if s.qr is not None]
    assert len(res.slides) == 2 and len(with_qr) == 1 and sign_up in _text(with_qr[0])
    assert res.issues == []
