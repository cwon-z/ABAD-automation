"""Notes to the media team on the 광고 card (abad.adnotes): which uses of 띄우다 are notes, what they ask
to show, and what stays on the slide. Every line here is made up."""

import time

import pytest

from abad.adnotes import ends_statement, find_notes, join_broken_notes, title_notes, without_team_talk
from abad.ads import AdImageLayout, build_ads
from abad.model import Attachment


@pytest.mark.parametrize("line", [
    # looking for someone, promising, reporting, giving a reason: not asking the team for anything
    "주일 예배 때 자막 띄워 줄 수 있는 분을 찾습니다.",
    "주일 예배 자막 띄워 주실분 구합니다!",
    "주일 예배 때 PPT를 띄워 주실 수 있는 분을 모집합니다.",
    "보내 주신 사진은 다음 주 광고 시간에 화면에 띄워 줄게요~",
    "뽑힌 사진은 화면에 띄워 준대요!",
    "포스터는 미디어팀이 띄워 주기 때문에 따로 안내하지 않습니다.",
    "포스터는 띄워 주기로 했습니다",
    "포스터 띄워 줄 거예요.",
    "포스터 띄워 줄 수 있어요.",
    "화면에 띄워 주시는 QR코드로 신청해 주세요.",
    # shown somewhere other than the screen
    "인증 사진을 인스타 스토리에 띄워 주세요.",
    "인증 사진을 단톡방에 매일 저녁 꼭 띄워 주세요.",
    "읽은 뒤 인증 사진을 각 목장 단톡방에도 띄워 주세요.",
    "인증 사진은 단톡방으로 띄워 주세요.",
    "입장하실 때 휴대폰 화면에 입장 QR코드를 띄워 주세요.",
    "QR코드를 휴대폰에 띄우지 않아도 입장 가능합니다.",
    # something else shown
    "포토존에서 사진 찍어서 스토리에 띄우고 교회 계정을 태그해 주세요!",
    "QR코드를 스캔해서 신청서를 띄우고 작성해 주세요.",
    "풍선을 하늘에 띄워 주세요",
])
def test_lines_for_the_congregation_stay_as_they_are(line):
    found = find_notes(line)
    assert (found.text, found.kinds) == (line, set())


@pytest.mark.parametrize("line,kinds,text", [
    # what is shown is the thing named nearest before 띄워, and what it is shown instead of is not shown
    ("(포스터 말고 QR코드만 띄워 주세요)", {"no-image", "qr"}, ""),
    ("포스터 대신 QR코드 띄워 주세요", {"no-image", "qr"}, ""),
    ("포스터 하단의 QR코드를 띄워 주세요", {"qr"}, ""),
    ("첨부한 포스터와 QR코드를 화면에 띄워 주세요", {"image", "qr"}, ""),
    ("포스터, QR코드 띄워 주세요", {"image", "qr"}, ""),
    # a QR code's name with spaces in it, and the QR code's own picture
    ("QR 코드를 화면에 띄워 주세요", {"qr"}, ""),
    ("큐알 코드 띄워주세요", {"qr"}, ""),
    ("QR 이미지 띄워 주세요", {"qr"}, ""),
    ("QR 코드 이미지 파일 띄워 주세요", {"qr"}, ""),
    ("QR 이미지와 포스터 띄워 주세요", {"image", "qr"}, ""),
    # a link is shown as its QR code; "텍스트로" asks for the words, not the picture
    ("(신청 링크 화면에 띄워 주세요)", {"qr"}, ""),
    ("포스터는 참고용입니다. 화면에는 텍스트로 띄워 주세요.", {"text"}, ""),
    # questions and polite forms that ask
    ("포스터 띄워 줄 수 있어요?", {"image"}, ""),
    ("포스터 띄워 줄수있어요?", {"image"}, ""),
    ("포스터 꼭 띄워 주실 거죠?", {"image"}, ""),
    ("포스터 띄워 줄 거지?", {"image"}, ""),
    ("포스터 화면에 띄워 주시는 거 부탁드려요", {"image"}, ""),
    ("※ 포스터 띄워주기", {"image"}, ""),
    ("포스터 띄워 주기 바랍니다", {"image"}, ""),
    # a place that belongs to another verb is not where it is shown
    ("단톡방에 올라온 포스터 띄워 주세요", {"image"}, ""),
    ("카톡방에 있는 이미지 띄워주세요", {"image"}, ""),
    # the verb 첨부한 is not the noun 첨부: the QR code named before it is what is meant
    ("QR 첨부한 거 있어요. 띄워 주세요.", {"qr"}, ""),
    # a weekday name and "다" (all) do not end a sentence
    ("금요 철야 포스터 띄워주세요", {"image"}, ""),
    ("QR 두 개 다 띄워 주세요", {"qr"}, ""),
    # the note ends at a tone mark, a separator or its bracket; the rest stays
    ("QR코드 띄워주세요~ 신청은 12월 13일(주일)까지입니다.", {"qr"}, "신청은 12월 13일(주일)까지입니다."),
    ("QR코드 띄워주세요ㅎㅎ 신청은 12월 20일까지입니다.", {"qr"}, "신청은 12월 20일까지입니다."),
    ("QR코드 띄워주세요～ 신청은 12월 13일(주일)까지입니다.", {"qr"}, "신청은 12월 13일(주일)까지입니다."),  # full width
    ("신청 바랍니다〜 QR 띄워주세요", {"qr"}, "신청 바랍니다〜"),
    ("12월 20일까지 신청 바랍니다^^ QR 띄워주세요", {"qr"}, "12월 20일까지 신청 바랍니다^^"),
    ("【QR코드 띄워 주세요】 1월 10일까지 신청해 주세요.", {"qr"}, "1월 10일까지 신청해 주세요."),
    ("신청 마감 2026. 12. 20. QR코드 띄워 주세요", {"qr"}, "신청 마감 2026. 12. 20."),
    ("회비 3만 원, QR 띄워주세요", {"qr"}, "회비 3만 원"),
    ("- 신청 마감: 12월 13일(주일) / QR코드 화면에 띄워 주세요", {"qr"}, "- 신청 마감: 12월 13일(주일)"),
    ("QR 띄워 주세요 - 1월 10일까지 신청해 주세요.", {"qr"}, "1월 10일까지 신청해 주세요."),
    # and what is left is tidied
    ("12월 20일까지(QR 띄워주세요), 꼭 신청 바랍니다.", {"qr"}, "12월 20일까지, 꼭 신청 바랍니다."),
    ("1월 10일까지 신청해 주세요(QR코드는 오른쪽에 띄워 주세요).", {"qr"}, "1월 10일까지 신청해 주세요."),
    ("📌 (QR 띄워주세요)", {"qr"}, ""),
    ("((QR 띄워주세요))", {"qr"}, ""),
    ("- (QR코드 화면에 띄워 주세요)", {"qr"}, ""),
    ("※ (QR코드 같이 띄워 주세요)", {"qr"}, ""),
    # words to the media team on a note's line go with it
    ("미디어팀 수고 많으십니다! QR코드는 맨 아래에 있어요. 화면에 띄워 주세요~", {"qr"}, ""),
    ("QR코드 띄워 주세요. 감사합니다!", {"qr"}, ""),
    # notes not to show something
    ("(QR은 안 띄워도 돼요)", {"no-qr"}, ""),
    ("QR코드는 안 띄워 주셔도 됩니다.", {"no-qr"}, ""),
    ("포스터는 띄우지 마세요", {"no-image"}, ""),
    ("포스터는 띄울 필요 없어요", {"no-image"}, ""),
    ("포스터는 참고용입니다. 안 띄워도 돼요.", {"no-image"}, ""),
    ("포스터, QR 둘 다 안 띄워도 돼요", {"no-image", "no-qr"}, ""),
    ("안 띄워도 됩니다", {"refused"}, ""),
    ("1월 10일까지 신청해 주세요. (포스터는 안 띄워도 되고 QR만 띄워 주세요)", {"no-image", "qr"},
     "1월 10일까지 신청해 주세요."),
])
def test_notes_are_followed_and_taken_out(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds) == (text, kinds)
    assert not found.partial


def test_a_sentence_cut_short_by_a_note_is_flagged():
    found = find_notes("1월 10일까지 신청해 주시고 QR코드 띄워 주세요")
    assert (found.text, found.kinds, found.partial) == ("1월 10일까지 신청해 주시고", {"qr"}, True)


def test_a_bare_request_shows_what_the_line_before_names():
    assert find_notes("띄워 주세요", context="QR코드는 맨 아래에 있어요").kinds == {"qr"}
    assert find_notes("화면에 띄워 주세요", context="").kinds == {"image"}
    # naming nothing anywhere, it is still a note: it leaves the slide, and the report asks what it meant
    found = find_notes("띄워 주세요", context="포스터는 참고용입니다")
    assert (found.text, found.kinds) == ("", {"unclear"})


@pytest.mark.parametrize("title,kept,kinds", [
    ("성경 읽기표 (이미지를 띄워주세요)", "성경 읽기표", {"image"}),
    ("성탄 발표회 - 포스터 / QR 띄워주세요", "성탄 발표회", {"image", "qr"}),
    ("청년부 / 대학부 연합 수련회 / 포스터 띄워주세요", "청년부 / 대학부 연합 수련회", {"image"}),
    ("청년부 성탄 예배 - 포스터 띄워주세요", "청년부 성탄 예배", {"image"}),
    ("성탄 발표회 ※ 이미지 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 <포스터 띄워주세요>", "성탄 발표회", {"image"}),
    ("성탄 발표회 【포스터 띄워주세요】", "성탄 발표회", {"image"}),
    ("성탄 발표회 → 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 -포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 - QR 안 띄워도 돼요", "성탄 발표회", {"no-qr"}),
    ("2026-2027 송구영신 예배", "2026-2027 송구영신 예배", set()),
    ("풍선 띄우기 대회", "풍선 띄우기 대회", set()),
])
def test_notes_after_a_title(title, kept, kinds):
    assert title_notes(title)[:2] == (kept, kinds)


def test_a_note_broken_over_two_lines_is_put_back_together():
    assert join_broken_notes(["1월 10일까지 신청해 주세요.", "(QR코드는 오른쪽 아래에", "띄워 주세요)"]) == [
        "1월 10일까지 신청해 주세요.", "(QR코드는 오른쪽 아래에 띄워 주세요)"]
    assert join_broken_notes(["QR코드를 화면에", "띄워 주세요."]) == ["QR코드를 화면에 띄워 주세요."]
    # a finished sentence, or a bracket that holds no note, is left alone
    assert join_broken_notes(["신청은 12월 20일까지입니다.", "띄워 주세요"]) == ["신청은 12월 20일까지입니다.", "띄워 주세요"]
    assert join_broken_notes(["(일정은 추후", "공지합니다)"]) == ["(일정은 추후", "공지합니다)"]


