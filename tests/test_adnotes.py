"""Notes to the media team on the 광고 card (abad.adnotes): which uses of 띄우다 are notes, what they ask
to show, and what stays on the slide. Every line here is made up."""

import pytest

from abad.adnotes import find_notes, join_broken_notes, title_notes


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
    # what is shown is the thing named nearest before 띄워
    ("(포스터 말고 QR코드만 띄워 주세요)", {"qr"}, ""),
    ("포스터 대신 QR코드 띄워 주세요", {"qr"}, ""),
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
    assert find_notes("띄워 주세요", context="포스터는 참고용입니다").kinds == set()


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
