"""Notes to the media team on the 광고 card (abad.adnotes): which uses of 띄우다 are notes, what they ask
to show, and what stays on the slide. Every line here is made up."""

import time

import pytest

from abad.adnotes import ends_statement, find_notes, join_broken_notes, title_notes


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