# -- the fourth review: how notes are written in the wild ------------------------------------------------------------
@pytest.mark.parametrize("line,kinds,text", [
    # the request's own 면 ("띄워 주시면 됩니다") belongs to the note; a sentence after "띄워 주시고" does not
    ("QR 띄워 주시면 됩니다", {"qr"}, ""),
    ("포스터를 화면에 띄워줬으면 좋겠습니다", {"image"}, ""),
    ("QR코드도 같이 띄워주시면 좋을 것 같아요", {"qr"}, ""),
    ("1월 10일까지 신청해 주세요. 포스터 띄워 주시면 됩니다.", {"image"}, "1월 10일까지 신청해 주세요."),
    ("QR코드 띄워 주시고 1월 10일까지 신청해 주세요", {"qr"}, "1월 10일까지 신청해 주세요"),
    # how big, how many, how long, in what order, for whom
    ("QR코드 좀 더 크게 띄워 주세요", {"qr"}, ""),
    ("QR코드는 크게 해서 띄워 주세요", {"qr"}, ""),
    ("포스터는 광고 시간 동안 띄워 주세요", {"image"}, ""),
    ("QR코드 광고하는 동안 띄워 주세요", {"qr"}, ""),
    ("QR코드 광고 내내 띄워 주세요", {"qr"}, ""),
    ("포스터 두 장만 띄워 주세요", {"image"}, ""),
    ("QR코드 일단 띄워 주세요", {"qr"}, ""),
    ("QR코드 끝까지 띄워 주세요", {"qr"}, ""),
    ("QR코드를 성도님들이 스캔할 수 있도록 띄워 주세요", {"qr"}, ""),
    ("카드 뉴스 띄워 주세요", {"image"}, ""),
    # an opener, the team's name, a greeting or thanks around the note go with it
    ("가능하면 QR코드도 같이 띄워 주세요", {"qr"}, ""),
    ("번거로우시겠지만 포스터 띄워 주세요", {"image"}, ""),
    ("미디어팀, QR코드 화면에 띄워 주세요", {"qr"}, ""),
    ("방송실, QR 띄워 주세요", {"qr"}, ""),
    ("미디어팀 → 포스터 띄워 주세요", {"image"}, ""),
    ("수고 많으세요~ QR 띄워 주세요!", {"qr"}, ""),
    ("포스터 띄워 주세요~ 늘 수고 많으세요", {"image"}, ""),
    ("미디어팀 안녕하세요~ QR코드 띄워 주세요", {"qr"}, ""),
    ("미디어팀 고생 많으십니다! QR코드 띄워 주세요", {"qr"}, ""),
    ("성탄 축제를 위해 수고해 주신 모든 분들께 감사드립니다. (포스터 띄워 주세요)", {"image"},
     "성탄 축제를 위해 수고해 주신 모든 분들께 감사드립니다."),
    ("가능하면 12월 20일까지 신청해 주시고 QR 띄워 주세요", {"qr"}, "가능하면 12월 20일까지 신청해 주시고"),
    # what it is shown instead of
    ("포스터 말고, QR코드만 띄워 주세요", {"no-image", "qr"}, ""),
    ("QR코드 말고 포스터만 띄워 주세요", {"image", "no-qr"}, ""),
    ("포스터 말고도 QR 띄워 주세요", {"qr"}, ""),
    ("QR 대신 링크 띄워 주세요", {"qr"}, ""),
    # the attachment, whatever it is
    ("첨부한 거 띄워 주세요", {"image"}, ""),
    ("(아래 첨부한 거 띄워 주세요)", {"image"}, ""),
    ("첨부해 드린 거 띄워 주세요", {"image"}, ""),
    ("첨부한 자료 띄워 주세요", {"image"}, ""),
    ("QR 첨부한 거 있어요. 띄워 주세요.", {"qr"}, ""),
    ("QR코드는 미디어팀 단톡방에 올려 드렸어요. 화면에 띄워 주세요", {"qr"}, ""),
    # a value on the note's line stays whole: dotted dates, ranges, labels
    ("신청 마감 2026. 12. 20.까지 QR 띄워 주세요", {"qr"}, "신청 마감 2026. 12. 20.까지"),
    ("신청은 12. 20.(주일)까지 QR코드 띄워 주세요", {"qr"}, "신청은 12. 20.(주일)까지"),
    ("- 일시: 2026. 12. 24.(목) 저녁 7시 포스터 띄워 주세요", {"image"}, "- 일시: 2026. 12. 24.(목) 저녁 7시"),
    ("- 시간: 오후 2시 - 5시 QR 띄워주세요", {"qr"}, "- 시간: 오후 2시 - 5시"),
    ("- 신청 기간: 12월 1일 - 12월 20일 QR 띄워 주세요", {"qr"}, "- 신청 기간: 12월 1일 - 12월 20일"),
    ("- 신청 마감: 12월 20일 QR코드 띄워 주세요", {"qr"}, "- 신청 마감: 12월 20일"),
    ("신청 마감 12월 20일 QR코드 띄워 주세요", {"qr"}, "신청 마감 12월 20일"),
    ("마감은 12월 20일 QR 띄워 주세요", {"qr"}, "마감은 12월 20일"),
    ("회비 3만 원 QR 띄워주세요", {"qr"}, "회비 3만 원"),
    ("QR 띄워 주세요 - 1월 10일까지 신청해 주세요.", {"qr"}, "1월 10일까지 신청해 주세요."),
    ("1부는 QR 띄워 주세요", {"qr"}, ""),
    ("광고는 3분 동안 QR 띄워 주세요", {"qr"}, ""),
    # the last thing in a list the line is about is not what is shown
    ("- 준비물: 여권 사본, 증명사진 / QR 띄워 주세요", {"qr"}, "- 준비물: 여권 사본, 증명사진"),
    ("준비물: 성경, 필기도구, 증명사진, QR 띄워 주세요", {"qr"}, "준비물: 성경, 필기도구, 증명사진"),
    ("포스터도 QR도 같이 띄워 주세요", {"image", "qr"}, ""),
    # not to show something, said in full
    ("포스터는 띄워 주지 마세요. QR코드만 띄워 주세요.", {"no-image", "qr"}, ""),
    ("(QR코드는 띄워 주시지 않아도 됩니다)", {"no-qr"}, ""),
    ("QR코드는 띄워 줄 필요 없어요", {"no-qr"}, ""),
    ("QR코드는 띄우실 필요 없습니다", {"no-qr"}, ""),
    ("포스터는 띄워 주실 필요는 없어요", {"no-image"}, ""),
    ("포스터는 띄우면 안 돼요", {"no-image"}, ""),
    ("(QR코드는 이제 안 띄워도 됩니다)", {"no-qr"}, ""),
    ("QR은 아직 안 띄워도 돼요", {"no-qr"}, ""),
    ("QR코드는 이번 주는 안 띄워도 됩니다", {"no-qr"}, ""),
    # a must, said by what happens if it is not shown
    ("QR코드 꼭 띄워 주세요. 안 띄우면 신청을 못 해요", {"qr"}, ""),
    ("포스터 꼭 띄워 주세요! 안 띄우시면 안 돼요ㅠㅠ", {"image"}, ""),
    ("QR 안 띄우면 안 돼요!", {"qr"}, ""),
    ("입장 시 휴대폰에 QR코드를 띄우면 됩니다. (포스터 띄워 주세요)", {"image"}, "입장 시 휴대폰에 QR코드를 띄우면 됩니다."),
    # the words, no picture
    ("(포스터는 참고용이고 텍스트 슬라이드로 띄워 주세요)", {"text"}, ""),
    ("글만 띄워 주세요", {"text"}, ""),
    ("내용만 띄워 주세요", {"text"}, ""),
    # asked in the third person or casually
    ("QR코드 화면에 띄워 주시기를 바랍니다", {"qr"}, ""),
    ("포스터 띄워 주기를 바랍니다", {"image"}, ""),
    ("QR 띄워 주실게요~", {"qr"}, ""),
    # marks around the note are kept
    ("→ 신청은 12월 20일까지 (QR 띄워 주세요)", {"qr"}, "→ 신청은 12월 20일까지"),
    ("많이 오세요 >_< (포스터 띄워주세요)", {"image"}, "많이 오세요 >_<"),
    # naming nothing: still a note, of a kind nobody knows
    ("이거 띄워 주세요", {"unclear"}, ""),
])
def test_notes_as_they_are_written(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds) == (text, kinds)


@pytest.mark.parametrize("line", [
    "성탄 축제를 위해 함께 수고해 주실 봉사자를 모집합니다.",
    "포토존에서 사진 찍어서 스토리 띄우고 교회 계정을 태그해 주세요!",
    "인증 사진 찍어 단톡 띄워 주세요",
    "읽은 뒤 인증 사진을 목장방에 띄워 주세요.",
    "매일 읽은 분량을 인증 사진으로 찍어 셀방에 띄워 주세요",
    "인증샷은 톡으로 띄워 주세요",
    "신청서를 작성해서 띄워 주세요",
    "풍선 하늘 높이 띄워 주세요",
    # what the team will do, or why: not asked of them here
    "당선된 사진은 미디어팀에서 성탄 주일에 화면에 띄워 주시기로 했습니다.",
    "당선작은 화면에 띄워 주신대요!",
    "당선작은 화면에 띄워 주신답니다",
    "포스터는 미디어팀이 띄워 주려고 해요",
    "포스터는 미디어팀이 띄워 주시기 때문에 따로 안내하지 않습니다",
])
def test_more_lines_for_the_congregation_stay(line):
    found = find_notes(line)
    assert (found.text, found.kinds) == (line, set())


@pytest.mark.parametrize("title,kept,kinds", [
    # a mark between two digits or letters is part of the title, not a separator
    ("2026-2027 송구영신 예배 포스터 띄워주세요", "2026-2027 송구영신 예배", {"image"}),
    ("D-30 성탄 축제 포스터 띄워 주세요", "D-30 성탄 축제", {"image"}),
    ("3-4월 새가족 양육반 QR 띄워주세요", "3-4월 새가족 양육반", {"qr"}),
    ("청년부 3/4분기 결산 보고 포스터 띄워 주세요", "청년부 3/4분기 결산 보고", {"image"}),
    ("성탄 발표회 (12/24) 포스터 띄워주세요", "성탄 발표회 (12/24)", {"image"}),
    ("1:1 제자 양육 신청 QR 띄워 주세요", "1:1 제자 양육 신청", {"qr"}),
    ("2부 예배 11:00 포스터 띄워 주세요", "2부 예배 11:00", {"image"}),
    ("1:1 제자 양육반 모집 - 포스터 띄워 주세요", "1:1 제자 양육반 모집", {"image"}),
    ("2026-2027 송구영신 예배", "2026-2027 송구영신 예배", set()),
    ("성탄 발표회 * 포스터 띄워 주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 - 포스터 좀 더 크게 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 - 띄워 주세요", "성탄 발표회", {"unclear"}),
])
def test_titles_with_numbers_keep_them(title, kept, kinds):
    assert title_notes(title)[:2] == (kept, kinds)


@pytest.mark.parametrize("line", [
    "회비" + "." * 40 + " 3만 원",
    "1부 찬양 " + "." * 40 + " 오후 7시",
    "~" * 60 + " 1부 " + "~" * 60,
    "1부 찬양" + " " * 60 + "오후 7시",
    "ㅎ" * 80 + "가",
    "^" * 60 + "a",
    "♡" * 60 + " x",
    "! " * 60 + "x",
])
def test_dotted_leaders_and_decorations_are_read_quickly(line):
    start = time.perf_counter()
    ends_statement(line)
    find_notes(line + " QR 띄워 주세요")
    assert time.perf_counter() - start < 0.5


# -- the fifth review: notes -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("line,kinds,text", [
    # a clause saying the file was sent, or where it is, leads into the note
    ("포스터 첨부했으니 띄워주세요", {"image"}, ""),
    ("QR코드는 맨 아래에 있으니 띄워 주세요", {"qr"}, ""),
    ("포스터 보내드렸으니 띄워 주세요", {"image"}, ""),
    ("포스터 첨부했는데 띄워주세요", {"image"}, ""),
    ("포스터 첨부했으니까 띄워 주세요", {"image"}, ""),
    ("포스터 올려 두었으니 띄워 주세요", {"image"}, ""),
    ("(포스터 첨부했으니 띄워주세요)", {"image"}, ""),
    ("(QR코드는 맨 아래에 있으니 띄워 주세요)", {"qr"}, ""),
    ("(포스터 올려 두었으니 띄워 주세요)", {"image"}, ""),
    ("포스터 확인하시고 띄워 주세요", {"image"}, ""),
    ("포스터 보내드려요 띄워주세요", {"image"}, ""),
    ("카드 뉴스 첨부했으니 띄워 주세요", {"image"}, ""),
    ("카드 뉴스 첨부했습니다. 띄워 주세요", {"image"}, ""),
    ("QR코드는 크게 해서 띄워 주세요", {"qr"}, ""),
    # a chat or a web site inside the note's own time or place
    ("포스터는 찬양 밴드 순서 전에 띄워 주세요", {"image"}, ""),
    ("포스터는 유튜브 생중계 시간에도 띄워 주세요", {"image"}, ""),
    ("QR코드는 카톡 공지 후에 띄워 주세요", {"qr"}, ""),
    ("QR코드는 유튜브 중계 때도 띄워 주세요", {"qr"}, ""),
    ("포스터는 2부 예배 때도 띄워 주세요", {"image"}, ""),
    ("QR코드는 예배 때마다 띄워 주세요", {"qr"}, ""),
    ("포스터는 매주 광고 시간마다 띄워 주시면 됩니다", {"image"}, ""),
    # what happens if it is not shown: it must be
    ("QR 꼭 띄워 주세요. 띄워 주지 않으면 신청을 못 해요", {"qr"}, ""),
    ("QR 띄워 주지 않으시면 신청이 어려워요ㅠㅠ", {"qr"}, ""),
    ("QR 띄워 주지 않으면 안 돼요", {"qr"}, ""),
    ("QR 띄우지 않으면 신청을 못 해요", {"qr"}, ""),
    ("(QR 띄워 주지 않으면 신청을 못 해요)", {"qr"}, ""),
    ("QR 안 띄우면 신청을 못 해요", {"qr"}, ""),
    ("포스터 띄워 주세요. 풍선을 안 띄우면 행사가 심심해요", {"image"}, "풍선을 안 띄우면 행사가 심심해요"),
    # ... but a wish not to show it is a refusal
    ("포스터는 띄워 주지 마세요", {"no-image"}, ""),
    ("포스터는 띄우지 않으면 좋겠어요", {"no-image"}, ""),
    ("포스터는 안 띄우면 좋겠어요", {"no-image"}, ""),
    # thanks for an event and apologies to the congregation stay; greetings and apologies to the team go
    ("다들 고생 많았습니다! QR 띄워 주세요", {"qr"}, "다들 고생 많았습니다!"),
    ("모두 수고 많았어요~ QR 띄워 주세요", {"qr"}, "모두 수고 많았어요~"),
    ("정말 고생하셨습니다. QR 띄워 주세요", {"qr"}, "정말 고생하셨습니다."),
    ("모두 수고 많았습니다! (QR 띄워 주세요)", {"qr"}, "모두 수고 많았습니다!"),
    ("일정이 변경되었습니다. 죄송합니다. QR 띄워 주세요", {"qr"}, "일정이 변경되었습니다. 죄송합니다."),
    ("늦게 공지해 드려 죄송합니다. QR 띄워 주세요", {"qr"}, "늦게 공지해 드려 죄송합니다."),
    ("기도해 주셔서 감사합니다. QR 띄워주세요", {"qr"}, "기도해 주셔서 감사합니다."),
    ("바자회에 참여해 주셔서 감사합니다. (QR 띄워 주세요)", {"qr"}, "바자회에 참여해 주셔서 감사합니다."),
    ("수고 많으세요~ QR 띄워 주세요!", {"qr"}, ""),
    ("미디어팀 고생 많으십니다! QR코드 띄워 주세요", {"qr"}, ""),
    ("오늘도 수고 많으십니다~ QR 띄워 주세요", {"qr"}, ""),
    ("늦게 보내 드려 죄송합니다. QR 띄워 주세요", {"qr"}, ""),
    ("미디어팀 죄송하지만 QR 띄워 주세요", {"qr"}, ""),
    ("미디어팀 늘 도와주셔서 감사합니다. QR 띄워 주세요", {"qr"}, ""),
    ("방송실에 부탁드립니다 QR 띄워주세요", {"qr"}, ""),
    # what is left out
    ("QR 없이 텍스트로만 띄워 주세요", {"no-qr", "text"}, ""),
    ("QR코드 없이 글만 띄워 주세요", {"no-qr", "text"}, ""),
    ("(QR 없이 띄워 주세요)", {"no-qr"}, ""),
    ("QR 제외하고 띄워 주세요", {"no-qr"}, ""),
    ("QR코드는 제외하고 포스터만 띄워 주세요", {"image", "no-qr"}, ""),
    ("포스터 첨부했습니다 (QR 없이 띄워 주세요)", {"image", "no-qr"}, ""),
    ("포스터 말고요 QR코드만 띄워 주세요", {"no-image", "qr"}, ""),
    ("QR 없이 화면에 띄워 주세요", {"image", "no-qr"}, ""),
    ("포스터 없이 화면에 띄워 주세요", {"no-image"}, ""),
    # ... also when it reads like the end of a sentence: what is left out leads into the note
    ("포스터 말고요 띄워 주세요", {"no-image"}, ""),
    ("신청 링크 없이요, 띄워 주세요", {"no-qr"}, ""),
    ("QR 제외하고 화면에 띄워 주세요", {"image", "no-qr"}, ""),
    ("QR 말고요 화면에 띄워 주세요", {"image", "no-qr"}, ""),
    ("QR 없이도 신청할 수 있어요. 포스터 띄워 주세요", {"image"}, "QR 없이도 신청할 수 있어요."),
    # each of the things listed
    ("(포스터, QR 띄워 주세요)", {"image", "qr"}, ""),
    ("(준비물: 성경, 필기도구, 증명사진, QR 띄워 주세요)", {"qr"}, ""),
    # a label naming the team or a memo heads a note, not a detail
    ("미디어팀: 2부 예배 때 QR 띄워 주세요", {"qr"}, ""),
    ("방송실: 12월 20일까지 QR 띄워 주세요", {"qr"}, ""),
    ("참고: 12월 20일까지만 QR 띄워 주세요", {"qr"}, ""),
    ("요청: 2부 예배 때 QR 띄워 주세요", {"qr"}, ""),
    ("부탁: 2부 때 QR 띄워 주세요", {"qr"}, ""),
    ("→ 미디어팀: 12월 20일까지 QR 띄워 주세요", {"qr"}, ""),
    ("※ 미디어팀: 3주 동안 QR 띄워 주세요", {"qr"}, ""),
    ("1부: QR 띄워 주세요", {"qr"}, ""),
    # after a detail's value, the note's own when, where and name go with it
    ("- 마감: 12월 20일 화면 오른쪽 아래에 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    ("- 마감: 12월 20일 홍보 이미지 띄워 주세요", {"image"}, "- 마감: 12월 20일"),
    ("- 마감: 12월 20일 신청 링크 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    ("- 마감: 12월 20일 2부 예배 때 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    ("- 마감: 12월 20일 광고 시간에 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    ("- 회비: 3만 원 화면 오른쪽에 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원"),
    ("- 일시: 12월 24일 오후 7시 크게 포스터 띄워 주세요", {"image"}, "- 일시: 12월 24일 오후 7시"),
    ("마감 12월 20일 - 2부 예배 후 QR 띄워 주세요", {"qr"}, "마감 12월 20일"),
    ("- 마감: 12월 20일 · 2부 예배 후 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    # a time takes the noun before it, and the service before that: the value is what is left
    ("- 장소: 본당 광고 시간에 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 장소: 본당 광고 시간 동안 포스터 띄워 주세요", {"image"}, "- 장소: 본당"),
    ("- 장소: 본당 광고 시간마다 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 대상: 청년부 전체 예배 전에 포스터 띄워 주세요", {"image"}, "- 대상: 청년부 전체"),
    ("- 대상: 청년부 전체 2부 예배 때 포스터 띄워 주세요", {"image"}, "- 대상: 청년부 전체"),
    ("- 장소: 본당 2부 예배때 포스터 띄워 주세요", {"image"}, "- 장소: 본당"),
    ("- 대상: 청년부 전체 3주 동안 QR 띄워 주세요", {"qr"}, "- 대상: 청년부 전체"),
    ("- 장소: 교회 앞마당에서 예배 전에 QR 띄워 주세요", {"qr"}, "- 장소: 교회 앞마당에서"),
    ("- 대상: 광고 시간에 QR 띄워 주세요", {"qr"}, ""),
    ("- 대상: 1부 ~ 2부 광고 시간에 포스터 띄워 주세요", {"image"}, "- 대상: 1부 ~ 2부"),
    # ... and the value stays whole: words, a place, a floor, a range, "까지만"
    ("- 장소: 본당 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 문의: 청년부 간사 QR 띄워 주세요", {"qr"}, "- 문의: 청년부 간사"),
    ("- 장소: 본당 화면에 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 대상: 청년부 전체 포스터 띄워 주세요", {"image"}, "- 대상: 청년부 전체"),
    ("- 장소: 교회 앞마당에서 QR 띄워 주세요", {"qr"}, "- 장소: 교회 앞마당에서"),
    ("- 장소: 본당 2층 QR 띄워 주세요", {"qr"}, "- 장소: 본당 2층"),
    ("- 문의: 청년부 간사 (010-1234-5678) QR 띄워 주세요", {"qr"}, "- 문의: 청년부 간사 (010-1234-5678)"),
    ("- 예배: 1부 - 2부 QR 띄워 주세요", {"qr"}, "- 예배: 1부 - 2부"),
    ("- 예배: 1부 ~ 2부 QR 띄워 주세요", {"qr"}, "- 예배: 1부 ~ 2부"),
    ("- 일시: 12월 24일 ~ 26일 홍보 이미지 띄워 주세요", {"image"}, "- 일시: 12월 24일 ~ 26일"),
    ("- 마감: 12월 20일까지만 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일까지만"),
])
def test_notes_from_the_fifth_review(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


@pytest.mark.parametrize("line", [
    # what the congregation does with a photo or a form before 띄워
    "인증 사진을 찍으시고 띄워 주세요",
    "신청서를 작성해서 띄워 주세요",
    "사진 찍어서 띄워 주세요",
    "입장 QR코드가 휴대폰에 있으니 띄워 주세요",
    "신청서가 아래에 있으니 띄워서 작성해 주세요",
    # a chat or a web site as the place it is shown
    "포스터는 카톡 공지방에 띄워 주세요",
    "QR코드는 유튜브 채널에 띄워 주세요",
    "인증 사진은 단톡방에 띄워 주세요",
    "생각날 때마다 기도 제목을 단톡방에 띄워 주세요",
    # on the congregation's own phone
    "QR코드를 휴대폰에 띄우지 않으면 입장할 수 없습니다.",
    # each other, not a place to show something
    "서로 띄워 주세요",
    "외로울 때도 서로 띄워 주세요",
    "힘들 때마다 서로 띄워 주세요",
    # what is left out is not a picture: the congregation's own sentence
    "선물 대신, 소원 풍선을 띄워 주세요",
])
def test_lines_for_the_congregation_stay_after_the_fifth_review(line):
    found = find_notes(line)
    assert (found.text, found.kinds) == (line, set())


@pytest.mark.parametrize("title,kept,kinds", [
    # a mark written without spaces before the thing a note shows is a separator
    ("여름 VBS/QR 띄워 주세요", "여름 VBS", {"qr"}),
    ("성탄 발표회 12/24/QR 띄워주세요", "성탄 발표회 12/24", {"qr"}),
    ("VBS/QR 띄워 주세요", "VBS", {"qr"}),
    ("여름 VBS-포스터 띄워주세요", "여름 VBS", {"image"}),
    # ... and one between two things to show joins them
    ("성탄 발표회 포스터/QR 띄워주세요", "성탄 발표회", {"image", "qr"}),
    ("성탄 발표회 - 포스터, QR 띄워주세요", "성탄 발표회", {"image", "qr"}),
    # the other separators
    ("여름 VBS / QR 띄워 주세요", "여름 VBS", {"qr"}),
    ("성탄 발표회 | 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회: 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 : 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 ※ 이미지 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 → 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회-포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회 【포스터 띄워주세요】", "성탄 발표회", {"image"}),
    ("성탄 발표회 <포스터 띄워주세요>", "성탄 발표회", {"image"}),
    ("성탄 발표회 12/24 / QR 띄워주세요", "성탄 발표회 12/24", {"qr"}),
])
def test_title_separators_after_the_fifth_review(title, kept, kinds):
    assert title_notes(title)[:2] == (kept, kinds)


def test_a_sentence_broken_before_its_verb_is_left_to_the_card():
    # join_broken_notes does not join a congregation sentence; the card keeps both halves (see test_ads)
    lines = ["매일 읽은 뒤 인증 사진을 목장 단톡방에", "띄워 주세요."]
    assert join_broken_notes(lines) == lines
    assert join_broken_notes(["예배 후 마당에서 소원 풍선을 하늘 높이", "띄워 주세요!"]) == [
        "예배 후 마당에서 소원 풍선을 하늘 높이", "띄워 주세요!"]


@pytest.mark.parametrize("line,kinds,text", [
    # a detail's value keeps its plain words: only the note's own when, where and how go with it
    ("- 장소: 수양관 2층 세미나실 QR 띄워 주세요", {"qr"}, "- 장소: 수양관 2층 세미나실"),
    ("- 장소: 본관 3층 청년부실 포스터 띄워 주세요", {"image"}, "- 장소: 본관 3층 청년부실"),
    ("- 대상: 20세 이상 청년 누구나 QR 띄워 주세요", {"qr"}, "- 대상: 20세 이상 청년 누구나"),
    ("- 시간: 오후 2시 이후 자유 참석 QR 띄워 주세요", {"qr"}, "- 시간: 오후 2시 이후 자유 참석"),
    ("- 문의: 010-1234-5678 청년부 간사 QR 띄워 주세요", {"qr"}, "- 문의: 010-1234-5678 청년부 간사"),
    ("- 회비: 3만 원 현장 납부 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원 현장 납부"),
    ("- 기간: 1월 2일부터 매일 새벽 QR 띄워 주세요", {"qr"}, "- 기간: 1월 2일부터 매일 새벽"),
    ("- 장소: 본당 옆에 QR 띄워 주세요", {"qr"}, "- 장소: 본당 옆에"),
    # ... under a time label a service time is the value; a time that says the announcements is the note's
    ("- 일시: 2부 예배 후 QR 띄워 주세요", {"qr"}, "- 일시: 2부 예배 후"),
    ("- 일시: 2부 예배 때 QR 띄워 주세요", {"qr"}, "- 일시: 2부 예배 때"),
    ("- 모임: 매주 주일 2부 예배 후 QR 띄워 주세요", {"qr"}, "- 모임: 매주 주일 2부 예배 후"),
    ("- 일시: 12월 24일 2부 예배 후 QR 띄워 주세요", {"qr"}, "- 일시: 12월 24일 2부 예배 후"),
    ("- 일시: 12월 24일 예배 끝나고 QR 띄워 주세요", {"qr"}, "- 일시: 12월 24일 예배 끝나고"),
    ("- 일시: 12월 24일 광고 시간에 QR 띄워 주세요", {"qr"}, "- 일시: 12월 24일"),
    # ... the last thing in a list before the note, and a mark that sets the note off
    ("- 준비물: 성경, 필기도구 QR 띄워 주세요", {"qr"}, "- 준비물: 성경, 필기도구"),
    ("준비물: 성경, 필기도구, 세면도구 포스터 띄워 주세요", {"image"}, "준비물: 성경, 필기도구, 세면도구"),
    ("- 장소: 본당, 2부 예배 때 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 마감: 12월 20일 ※ 신청 링크 띄워 주세요", {"qr"}, "- 마감: 12월 20일"),
    ("- 마감: 12월 20일 ※ QR을 다시 띄워 주세요!!", {"qr"}, "- 마감: 12월 20일"),
    # a label that only has a team or memo word in it is a detail; the team's own label heads a note
    ("- 영상 제출: 12월 20일까지 QR 띄워 주세요", {"qr"}, "- 영상 제출: 12월 20일까지"),
    ("- 방송 일시: 12월 24일 오후 7시 QR 띄워 주세요", {"qr"}, "- 방송 일시: 12월 24일 오후 7시"),
    ("- 요청 사항: 12월 20일까지 회신 QR 띄워 주세요", {"qr"}, "- 요청 사항: 12월 20일까지 회신"),
    ("- 영상 길이: 1분 이내 QR 띄워 주세요", {"qr"}, "- 영상 길이: 1분 이내"),
    ("- 미디어팀: 2부 예배 때 QR 띄워 주세요", {"qr"}, ""),
    ("방송실 요청: 2부 예배 때 QR 띄워 주세요", {"qr"}, ""),
    # an apology to the congregation stays; one for sending the card late goes
    ("결과 발표가 늦어져 죄송합니다. (QR 띄워 주세요)", {"qr"}, "결과 발표가 늦어져 죄송합니다."),
    ("접수가 갑자기 마감되어 죄송합니다. (QR 띄워 주세요)", {"qr"}, "접수가 갑자기 마감되어 죄송합니다."),
    ("회비 납부를 다시 요청드려 죄송합니다. (QR 띄워 주세요)", {"qr"}, "회비 납부를 다시 요청드려 죄송합니다."),
    ("신청서를 늦게 보내 드려 죄송합니다. (QR 띄워 주세요)", {"qr"}, "신청서를 늦게 보내 드려 죄송합니다."),
    ("급하게 부탁드려 죄송해요. QR 띄워 주세요", {"qr"}, ""),
    ("포스터 늦게 보내 드려 죄송합니다. 띄워 주세요", {"image"}, ""),
    # the file just sent, on the note's own line; not a picture put up somewhere for the congregation
    ("포스터 올려 두었습니다. QR 띄워 주세요", {"qr"}, ""),
    ("홍보 이미지 보내드려요 화면에 띄워 주세요", {"image"}, ""),
    ("단체 사진은 청년부실에 올려 두었습니다. QR 띄워 주세요", {"qr"}, "단체 사진은 청년부실에 올려 두었습니다."),
    ("신청서 양식 보내드려요. QR 띄워 주세요", {"qr"}, "신청서 양식 보내드려요."),
    ("신청 링크는 따로 보내 드립니다. 포스터 띄워 주세요", {"image"}, "신청 링크는 따로 보내 드립니다."),
    # asking leave not to show it, or wishing it were not shown, is a refusal
    ("(QR은 이번 주는 띄우지 않으면 안 될까요?)", {"no-qr"}, ""),
    ("포스터는 이번 주는 띄우지 않으면 안 될까요?", {"no-image"}, ""),
    ("QR 띄우지 않으면 안 되나요?", {"no-qr"}, ""),
    ("QR 안 띄우면 안 될까요?", {"no-qr"}, ""),
    ("QR 띄우지 않으면 정말 안 될까요?", {"no-qr"}, ""),
    ("포스터는 띄우지 않을 경우 더 좋아요", {"no-image"}, ""),
    ("포스터는 띄우지 않으면 좋겠어요", {"no-image"}, ""),
    # ... and what goes wrong if it is not shown asks for it, however the condition is spelled
    ("QR 띄우지 않으면 안 돼요", {"qr"}, ""),
    ("QR 안 띄우면 안 돼요!", {"qr"}, ""),
    ("QR 띄우지 않을 경우 신청이 어려워요", {"qr"}, ""),
    ("QR을 띄워 주지 않는다면 신청을 못 해요", {"qr"}, ""),
    ("QR 띄워 주시지 않으면 신청이 어려워요", {"qr"}, ""),
    ("QR 띄우지 않으시면 신청을 못 해요", {"qr"}, ""),
    # a bare request later in the same note shows what the one before it named
    ("(QR 꼭 띄워 주세요. 띄워 주지 않으면 신청을 못 해요)", {"qr"}, ""),
    ("(QR 꼭 띄워 주세요. 꼭 띄워 주세요)", {"qr"}, ""),
    ("(포스터 띄워 주세요. 다음 주부터는 안 띄워도 돼요)", {"image", "refused"}, ""),
    # for how long, after what, and as it is
    ("QR코드는 12월 20일까지만 띄워 주세요", {"qr"}, ""),
    ("포스터는 이번 주까지만 띄워 주세요", {"image"}, ""),
    ("포스터는 이번 주만 띄워 주세요", {"image"}, ""),
    ("포스터는 3주간 띄워 주세요", {"image"}, ""),
    ("포스터는 예배 끝나고 띄워 주세요", {"image"}, ""),
    ("포스터는 밴드 공연 끝나고 띄워 주세요", {"image"}, ""),
    ("포스터는 수정 없이 그대로 띄워 주세요", {"image"}, ""),
])
def test_notes_after_the_fifth_review_check(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


@pytest.mark.parametrize("line", [
    "자세한 안내 링크는 신청하신 분들께 따로 보내 드립니다.",
    "수련회 사진은 다녀온 뒤 단체 사진으로 보내 드려요.",
    "QR코드가 있는 안내지를 가정마다 보내 드립니다.",
    "포스터는 각 목장에 한 장씩 보내 드립니다.",
    "수련회 단체 사진은 청년부실에 올려 두었습니다.",
])
def test_sending_something_to_the_congregation_is_not_talk_to_the_team(line):
    assert without_team_talk(line).text == line
    assert without_team_talk("포스터 첨부했습니다.").text == ""


@pytest.mark.parametrize("context,line", [
    ("매일 읽은 뒤 인증 사진을 목장 단톡방에", "띄워 주세요."),
    ("매일 읽은 뒤 인증 사진을 목장 단톡방에", "꼭 띄워 주세요."),
    ("매일 읽은 뒤 인증 사진을 목장 단톡방에", "바로 띄워 주세요!"),
    ("매일 읽은 뒤 인증 사진을 목장 단톡방에", "띄워 주시고, 서로 격려해 주세요."),
    ("예배 후 마당에서 소원 풍선을 하늘 높이", "띄워 주세요!"),
    ("인증 사진 찍어 단톡", "띄워 주세요"),
    ("얼굴에 환한 미소를", "띄워 주세요"),
])
def test_the_end_of_a_sentence_for_the_congregation_is_not_a_note(context, line):
    assert join_broken_notes([context, line]) == [context, line]
    found = find_notes(line, context)
    assert (found.text, found.kinds) == (line, set())


@pytest.mark.parametrize("context,line,kinds", [
    # a note broken over two lines is still a note, also when the line before it is not one by itself
    ("포스터는 수정 없이 그대로", "띄워 주세요", {"image"}),
    ("포스터 이번 주까지만", "띄워 주세요", {"image"}),
    ("QR코드는 맨 아래에 있어요", "띄워 주세요", {"qr"}),
    ("성경 구절을 화면에", "띄워 주세요", {"unclear"}),
    ("- 회비: 3만 원", "띄워 주세요", {"unclear"}),
])
def test_a_bare_request_after_a_line_that_is_no_congregation_sentence_is_a_note(context, line, kinds):
    found = find_notes(line, context)
    assert (found.text, found.kinds) == ("", kinds)


def test_a_note_broken_before_a_word_of_how_is_joined():
    assert join_broken_notes(["QR코드를 화면에", "꼭 띄워 주세요."]) == ["QR코드를 화면에 꼭 띄워 주세요."]
    assert join_broken_notes(["포스터는 수정 없이 그대로", "띄워 주세요"]) == ["포스터는 수정 없이 그대로 띄워 주세요"]


@pytest.mark.parametrize("title,kept,kinds", [
    # a mark between words of the title is part of it
    ("청년부/대학부 연합 수련회 QR 띄워 주세요", "청년부/대학부 연합 수련회", {"qr"}),
    ("1부/2부 성가대 모집 포스터 띄워주세요", "1부/2부 성가대 모집", {"image"}),
    ("교사 모집(초등부/중등부) QR 띄워 주세요", "교사 모집(초등부/중등부)", {"qr"}),
    ("청년부-대학부 연합 수련회 QR 띄워 주세요", "청년부-대학부 연합 수련회", {"qr"}),
    # ... and one before the note's own words is a separator
    ("성탄 발표회/텍스트로 띄워 주세요", "성탄 발표회", {"text"}),
    ("성탄 발표회-홍보 포스터 띄워주세요", "성탄 발표회", {"image"}),
    ("성탄 발표회/2부 예배 때 QR 띄워 주세요", "성탄 발표회", {"qr"}),
    ("수련회 / /QR 띄워 주세요", "수련회", {"qr"}),
])
def test_title_marks_between_words_after_the_fifth_review_check(title, kept, kinds):
    assert title_notes(title)[:2] == (kept, kinds)


@pytest.mark.parametrize("line,kinds,text", [
    # a playful spelling of the ending ends a statement as "주세요" does: what follows the note stays
    ("QR 띄워 주세용 12월 20일까지 신청해 주세요", {"qr"}, "12월 20일까지 신청해 주세요"),
    ("[포스터 보내드려요 띄워 주세용] 많은 참여 바랍니다!", {"image"}, "많은 참여 바랍니다!"),
    ("QR은 안 띄워 주셔도 돼용 신청은 12월 20일까지!", {"no-qr"}, "신청은 12월 20일까지!"),
    ("많이 와 주세용 포스터 띄워 주세요", {"image"}, "많이 와 주세용"),
    ("포스터 띄워 주세용 신청은 사무실에서 받아용 감사합니당", {"image"}, "신청은 사무실에서 받아용"),
    # ... and thanks or the file sent, in any spelling, go with the note
    ("포스터 띄워 주세요 늘 고마워요~", {"image"}, ""),
    ("포스터 띄워 주세용!! 포스터 보내드려용", {"image"}, ""),
    ("포스터 띄워 주세용 고마워용", {"image"}, ""),
    # keep: words that only end like that, and sentences for the congregation
    ("QR 띄워 주세요 비용은 무료입니다", {"qr"}, "비용은 무료입니다"),
    ("포스터 띄워 주세요 내용은 주보 참고", {"image"}, "내용은 주보 참고"),
    ("포스터 띄워 주세요 고마운 분들께 감사 카드를 써 주세요", {"image"}, "고마운 분들께 감사 카드를 써 주세요"),
    ("QR 띄워 주세요 신청 링크는 따로 보내드려용", {"qr"}, "신청 링크는 따로 보내드려용"),
])
def test_a_playful_spelling_ends_a_note_as_the_plain_one_does(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


# -- the sixth review: notes -----------------------------------------------------------------------------------------
def _picture(name, width, height, caption):
    return Attachment(kind="image", name=name, block_id=name, caption=caption, path=f"assets/{name}",
                      width=width, height=height, status="downloaded")


def _slides(res):
    return [("IMG", s.image.name) if isinstance(s, AdImageLayout) else ("TXT", s.qr.name if s.qr else None,
                                                                         s.paragraphs) for s in res.slides]


QR_PICTURE = _picture("qr.png", 600, 600, "겨울 수련회 QR")
POSTER = _picture("poster.png", 1080, 1350, "겨울 수련회 포스터")


@pytest.mark.parametrize("line,kinds", [
    # what goes wrong if it is not shown asks for it, also after a word of degree: 되게 is 'very', not 되다
    ("QR 꼭 띄워 주세요. 안 띄우면 되게 곤란해요", {"qr"}),
    ("QR 안 띄우면 되게 헷갈려하세요", {"qr"}),
    ("QR 안 띄우면 되레 헷갈려요", {"qr"}),
    ("QR 안 띄우면 진짜 곤란해요", {"qr"}),
    # ... and so does a word of liking denied, or made an adverb
    ("QR 안 띄우면 좋지 않아요", {"qr"}),
    ("QR 안 띄우면 괜찮지 않습니다", {"qr"}),
    ("포스터는 안 띄우면 깔끔하지 않아요", {"image"}),
    ("QR 안 띄우면 편하게 신청을 못 해요", {"qr"}),
    # a wish not to show it, said in more words, is a refusal
    ("포스터는 띄우지 않으면 더 깔끔할 것 같아요", {"no-image"}),
    ("포스터는 안 띄우면 깔끔할 것 같아요", {"no-image"}),
    ("포스터는 안 띄우면 보기 좋을 것 같아요", {"no-image"}),
    ("포스터는 안 띄우면 편할 것 같아요", {"no-image"}),
    ("QR 안 띄우면 되게 좋아요", {"no-qr"}),
    ("QR 안 띄우면 진짜 좋겠어요", {"no-qr"}),
    # ... as before: suggesting, the verb 되다, and what is better
    ("QR 안 띄우면 좋지 않을까요?", {"no-qr"}),
    ("QR 안 띄우면 되겠어요", {"no-qr"}),
    ("포스터는 안 띄우면 나을 것 같아요", {"no-image"}),
])
def test_a_reason_to_show_it_is_not_leave_not_to(line, kinds):
    found = find_notes(line)
    assert (found.text, found.kinds) == ("", kinds)


def test_a_reason_to_show_the_qr_code_puts_it_on_the_slide():
    res = build_ads("● 겨울 수련회\n1월 10일까지 신청해 주세요.\nQR 꼭 띄워 주세요. 안 띄우면 되게 곤란해요", [QR_PICTURE])
    assert (_slides(res), res.issues) == ([("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])], [])
    res = build_ads("● 겨울 수련회\n1월 10일까지 신청해 주세요.\n포스터는 띄우지 않으면 더 깔끔할 것 같아요", [POSTER])
    assert _slides(res) == [("TXT", None, [["1월 10일까지 신청해 주세요."]])]


@pytest.mark.parametrize("line,kinds,text", [
    # a link is promised to the people who apply, not sent to the team
    ("신청하시면 링크 보내 드립니다. (QR 띄워 주세요)", {"qr"}, "신청하시면 링크 보내 드립니다."),
    ("참여를 원하시면 링크 보내 드려요! (QR 띄워 주세요)", {"qr"}, "참여를 원하시면 링크 보내 드려요!"),
    ("참여를 원하시면 아래 QR로 신청해 주세요. 링크 보내 드려요! (QR 띄워 주세요)", {"qr"},
     "참여를 원하시면 아래 QR로 신청해 주세요. 링크 보내 드려요!"),
    ("신청하신 분께는, 링크 보내 드려요 (QR 띄워 주세요)", {"qr"}, "신청하신 분께는, 링크 보내 드려요"),
    ("링크는 따로 보내 드립니다. QR 띄워 주세요", {"qr"}, "링크는 따로 보내 드립니다."),
    # ... and a picture sent, said to finish a sentence begun before it, is the congregation's too
    ("확인되면 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "확인되면 사진 보내 드려요"),
    ("수련회 후, 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "수련회 후, 사진 보내 드려요"),
    # the file sent to the team goes with the note: on its own, after a value, or said in the past
    ("QR 보내드려요. 띄워 주세요", {"qr"}, ""),
    ("포스터 보내 드렸어요. QR 띄워 주세요", {"qr"}, ""),
    ("회비 3만 원, 포스터 보내드려요 띄워 주세요", {"image"}, "회비 3만 원"),
])
def test_a_promise_to_the_congregation_stays_next_to_a_note(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_a_file_attached_for_the_team_goes_whatever_comes_before_it():
    found = find_notes("확인하시고 포스터 첨부했습니다. 띄워 주세요")
    assert (found.text, found.kinds, found.partial) == ("확인하시고", {"image"}, True)


def test_a_promise_on_a_notes_line_stays_on_the_slide():
    res = build_ads("● 온라인 기도회\n매주 목요일 밤 9시에 모입니다.\n참여를 원하시면 링크 보내 드려요! (QR 띄워 주세요)",
                    [_picture("qr.png", 600, 600, "온라인 기도회 QR")])
    (slide,) = res.slides
    assert (slide.qr.name, slide.paragraphs[-1], res.issues) == ("qr.png", ["참여를 원하시면 링크 보내 드려요!"], [])


@pytest.mark.parametrize("line,kinds,text", [
    # marks after a note answer it: a laugh, a face, a heart, a tilde, on their own or before words
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세용 ㅎㅎ", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 ^^", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 🙏", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 :)", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세욤 ♡", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. 포스터 띄워 주세용 ㅋㅋ", {"image"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 ㅠㅠ", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 ~", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. QR 띄워 주세요 🙏🙏 감사합니다", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("아래 QR코드로 신청해 주세요. (QR 띄워 주세용) ㅎㅎ", {"qr"}, "아래 QR코드로 신청해 주세요."),
    ("- 일시: 1월 15일(금) QR 띄워 주세용 ㅎㅎ", {"qr"}, "- 일시: 1월 15일(금)"),
    ("QR 띄워 주세요 ㅎㅎ 1월 3일까지 신청해 주세요.", {"qr"}, "1월 3일까지 신청해 주세요."),
    ("QR 띄워 주세요 :) 많이 와 주세요", {"qr"}, "많이 와 주세요"),
    # the words after a note stay, and so do marks that belong to the sentence or lead into the words after
    ("QR 띄워 주세용 1월 3일까지 신청해 주세요.", {"qr"}, "1월 3일까지 신청해 주세요."),
    ("1월 10일까지 신청해 주세요(QR코드는 오른쪽에 띄워 주세요).", {"qr"}, "1월 10일까지 신청해 주세요."),
    ("12월 20일까지(QR 띄워주세요), 꼭 신청 바랍니다.", {"qr"}, "12월 20일까지, 꼭 신청 바랍니다."),
    ("많이 오세요 >_< (포스터 띄워주세요)", {"image"}, "많이 오세요 >_<"),
    ("(QR 띄워 주세요) ★ 선착순 20명", {"qr"}, "★ 선착순 20명"),
    ("- 일시: 1월 3일(QR 띄워 주세요) ~ 1월 5일", {"qr"}, "- 일시: 1월 3일 ~ 1월 5일"),
    ("QR 띄워 주세요 🎉 많이 와 주세요", {"qr"}, "🎉 많이 와 주세요"),
])
def test_marks_after_a_note_go_with_it(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_the_marks_are_shown_with_the_note_they_answer():
    assert find_notes("아래 QR코드로 신청해 주세요. QR 띄워 주세용 ㅎㅎ").removed == ["QR 띄워 주세용 ㅎㅎ"]
    assert find_notes("아래 QR코드로 신청해 주세요. (QR 띄워 주세용) ㅎㅎ").removed == ["(QR 띄워 주세용) ㅎㅎ"]
    assert find_notes("(QR 띄워 주세요) ★ 선착순 20명").removed == ["(QR 띄워 주세요)"]


def test_marks_after_a_note_stay_off_the_slide():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n아래 QR코드로 신청해 주세요. QR 띄워 주세용 ㅎㅎ",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["아래 QR코드로 신청해 주세요."]])]
    assert (res.notes, res.issues) == (["'겨울 수련회': 'QR 띄워 주세용 ㅎㅎ'"], [])
    res = build_ads("● 겨울 수련회\n- 일시: 1월 15일(금) QR 띄워 주세용 ㅎㅎ\n- 장소: 수양관\n아래 QR코드로 신청해 주세요.",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["- 일시: 1월 15일(금)"], ["- 장소: 수양관"], ["아래 QR코드로 신청해 주세요."]])]


@pytest.mark.parametrize("line,kinds,text,partial", [
    # under a deadline the time it runs up to is the value's, all of it
    ("- 마감: 12월 20일(주일) 예배 전까지 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일(주일) 예배 전까지", False),
    ("- 신청 마감: 12월 20일 2부 예배 전까지 QR 띄워 주세요", {"qr"}, "- 신청 마감: 12월 20일 2부 예배 전까지", False),
    ("- 마감: 12월 20일 예배 전까지 크게 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일 예배 전까지", False),
    ("- 모집: 선착순 20명 마감될 때까지 QR 띄워 주세요", {"qr"}, "- 모집: 선착순 20명 마감될 때까지", False),
    ("- 신청: 정원이 찰 때까지 QR 띄워 주세요", {"qr"}, "- 신청: 정원이 찰 때까지", False),
    # ... but a time up to the announcements, or under another label, is the note's
    ("- 마감: 12월 20일 광고 시간까지 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일", False),
    ("- 대상: 청년 누구나 정원이 찰 때까지 QR 띄워 주세요", {"qr"}, "- 대상: 청년 누구나", False),
    # a time said with a verb goes whole, with what the verb is said of; or, said of the value, stays whole
    ("- 회비: 3만 원 광고 시작할 때 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원", False),
    ("- 회비: 3만 원 광고 시작하기 전에 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원", False),
    ("- 회비: 3만 원 예배가 끝날 때 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원", False),
    ("- 회비: 3만 원 2부 예배 끝날 때 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원", False),
    ("- 대상: 선착순 20명이 찰 때까지 QR 띄워 주세요", {"qr"}, "- 대상: 선착순 20명이 찰 때까지", False),
    ("- 회비: 3만 원 광고할 때 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원", False),
    ("- 장소: 본당 광고할 때 QR 띄워 주세요", {"qr"}, "- 장소: 본당", False),
    # under a deadline, a time before or after a service may have said when to apply: the team checks the line
    ("- 접수: 12월 20일(주일) 예배 후 QR 띄워 주세요", {"qr"}, "- 접수: 12월 20일(주일)", True),
    ("- 접수: 12월 20일 예배 끝날 때 QR 띄워 주세요", {"qr"}, "- 접수: 12월 20일", True),
    ("- 마감: 1부 - 2부 예배 전에 포스터 띄워 주세요", {"image"}, "- 마감: 1부 - 2부", True),
    # ... not a time during a service, one set off from the value, or one under another label
    ("- 마감: 12월 20일 2부 예배 때 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일", False),
    ("- 마감: 12월 20일 · 2부 예배 후 QR 띄워 주세요", {"qr"}, "- 마감: 12월 20일", False),
    ("- 대상: 청년부 전체 예배 후 QR 띄워 주세요", {"qr"}, "- 대상: 청년부 전체", False),
])
def test_a_deadline_keeps_its_time_and_a_clause_is_never_split(line, kinds, text, partial):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, partial)


def test_a_deadline_keeps_its_time_on_the_slide():
    card = "● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n- 마감: 12월 20일(주일) 예배 전까지 QR 띄워 주세요"
    res = build_ads(card, [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["- 마감: 12월 20일(주일) 예배 전까지"]])]
    assert res.issues == []
    res = build_ads(card.replace("마감", "접수").replace("예배 전까지", "예배 후"), [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["- 접수: 12월 20일(주일)"]])]
    assert res.issues == ["광고 '겨울 수련회': '- 접수: 12월 20일(주일)' 뒤의 운영 메모를 뺐습니다. 문장이 자연스러운지 확인해 주세요."]


@pytest.mark.parametrize("line,kinds,text", [
    # each thing listed before one verb is asked for, however many there are
    ("포스터, QR, 신청 링크 띄워 주세요", {"image", "qr"}, ""),
    ("포스터, QR코드, 링크 띄워 주세요", {"image", "qr"}, ""),
    ("QR, 포스터, 링크 다 띄워 주세요", {"image", "qr"}, ""),
    ("(포스터, QR, 신청 링크 띄워 주세요)", {"image", "qr"}, ""),
    ("(QR, 포스터, 링크 다 띄워 주세요)", {"image", "qr"}, ""),
    ("포스터와 QR, 링크 띄워 주세요", {"image", "qr"}, ""),
    # ... or not to be shown
    ("포스터, QR, 신청 링크 띄우지 마세요", {"no-image", "no-qr"}, ""),
    ("포스터, QR, 신청 링크는 안 띄워도 돼요", {"no-image", "no-qr"}, ""),
    # ... and one left out stays left out, first or last
    ("QR없이, 포스터만 띄워 주세요", {"image", "no-qr"}, ""),
    ("(QR없이, 포스터만 띄워 주세요)", {"image", "no-qr"}, ""),
    ("포스터만, QR없이 띄워 주세요", {"image", "no-qr"}, ""),
    # a list of other things stays: the detail's, or something the slides do not show
    ("준비물: 성경, 필기도구, QR 띄워 주세요", {"qr"}, "준비물: 성경, 필기도구"),
    ("(준비물: 성경, 필기도구, 증명사진, QR 띄워 주세요)", {"qr"}, ""),
])
def test_every_thing_in_a_list_before_one_verb_counts(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds) == (text, kinds)


def test_a_list_of_three_shows_what_a_list_of_two_does():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    three = build_ads(card + "포스터, QR, 신청 링크 띄워 주세요", [QR_PICTURE, POSTER])
    two = build_ads(card + "포스터, QR 띄워 주세요", [QR_PICTURE, POSTER])
    assert ("IMG", "poster.png") in _slides(three)
    assert (_slides(three), three.issues) == (_slides(two), two.issues)


@pytest.mark.parametrize("line,text,partial", [
    # thanks set before a note in brackets are the congregation's, and so are thanks that finish a sentence to
    # people named before them
    ("신청해 주신 분들, 감사합니다! (QR 띄워 주세요)", "신청해 주신 분들, 감사합니다!", False),
    ("청년부 여러분, 감사합니다! (포스터 띄워 주세요)", "청년부 여러분, 감사합니다!", False),
    ("벌써 30명이 신청해 주셨어요. 감사합니다! (QR 띄워 주세요)", "벌써 30명이 신청해 주셨어요. 감사합니다!", False),
    ("벌써 30명이 신청해 주셨어요. 감사합니다 🙏 (QR 띄워 주세요)", "벌써 30명이 신청해 주셨어요. 감사합니다 🙏", False),
    ("벌써 50명이 신청했어요! 신청해 주신 분들, 감사합니다! 아직 안 하신 분들은 서둘러 주세요 (QR 띄워 주세요)",
     "벌써 50명이 신청했어요! 신청해 주신 분들, 감사합니다! 아직 안 하신 분들은 서둘러 주세요", False),
    ("감사합니다! (QR 띄워 주세요)", "감사합니다!", False),
    ("신청해 주신 분들, (QR 띄워 주세요) 감사합니다!", "신청해 주신 분들, 감사합니다!", False),
    ("신청해 주신 분들, 감사합니다! QR 띄워 주세요", "신청해 주신 분들, 감사합니다!", False),
    # thanks after a note, after words to the team, or to the team by name are the team's
    ("(QR 띄워 주세요) 감사합니다!", "", False),
    ("QR 띄워 주세요. 감사합니다! (포스터도 띄워 주세요)", "", False),
    ("포스터 첨부했습니다. 감사합니다! (QR 띄워 주세요)", "", False),
    ("미디어팀 감사합니다! (QR 띄워 주세요)", "", False),
    ("벌써 30명이 신청해 주셨어요. 감사합니다! QR 띄워 주세요", "벌써 30명이 신청해 주셨어요.", False),
    # people spoken to, left before a note, are a sentence cut off: the team checks it
    ("청년부 여러분, QR 띄워 주세요", "청년부 여러분", True),
])
def test_thanks_before_a_note_in_brackets_stay(line, text, partial):
    found = find_notes(line)
    assert (found.text, found.partial) == (text, partial) and found.kinds


def test_thanks_to_the_congregation_stay_on_the_slide():
    res = build_ads("● 겨울 수련회\n1월 10일까지 신청해 주세요.\n신청해 주신 분들, 감사합니다! (QR 띄워 주세요)", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 10일까지 신청해 주세요."], ["신청해 주신 분들, 감사합니다!"]])]
    assert res.issues == []


# -- the sixth review, a second look: notes ----------------------------------------------------------------------------
@pytest.mark.parametrize("line,kinds,text", [
    # a value that ends in a room or a service stays whole before a note said with 광고, which the team does
    ("- 장소: 대예배실 광고할 때 QR 띄워 주세요", {"qr"}, "- 장소: 대예배실"),
    ("- 장소: 교육관 예배실 광고하는 동안 QR 띄워 주세요", {"qr"}, "- 장소: 교육관 예배실"),
    ("- 장소: 1층 대예배실 광고할 때 포스터 띄워 주세요", {"image"}, "- 장소: 1층 대예배실"),
    ("- 모임: 청년 예배 광고할 때 QR 띄워 주세요", {"qr"}, "- 모임: 청년 예배"),
    ("- 일시: 1월 3일 신년 예배 광고하기 전에 QR 띄워 주세요", {"qr"}, "- 일시: 1월 3일 신년 예배"),
    ("- 대상: 유치부 어린이 광고할 때 QR 띄워 주세요", {"qr"}, "- 대상: 유치부 어린이"),
    # ... and before a time said with what its verb is said of, which goes with the note
    ("- 장소: 대예배실 광고 시작할 때 QR 띄워 주세요", {"qr"}, "- 장소: 대예배실"),
    ("- 장소: 대예배실 예배가 끝날 때 QR 띄워 주세요", {"qr"}, "- 장소: 대예배실"),
    ("- 일시: 1월 3일 신년 예배 광고 시작할 때 QR 띄워 주세요", {"qr"}, "- 일시: 1월 3일 신년 예배"),
    # a word of degree between a subject and its verb leaves the clause whole
    ("- 신청: 자리가 다 찰 때까지 QR 띄워 주세요", {"qr"}, "- 신청: 자리가 다 찰 때까지"),
    ("- 신청: 자리가 꽉 찰 때까지 QR 띄워 주세요", {"qr"}, "- 신청: 자리가 꽉 찰 때까지"),
])
def test_a_value_ending_in_a_room_or_a_service_stays_whole(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_a_room_named_after_a_service_stays_on_the_slide():
    res = build_ads("● 겨울 수련회\n1월 15일 저녁 7시에 모입니다.\n- 장소: 대예배실 광고할 때 QR 띄워 주세요\n- 회비: 3만 원",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일 저녁 7시에 모입니다."], ["- 장소: 대예배실"], ["- 회비: 3만 원"]])]
    assert (res.notes, res.issues) == (["'겨울 수련회': '광고할 때 QR 띄워 주세요'"], [])


@pytest.mark.parametrize("line,kinds,text", [
    # what the sender says to the team before a file sent goes with it: an opener, sorry, what they did or ask
    ("죄송한데 QR 다시 보내드려요~ 띄워주세요", {"qr"}, ""),
    ("늦어서 죄송하지만 QR 올려 두었어요. 띄워 주세요!", {"qr"}, ""),
    ("번거로우시겠지만, QR 보내드려요. 띄워 주세요", {"qr"}, ""),
    ("혹시 가능하시면 QR 보내드려요. 띄워 주세요", {"qr"}, ""),
    ("늦어서 죄송하지만 QR 띄워 주세요", {"qr"}, ""),
    ("번거로우시겠지만, 감사합니다! QR 띄워 주세요", {"qr"}, ""),
    ("확인 부탁드리고, 포스터 보내드려요. 띄워 주세요", {"image"}, ""),
    ("수정했고, 포스터 다시 보내드려요. 띄워 주세요", {"image"}, ""),
    ("다시 수정했고, 포스터 보내드려요 (띄워 주세요)", {"image"}, ""),
    ("날짜 수정했고, 포스터 다시 보내드려요. 띄워 주세요", {"image"}, ""),
    # ... also after marks that end the words before it
    ("많이 와 주세요 ㅎㅎ 번거로우시겠지만, QR 보내드려요. 띄워 주세요", {"qr"}, "많이 와 주세요"),
    ("많이 오세요 ^^ 가능하면 QR 띄워 주세요", {"qr"}, "많이 오세요"),
    # ... not a promise to the congregation, or thanks that end a sentence of theirs
    ("함께 기도했고, 사진 보내 드려요 (QR 띄워 주세요)", {"qr"}, "함께 기도했고, 사진 보내 드려요"),
    ("은혜롭게 마무리됐고, 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "은혜롭게 마무리됐고, 사진 보내 드려요"),
    ("1월 3일까지 참석 가능하시면, 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "1월 3일까지 참석 가능하시면, 사진 보내 드려요"),
    ("신청하신 분께는, 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "신청하신 분께는, 사진 보내 드려요"),
    ("참여가 가능하시면 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "참여가 가능하시면 사진 보내 드려요"),
    ("수련회 잘 마쳤고, 사진 보내 드려요 (포스터 띄워 주세요)", {"image"}, "수련회 잘 마쳤고, 사진 보내 드려요"),
    ("수련회 잘 마쳤고, 감사합니다! QR 띄워 주세요", {"qr"}, "수련회 잘 마쳤고, 감사합니다!"),
    ("바쁘시겠지만 많이 참석해 주시면 감사드리겠습니다. QR 띄워 주세요", {"qr"}, "바쁘시겠지만 많이 참석해 주시면 감사드리겠습니다."),
])
def test_what_the_sender_says_before_a_file_sent_goes_with_it(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


@pytest.mark.parametrize("line,kinds,text", [
    # an opener or what the sender did, after other words without a break: the file sent after it goes, and the
    # words left before it are to be checked
    ("- 장소: 본당 번거로우시겠지만, QR 보내드려요. 띄워 주세요", {"qr"}, "- 장소: 본당 번거로우시겠지만"),
    ("- 장소: 본당 늦어서 죄송하지만 QR 올려 두었어요. 띄워 주세요!", {"qr"}, "- 장소: 본당 늦어서 죄송하지만"),
    ("- 장소: 본당 수정했고, 포스터 다시 보내드려요. 띄워 주세요", {"image"}, "- 장소: 본당 수정했고"),
])
def test_a_file_sent_after_an_opener_run_into_other_words_goes(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, True)


def test_an_apology_to_the_team_stays_off_the_slide():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    for line in ("죄송한데 QR 다시 보내드려요~ 띄워주세요", "늦어서 죄송하지만 QR 올려 두었어요. 띄워 주세요!"):
        res = build_ads(card + line, [QR_PICTURE])
        assert (_slides(res), res.issues) == ([("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])], [])


@pytest.mark.parametrize("line,kinds", [
    # a word of liking denied, however the denial is said, gives a reason to show it; so does a word of degree
    # written with a tilde
    ("QR 안 띄우면 좋진 않아요", {"qr"}),
    ("QR 안 띄우면 좋지가 않아요", {"qr"}),
    ("QR 안 띄우면 좋지는 않아요", {"qr"}),
    ("QR 안 띄우면 괜찮지가 않아요", {"qr"}),
    ("QR 안 띄우면 괜찮진 않을 것 같아요", {"qr"}),
    ("QR 안 띄우면 좋을 거 같진 않아요", {"qr"}),
    ("QR 안 띄우면 되~게 곤란해요", {"qr"}),
    ("QR 꼭 띄워 주세요! 안 띄우면 좋진 않아요", {"qr"}),
    ("포스터는 안 띄우면 화면이 허전할 것 같아요", {"image"}),
    ("포스터는 안 띄우면 화면이 깔끔하지 않아요", {"image"}),
    # ... all of it, to the end of its sentence
    ("QR 안 띄우면 신청을 못 하시고 헤매세요", {"qr"}),
    ("QR 띄우지 않으면 신청이 안 되고 문의가 와요", {"qr"}),
    # a wish not to show it may say how the screen would look, or like it with a tilde or a word of degree
    ("포스터는 안 띄우면 화면이 더 깔끔할 것 같아요", {"no-image"}),
    ("포스터는 띄우지 않으면 슬라이드가 더 깔끔할 것 같아요", {"no-image"}),
    ("포스터는 안 띄우면 보기에 더 좋을 것 같아요", {"no-image"}),
    ("포스터는 안 띄우면 화면도 깔끔하고 좋을 것 같아요", {"no-image"}),
    ("QR 안 띄우면 되~게 좋아요", {"no-qr"}),
    ("QR 안 띄우면 너~무 좋겠어요", {"no-qr"}),
    ("QR 안 띄우면 넘 좋겠어요", {"no-qr"}),
    # ... and a suggestion is one too
    ("QR 안 띄우면 좋을 것 같지 않나요?", {"no-qr"}),
])
def test_a_liking_denied_asks_for_it_and_a_cleaner_screen_does_not(line, kinds):
    found = find_notes(line)
    assert (found.text, found.kinds) == ("", kinds)


def test_a_liking_denied_or_a_cleaner_screen_decides_what_is_shown():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    res = build_ads(card + "QR 꼭 띄워 주세요! 안 띄우면 좋진 않아요", [QR_PICTURE])
    assert (_slides(res), res.issues) == ([("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])], [])
    res = build_ads(card + "포스터는 안 띄우면 화면이 더 깔끔할 것 같아요", [POSTER])
    assert _slides(res) == [("TXT", None, [["1월 10일까지 신청해 주세요."]])]
    res = build_ads(card + "포스터는 안 띄우면 화면도 깔끔하고 좋을 것 같아요", [POSTER])
    assert _slides(res) == [("TXT", None, [["1월 10일까지 신청해 주세요."]])]


@pytest.mark.parametrize("line,text", [
    # thanks with marks around them, set before a note in brackets, are the congregation's
    ("벌써 30명이 신청해 주셨어요. 🙏 감사합니다! (QR 띄워 주세요)", "벌써 30명이 신청해 주셨어요. 🙏 감사합니다!"),
    ("1월 3일까지 신청해 주세요 ♡ 감사합니다 ♡ (QR 띄워 주세요)", "1월 3일까지 신청해 주세요 ♡ 감사합니다 ♡"),
    ("♡ 감사합니다 ♡ (QR 띄워 주세요)", "♡ 감사합니다 ♡"),
    ("많은 기도 부탁드립니다. ^^ 감사합니다! (QR 띄워 주세요)", "많은 기도 부탁드립니다. ^^ 감사합니다!"),
    ("(QR 띄워 주세요) 벌써 30명이 신청해 주셨어요. 감사합니다! (포스터도 띄워 주세요)",
     "벌써 30명이 신청해 주셨어요. 감사합니다!"),
    # thanks in advance, an ask, and thanks between two notes or after one are the team's
    ("미리 감사드립니다! (QR 띄워 주세요)", ""),
    ("부탁드려요~ (포스터 띄워 주세요)", ""),
    ("부탁드립니다! (QR 띄워 주세요)", ""),
    ("(QR 띄워 주세요) 감사합니다! (포스터도 띄워 주세요)", ""),
    ("(QR 띄워 주세요) 🙏 감사합니다! (포스터도 띄워 주세요)", ""),
    ("QR 띄워 주세요 🙏 감사합니다", ""),
    ("QR 띄워 주세요~ 미리 감사드립니다!", ""),
])
def test_thanks_with_marks_stay_and_thanks_in_advance_go(line, text):
    found = find_notes(line)
    assert (found.text, found.partial) == (text, False) and found.kinds


def test_thanks_with_marks_stay_on_the_slide_and_thanks_in_advance_do_not():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    res = build_ads(card + "♡ 감사합니다 ♡ (QR 띄워 주세요)", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 10일까지 신청해 주세요."], ["♡ 감사합니다 ♡"]])]
    res = build_ads(card + "미리 감사드립니다! (QR 띄워 주세요)", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])]


@pytest.mark.parametrize("line,text,partial", [
    # a detail's value is whole, whoever it names
    ("- 신청: 각 셀 리더에게 QR 띄워 주세요", "- 신청: 각 셀 리더에게", False),
    ("- 문의: 청년부 간사님께 QR 띄워 주세요", "- 문의: 청년부 간사님께", False),
    ("- 신청: 셀 리더한테 QR 띄워 주세요", "- 신청: 셀 리더한테", False),
    ("- 강사: 부장님, 포스터 띄워 주세요", "- 강사: 부장님", False),
    ("- 문의: 청년부 회장님, QR 띄워 주세요", "- 문의: 청년부 회장님", False),
    ("- 신청: 청년부 회장에게 (QR 띄워 주세요)", "- 신청: 청년부 회장에게", False),
    # ... but a sentence cut off after people spoken to or given something, or on a connective, is checked
    ("신청하신 분께는, QR 띄워 주세요", "신청하신 분께는", True),
    ("신청해 주신 분들, QR 띄워 주세요", "신청해 주신 분들", True),
    ("- 신청: 1월 10일까지 신청해 주시고 QR 띄워 주세요", "- 신청: 1월 10일까지 신청해 주시고", True),
])
def test_a_value_naming_whom_is_whole(line, text, partial):
    found = find_notes(line)
    assert (found.text, found.partial) == (text, partial) and found.kinds


def test_a_value_naming_whom_is_not_reported():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n- 회비: 3만 원\n- 신청: 각 셀 리더에게 QR 띄워 주세요",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["- 회비: 3만 원"],
                                               ["- 신청: 각 셀 리더에게"]])]
    assert res.issues == []


@pytest.mark.parametrize("unit,sep,tail", [
    ("수련회 후, 사진 보내 드려요,", " ", " (포스터 띄워 주세요)"),
    ("신청해 주신 분들, 감사합니다", ", ", " QR 띄워 주세요"),
])
def test_a_long_line_of_clauses_is_read_in_one_pass(unit, sep, tail):
    line = sep.join([unit] * 500) + tail  # about 9000 characters
    start = time.perf_counter()
    find_notes(line)
    assert time.perf_counter() - start < 0.5


@pytest.mark.parametrize("line,kinds,text", [
    # a mark that pairs with one on the other side of the words frames them and stays with them
    ("(QR 띄워 주세요) ♡ 모두 환영합니다 ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("(포스터 띄워 주세요) ❤ 사랑의 쌀 나눔 ❤", {"image"}, "❤ 사랑의 쌀 나눔 ❤"),
    ("QR 띄워 주세요 ♥ 많이 와 주세요 ♥", {"qr"}, "♥ 많이 와 주세요 ♥"),
    ("♡ 모두 환영합니다 (QR 띄워 주세요) ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("- ♡ 모두 환영합니다 (QR 띄워 주세요) ♡", {"qr"}, "- ♡ 모두 환영합니다 ♡"),
    ("(QR 띄워 주세요) ㅎㅎ ♡ 모두 환영합니다 ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("♡ 모두 환영합니다 ♡ QR 띄워 주세요", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("♡ 모두 환영합니다 ♡ 죄송한데 QR 다시 보내드려요~ 띄워주세요", {"qr"}, "♡ 모두 환영합니다 ♡"),
    # ... once: words that have their pair leave the marks after a note to it
    ("♡ 모두 환영합니다 ♡ (QR 띄워 주세요) ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("♡ (QR 띄워 주세요) ♡ 모두 환영합니다 ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("(QR 띄워 주세요) ♡ ♡ 모두 환영합니다 ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    ("♡ 모두 환영합니다 ♡ QR 띄워 주세요 ♡", {"qr"}, "♡ 모두 환영합니다 ♡"),
    # ... not a laugh, or a mark with no pair: it answers the note
    ("(QR 띄워 주세요) ♡ 모두 환영합니다", {"qr"}, "모두 환영합니다"),
    ("QR 띄워 주세용 ㅎㅎ 모두 환영합니다 ㅎㅎ", {"qr"}, "모두 환영합니다 ㅎㅎ"),
    ("(QR 띄워 주세용) ㅎㅎ 많이 오세요 (포스터도 띄워 주세요) ㅎㅎ", {"qr", "image"}, "많이 오세요"),
    ("1월 3일까지 신청해 주세요 ♡ (QR 띄워 주세요) ♡", {"qr"}, "1월 3일까지 신청해 주세요 ♡"),
])
def test_a_mark_that_frames_words_stays_with_them(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_a_mark_that_frames_words_is_not_shown_as_the_notes():
    assert find_notes("(QR 띄워 주세요) ♡ 모두 환영합니다 ♡").removed == ["(QR 띄워 주세요)"]
    assert find_notes("♡ QR 띄워 주세요 ♡").removed == ["♡ QR 띄워 주세요 ♡"]
    assert find_notes("♡ 모두 환영합니다 ♡ QR 띄워 주세요").removed == ["QR 띄워 주세요"]
    assert find_notes("♡ 모두 환영합니다 ♡ (QR 띄워 주세요) ♡").removed == ["(QR 띄워 주세요) ♡"]
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n(QR 띄워 주세요) ♡ 모두 환영합니다 ♡", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["♡ 모두 환영합니다 ♡"]])]
    assert (res.notes, res.issues) == (["'겨울 수련회': '(QR 띄워 주세요)'"], [])


# -- the sixth review, a third look: notes -----------------------------------------------------------------------------
@pytest.mark.parametrize("line,kinds,text", [
    # leave not to show it, given right after the condition, ends the note: the congregation's words after it stay
    ("포스터는 안 띄우면 되고 1월 3일까지 신청해 주세요", {"no-image"}, "1월 3일까지 신청해 주세요"),
    ("QR은 띄우지 않으시면 되고 신청은 현장에서 받습니다", {"no-qr"}, "신청은 현장에서 받습니다"),
    ("QR은 안 띄우면 되고 신청은 1월 3일까지 받아요", {"no-qr"}, "신청은 1월 3일까지 받아요"),
    ("포스터는 띄우지 않으면 되고 회비는 3만 원입니다", {"no-image"}, "회비는 3만 원입니다"),
    ("이번 주는 포스터 안 띄우면 되고 다음 주부터 신청 받습니다", {"no-image"}, "다음 주부터 신청 받습니다"),
    ("포스터는 안 띄우면 되며 1월 3일까지 신청해 주세요", {"no-image"}, "1월 3일까지 신청해 주세요"),
    ("포스터는 안 띄우면 되는데 1월 3일까지 신청해 주세요", {"no-image"}, "1월 3일까지 신청해 주세요"),
    ("포스터는 안 띄워 주시면 되고 1월 3일까지 신청해 주세요", {"no-image"}, "1월 3일까지 신청해 주세요"),
    ("포스터는 안 띄우면 되고 선착순 20명입니다", {"no-image"}, "선착순 20명입니다"),
    ("포스터는 안 띄우면 되고 1월 3일까지 신청해 주세요. 회비는 3만 원입니다.", {"no-image"},
     "1월 3일까지 신청해 주세요. 회비는 3만 원입니다."),
    ("포스터는 안 띄우면 되고 QR만 띄워 주세요", {"no-image", "qr"}, ""),
    # ... while what would happen if it were not shown still runs to the end of its sentence
    ("안 띄우면 화면도 깔끔하고 좋을 것 같아요", {"refused"}, ""),
    ("QR 안 띄우면 신청을 못 하니 꼭 띄워 주세요", {"qr"}, ""),
    ("QR 띄우지 않으면 신청을 못 하고 꼭 띄워 주세요", {"qr"}, ""),
])
def test_leave_not_to_show_it_ends_the_note(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_the_words_after_leave_not_to_show_it_stay_on_the_slide():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n포스터는 안 띄우면 되고 1월 3일까지 신청해 주세요",
                    [POSTER])
    assert _slides(res) == [("TXT", None, [["1월 15일부터 수양관에서 모입니다."], ["1월 3일까지 신청해 주세요"]])]
    assert res.notes == ["'겨울 수련회': '포스터는 안 띄우면 되고'"]


@pytest.mark.parametrize("line,kinds,text", [
    # a service named with its particle, before the note's time, is the note's
    ("- 회비: 3만 원 2부예배가 끝날 때 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원"),
    ("- 장소: 본당 1부가 끝날 때 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 준비물: 성경 2부예배가 끝날 때 QR 띄워 주세요", {"qr"}, "- 준비물: 성경"),
    ("- 장소: 수양관 3부예배가 시작하기 전에 QR 띄워 주세요", {"qr"}, "- 장소: 수양관"),
    ("- 대상: 청년부 누구나 2부예배가 끝날 때 QR 띄워 주세요", {"qr"}, "- 대상: 청년부 누구나"),
    # ... and so is the one who will give the announcements, when it is the writer
    ("- 장소: 본당 제가 광고할 때 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 장소: 본당 저희가 광고할 때 QR 띄워 주세요", {"qr"}, "- 장소: 본당"),
    ("- 회비: 3만 원 제가 광고하는 동안 QR 띄워 주세요", {"qr"}, "- 회비: 3만 원"),
    # ... while a count, or a deadline, keeps the clause whole
    ("- 신청: 20명이 찰 때까지 QR 띄워 주세요", {"qr"}, "- 신청: 20명이 찰 때까지"),
    ("- 모집: 1차가 끝날 때까지 QR 띄워 주세요", {"qr"}, "- 모집: 1차가 끝날 때까지"),
])
def test_a_service_or_the_writer_before_the_notes_time_is_the_notes(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_someone_named_before_a_note_said_with_gwanggo_may_be_the_value():
    # "강사: 부장님" is the detail; the note's 광고하실 때 takes no one it names
    assert find_notes("- 강사: 부장님이 광고하실 때 QR 띄워 주세요").text.startswith("- 강사: 부장님")
    assert find_notes("- 문의: 청년부 회장이 광고할 때 QR 띄워 주세요").text.startswith("- 문의: 청년부 회장")


def test_a_service_named_with_its_particle_stays_off_the_slide():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n- 회비: 3만 원 2부예배가 끝날 때 QR 띄워 주세요",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["- 회비: 3만 원"]])]
    assert (res.notes, res.issues) == (["'겨울 수련회': '2부예배가 끝날 때 QR 띄워 주세요'"], [])


@pytest.mark.parametrize("line,kinds,text,partial", [
    # a QR code or poster sent to the team goes with the note whatever comes before it, and a greeting, a reply
    # or a word that adds on before it goes too
    ("안녕하세요, 포스터 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("안녕하세요! 포스터 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("안녕하세요 미디어팀, 포스터 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("네, 포스터 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("아, 그리고 포스터도 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("그리고, QR도 같이 보내드려요. 띄워 주세요", {"qr"}, "", False),
    ("참고로, QR 보내드려요. 띄워 주세요", {"qr"}, "", False),
    ("요청하신 대로, 포스터 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("말씀하신 대로, QR 다시 보내드려요. 띄워 주세요", {"qr"}, "", False),
    ("정말 죄송한데요, 포스터 다시 보내드려요. 띄워 주세요", {"image"}, "", False),
    ("안녕하세요, 포스터 보내드려요 (포스터 띄워 주세요)", {"image"}, "", False),
    ("그리고, QR도 같이 보내드려요 (QR 띄워 주세요)", {"qr"}, "", False),
    ("안녕하세요, 포스터 보내드려요. QR만 띄워 주세요", {"qr"}, "", False),
    ("안녕하세요, 포스터 늦게 보내 드려 죄송합니다. 띄워 주세요", {"image"}, "", False),
    ("안녕하세요, 포스터 첨부했습니다. 띄워 주세요", {"image"}, "", False),
    ("QR 띄워 주세요. 그리고, 감사합니다!", {"qr"}, "", False),
    # ... other words left before it are cut off from what they led into: the team checks them
    ("이번 주는, QR 보내드려요. 띄워 주세요", {"qr"}, "이번 주는", True),
    ("이번 주도, 포스터 올려 두었어요. 띄워 주세요", {"image"}, "이번 주도", True),
    ("오타가 있어서, 포스터 다시 보내드려요. 띄워 주세요", {"image"}, "오타가 있어서", True),
    ("늦었지만, 포스터 보내드려요. 띄워 주세요", {"image"}, "늦었지만", True),
    ("늦었지만 포스터 보내드려요. 띄워 주세요", {"image"}, "늦었지만", True),
    ("1월 3일까지 신청해 주세요. 정말 죄송한데요, 포스터 다시 보내드려요. 띄워 주세요", {"image"},
     "1월 3일까지 신청해 주세요. 정말 죄송한데요", True),
    ("신청하시면 QR 보내 드려요 (QR 띄워 주세요)", {"qr"}, "신청하시면", True),
    # ... but not a detail's value, which is whole however it ends
    ("- 장소: 본당, 포스터 보내드려요. 띄워 주세요", {"image"}, "- 장소: 본당", False),
    # ... while a link, materials or photos promised to the congregation stay with what leads into them
    ("신청하시면 링크 보내 드립니다 / QR 띄워 주세요", {"qr"}, "신청하시면 링크 보내 드립니다", False),
    ("참석하신 분들께, 사진 보내 드립니다 (QR 띄워 주세요)", {"qr"}, "참석하신 분들께, 사진 보내 드립니다", False),
    ("신청하신 분들께, 자료 보내 드립니다 (QR 띄워 주세요)", {"qr"}, "신청하신 분들께, 자료 보내 드립니다", False),
    ("신청하시면, 파일 보내 드려요 (QR 띄워 주세요)", {"qr"}, "신청하시면, 파일 보내 드려요", False),
])
def test_a_qr_code_or_poster_sent_goes_whatever_leads_into_it(line, kinds, text, partial):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, partial)


def test_a_qr_code_sent_after_a_lead_in_stays_off_the_slide():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    res = build_ads(card + "그리고, QR도 같이 보내드려요. 띄워 주세요", [QR_PICTURE])
    assert (_slides(res), res.issues) == ([("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])], [])
    res = build_ads(card + "늦었지만, QR 보내드려요. 띄워 주세요", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 10일까지 신청해 주세요."], ["늦었지만"]])]
    assert res.issues == ["광고 '겨울 수련회': '늦었지만' 뒤의 운영 메모를 뺐습니다. 문장이 자연스러운지 확인해 주세요."]


@pytest.mark.parametrize("line,text,partial", [
    # a topic, said whole with whom to ask, is a value too: nothing to check
    ("문의는 청년부 간사님께, QR 띄워 주세요", "문의는 청년부 간사님께", False),
    ("문의는 청년부 간사님께 / QR 띄워 주세요", "문의는 청년부 간사님께", False),
    ("자세한 문의는 회장에게, QR 띄워 주세요", "자세한 문의는 회장에게", False),
    ("1월 3일까지 신청해 주세요. 문의는 간사님께, QR 띄워 주세요", "1월 3일까지 신청해 주세요. 문의는 간사님께", False),
    ("자세한 문의는 2층 청년부실에 QR 띄워 주세요", "자세한 문의는 2층 청년부실에", False),
    # ... but a sentence cut off after someone given something still is
    ("문의는 간사님께 해 주시고, QR 띄워 주세요", "문의는 간사님께 해 주시고", True),
])
def test_a_topic_said_with_whom_to_ask_is_whole(line, text, partial):
    found = find_notes(line)
    assert (found.text, found.partial) == (text, partial) and found.kinds == {"qr"}


def test_a_topic_said_with_whom_to_ask_is_not_reported():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n문의는 청년부 간사님께, QR 띄워 주세요", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["문의는 청년부 간사님께"]])]
    assert res.issues == []


@pytest.mark.parametrize("line,kinds,text", [
    # a thing named with a word or two before it is one of the list too
    ("수련회 포스터, QR 띄워 주세요", {"image", "qr"}, ""),
    ("겨울 수련회 포스터, QR 띄워 주세요", {"image", "qr"}, ""),
    ("QR, 신청 링크, 사진 다 띄워 주세요", {"image", "qr"}, ""),
    ("포스터, 신청 링크, QR 띄워 주세요", {"image", "qr"}, ""),
    ("포스터, 수련회 QR, 사진 다 띄워 주세요", {"image", "qr"}, ""),
    ("수련회 포스터, QR 안 띄워도 돼요", {"no-image", "no-qr"}, ""),
    # ... not a detail that points at it, words of the congregation's, a date, or a list the line is about
    ("- 신청: 아래 QR코드, QR 띄워 주세요", {"qr"}, "- 신청: 아래 QR코드"),
    ("- 참가 신청: 아래 QR코드, QR 꼭 띄워 주세요!", {"qr"}, "- 참가 신청: 아래 QR코드"),
    ("신청은 아래 QR코드, QR 띄워 주세요", {"qr"}, "신청은 아래 QR코드"),
    ("자세한 내용은 포스터, QR 띄워 주세요", {"qr"}, "자세한 내용은 포스터"),
    ("1월 15일 수련회 포스터, QR 띄워 주세요", {"qr"}, "1월 15일 수련회 포스터"),
    ("많이 와 주세요, 수련회 포스터, QR 띄워 주세요", {"qr"}, "많이 와 주세요, 수련회 포스터"),
    ("준비물: 성경, 필기도구, 수련회 포스터, QR 띄워 주세요", {"qr"}, "준비물: 성경, 필기도구, 수련회 포스터"),
])
def test_a_thing_named_with_a_word_before_it_is_listed_too(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds) == (text, kinds)


def test_a_poster_named_with_a_word_before_it_is_shown():
    card = "● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n"
    named = build_ads(card + "수련회 포스터, QR 띄워 주세요", [QR_PICTURE, POSTER])
    plain = build_ads(card + "포스터, QR 띄워 주세요", [QR_PICTURE, POSTER])
    assert ("IMG", "poster.png") in _slides(named)
    assert (_slides(named), named.issues) == (_slides(plain), plain.issues)


def _best_time(line):
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        find_notes(line)
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.parametrize("head,unit,tail", [
    ("", "가, ", "QR 띄워 주세요"),
    ("님, ", "감사, ", "QR 띄워 주세요"),
    ("", "분들, 감사합니다, ", "QR 띄워 주세요"),
    ("(QR 띄워 주세요)", " ♡", " 모두 환영합니다 ♡"),
    ("QR 띄워 주세요", " ㅎ", " 많이 와 주세요"),
    ("", "(QR 띄워 주세요) ㅎㅎ ", "모두 환영합니다"),
    ("QR 띄워 주세요 ", "^^ ", "많이 와 주세요 ^^"),
    ("♡ 모두 환영합니다. ", "♡ ", "QR 띄워 주세요"),
    ("", "그리고, ", "QR 보내드려요. 띄워 주세요"),
    ("", "가", " QR 띄워 주세요"),
    ("", "2026. 12. 20. ", "QR 띄워 주세요"),
    ("", "1부 - 2부 ", "QR 띄워 주세요"),
    # a note's time walked back over a long value, and a condition that runs on
    ("- 장소: 본당 ", "제가 광고할 때 ", "QR 띄워 주세요"),
    ("- 회비: 3만 원 ", "2부예배가 끝날 때 ", "QR 띄워 주세요"),
    ("- 회비: 3만 원 ", "2부 예배가 끝날 때 ", "QR 띄워 주세요"),
    ("QR 안 띄우면 ", "신청을 못 하고 ", "꼭 띄워 주세요"),
    ("QR은 안 띄우면 ", "안 되고 신청은 1월 3일까지이고 ", "꼭 띄워 주세요"),
    ("", "띄워 주시면 ", "좋겠어요"),
    ("", "그리고, ", "QR 띄워 주세요"),
])
def test_a_long_line_takes_time_in_step_with_its_length(head, unit, tail):
    def line(size):
        return head + unit * ((size - len(head) - len(tail)) // len(unit)) + tail

    short, long = _best_time(line(2000)), _best_time(line(8000))
    assert long < 0.5
    assert long < 9 * short + 0.005  # four times as long takes about four times as long, not sixteen


# -- the sixth review, a fourth look: notes ----------------------------------------------------------------------------
@pytest.mark.parametrize("line,kinds,text", [
    # that it must be shown, said right after the condition, ends the note: the congregation's words after it stay
    ("QR은 안 띄우면 안 되고 신청은 1월 3일까지입니다", {"qr"}, "신청은 1월 3일까지입니다"),
    ("QR은 띄우지 않으면 안 되고 1월 3일까지 신청해 주세요", {"qr"}, "1월 3일까지 신청해 주세요"),
    ("QR은 안 띄우면 안되고 신청은 1월 3일까지입니다", {"qr"}, "신청은 1월 3일까지입니다"),
    ("QR은 안 띄우면 절대 안 되며 회비는 3만 원입니다", {"qr"}, "회비는 3만 원입니다"),
    # ... and so does the request after the reason for it
    ("QR 안 띄우면 신청을 못 하니 꼭 띄워 주시고 1월 3일까지 신청해 주세요", {"qr"}, "1월 3일까지 신청해 주세요"),
    ("QR 안 띄우면 신청을 못 하니 꼭 띄워주시고 1월 3일까지 신청해 주세요", {"qr"}, "1월 3일까지 신청해 주세요"),
    ("QR 안 띄우시면 신청이 어려우니 꼭 띄워 주시고 회비는 3만 원입니다", {"qr"}, "회비는 3만 원입니다"),
    ("포스터 안 띄우면 아쉬우니 꼭 띄워 주시고 많이 참석해 주세요", {"image"}, "많이 참석해 주세요"),
    ("QR 안 띄우면 신청을 못 해서 꼭 띄워 주시고 신청은 1월 3일까지예요", {"qr"}, "신청은 1월 3일까지예요"),
    ("QR 안 띄우면 신청을 못 하는데 포스터는 띄울 필요 없고 1월 3일까지 신청해 주세요", {"qr", "no-image"},
     "1월 3일까지 신청해 주세요"),
    # ... while what would happen if it were not shown still runs to the end of its sentence
    ("QR 띄우지 않으면 신청이 안 되고 문의가 와요", {"qr"}, ""),
    ("QR 안 띄우면 신청을 못 하시고 헤매세요", {"qr"}, ""),
    ("포스터 안 띄우면 화면도 깔끔하고 좋을 것 같아요", {"no-image"}, ""),
])
def test_must_show_or_the_request_after_its_reason_ends_the_note(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_the_words_after_must_show_stay_on_the_slide():
    card = "● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n"
    res = build_ads(card + "QR은 안 띄우면 안 되고 신청은 1월 3일까지입니다", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["신청은 1월 3일까지입니다"]])]
    assert (res.notes, res.issues) == (["'겨울 수련회': 'QR은 안 띄우면 안 되고'"], [])
    res = build_ads(card + "QR 안 띄우면 신청을 못 하니 꼭 띄워 주시고 1월 3일까지 신청해 주세요", [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["1월 3일까지 신청해 주세요"]])]
    assert res.issues == []


@pytest.mark.parametrize("line,kinds,text", [
    # a detail written without its colon is not one of a list: its value stays, and only the note goes
    ("준비물 증명사진, QR 띄워 주세요", {"qr"}, "준비물 증명사진"),
    ("- 준비물 증명사진, QR 띄워 주세요", {"qr"}, "- 준비물 증명사진"),
    ("준비물 여권 사진, 포스터 띄워 주세요", {"image"}, "준비물 여권 사진"),
    ("신청 방법 링크, QR 띄워 주세요", {"qr"}, "신청 방법 링크"),
    # ... while a thing named with a word or two before it still is
    ("수련회 포스터, QR 띄워 주세요", {"image", "qr"}, ""),
    ("신청 링크, QR 띄워 주세요", {"qr"}, ""),
    ("겨울 수련회 QR, 포스터 띄워 주세요", {"image", "qr"}, ""),
    ("홍보 포스터, QR 띄워 주세요", {"image", "qr"}, ""),
])
def test_a_detail_without_its_colon_is_not_listed(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_a_detail_without_its_colon_stays_next_to_the_qr_code_asked_for():
    card = "● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n- 회비: 5만 원\n- 준비물 증명사진, QR 띄워 주세요"
    res = build_ads(card, [POSTER, QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["- 회비: 5만 원"],
                                               ["- 준비물 증명사진"]])]
    assert res.notes == ["'겨울 수련회': 'QR 띄워 주세요'"]


@pytest.mark.parametrize("line,text,partial", [
    # a whole sentence before a QR code or poster sent to the team stays as it is: nothing to check
    ("많이 와 주세요, 포스터 보내드려요. 띄워 주세요", "많이 와 주세요", False),
    ("모두 환영합니다, QR 보내드려요~ 띄워 주세요", "모두 환영합니다", False),
    ("모두 환영합니다^^, QR 보내드려요~ 띄워 주세요", "모두 환영합니다^^", False),
    # ... but words cut off from what they led into, an ending that leads on, and an apology still are checked
    ("수련회 후, 포스터 보내드려요. 띄워 주세요", "수련회 후", True),
    ("오타가 있었는데요, 포스터 다시 보내드려요. 띄워 주세요", "오타가 있었는데요", True),
    ("수정했고요, 포스터 다시 보내드려요. 띄워 주세요", "수정했고요", True),
    ("일정이 바뀌어서 죄송한데요, 포스터 다시 보내드려요. 띄워 주세요", "일정이 바뀌어서 죄송한데요", True),
    ("늦어서 죄송합니다, 포스터 보내드려요. 띄워 주세요", "늦어서 죄송합니다", True),
])
def test_a_whole_sentence_before_a_file_sent_is_not_checked(line, text, partial):
    found = find_notes(line)
    assert (found.text, found.partial) == (text, partial)


def test_a_whole_sentence_before_a_qr_code_sent_is_not_reported():
    res = build_ads("● 겨울 수련회\n1월 15일부터 수양관에서 모입니다.\n많이 와 주세요, QR 보내드려요. 띄워 주세요",
                    [QR_PICTURE])
    assert _slides(res) == [("TXT", "qr.png", [["1월 15일부터 수양관에서 모입니다."], ["많이 와 주세요"]])]
    assert res.issues == []


@pytest.mark.parametrize("line,kinds,text", [
    # a greeting or a word that adds on before the note itself goes with it, and so does an opener around it
    ("안녕하세요, QR 띄워 주세요", {"qr"}, ""),
    ("안녕하세요! QR 띄워 주세요", {"qr"}, ""),
    ("그리고, QR도 같이 띄워 주세요", {"qr"}, ""),
    ("참고로, 포스터 띄워 주세요", {"image"}, ""),
    ("네, QR 띄워 주세요", {"qr"}, ""),
    ("요청하신 대로, 포스터 띄워 주세요", {"image"}, ""),
    ("안녕하세요, 가능하면 QR 띄워 주세요", {"qr"}, ""),
    ("미디어팀, 안녕하세요, QR 띄워 주세요", {"qr"}, ""),
    ("그리고, 포스터는 안 띄워도 돼요", {"no-image"}, ""),
    ("1월 3일까지 신청해 주세요. 그리고, QR 띄워 주세요", {"qr"}, "1월 3일까지 신청해 주세요."),
    ("모두 환영합니다, 그리고, QR 띄워 주세요", {"qr"}, "모두 환영합니다"),
    # ... not one that goes on with the congregation's words, one before a detail whose value stays, or one before
    # a note in brackets
    ("여러분, 안녕하세요! QR 띄워 주세요", {"qr"}, "여러분, 안녕하세요!"),
    ("그리고, 회비 3만 원 QR 띄워 주세요", {"qr"}, "그리고, 회비 3만 원"),
    ("안녕하세요! (포스터 띄워 주세요)", {"image"}, "안녕하세요!"),
    ("1월 3일까지 신청해 주세요. 그리고, (QR 띄워 주세요) 많이 와 주세요.", {"qr"},
     "1월 3일까지 신청해 주세요. 그리고, 많이 와 주세요."),
    # ... and an apology that ends the congregation's sentence stays before it
    ("일정이 변경되었습니다. 죄송합니다. 그리고, QR 띄워 주세요", {"qr"}, "일정이 변경되었습니다. 죄송합니다."),
])
def test_a_greeting_or_a_word_that_adds_on_goes_with_the_note(line, kinds, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, kinds, False)


def test_a_greeting_before_a_note_stays_off_the_slide():
    card = "● 겨울 수련회\n1월 10일까지 신청해 주세요.\n"
    res = build_ads(card + "안녕하세요, QR 띄워 주세요", [QR_PICTURE])
    assert (_slides(res), res.issues) == ([("TXT", "qr.png", [["1월 10일까지 신청해 주세요."]])], [])
    assert res.notes == ["'겨울 수련회': '안녕하세요,' / 'QR 띄워 주세요'"]


@pytest.mark.parametrize("line,text", [
    # the writer before 광고 and the verb said of it goes with the note, as before "광고할 때"
    ("- 장소: 수양관 제가 광고 시작할 때 QR 띄워 주세요", "- 장소: 수양관"),
    ("- 장소: 본당 저희가 광고 시작할 때 QR 띄워 주세요", "- 장소: 본당"),
    ("- 회비: 3만 원 2부 광고 시작할 때 QR 띄워 주세요", "- 회비: 3만 원"),
    # ... and a place before it stays the value's
    ("- 장소: 대예배실 광고 시작할 때 QR 띄워 주세요", "- 장소: 대예배실"),
])
def test_the_writer_before_the_announcements_and_their_verb_is_the_notes(line, text):
    found = find_notes(line)
    assert (found.text, found.kinds, found.partial) == (text, {"qr"}, False)
