"""광고 card → slide layouts. Deterministic, except that a title too long for its line may be passed
to an optional shortener (the AI) when the rules here can't shorten it.

* Items start with ●. Details start with "-", "*" or "1.". Other lines continue the item.
* Notes to the people running the slides are taken out of the text and followed (see adnotes):
  "첨부한 이미지 띄워주세요" (and variants) turns the item into a full-screen image slide, and
  "QR코드 화면에 띄워 주세요" puts the item's QR code on its text slide.
* Each picture on the card is a QR code or a poster, by its caption's words or else by its pixels
  (see imagekind), and goes to the item its caption names, or else to the item that asks for one.
* Prose is reflowed sentence by sentence; a source line that ends a statement ("…합니다", "…주세요")
  or is a short heading ends its paragraph. List lines keep their source line breaks.
* Lines are broken at natural points (sentence end, "/", comma, clause endings, before "(")
  and never inside a date/time, a number or a bracketed phrase unless unavoidable.
* Body text stays at 37 pt; a long item is split over several slides with the same
  title before any shrinking (never below 32 pt).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import accumulate
from pathlib import Path
from typing import Callable

from .adnotes import (
    DOTTED_DATE,
    PICTURE_NOUN,
    QR_HINT,
    QR_PATTERN,
    QR_PICTURE,
    QR_WORD,
    URL,
    Notes,
    display_request,
    ends_statement,
    find_notes,
    join_broken_notes,
    sentence_ends,
    title_notes,
    without_team_talk,
)
from .imagekind import picture_kind
from .model import Attachment
from .textfit import (
    AD_TITLE_SIZE,
    GIMPO,
    ad_body_capacity_em,
    ad_title_capacity_em,
    ad_title_fits,
    em_prefix,
    estimate_em,
)

BODY_SIZES = (37.0, 36.0, 35.0, 34.0, 33.0, 32.0)
# "- 일시", "* 참고", "•장소", "1) 일시", "2. 장소" — but not a dotted date such as "2026. 12. 20.".
LIST_MARK = re.compile(r"^\s*([-*•·▪◦](?=\s|[가-힣A-Za-z0-9(\[<\"'])|\d+[.)](?=\s|[가-힣])(?!\s*\d))")
_PLACE = r"(아래|하단|화면|옆|오른쪽|왼쪽|우측|좌측)\S*\s*"
_QR_AT = re.compile(rf"{_PLACE}({QR_PATTERN})", re.IGNORECASE)  # "아래 QR코드": the code on the screen
_QR_SCAN = re.compile(rf"({QR_PATTERN})\S*\s*(찍|스캔|인식|촬영)", re.IGNORECASE)  # "QR 찍고", "QR코드를 스캔해"
QR_REF = re.compile(  # the QR code as the way to act: "아래 QR코드로 신청", "QR을 통해", "QR 찍고", "아래 링크로"
    rf"{_PLACE}({QR_PATTERN}|링크)"
    rf"|({QR_PATTERN}|링크)\s*(코드)?\s*(로|으로|를\s*통해|을\s*통해)(는|도|만)?(?![가-힣])"
    rf"|{_QR_SCAN.pattern}",
    re.IGNORECASE,
)
# What the QR code shown is most often for: of two lines pointing at a code or link, the one that asks to sign up
# ("참가 신청은 QR코드로 해 주세요") gets it before one that points at another ("자세한 일정은 아래 링크를 참고해 주세요").
_SIGN_UP = re.compile(r"신청|접수|지원|등록")
# Paying by QR ("카카오페이 QR로 결제", "QR로 송금 가능") is about another QR code, at the counter or in an app.
_PAY_QR = re.compile(
    rf"(페이|계좌)\s*({QR_PATTERN})\S*|({QR_PATTERN})\S*\s*(코드\S*\s*)?(결제|송금|입금|계좌|이체|납부)", re.IGNORECASE
)
# So is scanning one to pay, in one clause and either order ("QR 찍고 결제", "QR코드 스캔 후에 회비 입금", "결제는
# 현장에서 QR 찍어서"): not across something else done with the code, such as checking in ("QR 찍고 입장 후 결제") or
# filling in a form ("QR 찍고 정보 입력 후 결제"), nor across a word marked as a new topic, which pays another way
# ("QR코드 스캔하시고 회비는 현장에서 납부"), and not when that is how one signs up (see _PAID_SIGN_UP).
_PAY_WORD = r"(결제|송금|입금|이체|납부)"
_SCAN = rf"({QR_PATTERN})\S*\s*(코드\S*\s*)?(찍|스캔|인식|촬영)"
_SCAN_PAY = re.compile(
    rf"{_SCAN}((?!출석|체크|입장|탑승|확인|인증|작성|입력|제출|\s\S*[은는]\s)[^.!?\n()]){{0,14}}?{_PAY_WORD}"
    rf"|{_PAY_WORD}(은|는|도|\s*시(?![가-힣])|할\s*때|하실\s*때)[^.!?\n()]{{0,10}}?{_SCAN}",
    re.IGNORECASE,
)
# Signing up by scanning and paying ("QR 찍고 결제하시면 신청 완료", "…참가 확정", "선착순 30명, QR 찍고 바로 결제") is
# what the code shown is for: in the same sentence, a sign-up word, or one that says taking part is settled, or first
# come first served. Not a fee (신청비, 등록금), a desk or a moment named by a sign-up word, where one pays another way
# ("접수처에서", "등록 데스크에서", "현장 등록 시"), nor a sign-up done before the code is scanned ("신청 후에 QR 찍고 결제").
_PAID_SIGN_UP = re.compile(
    rf"(신청|접수|등록)(?![비금료처대]|\s*(데스크|창구|부스|시(?![가-힣]))|(할|하실)\s*때)"
    rf"(?!\S*\s+(\S+\s+)?(후|뒤)(에|엔)?(?![가-힣])[^.!?\n]*({QR_PATTERN}))"
    r"|(참가|참석|예약|예매)\s*(이|가)?\s*(확정|완료)|선착순",
    re.IGNORECASE,
)
ORG_WORDS = ("수원성교회", "청년공동체", "청년교구", "청년부", "아바드")
QUOTES = "'\"‘’“”「」『』"

# Spans that should not be split across lines. Each starts with a lookahead for its first letter: the
# regex then skips ahead to it, several times faster on a long paragraph.
_WEEKDAY = r"(\s*[(（][^)）]{1,4}[)）])"  # (목), and （목） from HWP
_WEEKDAY_NAME = r"([월화수목금토일](요일?|(?![가-힣]))|주일)"  # 금, 금요, 금요일, 주일; not 일정, 수련회
_DAY = rf"\d{{1,2}}\s*일{_WEEKDAY}"  # 31일(목)
_DATE = (
    r"(?=\d)((\d{4}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일"  # 2026년 12월 20일
    r"|\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-20
    r"|(\d{4}\s*\.\s*)?\d{1,2}\s*\.\s*\d{1,2}\s*\.?"  # 2026. 12. 20.  12.20
    r"|(\d{4}/)?\d{1,2}/\d{1,2})"  # 12/20
    + _WEEKDAY
    + "?"
)
_TIME = (
    r"(?=[\d오아점낮저밤새정자])(((오전|오후|아침|점심|낮|저녁|밤|새벽)\s*)?\d{1,2}\s*(:\s*\d{2}|시(\s*\d{1,2}\s*분|\s*반)?)"
    r"|정오|자정)"
)
# A range may be written with a full-width tilde ("15일(금) ～ 17일(주일)", from HWP or the IME's symbol
# list). Line breaks are chosen as if it were "~"; the slide shows what was written.
TILDES = "～〜∼"
_TILDE_RUN = re.compile(r"[~～〜∼]+")
# A tilde after a final ending is a tone mark, not a range: "많이 와 주세요~ 새가족 여러분도", "감사합니당 ~^^",
# "다들 고마워~". No range starts with "…주세요" or "…예요", so not even before a time: "기대해 주세요~ 오후 2시에
# 시작해요". So is a tilde with only marks after it ("~^^", "~ ♡"): a range needs an end. It is scored like "!", a
# sentence end, with the spaces before it and the marks after it.
_TONE_TAIL = re.compile(r"(?:\s*[~～〜∼^♡♥❤!?.…ㅎㅋㅠㅜ☀-➿\U0001f300-\U0001faff])*")
_NOT_TILDE = re.compile(r"[^\s~～〜∼]")
# Casual and playful final endings that ends_statement leaves out: 주세용, 감사합니당, 축하해, 좋네, 가자, 모여, 기다려,
# 고마워, 와줘, 해봐, 안 돼, 할 거야, 꼭 와, 놀러와, 모여라, 가보자고, and cheers and greetings: 화이팅, 홧팅, 아멘,
# 할렐루야, 가즈아, 고고, 렛츠고, 출동, 야호, 와우, 짱, 굿굿, 기대기대, 두근두근, 만세, 샬롬, 메리 크리스마스, 최고, 대박,
# 환영, 축하. Not the nouns that end like them, where a range can start: 올해, 새해, 첫해, 동해, 서해 (해), 본당, 식당
# (당), 참여, 대여 (여), 배려, 격려 (려), 파워, 타워 (워). _ends_in_tone tells the rest by the syllable before.
_CASUAL_END = re.compile(
    r"((?<=[세해어아게께래예에네지워와봐려셔져])[용염욤]|(?<![참기대급부증관잉수결잔])여|(?<![배염격장고])려"
    r"|(?<=[니었았였했겠])당|[쥬죵줘봐돼셔져쳐켜펴]|(?<=[가-힣])(?<![올새난한첫듬])(?<!(?<![가-힣])[동서남북홍사])해"
    r"|(?<![파타샤아])(?<!플라)워|(?<=[이거])야|(?<![가-힣])와|(?<=러)와|(?<!\d)[네자]|(?<=[여와봐해거너러하])라|(?<=[가오보놀먹하])자고"
    r"|[화파]이팅|[홧팟]팅|아멘|할렐루야|가즈아|고고|렛츠고|출동|[야얏]호|와우|짱|굿굿|기대기대|두근두근|만세|샬롬"
    r"|메리 ?크리스마스|최고|대박|환영|축하)$"
)
# 자 also ends a person (초보자, 새신자, 참가자, 남자): with a space between the word and the tilde, a range starts
# there ("초보자 ~ 중급자"), unlike "가자~", unless the word is plainly "let's" or a time comes next, which no person
# ranges to ("…자 ~ 오후 2시에", "…자 ~ 12월 27일(주일)"). Plainly "let's": ~하자 (기도하자), a verb few persons end
# like (모이자, 만나자, 나누자, 부르자, 드리자, 외치자, 지키자, 즐기자, 걷자, 듣자, 읽자, 받자, 쉬자, 웃자, 만들자, 뛰자,
# 마시자, 외우자, 채우자; of the persons, 관리자 and 승리자 end like 드리자, but a range seldom starts there; 배우자 is
# also a spouse, so it is left out), 힘내자, 보내자, 지내자, 끝내자 (not 안내자), 놀자, 먹자, 살자 and 말자 alone, and 가자,
# 오자, 보자 alone or after a verb (달려가자, 돌아오자, 해보자, 가보자, 나가자, 힘내보자, 놀러가자) but not after a noun
# (참가자, 후보자).
_LETS = re.compile(
    r"(하자|[이나누르리치키걷듣읽받쉬웃들뛰]자|(?<=[가-힣])기자|마시자|(?<=[외채])우자|(?<=[힘보지끝])내자"
    r"|(?<![가-힣])[가오보놀먹살말]자|(?<=[아어여해라려와워봐가나내러])[가오보]자)$"
)
_TIME_NEXT = re.compile(
    rf"\s*[(\[]?\s*({_DATE}|{_TIME}(?!간)|\d{{1,2}}\s*일|오전|오후|아침|점심|낮|저녁|밤|새벽|정오|자정|오늘|내일|주말"
    rf"|(이번|다음)\s*주|매주|{_WEEKDAY_NAME})"
)
_MARKS = "~～〜∼^♡♥❤!?.…ㅎㅋㅠㅜ)]}>\"'”’」』"
_FINALS = "_ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"  # a Hangul syllable's final consonant by index
# For each vowel of a Hangul syllable by index (ㅏ ㅐ ㅑ ㅒ ㅓ ㅔ ㅕ ㅖ ㅗ ㅘ ㅙ ㅚ ㅛ ㅜ ㅝ ㅞ ㅟ ㅠ ㅡ ㅢ ㅣ), the vowel it ends on:
# a stretched 요 goes on as 오 (주세요오, 주세요옹).
_VOWEL_TAIL = (0, 1, 0, 1, 4, 5, 4, 5, 8, 0, 1, 5, 8, 13, 4, 5, 20, 13, 18, 20, 20)
# What ends a range after its tilde: a number, a school year, a time of day or a weekday ("~ 오후 4시", "~17일",
# "~ 고3", "~(금)", "~ 금요"), also after a word that leads one ("~ 익일 새벽 1시", "~ 이튿날 오전", "~ 다음 주
# 토요일", "~ 첫 주일 새벽", "~ 성탄절 아침", "~ 만 39세", "~ 새해 1월 1일"); 당일, 전날, 전야 or 이튿날, of the word
# before it if any ("~ 성탄절 당일", "~ 바자회 전날", "~ 성탄 전야"); or a word ending in 까지 among the next four ("~
# 성탄절 전날까지", "~ 모든 순서가 끝날 때까지"). Not past a word that starts a way of its own ("10시~ 본당에서
# 교육관까지": from 10 on, from 본당 to 교육관) or ends a clause ("10시~ 시작되며 오후까지": from 10 on, and on until
# the afternoon; "10시~ 시작되니 당일 …"). A tilde after a number or a time (_OPEN_START) with none of these after it
# is open-ended and stays with its start: "오전 10시~ 진행됩니다" (from 10 on), "오후 2시~(교육관)". After a word, what
# follows ends the range: "유아 | ~초등".
_NOT_A_RANGE_WORD = r"(?![^\s~]*(에서|부터|며|면서|고|니|는데|지만|으면|하면|되면|어서|아서|해서|여서) )"
_RANGE_END = re.compile(
    rf"~+\s*[(\[]?\s*((익일|다음\s*날|당일|전날|이튿날|[둘셋넷]째\s*날|마지막\s*날|(다음|이번)\s*주|첫|만|새해|내년|올해"
    rf"|(성탄|부활|추수감사|맥추감사|오순)절)\s*)?"
    rf"(\d|([초중고]|초등|중등|고등)\s*\d|오전|오후|아침|점심|낮|저녁|밤|새벽|정오|자정|{_WEEKDAY_NAME})"
    rf"|~+ *({_NOT_A_RANGE_WORD}[^\s~]+ +)?(당일(?!치기)|전날|전야|이튿날)"
)
_RANGE_UNTIL = re.compile(rf"~+ *({_NOT_A_RANGE_WORD}[^\s~]+ +){{0,3}}[^\s~]*까지(?![가-힣])")
_OPEN_START = re.compile(r"(\d[^\s~]*|오전|오후|아침|점심|낮|저녁|밤|새벽|정오|자정|후)$")
_BREAKABLE = re.compile(r"[ (<\[「『~]")  # where a line may break: at a space, before a bracket or a tilde


def _final(ch: str) -> str:
    """The final consonant of a Hangul syllable, "" if it has none or is not one: 했 -> "ㅆ"."""
    code = ord(ch) - 0xAC00 if len(ch) == 1 else -1
    return _FINALS[code % 28].strip("_") if 0 <= code < 11172 else ""


def _unstretched(word: str) -> str:
    """The word without the syllables that only draw out its last vowel: 주세요오, 주세요옹, 주세요용 -> 주세요."""
    while len(word) > 1:
        a, b = ord(word[-2]) - 0xAC00, ord(word[-1]) - 0xAC00
        # b draws out a if a ends in its vowel and b is that vowel (or the one a's ends on) alone, or with ㅇ under it
        if not (0 <= a < 11172 and 0 <= b < 11172) or a % 28 or b // 588 != 11 or b % 28 not in (0, 21):
            break
        vowel = a % 588 // 28
        if b % 588 // 28 not in (vowel, _VOWEL_TAIL[vowel]):
            break
        word = word[:-1]
    return word


@lru_cache(maxsize=4096)  # the same words come back in every piece _cut_prose tries
def _ends_in_tone(word: str) -> bool:
    """Whether a tilde right after this word is a tone mark: the word ends a statement, casually too, drawn out
    ("주세요오", "주세요옹") or not, or is a cheer ("화이팅", "아멘")."""
    if ends_statement(word):
        return True
    core = _unstretched(word.rstrip(_MARKS))
    if _CASUAL_END.search(core) or ends_statement(core):
        return True
    # By the syllable before: 어/아 after a closed one (있어, 먹어, 했어, 좋아, 얘들아; no verb stem ends in ㅇ and few
    # in ㄴ, so not 영어, 단어, nor the languages 국어, 불어), 래/게/까 after ㄹ (할래, 갈게, 볼까), 지/니 after ㅆ (했지, 했니).
    last, final = core[-1:], _final(core[-2:-1])
    if last in ("어", "아"):
        return final not in ("", "ㄴ", "ㅇ") and not core.endswith(("국어", "독어", "숙어", "불어", "일어"))
    return (last in ("래", "게", "까") and final == "ㄹ") or (last in ("지", "니") and final == "ㅆ")


def _scored(text: str) -> str:
    """The text as line breaks see it, one character for one: a range tilde as "~", a tone tilde as "!"."""
    if not _TILDE_RUN.search(text):
        return text
    out, pos, prev = [], 0, 0
    for m in _TILDE_RUN.finditer(text):
        if m.start() < pos:
            continue  # among the marks after a tone tilde ("~^^~")
        end = m.start()
        while end > pos and text[end - 1].isspace():  # "주세요 ~"
            end -= 1
        start = end
        while start > prev and not text[start - 1].isspace():  # the word, back to a space or the last tilde
            start -= 1
        if start - 3 >= prev and text[start - 3 : start] == "메리 ":
            start -= 3  # a greeting of two words: "메리 크리스마스~"
        prev = m.end()
        stop = _TONE_TAIL.match(text, m.end()).end()
        marks_only = (stop == len(text) or text[stop].isspace()) and bool(_NOT_TILDE.search(text, m.end(), stop))
        word = text[start:end]
        core = word.rstrip(_MARKS)
        if end < m.start() and core.endswith("자") and not _LETS.search(core) and not _TIME_NEXT.match(text, m.end()):
            word = ""  # "초보자 ~ 중급자"
        if marks_only or (word and _ends_in_tone(word)):  # "오후 2시~ ^^", "주세요~"
            out += (text[pos:end], "!" * (stop - end))
            pos = prev = stop
    out.append(text[pos:])
    scored = "".join(out)
    for tilde in TILDES:  # str.replace: far faster than str.translate on Korean text
        scored = scored.replace(tilde, "~")
    return scored


PROTECTED = [
    re.compile(rf"{_DATE}[)）]?(\s+{_TIME})?"),  # a date with its time, "(12월 25일) 오후 2시" too: keep together if possible
    re.compile(_DATE),  # never split the date itself, e.g. 1월 15일(화), 2026. 12. 20.(주일)
    # the end of a range: 15일(금)~17일(주일), 오전 10시 ~ 오후 4시, 12월 1일(화) ~ 12월 20일(주일), 10시~ 정오,
    # 월요일 ~ 금요일, (월)~(금)
    re.compile(rf"~\s*({_DATE}|{_TIME}|\d{{1,2}}\s*일{_WEEKDAY}?|오전|오후|아침|점심|낮|저녁|밤|새벽|정오|자정"
               rf"|[(（]?{_WEEKDAY_NAME}[)）]?)"),
    re.compile(_DAY),  # a day with its weekday: 15일(수)부터 17일(금)까지
    re.compile(r"\d+\s*박\s*\d+\s*일"),  # 2박 3일
    re.compile(_TIME),
    re.compile(r"\d{2,3}-\d{3,4}-\d{4}"),  # phone numbers
    re.compile(r"\d[\d,.]*(\s*[만천백억](\s*\d[\d,.]*)?)*\s*(원|명|개|회|팀|분|초|시간|주|%)"),  # 3만 원, 1만 5천 원
]
# Kept on one line unless that takes one more line, unlike PROTECTED, and priced under a split bracketed phrase:
# a date in the other ways it is written next to its time ("31일(목) 오후 2시", "12월 31일 목요일 오후 2시",
# "12월 20일 주일 오후 2시", "12월 31일(목), 오후 2시", "[12월 31일] 오전 11시", "(12월 31일, 목) 오전 11시"), and a
# range of weekdays ("월요~ 금요", "(월)~(금)").
_KEEP_TOGETHER = [
    re.compile(
        rf"(?=\d)({_DATE}|\d{{1,2}}\s*일{_WEEKDAY}?)(\s+([월화수목금토일]요일|주일(?![가-힣]))|,\s*{_WEEKDAY_NAME}(?=\s*[)\]]))?"
        rf"([)\]）］]?,?\s+{_TIME})?"
    ),
    re.compile(rf"(?=[(（월화수목금토일주])(?<![가-힣\d])[(（]?{_WEEKDAY_NAME}[)）]?\s*~+\s*[(（]?{_WEEKDAY_NAME}[)）]?"),
]
# Words a line can end with when the sentence carries on: particles, connective and adnominal endings.
_OPEN_ENDINGS = (
    "이", "가", "을", "를", "은", "는", "의", "에", "로", "와", "과", "도", "만", "께", "고", "며", "면", "서",
    "니", "데", "때", "및", "할", "될", "실", "던", "릴", "갈", "올", "볼", "줄", "까지", "부터", "처럼", "보다",
    "마다", "또는", "그리고", "하여", "위해", "통해", "대해", "따라",
)
_TIME_WORDS = re.compile(r"\d|요일|주일|오전|오후|저녁|아침|새벽|오늘|내일|이번|다음")
BRACKET_PAIRS = {"(": ")", "<": ">", "[": "]", "「": "」", "『": "』", "“": "”"}
CONNECTIVE_ENDINGS = ("니", "고", "며", "면", "서", "데", "지만", "므로", "도록", "려고", "는데")

LINE_COST = 1000.0
SLACK_WEIGHT = 40.0


# --------------------------------------------------------------------------------------------
@dataclass
class AdPara:
    kind: str  # prose | list
    lines: list[str]  # source lines (list: hard breaks; prose: one sentence, soft source breaks)

    @property
    def text(self) -> str:
        return " ".join(self.lines)


@dataclass
class AdItem:
    index: int
    title: str
    body_lines: list[str] = field(default_factory=list)
    image_request: bool = False  # "첨부한 이미지 띄워주세요": the item is shown as its picture
    qr_request: bool = False  # "QR코드 화면에 띄워주세요": the item's text slide gets its QR code
    wants: set[str] = field(default_factory=set)  # what its notes ask: "image", "qr", "text", "no-qr", ...
    no_qr: bool = False  # "QR은 안 띄워도 돼요": no QR code on its slides
    paras: list[AdPara] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # the notes (and words to the team) taken out, as written
    note_issues: list[str] = field(default_factory=list)
    text_issues: list[str] = field(default_factory=list)  # about its text: not reported when it is shown as a picture


@dataclass
class AdSlideLayout:
    title: str
    paragraphs: list[list[str]]  # each paragraph as its visual lines (soft breaks between them)
    size: float = 37.0
    qr: Attachment | None = None
    item_index: int = 0
    title_size: float = AD_TITLE_SIZE

    @property
    def line_count(self) -> int:
        return sum(len(p) for p in self.paragraphs)


@dataclass
class AdImageLayout:
    title: str
    image: Attachment | None
    item_index: int = 0


@dataclass
class AdsResult:
    slides: list[AdSlideLayout | AdImageLayout] = field(default_factory=list)
    shortened_titles: list[tuple[str, str]] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    items: list[AdItem] = field(default_factory=list)
    qr_used: list[tuple[str, str]] = field(default_factory=list)  # (item title, image name)
    notes: list[str] = field(default_factory=list)  # the notes followed, one line per item


# -- parsing -----------------------------------------------------------------------------------
def parse_ads(code_text: str) -> tuple[list[AdItem], list[str]]:
    items: list[AdItem] = []
    stray: list[str] = []
    current: AdItem | None = None
    for raw in code_text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("●"):
            title, kinds, removed = title_notes(_clean_title(stripped.lstrip("●").strip()))
            current = AdItem(index=len(items), title=title, wants=set(kinds), notes=list(removed))
            items.append(current)
            continue
        if current is None:
            if stripped:
                stray.append(stripped)
            continue
        current.body_lines.append(line)
    for item in items:
        _build_paras(item)
    return items, stray


def _clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", title).strip()


def strip_notes(line: str, context: str = "") -> tuple[str, set[str]]:
    """The line without its notes to the people running the slides, and what they ask to show ("image",
    "qr", or "text" for the words rather than a picture). See adnotes.find_notes."""
    found = find_notes(line, context)
    return found.text, found.kinds


def is_image_request(line: str) -> bool:
    return display_request(line) == "image"


def _build_paras(item: AdItem) -> None:
    lines = join_broken_notes(item.body_lines)
    found: list[Notes] = []
    context = item.title
    for line in lines:
        found.append(find_notes(line, context))
        if line.strip():
            context = line
    if item.notes or any(n.kinds for n in found):  # "포스터 첨부했습니다", "QR코드는 맨 아래에 있어요": to the team
        found = [n if n.kinds else without_team_talk(line) for n, line in zip(found, lines)]
    # the notes that say not to show something, or ask for something, without saying what (the title's first)
    unsaid: dict[str, list[str]] = {k: list(item.notes) if k in item.wants else [] for k in ("refused", "unclear")}
    kept: list[str] = []
    for n in found:
        item.wants |= n.kinds
        item.notes.extend(n.removed)
        for kind, said in unsaid.items():
            if kind in n.kinds:
                said.extend(n.removed)
        if n.partial:
            item.text_issues.append(f"광고 '{item.title}': '{n.text}' 뒤의 운영 메모를 뺐습니다. "
                                    "문장이 자연스러운지 확인해 주세요.")
        if n.removed and not n.text.strip():
            continue  # the whole line was a note
        kept.append(n.text)
    # "텍스트로 띄워 주세요", "포스터는 안 띄워도 돼요": the words, whatever else a note says about the picture
    item.image_request = "image" in item.wants and not item.wants & {"text", "no-image"}
    item.no_qr = "no-qr" in item.wants
    item.qr_request = "qr" in item.wants and not item.no_qr
    for kind, what in (("refused", "무엇을 띄우지 말라는 것인지"), ("unclear", "무엇을 띄우라는 것인지")):
        if kind in item.wants:
            said = " / ".join(f"'{n}'" for n in (unsaid[kind] or item.notes))
            item.note_issues.append(f"광고 '{item.title}': 메모 {said} 는 슬라이드에서 뺐지만, {what} 몰라 광고는 "
                                    "평소대로 넣었습니다. 확인해 주세요.")
    paras: list[AdPara] = []
    prose: list[str] = []
    last_list: AdPara | None = None

    def flush_prose() -> None:
        nonlocal prose
        if prose:
            paras.extend(_split_sentences(prose))
            prose = []

    for line in kept:
        s = line.strip()
        if not s:
            flush_prose()
            last_list = None
            continue
        if LIST_MARK.match(s):
            flush_prose()
            last_list = AdPara("list", [s])
            paras.append(last_list)
            continue
        if last_list is not None and _continues_list(last_list.lines[-1], s):
            last_list.lines.append(s)
            continue
        last_list = None
        prose.append(s)
        if ends_statement(s) or (len(prose) == 1 and is_heading(s)):
            flush_prose()
    flush_prose()
    item.paras = paras


def _continues_list(prev: str, line: str) -> bool:
    prev, line = _scored(prev), _scored(line)
    return line[0] in "(~※→)" or prev.rstrip().endswith(("~", ",", "/", "·", "-", "→"))


def is_heading(line: str) -> bool:
    """A short label on a line of its own, such as "참여 방법"."""
    words = line.split()
    if not 1 <= len(words) <= 3 or len(line) > 16 or re.search(r"[.,:;~/·\-→(]$", _scored(line)):
        return False
    last = words[-1]
    return not last.endswith(_OPEN_ENDINGS) and not _TIME_WORDS.search(last) and not ends_statement(line)


def _ends_with_stop(piece: str) -> bool:
    if not re.search(r"[.!?。]$", piece):
        return False
    return not any(m.end() == len(piece) and piece.endswith(".") for m in DOTTED_DATE.finditer(piece))


def _split_sentences(lines: list[str]) -> list[AdPara]:
    """Join prose lines and make one paragraph per sentence, remembering the source breaks."""
    out: list[AdPara] = []
    current: list[str] = []
    for line in lines:
        cuts = sentence_ends(line)
        pieces, start = [], 0
        for m in cuts:
            pieces.append(line[start : m.start()])
            start = m.end()
        pieces.append(line[start:])
        for i, piece in enumerate(pieces):
            piece = piece.strip()
            if not piece:
                continue
            current.append(piece)
            if i < len(pieces) - 1 or _ends_with_stop(piece):
                out.append(AdPara("prose", current))
                current = []
    if current:
        out.append(AdPara("prose", current))
    return out


# -- line breaking -------------------------------------------------------------------------------
@dataclass
class _Break:
    end: int  # line ends before this index
    start: int  # next line starts at this index
    penalty: float
    keep: float = 0.0  # what a line break here costs on top, inside a _KEEP_TOGETHER span; a slide cut ignores it


def wrap_text(text: str, capacity_em: float, source_breaks: set[int] | None = None) -> list[str]:
    """Split one paragraph into lines no wider than capacity_em, choosing natural breaks."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    if estimate_em(text, GIMPO) <= capacity_em:
        return [text]
    nodes = _break_nodes(text, source_breaks or set())
    path = _wrap_path(text, nodes, capacity_em)
    if path is None:
        return [text]
    return [text[nodes[i].start : nodes[k].end].strip() for i, k in zip(path, path[1:])]


def _break_nodes(text: str, source_breaks: set[int]) -> list[_Break]:
    """The places a line may end, with the start and end of the text as the first and last."""
    scored = _scored(text)  # one character for one: the indices stay those of text
    return [_Break(0, 0, 0.0)] + _break_candidates(scored, source_breaks) + [_Break(len(text), len(text), 0.0)]


def _wrap_path(text: str, nodes: list[_Break], capacity_em: float) -> list[int] | None:
    """The cheapest line breaks as node indices, first and last node included (None if there are none).

    A _KEEP_TOGETHER span stays on one line only if that takes no more lines than breaking it: its price is under
    a line's, but enough of them broken in one paragraph would add up to one.
    """
    return _part_path(_measure(text, nodes), nodes, 0, len(nodes) - 1, capacity_em)


_Measured = tuple[list[int], list[int], list[int], list[int]]


def _measure(text: str, nodes: list[_Break]) -> _Measured:
    """What the line breaks of a text are chosen by, measured once: the running widths (see em_prefix), the letters
    and digits before each index, and where the line from each node starts and ends."""
    widths = em_prefix(text, GIMPO)
    letters = list(accumulate((ch.isalnum() for ch in text), initial=0))
    # The line from node i to node k is text[starts[i]:ends[k]], without spaces at either end.
    starts, ends = [], []
    for node in nodes:
        a, b = node.start, node.end
        while a < len(text) and text[a].isspace():
            a += 1
        while b > 0 and text[b - 1].isspace():
            b -= 1
        starts.append(a)
        ends.append(b)
    return widths, letters, starts, ends


class _PartLines:
    """How many lines the part of a text from node a to node b takes, as _part_path would break it, for many parts.

    The parts that start at one node share all but their last line, which alone is priced apart (no price for its
    break, no slack): one search from each first node serves every last node, where a search for each part took
    most of the time it took to cut a long sentence.
    """

    def __init__(self, measured: _Measured, nodes: list[_Break], capacity_em: float) -> None:
        self.measured = measured
        self.capacity_em = capacity_em
        self.penalties = ([nd.penalty for nd in nodes], [nd.penalty + nd.keep for nd in nodes])
        self.kept = list(accumulate((nd.keep > 0 for nd in nodes), initial=0))  # nodes with a keep before each index
        self.searches: dict[tuple[int, bool], tuple[list[float], list[int]]] = {}

    def __call__(self, a: int, b: int) -> int:
        n = self._count(a, b, True)
        if self.kept[b] > self.kept[a + 1]:  # a _KEEP_TOGETHER break inside the part: as _part_path does
            free = self._count(a, b, False)
            if free is not None and (n is None or free < n):
                n = free
        return n or 1  # no way to break it: wrap_text's one line

    def _count(self, a: int, b: int, keep: bool) -> int | None:
        """The lines of _cheapest's path from node a to node b, None if there is none."""
        widths, letters, starts, ends = self.measured
        cost, lines = self._search(a, b, keep)
        cap, end = self.capacity_em, ends[b]
        best, count = float("inf"), None
        for i in range(b - 1, a - 1, -1):  # the last line, as _cheapest prices it
            start = starts[i]
            if cost[i - a] == float("inf") or start >= end:
                continue
            width = (widths[end] - widths[start]) / 100
            if width > cap:
                if i == b - 1 and cost[i - a] + LINE_COST + 10_000 < best:
                    best, count = cost[i - a] + LINE_COST + 10_000, lines[i - a] + 1
                break
            total = cost[i - a] + LINE_COST
            if letters[end] == letters[start]:
                total += 10_000
            if i > a and width < 0.2 * cap:
                total += 5.0
            if total < best:
                best, count = total, lines[i - a] + 1
        return count

    def _search(self, a: int, b: int, keep: bool) -> tuple[list[float], list[int]]:
        """_cheapest from node a, each node before b taken as a line's end before the last: the cost of the cheapest
        breaks up to it and the lines they make, by index from a. Kept and carried on as later parts need it."""
        widths, letters, starts, ends = self.measured
        cost, lines = self.searches.setdefault((a, keep), ([0.0], [0]))
        penalties, cap, inf = self.penalties[keep], self.capacity_em, float("inf")
        for k in range(a + len(cost), b):
            end = ends[k]
            best, count = inf, 0
            for i in range(k - 1, a - 1, -1):
                start = starts[i]
                if cost[i - a] == inf or start >= end:
                    continue
                width = (widths[end] - widths[start]) / 100
                if width > cap:
                    if i == k - 1 and cost[i - a] + LINE_COST + 10_000 < best:
                        best, count = cost[i - a] + LINE_COST + 10_000, lines[i - a] + 1
                    break
                total = cost[i - a] + LINE_COST
                if letters[end] == letters[start]:
                    total += 10_000
                slack = (cap - width) / cap
                total += penalties[k] + SLACK_WEIGHT * slack * slack
                if total < best:
                    best, count = total, lines[i - a] + 1
            cost.append(best)
            lines.append(count)
        return cost, lines


def _part_path(measured: _Measured, nodes: list[_Break], a: int, b: int, capacity_em: float) -> list[int] | None:
    """_wrap_path for the part of the text from node a to node b, as node indices counted from a."""
    widths, letters, starts, ends = measured
    part = nodes[a : b + 1]
    starts, ends = starts[a : b + 1], ends[a : b + 1]
    path = _cheapest(widths, letters, starts, ends, [nd.penalty + nd.keep for nd in part], capacity_em)
    if any(nd.keep for nd in part[1:-1]):  # a line ends at neither end of the part
        free = _cheapest(widths, letters, starts, ends, [nd.penalty for nd in part], capacity_em)
        if free is not None and (path is None or len(free) < len(path)):
            return free
    return path


def _cheapest(widths: list[float], letters: list[int], starts: list[int], ends: list[int], penalties: list[float],
              capacity_em: float) -> list[int] | None:
    """_wrap_path's search: a line from node i to node k is the text from starts[i] to ends[k]."""
    n = len(penalties)
    inf = float("inf")
    best: list[float] = [0.0] + [inf] * (n - 1)
    back = [-1] * n
    for k in range(1, n):
        last = k == n - 1
        b = ends[k]
        for i in range(k - 1, -1, -1):
            a = starts[i]
            if best[i] == inf or a >= b:
                continue
            width = (widths[b] - widths[a]) / 100  # == estimate_em(text[a:b]), without measuring it again
            if width > capacity_em:
                if i == k - 1:  # an unbreakable piece wider than the box
                    cost = best[i] + LINE_COST + 10_000
                    if cost < best[k]:
                        best[k], back[k] = cost, i
                break  # going further left only makes the line longer
            cost = best[i] + LINE_COST
            if letters[b] == letters[a]:
                cost += 10_000  # marks alone ("~", "^^"): worse than any split, as bad as a line too wide
            if not last:
                slack = (capacity_em - width) / capacity_em
                cost += penalties[k] + SLACK_WEIGHT * slack * slack
            elif i > 0 and width < 0.2 * capacity_em:
                cost += 5.0  # avoid a one-word last line
            if cost < best[k]:
                best[k], back[k] = cost, i
    path = [n - 1]
    while path[-1] > 0:
        i = back[path[-1]]
        if i < 0:
            return None
        path.append(i)
    return list(reversed(path))


def _break_candidates(text: str, source_breaks: set[int]) -> list[_Break]:
    protected = _inside(_protected_spans(text), len(text))
    brackets = _inside(_bracket_spans(text), len(text))
    together = _inside([(m.start(), m.end()) for rx in _KEEP_TOGETHER for m in rx.finditer(text)], len(text))
    out: list[_Break] = []
    for m in _BREAKABLE.finditer(text, 1):
        idx, ch = m.start(), m.group()
        # Under the price of a split bracketed phrase (50), and _wrap_path never lets it take one more line; not on top
        # of PROTECTED, whose price stays.
        keep = 40.0 if together[idx] and not protected[idx] else 0.0
        if ch == " ":
            nxt = text[idx + 1 : idx + 2]
            if nxt == "~" and _open_ended(text, idx + 1):
                continue  # "오전 10시 ~": an open-ended time keeps its tilde
            prev_word = text[text.rfind(" ", 0, idx) + 1 : idx]
            pen = _space_penalty(prev_word, nxt)
            if idx in source_breaks:
                pen = min(pen, 0.0)
            tilde = len(prev_word.rstrip("~")) + idx - len(prev_word)  # the tilde run the word ends with, if any
            if tilde < idx and not protected[idx] and _surely_a_range(text, tilde):
                pen += 2 * LINE_COST  # a range tilde may start a line but never ends one: "만 19세 | ~ 만 39세"
            out.append(_Break(idx, idx + 1, pen + _inside_penalty(idx, protected, brackets), keep))
        elif ch in "(<[「『~" and text[idx - 1] not in " (<[" and text[idx - 1 : idx + 1] != "~~":
            if ch == "~" and _open_ended(text, idx):
                continue  # "오전 10시~", "오후 2시~ 진행됩니다": no line holds the tilde alone or starts with it
            pen = 0.5 if ch == "~" else 1.5  # "…오후 2시~" | "(교육관 3층)": before a bracket, after a tilde too
            out.append(_Break(idx, idx, pen + _inside_penalty(idx, protected, brackets), keep))
    return out


def _range_end_after(text: str, at: int) -> bool:
    """Whether the end of a range follows the tilde at index at (see _RANGE_END and _RANGE_UNTIL)."""
    return bool(_RANGE_END.match(text, at) or _RANGE_UNTIL.match(text, at, at + 48))  # four words: a short look ahead


def _open_ended(text: str, at: int) -> bool:
    """Whether the tilde at index at follows a number or a time and nothing after it ends a range: "10시~ 진행됩니다"."""
    if _range_end_after(text, at):
        return False
    end = at
    while end and text[end - 1] == " ":
        end -= 1
    return bool(_OPEN_START.search(text, max(text.rfind(" ", 0, end) + 1, end - 24), end))  # the word before it


def _surely_a_range(text: str, at: int) -> bool:
    """Whether the tilde at index at surely joins the two ends of a range, so that no line should end with it: the end
    of a range follows it ("만 19세 ~ 만 39세"), or it stands apart from a word that is not a time ("초보자 ~ 중급자").
    Stuck to a word with plain words after it, it may be a tone the rules here do not know ("…수련회 출발~ 자세한
    내용은"), and a line may end after it as after any word. text: the text as _scored gives it, tone tildes as "!"."""
    if _range_end_after(text, at):
        return True
    return at > 0 and text[at - 1] == " " and not _open_ended(text, at)


def _space_penalty(prev_word: str, next_char: str) -> float:
    if not prev_word:
        return 4.0
    last = prev_word[-1]
    if last in ".!?。":
        return 4.0 if re.search(r"\d\.$", prev_word) else 0.0  # "12." is part of a date, not a sentence end
    if last == "/":
        return 0.0
    if next_char == "~":
        return 0.5
    if next_char in BRACKET_PAIRS:
        return 1.5  # before a bracketed phrase
    if last in ",·":
        return 1.0
    if last == ":":
        return 3.0
    if last in "-~":
        return 2.0
    core = prev_word.rstrip(")]>\"'")
    if core.endswith(("에서", "로서")):  # after a place ("…본관에서"): less of a pause than a clause ending (~며, ~고)
        return 2.0
    if core.endswith(CONNECTIVE_ENDINGS):
        return 1.5
    if core.endswith("때"):
        return 2.0
    return 4.0


def _protected_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for rx in PROTECTED:
        spans.extend((m.start(), m.end()) for m in rx.finditer(text))
    return spans


def _bracket_spans(text: str) -> list[tuple[int, int]]:
    spans, stack = [], []
    for i, ch in enumerate(text):
        if ch in BRACKET_PAIRS:
            stack.append((ch, i))
        elif stack and ch == BRACKET_PAIRS[stack[-1][0]]:
            _, start = stack.pop()
            spans.append((start, i + 1))
    return spans


def _inside(spans: list[tuple[int, int]], n: int) -> list[int]:
    """For each index of a text n long, how many of the spans hold it strictly inside them."""
    diff = [0] * (n + 1)
    for s, e in spans:
        if e - s > 1:
            diff[s + 1] += 1
            diff[e] -= 1
    return list(accumulate(diff))


def _inside_penalty(pos: int, protected: list[int], brackets: list[int]) -> float:
    """protected, brackets: _inside of the protected spans and the bracketed phrases."""
    # An extra line is better than a split date, time, phone number or amount. Spans nest (a date
    # inside "date + time"), so breaking between a date and its time costs less than inside either.
    return 2 * LINE_COST * protected[pos] + (50.0 if brackets[pos] else 0.0)


def wrap_para(para: AdPara, size: float, qr: bool) -> list[str]:
    cap = ad_body_capacity_em(size, qr)
    if para.kind == "list":
        lines: list[str] = []
        for src in para.lines:
            lines.extend(wrap_text(src, cap))
        return lines
    joined, breaks, pos = [], set(), 0
    for i, src in enumerate(para.lines):
        if i:
            breaks.add(pos)
            pos += 1
        joined.append(src)
        pos += len(src)
    return wrap_text(" ".join(joined), cap, breaks)


# -- titles ----------------------------------------------------------------------------------------
def shorten_title(title: str) -> str:
    """Rule-based shortening; returns the original if nothing fits."""
    candidates = []
    t = title
    t = t.translate(str.maketrans("", "", QUOTES)).strip()
    candidates.append(t)
    for word in ORG_WORDS:
        t = re.sub(rf"(^|\s){word}(\s|$)", " ", t).strip()
        t = re.sub(r"\s+", " ", t)
    candidates.append(t)
    t2 = re.sub(r"\s*(안내|소식|알림)$", "", t).strip()
    candidates.append(t2)
    t3 = re.sub(r"\s*\([^)]*\)", "", t2).strip()
    candidates.append(t3)
    for cand in candidates:
        if cand and ad_title_fits(cand):
            return cand
    return title


# -- slide layout -------------------------------------------------------------------------------------
def _max_lines(size: float) -> int:
    return 5 if size >= 35 else 6


def _fit_group(
    paras: list[AdPara], qr: bool, wrap: Callable[[AdPara, float, bool], list[str]] = wrap_para
) -> tuple[float, list[list[str]]] | None:
    """The largest size at which the paragraphs fit on one slide, with their lines; None if none does.

    A size fits when the lines are few enough and none is wider than the box. If a word can't fit
    on a line at any size (a long URL), the smallest size with few enough lines is used, so it
    overflows least.
    """
    fallback = None
    for size in BODY_SIZES:
        wrapped = [wrap(p, size, qr) for p in paras]
        if sum(len(w) for w in wrapped) > _max_lines(size):
            continue
        cap = ad_body_capacity_em(size, qr)
        if all(estimate_em(line, GIMPO) <= cap for w in wrapped for line in w):
            return size, wrapped
        fallback = (size, wrapped)
    return fallback


def layout_item(item: AdItem, title: str, qr: Attachment | None) -> tuple[list[AdSlideLayout], list[str]]:
    issues: list[str] = []
    paras = item.paras
    if not paras:
        return [AdSlideLayout(title=title, paragraphs=[], item_index=item.index, qr=qr)], [
            f"광고 '{item.title}': 본문이 없어 제목만 넣었습니다."
        ]
    qr_para = _qr_para(paras) if qr else -1
    best = best_grouping(paras, qr_para)
    if best is None:
        # A paragraph too long for one slide even at 32 pt: cut just that paragraph into slide-sized
        # pieces at natural line breaks, then lay everything out as usual.
        paras = split_long_paras(paras, qr_para)
        qr_para = _qr_para(paras) if qr else -1
        best = best_grouping(paras, qr_para)
        issues.append(f"광고 '{item.title}': 문단이 길어 여러 장으로 나눴습니다. 확인해 주세요.")
    if best is None:  # still no fit (an unbreakable run of text): one paragraph per slide, smallest size
        size, per = BODY_SIZES[-1], _max_lines(BODY_SIZES[-1])
        slides = []
        for k, p in enumerate(paras):
            wrapped = wrap_para(p, size, k == qr_para)
            for i in range(0, len(wrapped), per):
                slides.append(AdSlideLayout(title, [wrapped[i : i + per]], size, qr if k == qr_para and i == 0 else None,
                                            item.index))
        issues.append(f"광고 '{item.title}': 본문이 슬라이드에 다 들어가지 않을 수 있습니다. 확인해 주세요.")
        return slides, issues
    slides = [
        AdSlideLayout(title=title, paragraphs=wrapped, size=size, qr=qr if start <= qr_para < end else None,
                      item_index=item.index)
        for start, end, size, wrapped in best
    ]
    for s in slides:
        if s.size < 37:
            issues.append(f"광고 '{item.title}': 본문을 {s.size:g}pt로 줄였습니다.")
    return slides, issues


def split_long_paras(paras: list[AdPara], qr_para: int = -1) -> list[AdPara]:
    """Cut each paragraph that can't fit on one slide into pieces that each fit on a slide at 37 pt.

    A sentence is cut where a reader would pause (see _cut_prose). A list item, or a sentence with
    no workable cut, is cut between its lines as evenly as possible.

    Short paragraphs right before or after a sentence that would take a slide of their own can share one with its
    first or last piece ("- 일시: …" above the sentence). If its pieces leave them no room, the sentence is cut a
    second time leaving room for them (see _room_beside and _cut_prose), and that cut is kept if the whole item then
    takes fewer slides, at no smaller size.
    """
    out: list[AdPara] = []
    shared: list[AdPara] = []
    per = _max_lines(BODY_SIZES[0])
    whole = [_fit_group([p], k == qr_para) is not None for k, p in enumerate(paras)]
    for k, p in enumerate(paras):
        qr = k == qr_para
        if whole[k]:
            out.append(p)
            shared.append(p)
            continue
        pieces, room = None, None
        if p.kind == "prose":
            head, tail = _room_beside(paras, whole, qr_para, k, -1), _room_beside(paras, whole, qr_para, k, 1)
            pieces, room = _cut_prose(p, qr, head, tail)
        if pieces is None:
            lines = wrap_para(p, BODY_SIZES[0], qr)
            count = -(-len(lines) // per)
            step = -(-len(lines) // count)
            pieces = [
                AdPara(p.kind, [" ".join(lines[i : i + step])] if p.kind == "prose" else lines[i : i + step])
                for i in range(0, len(lines), step)
            ]
        out.extend(pieces)
        shared.extend(room or pieces)
    if shared != out:
        now, other = (best_grouping(ps, _qr_para(ps) if qr_para >= 0 else -1) for ps in (out, shared))
        if other is not None and (now is None or (
            len(other) < len(now) and min(g[2] for g in other) >= min(g[2] for g in now)
        )):
            return shared
    return out


def _room_beside(paras: list[AdPara], whole: list[bool], qr_para: int, k: int, step: int) -> tuple[int, int] | None:
    """The lines at 37 pt (at the full width, and beside the QR code) of the fewest paragraphs right before paragraph k
    (step -1) or after it (step 1) that take a slide of their own unless they share one with k's nearest piece: those
    next to it that fit on one slide each, short enough to leave a line of the piece. None if there are none.

    Only the paragraphs between k and the next one to cut are looked at, and none past the one the QR code goes
    beside: there the piece would be measured anew. Packed in their order from the far end, as many lines to a slide
    as it holds, they take the fewest slides they can (best_grouping does not shrink text that fits at 37 pt to save
    a slide), and the last slide, next to k, holds the fewest paragraphs whose leaving saves one: leave any of them
    there, and the rest still take as many slides.
    """
    per = _max_lines(BODY_SIZES[0])
    run = []
    i = k + step
    while 0 <= i < len(paras) and whole[i] and i != qr_para:
        run.append(paras[i])
        i += step
    lines, near = 0, 0  # the lines on the slide being filled, and how many of the paragraphs nearest to k it holds
    for p in reversed(run):  # from the far end
        n = len(wrap_para(p, BODY_SIZES[0], False))
        lines, near = (n, 1) if lines + n > per else (lines + n, near + 1)
    if not run or lines >= per:
        return None
    return lines, sum(len(wrap_para(p, BODY_SIZES[0], True)) for p in run[:near])


def _cut_prose(para: AdPara, qr: bool, head: tuple[int, int] | None = None, tail: tuple[int, int] | None = None
               ) -> tuple[list[AdPara] | None, list[AdPara] | None]:
    """Cut a sentence too long for one slide into pieces of at most five lines at 37 pt, one per slide.

    A slide that ends mid-phrase ("…오후 체육" | "대회와 …") reads worse than one more slide, so each cut
    goes where a reader pauses: the author's own line break, a sentence end, a comma, a connective
    ending (~며, ~고), never inside a date or brackets, even if that takes another slide. An extra
    slide costs what it costs in best_grouping (10); a cut costs 6 × _slide_cut_penalty squared
    (96 mid-phrase, 150 before a bracket or inside a range, 54 after a bracket, 24 after a place (~에서) or
    ~서, 13.5 after ~며, 6 after a comma, 0 at a sentence end); even pieces break ties.

    qr: whether the item's QR code goes beside this paragraph. Once cut, it goes beside one piece only, the one
    _qr_para picks: the first of those that point at it most plainly (see _qr_key). That piece is measured at the
    width beside the code and the others at full width, the width they will have, so a clean cut is not lost to a
    mid-phrase one for lines a piece won't take.

    head, tail: the lines at 37 pt (at the full width, and beside the QR code) of the short paragraphs right before
    and after the sentence that take a slide of their own unless they share the first or the last piece's (see
    _room_beside). If the pieces leave no room for them, the sentence is cut a second time with that slide priced
    like a piece's, so a piece that leaves room for them saves it.

    Returns the pieces (None if no cut works), and the pieces of the second cut (None if there is none).
    """
    per = _max_lines(BODY_SIZES[0])
    lines = [ln for ln in (re.sub(r"\s+", " ", x).strip() for x in para.lines) if ln]
    text = " ".join(lines)
    source_breaks: set[int] = set()
    pos = 0
    for ln in lines[:-1]:
        pos += len(ln)
        source_breaks.add(pos)
        pos += 1
    nodes = _break_nodes(text, source_breaks)
    last = len(nodes) - 1
    scored = _scored(text)  # once: scoring it for every node took longer than the cutting
    cut_pen = [_slide_cut_penalty(scored, node) for node in nodes]
    # after a bracket is a pause to look at, but often mid-phrase ("새가족(등록 6개월 이내) | 여러분은")
    price = [3.0 if _after_bracket(scored, node) and 2.0 < node.penalty <= 4.0 else p for p, node in zip(cut_pen, nodes)]
    # Each piece ends at a line end of the whole sentence's own wrap, or at one of the three best pauses
    # inside one of its lines, both the earliest and the latest three among equals: a line of a long list
    # ("떡, 빵, 귤, …") holds many equal commas, and the cut that saves a slide can be near either end.
    # Every pause would be slower and, over many generated sentences, found no better cut. With a QR code,
    # the sentence is wrapped at both widths a piece can have.
    measured = _measure(text, nodes)
    caps = {beside: ad_body_capacity_em(BODY_SIZES[0], beside) for beside in (False, True)}
    cand_set = {0, last}
    for beside in {False, qr}:
        wrapped = _part_path(measured, nodes, 0, last, caps[beside]) or [0, last]
        cand_set.update(wrapped)
        for i, k in zip(wrapped, wrapped[1:]):
            pauses = [j for j in range(i + 1, k) if cut_pen[j] <= 2.0]
            cand_set.update(sorted(pauses, key=lambda j: (cut_pen[j], j))[:3])
            cand_set.update(sorted(pauses, key=lambda j: (cut_pen[j], -j))[:3])
    cands = sorted(cand_set)

    def piece(a: int, b: int) -> AdPara:
        start, end = nodes[a].start, nodes[b].end
        cuts = [start] + sorted(x for x in source_breaks if start < x < end) + [end]
        return AdPara("prose", [f for f in (text[x:y].strip() for x, y in zip(cuts, cuts[1:])) if f])

    part_lines = {beside: _PartLines(measured, nodes, cap) for beside, cap in caps.items()}

    def counted(a: int, b: int, beside: bool) -> int:
        """The piece's lines at 37 pt, from the sentence's own break nodes: what wrap_para gives, but at the piece's
        ends, where a span the piece cuts (a date, brackets, a range) is still priced whole and a tilde still reads
        as the whole sentence has it. Wrapping each piece afresh took most of the time."""
        widths, _, starts, ends = measured
        if (widths[ends[b]] - widths[starts[a]]) / 100 <= caps[beside]:
            return 1
        return part_lines[beside](a, b)

    def wrapped_afresh(a: int, b: int, beside: bool) -> int:
        return len(wrap_para(piece(a, b), BODY_SIZES[0], beside))

    Room = tuple[tuple[int, int] | None, tuple[int, int] | None]

    def neighbours(a: int, b: int, lines: int, beside: bool, rooms: Room) -> tuple[int, float]:
        """The lines on the slide of the piece from node a to node b, lines its own, with the head or the tail of
        rooms if they share it, and what their own slide costs if they can't: 10, and 0.2 for each line it could
        still hold squared, as a piece's."""
        cost = 0.0
        for room, here in zip(rooms, (a == 0, b == last)):
            if room and here:
                if lines + room[beside] <= per:
                    lines += room[beside]
                else:
                    cost += 10.0 + 0.2 * (per - room[0]) ** 2
        return lines, cost

    keys: dict[tuple[int, int], tuple[int, bool]] = {}

    def key_of(a: int, b: int) -> tuple[int, bool]:
        if (a, b) not in keys:
            keys[(a, b)] = _qr_key(piece(a, b))
        return keys[(a, b)]

    # best[b][state] = (cost, a, state at a): the cheapest pieces up to node b. state is (False, the plainest
    # _qr_key so far) until the piece the QR code goes beside, then (True, that piece's key): the pieces before it
    # must point at the code less plainly and those after it no more plainly, or it would go beside another.
    # Without a code, every piece is after it.
    State = tuple[bool, tuple[int, bool] | None]
    first: State = (not qr, None)

    def cheapest(lines_of: Callable[[int, int, bool], int], rooms: Room) -> list[tuple[int, int, bool]] | None:
        """The cheapest pieces as (a, b, whether the QR code goes beside it), a piece's lines counted by lines_of,
        with the head and the tail of rooms beside the first and the last."""
        best: dict[int, dict[State, tuple[float, int, State]]] = {0: {first: (0.0, -1, first)}}
        for bi in range(1, len(cands)):
            b = cands[bi]
            cut = 6.0 * price[b] ** 2 if b != last else 0.0
            for a in reversed(cands[:bi]):
                if a not in best:
                    continue
                n = lines_of(a, b, False)
                if n > per:
                    break  # starting further back only makes the piece longer, at either width
                key = key_of(a, b) if qr else None
                beside = 0  # its lines beside the code, counted only if it can go there
                for state, (cost, _, _) in best[a].items():
                    placed, plainest = state
                    moves: list[tuple[State, int]] = []
                    if placed:
                        if plainest is None or key >= plainest:
                            moves.append((state, n))
                    else:
                        moves.append(((False, key if plainest is None else min(plainest, key)), n))
                        if plainest is None or key < plainest:
                            beside = beside or lines_of(a, b, True)
                            moves.append(((True, key), beside))
                    for new, lines_here in moves:
                        if lines_here > per:
                            continue
                        on_slide, apart = neighbours(a, b, lines_here, new[0] and not placed, rooms)
                        total = cost + 10.0 + cut + 0.2 * (per - on_slide) ** 2 + apart
                        if total < best.setdefault(b, {}).get(new, (float("inf"), -1, new))[0]:
                            best[b][new] = (total, a, state)
        ends = [state for state in best.get(last, {}) if state[0]]
        if not ends:
            return None
        state = min(ends, key=lambda s: best[last][s][0])
        out = []
        b = last
        while b != 0:
            _, a, before = best[b][state]
            out.append((a, b, state[0] and not before[0]))
            b, state = a, before
        return out[::-1]

    def cut_with(rooms: Room) -> list[tuple[int, int, bool]] | None:
        found = cheapest(counted, rooms)
        # Wrapped afresh, as the slide will be, a piece that reads differently at its ends could take a line more
        # than counted: then count every piece that way.
        if found is not None and any(wrapped_afresh(a, b, beside) > per for a, b, beside in found):
            found = cheapest(wrapped_afresh, rooms)
        return found

    found = cut_with((None, None))
    if found is None:
        return None, None
    plain = [piece(a, b) for a, b, _ in found]
    if all(room is None or wrapped_afresh(a, b, beside) + room[beside] <= per
           for room, (a, b, beside) in zip((head, tail), (found[0], found[-1]))):
        return plain, None  # the first and the last piece leave room for the head and the tail already
    other = cut_with((head, tail))
    return plain, None if other is None else [piece(a, b) for a, b, _ in other]


def _after_bracket(scored: str, node: _Break) -> bool:
    """Whether the break is a space right after a bracketed phrase. scored: the text as _scored gives it."""
    before = scored[: node.end].rstrip()[-1:]
    return node.start != node.end and bool(before) and before in ")]>」』"


def _slide_cut_penalty(scored: str, node: _Break) -> float:
    """What it costs to end a slide at a line break: the break's own penalty, with these exceptions.

    Ending a slide inside a range or before a bracketed phrase ("15일(금)" | "~17일(주일)", "8만원" |
    "(지원금 포함)"), which a line may do, costs more than a cut mid-phrase, so it happens only when nothing
    else fits. Right after a bracketed phrase is a pause ("…주제 강의(외부 강사 초청)" | "오후 조별 활동…"),
    like a comma, unless the space is itself inside brackets or a date. Between two words a line may split but
    a reader takes as one phrase (see _one_phrase) is mid-phrase, and after ~서, which leads into the next verb
    ("오셔서" | "함께해 주세요"), is less of a pause than after ~며 or ~고. scored: the text as _scored gives it.
    """
    before = scored[: node.end].rstrip()[-1:]
    after = scored[node.start :].lstrip()[:1]
    if node.start == node.end or (after and after in "~(<[「『") or (before and before in "~-"):
        return max(node.penalty, 5.0)
    if before and before in ")]>」』" and node.penalty <= 4.0:  # 4.0: a plain space, not inside anything
        return min(node.penalty, 2.0)
    if 0.0 < node.penalty < 4.0:  # a pause by its word, not the author's own line break (0.0)
        word = scored[scored.rfind(" ", 0, node.end) + 1 : node.end]
        stop = scored.find(" ", node.start)
        if _one_phrase(word, scored[node.start :] if stop < 0 else scored[node.start : stop]):
            return 4.0
        if word.rstrip(")]>\"'").endswith("서"):
            return max(node.penalty, 2.0)
    return node.penalty


# ~고 before its auxiliary verb: "모집하고 있으니", "돕고 싶은", "기도하고 계시니", "섬기고 계셨던", "기다리고 계세요",
# "끝나고 나서", "마치고 난 후", "놓치고 말았습니다". Not a new clause after ~고 ("신청하고 회비는", "기도하고 계획을
# 세우며", "기도하고 말씀을 나누며", "마치고 난방은").
_AUXILIARY = re.compile(r"(있|계[시신셔십실셨세심]|싶|나[서면니야]|난(?![가-힣])|났|말[았겠])")
# ~려고 before 하다: "나누려고 합니다", "드리려고 하는데", "모이려고 할 때". Not "…려고 한복을".
_INTEND = re.compile(r"[하합해했]|[한할](?![가-힣])")
# A group acting as subject: "새가족부에서 (정성껏) 준비한", "찬양팀에서", "운영위원회에서", "3교구에서", "임원회에서",
# "학생회에서", "찬양대에서", "중창단에서", "임원단에서", "운영진에서", "소그룹에서", "각 셀에서", "각 목장에서". Not an
# event held somewhere, which is a place: "수련회에서", "음악회에서"; nor a place that ends like a group: "학생회관에서",
# "강단에서", "엑셀에서".
_GROUP_AT = re.compile(
    r"(부|팀|교구|위원회|청년회|학생회|선교회|전도회|임원회|당회|제직회|권사회|교사회|찬양대|성가대|중창단|합창단|찬양단|봉사단"
    r"|선교단|임원단|운영진|임원진|그룹|(?<![가-힣])셀|목장|구역)에서$"
)


def _one_phrase(word: str, nxt: str) -> bool:
    """Whether two words a line may split are one phrase to a reader, so no slide should end between them: ~고 and its
    auxiliary verb ("모집하고" | "있으니", "마치고" | "난 후"), ~려고 and 하다 ("나누려고" | "합니다"), a role and what it
    does ("교사로서" | "섬기실"), a group acting as subject and what it does ("새가족부에서" | "정성껏 준비한"), a place
    and its own verb ("본당에서" | "드리며", "교육관에서" | "모이니", "본당에서" | "있습니다") or the end of its way
    ("본당에서" | "교육관까지"). A place before a clause of its own stays a pause ("…본관에서" | "3개 교구 청년들과 …")."""
    core = word.rstrip(")]>\"'")
    if core.endswith("로서"):
        return True
    if core.endswith("고"):
        return bool(_AUXILIARY.match(nxt) or (core.endswith("려고") and _INTEND.match(nxt)))
    if not core.endswith("에서"):
        return False
    verb = nxt.rstrip(_MARKS)
    return bool(_GROUP_AT.search(core)) or verb.endswith(CONNECTIVE_ENDINGS + ("까지",)) or ends_statement(verb)


def _qr_para(paras: list[AdPara]) -> int:
    """The paragraph whose slide gets the QR code: the first of those that point at it most plainly (see
    _qr_key), else the first."""
    return min(range(len(paras)), key=lambda i: (*_qr_key(paras[i]), i), default=0)


def _qr_rank(para: AdPara) -> int:
    """How plainly a paragraph is the place for the QR code, 0 best: it says where the code is or what to do with it
    ("아래 QR코드로 신청", "QR 찍고"); it gives the code or a link as the way to act, or points at a link ("QR로
    신청", "아래 링크로", "하단 링크"); it names a QR code; it mentions 링크, 신청 or 접수; it only mentions paying by
    QR ("카카오페이 QR로 결제", "QR 찍고 결제"), which is another code, unless it signs up that way ("QR 찍고 결제하시면
    신청 완료", "…참가 확정"); else 5."""
    text = URL.sub(" ", para.text)  # a form link can contain "Qr"
    own = _PAY_QR.sub(" ", text)
    if not _PAID_SIGN_UP.search(text):
        own = _SCAN_PAY.sub(" ", own)
    if _QR_AT.search(text) or _QR_SCAN.search(own):
        return 0
    for rank, rx in enumerate((QR_REF, QR_WORD, QR_HINT), 1):
        if rx.search(own):
            return rank
    return 4 if QR_WORD.search(text) else 5


def _qr_key(para: AdPara) -> tuple[int, bool]:
    """_qr_rank, then whether the paragraph does not ask to sign up (see _SIGN_UP), lower first."""
    return _qr_rank(para), not _mentions(_SIGN_UP, para)


def _mentions(rx: re.Pattern[str], para: AdPara) -> bool:
    """Whether the paragraph's words match, leaving out web addresses (a form link can contain "Qr")."""
    return bool(rx.search(URL.sub(" ", para.text)))


def best_grouping(paras: list[AdPara], qr_para: int = -1) -> list[tuple[int, int, float, list[list[str]]]] | None:
    """Split the paragraphs into slides: (start, end, size, wrapped lines) per slide, or None if one can't fit.

    Each slide holds a run of whole paragraphs. A layout costs 10 per slide, 15 per point the text is
    shrunk, 3 per split between two paragraphs of the same kind, and 0.1 per line of difference between
    the fullest and emptiest slide. The cheapest layout wins, ties going to the one that splits latest
    in the text least. This is a dynamic program over (paragraphs placed, fewest lines, most lines on a
    slide so far), so it takes polynomial time however long the item is.
    """
    n = len(paras)
    wraps: dict[tuple[int, float, bool], list[str]] = {}
    index = {id(p): k for k, p in enumerate(paras)}

    def wrap(para: AdPara, size: float, qr: bool) -> list[str]:
        key = (index[id(para)], size, qr)
        if key not in wraps:
            wraps[key] = wrap_para(para, size, qr)
        return wraps[key]

    def fit(i: int, j: int) -> tuple[float, list[list[str]]] | None:
        return _fit_group(paras[i:j], qr=i <= qr_para < j, wrap=wrap)

    # states[j][(fewest, most)] = (cost, cut mask, previous position, previous key) for paragraphs[:j].
    # Bit i-1 of the mask is a split before paragraph i; among equal costs the smaller mask wins.
    Key = tuple[int, int]
    states: list[dict[Key, tuple[float, int, int, Key]]] = [{} for _ in range(n + 1)]
    states[0][(10**9, -1)] = (0.0, 0, -1, (0, 0))
    fitted: dict[tuple[int, int], tuple[float, list[list[str]]]] = {}
    for i in range(n):
        if not states[i]:
            continue
        for j in range(i + 1, n + 1):
            f = fit(i, j)
            if f is None:
                break  # adding paragraphs never makes a slide fit
            fitted[(i, j)] = f
            size, wrapped = f
            lines = sum(len(w) for w in wrapped)
            step = 10 + 15 * (37.0 - size) + (3 if i > 0 and paras[i - 1].kind == paras[i].kind else 0)
            bit = 1 << (i - 1) if i > 0 else 0
            for key, (cost, mask, _, _) in states[i].items():
                new_key = (min(key[0], lines), max(key[1], lines))
                cand = (cost + step, mask | bit, i, key)
                cur = states[j].get(new_key)
                if cur is None or (round(cand[0], 6), cand[1]) < (round(cur[0], 6), cur[1]):
                    states[j][new_key] = cand
    if not states[n]:
        return None
    end_key = min(states[n], key=lambda k: (round(states[n][k][0] + 0.1 * (k[1] - k[0]), 6), states[n][k][1]))
    groups = []
    j, key = n, end_key
    while j > 0:
        _, _, i, prev = states[j][key]
        groups.append((i, j, *fitted[(i, j)]))
        j, key = i, prev
    return groups[::-1]


# -- images: QR codes and full-screen images --------------------------------------------------------
# Caption words that say what a picture is but not whose it is.
_GENERIC_CAPTION = re.compile(
    r"(QR|QRcode|code|큐알|코드|이미지|사진|포스터|웹자보|자보|배너|신청|접수|링크|안내|파일|첨부|png|jpe?g|gif|webp)",
    re.IGNORECASE,
)
_GENERIC_SUFFIX = re.compile(r"(신청|접수|안내|링크|포스터|이미지|사진|코드|큐알|용|의|QR)$", re.IGNORECASE)


@dataclass
class _Pic:
    """A downloaded picture on the 광고 card: what it is, and the words its caption (or else its file name)
    names an item by."""

    att: Attachment
    kind: str  # "qr", "picture", or "square": a square that neither its caption nor its pixels place
    keys: list[str]
    n: int = 0  # its place among the card's pictures, from 1
    same_name: bool = False  # another picture on the card has the same file name ("image.png")

    @property
    def ref(self) -> str:
        return f"'{self.att.name}'" + (f" (카드의 {self.n}번째 이미지)" if self.same_name else "")

    @property
    def unsaid(self) -> bool:
        """Neither its caption nor its file name says it is a QR code or a link ("qr.png", "QRcode_수련회.png",
        "신청 링크.png"): only its pixels or shape do."""
        return not _SAYS_QR.search(self.att.caption) and not _SAYS_QR.search(Path(self.att.name).stem)

    @property
    def maybe_poster(self) -> bool:
        """A square, or a picture only its pixels call a QR code and that has no caption: a sign-up card with a big
        code on it is a poster too. A captioned one stays a QR code."""
        return self.kind == "square" or (self.kind == "qr" and self.unsaid and not self.att.caption.strip())

    def label(self, what: str = "") -> str:
        what = what or {"qr": "QR 이미지", "square": "정사각형 이미지"}.get(self.kind, "이미지")
        caption = self.att.caption.strip()
        if not caption:
            return f"캡션 없는 {what} {self.ref}"
        where = f"카드의 {self.n}번째 이미지, " if self.same_name else ""
        return f"{what} '{self.att.name}' ({where}캡션: '{caption}')"


def _keywords(caption: str) -> list[str]:
    """The words of a caption that can name an item: "수련회QR" → ["수련회"], "겨울수련회 신청" → ["겨울수련회"]."""
    out: list[str] = []
    for word in re.findall(r"[0-9]+|[A-Za-z]+|[가-힣]+", caption):
        while len(word) > 2 and _GENERIC_SUFFIX.search(word) and not _GENERIC_CAPTION.fullmatch(word):
            word = _GENERIC_SUFFIX.sub("", word)
        if len(word) >= 2 and not _GENERIC_CAPTION.fullmatch(word) and word not in out:
            out.append(word)
    return out


def _name_words(name: str) -> str:
    """The Korean words of a file name, which can say what and whose a picture is when it has no caption:
    "수련회_QR.png" → "수련회 QR", "qrcode_수련회.png" → "qrcode 수련회". Not "IMG_2026.png" or
    "KakaoTalk_20261201.jpg"."""
    return " ".join(_NAME_WORD.findall(_MADE_WORDS.sub(" ", Path(name).stem)))


_NAME_WORD = re.compile(r"[가-힣]+(?:\s*QR(?:code|코드)?)?|(?<![A-Za-z])QR(?:code|코드)?(?![A-Za-z])", re.IGNORECASE)
# A caption or file name that says the picture is a QR code, or a link, which is shown as one ("신청 링크.png").
_SAYS_QR = re.compile(rf"{QR_PATTERN}|링크|(?<![A-Za-z])URL(?![A-Za-z])|(구글|네이버)\s*폼", re.IGNORECASE)


# How or when a file was made, not what it shows: "화면 캡처 2026-12-01 151522", "스크린샷 2026-12-01 오후 3.15.22",
# "제목 없는 디자인 (1).png". The short ones only as whole words, as they begin others: "오후예배" names an item.
_MADE_WORDS = re.compile(
    r"화면\s*캡[처쳐]|캡[처쳐]|스크린\s*샷|다운로드|제목\s*없(음|는\s*디자인)|(?<![가-힣])(오전|오후|무제)(?![가-힣])"
)
# A file name that calls the picture a poster ("성탄 포스터.png"): more than a QR code its pixels show, since a
# sign-up poster often carries a big one. Not 이미지, 사진 or 캡처: a QR code is saved under those names too.
_POSTER_NAME = re.compile(r"포스터|자보|전단|배너|홍보물")
_NUMBER = re.compile(r"\d+")


def _names_a_word(key: str, title: str) -> bool:
    """Whether a file name's word names a word of the title: it begins one, spaces between its letters allowed
    ("수련회" and "겨울수련회" in '겨울 수련회'), or it is three letters or more inside one ("수련회" in
    '겨울수련회'). Not "가족" in '새가족 환영': two letters inside a word are often part of another word."""
    if len(key) >= 3 and any(key in word for word in title.split()):
        return True
    return bool(re.search(r"(?:^|(?<=\s))" + r"\s*".join(map(re.escape, key)), title))


def _match(pic: _Pic, title: str) -> tuple[int, float]:
    """How well a caption names an item: the letters of its words found in the title, then the share of the
    title they cover ("성탄 축제" names '성탄 축제' better than '성탄 축제 봉사자 모집'). A number counts as one
    letter, and only as a whole number of the title: many titles carry the year ('2027 찬양팀 모집'). The share
    is of the whole title, year and all, so a year does not make the rest of a title count for more."""
    t = title.replace(" ", "")
    numbers = _NUMBER.findall(title)
    score = sum(1 if w.isdigit() else len(w) for w in pic.keys if (w in numbers if w.isdigit() else w in t))
    return score, round(score / len(t), 4) if t else 0.0


def _own_words(caption: str, titles: tuple[str, ...] = ()) -> str:
    """A caption's words that can say what the picture is: a QR code's own picture as "QR" ("QR 이미지"), and
    without the words of an item's title, which say whose it is, not what ("가족사진 공모전")."""
    words = QR_PICTURE.sub(" QR ", caption)
    if titles:
        joined = [t.replace(" ", "") for t in titles]

        def whose(m: re.Match[str]) -> str:
            w = m.group(0)
            return " " if any(w in t or (len(w) > 2 and w[:-1] in t) for t in joined) else w

        words = re.sub(r"[가-힣]+|[A-Za-z]+", whose, words)
    return words


def _caption_kind(caption: str, titles: tuple[str, ...] = ()) -> str | None:
    """What a caption's own words say the picture is: "수련회 신청 QR" a QR code, "성탄 포스터" a picture."""
    words = _own_words(caption, titles)
    qr, picture = bool(QR_WORD.search(words)), bool(PICTURE_NOUN.search(words))
    return "qr" if qr and not picture else "picture" if picture and not qr else None


def image_kind(im: Attachment, base_dir: Path | None = None, titles: tuple[str, ...] = ()) -> str:
    """"qr", "picture" or "square": by the caption's words; else by a QR code's finder patterns in the pixels
    (a file named "캡처.PNG" or "가족사진 공모전.png" can be a QR code), unless the file name calls it a poster;
    else, without a caption, by the file name's words; else by the pixels (a poster's colour) or the shape (a
    wide or tall picture is a poster; a square could be either). titles: the card's item titles, whose words say
    whose it is, not what."""
    said = _caption_kind(im.caption, titles)
    if said:
        return said
    named = "" if im.caption.strip() else _own_words(_name_words(im.name), titles)
    seen = _pixels(im, base_dir)
    if seen == "qr" and not (_POSTER_NAME.search(named) and not QR_WORD.search(named)):
        return "qr"
    kind = _caption_kind(named)
    if kind:
        return kind
    if not im.is_square:
        return "picture"
    return seen or "square"


def _pixels(im: Attachment, base_dir: Path | None) -> str | None:
    if base_dir is None or not im.path:
        return None
    root = Path(base_dir).resolve()
    path = (root / im.path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return picture_kind(path)


def _title_groups(items: list[AdItem]) -> list[list[AdItem]]:
    """Items in order, with an item whose title repeats the one before it (a deliberate split) grouped."""
    groups: list[list[AdItem]] = []
    for it in items:
        if groups and groups[-1][0].title == it.title:
            groups[-1].append(it)
        else:
            groups.append([it])
    return groups


def _says(rx: re.Pattern[str], item: AdItem) -> bool:
    return any(_mentions(rx, p) for p in item.paras)


def _points_at_qr(item: AdItem) -> bool:
    """Its text points at a QR code ("아래 QR코드로 신청해 주세요"), not only at paying by one ("카카오페이 QR로
    결제 가능"): that is another code, which it only names (see _qr_rank)."""
    return any(_qr_rank(p) <= 1 for p in item.paras)


def _asks_for_qr(item: AdItem) -> bool:
    """A note asks for its QR code, or its text points at it."""
    return item.qr_request or _points_at_qr(item)


def _says_qr(item: AdItem) -> bool:
    return _says(QR_WORD, item)


def _says_signup(item: AdItem) -> bool:
    return _says(QR_HINT, item)


# How strongly an item wants a QR code: a note asking for it or text pointing at it, then text naming one
# ("입장 QR코드"), then text mentioning a link or sign-up.
_QR_WANTS = (_asks_for_qr, _says_qr, _says_signup)


def _most_wanting(groups: list[list[AdItem]], asked: frozenset[str] = frozenset()) -> tuple[int, list[list[AdItem]]]:
    """The groups that want a QR code most, and how strongly (an index into _QR_WANTS). A group titled as in
    asked is the text part of an item whose picture part asked for its QR code: it asks for it."""
    for tier, wants in enumerate(_QR_WANTS):
        found = [g for g in groups if any(wants(it) for it in g) or (tier == 0 and g[0].title in asked)]
        if found:
            return tier, found
    return len(_QR_WANTS), []


def _qr_target(group: list[AdItem]) -> AdItem:
    """The part of a split item that gets the QR code: the one whose text says where the code is or what to do
    with it ("아래 QR코드로", "QR 찍고") and whose note asks for it, else one of the two, then by its text (see
    _qr_key). A note outranks the code given as the way to act ("QR로 신청") and paying by QR ("카카오페이 QR로
    결제"), which is about another code."""

    def rank(it: AdItem) -> tuple[bool, bool, bool, int, bool, int]:
        r, other = min((_qr_key(p) for p in it.paras), default=(5, True))
        return not (r == 0 and it.qr_request), r != 0, not it.qr_request, r, other, it.index

    return min(group, key=rank)


_Pairs = tuple[list[tuple[_Pic, int]], list[tuple[_Pic, list[int]]], set[int]]


def _match_pairs(cands: list[tuple[tuple, _Pic, int]]) -> _Pairs:
    """Pictures matched to targets, best match first, each picture and target used once. A picture whose
    best match is shared by two free targets is a tie: it is left out unless later matches leave one free.
    Also the pictures (by id) that went to one of two targets their caption names by the same letters, only
    because it covers more of that title ("수련회" for '겨울 수련회' over '청년부 수련회 신청'): a guess."""
    cands = sorted(cands, key=lambda c: c[0], reverse=True)  # stable: earlier pictures and targets first
    done: set[int] = set()
    used: set[int] = set()
    pairs: list[tuple[_Pic, int]] = []
    ties: list[tuple[_Pic, list[int]]] = []
    guessed: set[int] = set()
    for key, pic, target in cands:
        if id(pic) in done or target in used:
            continue
        done.add(id(pic))
        rivals = [t for k, p, t in cands if p is pic and k == key and t not in used]
        if len(rivals) > 1:
            ties.append((pic, rivals))
            continue
        pairs.append((pic, target))
        used.add(target)
        if key[1] < 1 and any(p is pic and k[0] == key[0] and t not in used for k, p, t in cands):
            guessed.add(id(pic))
    still = []
    for pic, targets in ties:
        free = [t for t in targets if t not in used]
        if len(free) == 1:
            pairs.append((pic, free[0]))
            used.add(free[0])
        else:
            still.append((pic, free or targets))
    return pairs, still, guessed


def assign_images(
    items: list[AdItem], images: list[Attachment], base_dir: Path | None = None
) -> tuple[dict[int, Attachment], dict[int, Attachment], list[str]]:
    """Which QR code goes on which text slide, and which picture fills which "이미지 띄워주세요" item.

    Each picture is a QR code, a picture (poster, photo), or an undecided square (see image_kind). Its
    caption names the item it belongs to; without a caption, the words of its file name that name a word of
    a title (see _names_a_word).
    1. Pictures and squares whose caption names an image item go to it, best match first; a square whose
       caption names a text item better is that item's QR code instead. The parts of a split image item show
       theirs in card order.
    2. Pictures whose caption names no item go, in order, to the image items still without one. An uncaptioned
       picture only the pixels call a QR code (a sign-up card with a big code on it) goes to the image item
       still without one that its file name names best, if no part of that item asks for or names a QR code
       and it names no item that does as well, said so; not if that item has a text part to show the code on
       and the card has an unnamed square to spare: the square is likelier its poster, and the picture goes on
       that text part after step 4 (said so if its file name names another item as well), unless a code whose
       caption names the item (step 3), or whose caption or file name says it is a QR code (step 4), went there
       first. Squares are to spare beyond one for each other image item still without a picture (step 5), and
       one for each other item that asks for, points at or names a QR code that no QR code on the card names,
       where the QR codes that name no item do not go round (step 4). If the picture does not end on that text
       part, or the item gets no square, the steps are taken again with that picture as its poster.
    3. QR codes (and squares) whose caption names an item go on its text slide, best match first; an image
       item still without a picture is shown as text and can take one. An image item named as well is a rival,
       but not the picture part of the same item: its text part shows its QR code. A square that neither its
       caption nor its file name calls a QR code, on an item that wants none, is said so: it may be a photo.
       An image item still without a picture that would take a code shows an unnamed square to spare as its
       picture instead (see square_for); its text part, if any, takes the code, else the code is left over.
    4. A QR code without a caption goes to the one item that wants one most (see _QR_WANTS); a square, or an
       uncaptioned picture only the pixels call a QR code, goes there too unless only sign-up words want it
       while an image item is left that step 5 can give it to, one picture each. QR codes go first, and the
       squares still to come count against those image items, so a square is the one kept back; and, as in
       step 3, an image item about to take a code shows a square to spare instead. The text part of an item
       whose picture part asked for its QR code asks for it too; that of an item whose sign-up card is held
       back (step 2) takes only a code whose caption or file name says it is one.
    5. A square nobody took, or an uncaptioned picture only the pixels call a QR code and nothing names, is
       the picture of an image item still without one, in card order, said so; not that QR code while an item
       asked for its own or said not to show it, which it likely is. If there are more of them than such
       items, the squares are the ones shown.
    An item whose note says not to show its QR code ("QR은 안 띄워도 돼요") gets none, in any of its parts,
    and a QR code that names it best is not moved to another item. A QR code an image item asked for, and no
    caption gives it, is kept for it unless a text item points at one. A tie is reported, not guessed, and so
    is a caption that only names one item better because it covers more of its title, every picture left
    over and every item left without.
    """
    titles = tuple(it.title for it in items)
    names = [im.name for im in images]

    def keys_of(im: Attachment) -> list[str]:
        # A file name's words are a caption only where they name a word of a title: not "스크린샷", "구글폼",
        # nor "가족" ("가족사진.png") in '새가족 환영'.
        return _keywords(im.caption) or [k for k in _keywords(_name_words(im.name))
                                         if any(_names_a_word(k, t) for t in titles)]

    pics = [
        _Pic(im, image_kind(im, base_dir, titles), keys_of(im), n, names.count(im.name) > 1)
        for n, im in enumerate(images, 1)
        if im.status == "downloaded"
    ]
    given: frozenset[int] = frozenset()  # items step 2 gives their sign-up card, not holding it back for a square
    while True:
        qr_by_item, img_by_item, issues, lost = _assign_images(items, pics, given)
        if not lost:
            return qr_by_item, img_by_item, issues
        given |= lost


def _assign_images(
    items: list[AdItem], pics: list[_Pic], given: frozenset[int]
) -> tuple[dict[int, Attachment], dict[int, Attachment], list[str], frozenset[int]]:
    """The steps of assign_images, and the items step 2 held a sign-up card back from that did not end with the
    card on their text part and a square as their picture. given: the items step 2 gives their card regardless."""
    issues: list[str] = []
    titles = tuple(it.title for it in items)
    left = list(pics)
    pic_of = {id(p.att): p for p in left}
    qr_by_item: dict[int, Attachment] = {}
    img_by_item: dict[int, Attachment] = {}
    image_items = [it for it in items if it.image_request]
    no_qr = {it.title for it in items if it.no_qr}  # "QR은 안 띄워도 돼요" in any part covers the whole item
    text_groups = _title_groups([it for it in items if not it.image_request and it.title not in no_qr])
    by_index = {it.index: it for it in items}
    undecided: dict[int, tuple[_Pic, list[str], str]] = {}  # id(picture) -> the titles it could be for, and as what
    tied_items: set[int] = set()

    def take(pic: _Pic) -> Attachment:
        left.remove(pic)
        return pic.att

    def names_any(pic: _Pic) -> bool:
        return any(_match(pic, it.title)[0] > 0 for it in items)

    def names_best(pic: _Pic, title: str) -> bool:
        m = _match(pic, title)
        return m[0] > 0 and m >= max(_match(pic, t) for t in titles)

    def asking() -> list[AdItem]:
        # image items shown as their picture that asked for their QR code too ("포스터랑 QR 같이 띄워 주세요"),
        # with no text part of their own to show it and no QR code whose caption names them best
        text_titles = {it.title for it in items if it.index not in img_by_item}
        return [it for it in image_items if it.index in img_by_item and it.qr_request and it.title not in text_titles
                and not any(p.keys and p.kind != "picture" and names_best(p, it.title) for p in left)]

    # 1. pictures for image items, by caption (the parts of a split image item take theirs in card order)
    part = {it.index: [i.title for i in image_items[:k]].count(it.title) for k, it in enumerate(image_items)}
    cands = []
    for pic in left:
        if pic.kind == "qr" or not pic.keys:
            continue
        for_text = max((_match(pic, g[0].title) for g in text_groups), default=(0, 0.0))
        for it in image_items:
            m = _match(pic, it.title)
            if m[0] > 0 and not (pic.kind == "square" and for_text[0] > m[0]):
                cands.append(((*m, pic.kind == "picture", not pic.att.is_square, -part[it.index]), pic, it.index))
    pairs, ties, _ = _match_pairs(cands)  # the parts of a split item have the same letters: not guesses
    for pic, index in pairs:
        img_by_item[index] = take(pic)
    for title in {by_index[i].title for i in img_by_item}:  # taken poster first, shown in card order
        parts = [it.index for it in image_items if it.title == title and it.index in img_by_item]
        img_by_item.update(zip(parts, sorted((img_by_item[i] for i in parts), key=lambda a: pic_of[id(a)].n)))
    for pic, indexes in ties:
        undecided[id(pic)] = (pic, [by_index[i].title for i in indexes], "")
        tied_items.update(indexes)

    # 2. pictures whose caption names no item, for image items still without one
    lacking = [it for it in image_items if it.index not in img_by_item and it.index not in tied_items]
    loose = [p for p in left if p.kind == "picture" and id(p) not in undecided and not names_any(p)]
    sure = len(lacking) == 1 and len(loose) == 1 and not loose[0].keys
    for it, pic in zip(lacking, loose):
        img_by_item[it.index] = take(pic)
        if not sure:
            issues.append(f"{pic.label()} 를 '{it.title}' 의 화면 이미지로 넣었습니다. 맞는지 확인해 주세요.")
    # an uncaptioned picture only the pixels call a QR code (a sign-up card with a big code on it), its file name
    # naming best an image item still without one that asks for or names no QR code, and as well only items that
    # do not: its picture, said so. Sign-up words alone ("신청은 …까지 받습니다") do not make it a QR code.
    def wants_qr(title: str) -> bool:
        return any(_asks_for_qr(it) or _says_qr(it) for it in items if it.title == title)

    def square_to_spare(it: AdItem, pic: _Pic) -> bool:
        # More unnamed squares than others want: one each for the other image items still without a picture (step
        # 5), and for the other items that ask for, point at or name a QR code that no QR code on the card names
        # (step 4), but the QR codes that name no item go to those first.
        squares = [q for q in left if q.kind == "square" and not q.keys]
        needing = [x for x in image_items if x.title != it.title and x.index not in img_by_item
                   and x.index not in tied_items]
        asked = {x.title for x in image_items if x.index in img_by_item and x.qr_request}
        texts = [x for x in items if not x.image_request and x.title != it.title and x.title not in no_qr]
        unserved = [g for g in _title_groups(texts)
                    if (g[0].title in asked or any(w(x) for w in _QR_WANTS[:2] for x in g))
                    and not any(q.keys and q.kind != "picture" and q is not pic and _match(q, g[0].title)[0] > 0
                                for q in left)]
        bare = [q for q in left if q.kind == "qr" and not q.keys]
        return len(squares) > len(needing) + max(0, len(unserved) - len(bare))

    held: list[tuple[_Pic, AdItem]] = []  # sign-up cards held back for a square, and their items
    for pic in [p for p in left if p.maybe_poster and p.kind == "qr" and p.keys]:
        it = max((it for it in image_items if it.index not in img_by_item and it.index not in tied_items),
                 key=lambda it: _match(pic, it.title), default=None)
        if it is None or it.title in no_qr or wants_qr(it.title):
            continue
        m = _match(pic, it.title)[0]
        others = [(_match(pic, t)[0], t) for t in {x.title for x in items} - {it.title}]
        if not (m > 0 and all(n < m or (n == m and not wants_qr(t)) for n, t in others)):
            continue
        # an item with a text part of its own shows the code there (after step 4), and an unnamed square on the
        # card, likelier its poster than a QR code, is its picture (step 5), if one is to spare
        if it.index not in given and any(x.title == it.title and not x.image_request for x in items) and (
                square_to_spare(it, pic)):
            held.append((pic, it))
            continue
        img_by_item[it.index] = take(pic)
        issues.append(f"{pic.label('QR 코드가 든 이미지')} 를 '{it.title}' 의 화면 이미지로 넣었습니다. "
                      "맞는지 확인해 주세요.")

    # 3. QR codes by caption, for text slides (an image item without its picture is shown as text)
    groups = _title_groups([it for it in items if it.index not in img_by_item and it.title not in no_qr])
    no_qr_groups = _title_groups([it for it in items if it.title in no_qr])
    shown = [it for it in image_items if it.index in img_by_item]

    def asked_titles() -> frozenset[str]:
        # items whose picture part is shown and asked for the QR code too: their text part asks for it
        return frozenset(it.title for it in image_items if it.index in img_by_item and it.qr_request)

    def free(group: list[AdItem]) -> bool:
        return not any(it.index in qr_by_item for it in group)

    def wants(group: list[AdItem]) -> bool:
        return group[0].title in asked_titles() or any(w(it) for w in _QR_WANTS for it in group)

    def pictureless() -> list[AdItem]:
        # image items step 5 can still give a picture: none yet, no QR code shown instead, not tied
        return [it for it in image_items
                if it.index not in img_by_item and it.index not in qr_by_item and it.index not in tied_items]

    def show(pic: _Pic, it: AdItem) -> None:
        img_by_item[it.index] = take(pic)
        what = "정사각형 이미지" if pic.kind == "square" else "QR 코드가 든 이미지"
        issues.append(f"{pic.label(what)} 를 '{it.title}' 의 화면 이미지로 넣었습니다. 맞는지 확인해 주세요.")

    def square_for(target: AdItem, pic: _Pic) -> _Pic | None:
        # An image item about to be shown as text with pic as its code asked for a picture: an unnamed square on
        # the card is likelier that picture than pic is, unless the other image items still without one need
        # every such square (one each, as in step 5). That square, the first on the card (pic itself if it is
        # one), or None.
        if target not in pictureless():
            return None
        squares = [p for p in left if p.kind == "square" and not p.keys and id(p) not in undecided]
        if len([p for p in squares if p is not pic]) < len(pictureless()):
            return None
        return squares[0]

    cands = []
    held_cards = {id(pic) for pic, _ in held}  # placed after step 4, on their own item only
    for pic in left:
        if pic.kind in ("qr", "square") and pic.keys and id(pic) not in undecided and id(pic) not in held_cards:
            sink = max((_match(pic, g[0].title) for g in no_qr_groups), default=(0, 0.0))
            for n, group in enumerate(groups):
                m = _match(pic, group[0].title)
                rival = max((_match(pic, it.title) for it in shown if it.title != group[0].title), default=(0, 0.0))
                if m[0] > 0 and not (sink[0] > 0 and sink >= m) and (wants(group) or rival < m):
                    cands.append(((*m, pic.kind == "qr"), pic, n))
    pairs, ties, guessed = _match_pairs(cands)
    for pic, n in pairs:
        group = groups[n]
        target = _qr_target(group)
        square = square_for(target, pic)
        if square is not None:
            show(square, target)
            group = [it for it in group if it.index not in img_by_item]
            if not group:
                continue  # reported as the code of an item shown as its picture
            target = _qr_target(group)
        qr_by_item[target.index] = take(pic)
        # a square nothing calls a QR code, for an item that wants none: maybe a photo of the item
        if id(pic) in guessed or (pic.kind == "square" and pic.unsaid and not wants(groups[n])):
            issues.append(f"{pic.label('QR 이미지')} 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
    for pic, ns in ties:
        undecided[id(pic)] = (pic, [groups[n][0].title for n in ns], "QR 이미지")

    # 4. QR codes without a caption to go by: the item that wants one most. QR codes go before squares: a square
    # is likelier a poster, so it is the one kept back for step 5, or shown in place of a code (see square_for).
    unnamed = sorted((p for p in left if p.kind in ("qr", "square") and not p.keys and id(p) not in undecided),
                     key=lambda p: p.kind != "qr")

    def poster_like(pic: _Pic) -> bool:
        # step 5 may show it as a picture; not a QR code only the pixels saw while an item asked for its own or
        # said not to show it: likely that one
        return pic.maybe_poster and (pic.kind == "square" or not (asking() or no_qr))

    kept: list[_Pic] = []  # pictures kept back for step 5
    held_titles = {it.title for _, it in held}
    for k, pic in enumerate(unnamed):
        while pic in left:  # again when the item it was going to shows a square instead
            asked = asking()
            # the text part of an item whose card is held back takes only a code that says it is one, before the card
            parts = ([it for it in g if it.index not in img_by_item] for g in groups
                     if free(g) and not (pic.unsaid and g[0].title in held_titles))
            tier, wanting = _most_wanting([g for g in parts if g], asked_titles())
            if asked and tier > 0:
                break  # credited to that item below
            # wanted by no item, or only by sign-up words while an image item is left for it: maybe its poster, one
            # picture each, the squares still to come before a QR code
            later = sum(p.kind == "square" for p in unnamed[k + 1:] if p in left) if pic.kind == "qr" else 0
            room = len(pictureless()) - sum(p in left for p in kept) - later
            if poster_like(pic) and (not wanting or (tier == len(_QR_WANTS) - 1 and room > 0)):
                kept.append(pic)
                break  # see step 5
            if len(wanting) == 1:
                target = _qr_target(wanting[0])
                square = square_for(target, pic)
                if square is not None:
                    show(square, target)
                    continue
                qr_by_item[target.index] = take(pic)
                if pic.kind != "qr" or tier > 0 or len(unnamed) > 1 or _keywords(_name_words(pic.att.name)):
                    issues.append(f"{pic.label('QR 이미지')} 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
            elif wanting:
                undecided[id(pic)] = (pic, [g[0].title for g in wanting], "QR 이미지")
            break

    # the cards held back in step 2: on their own item's text part, if no code that names the item (step 3) or says it
    # is a QR code (step 4) went there first; said so if the file name names another item by as many letters
    for pic, it in held:
        group = [x for x in items if x.title == it.title]
        if pic in left and free(group):
            target = _qr_target([x for x in group if not x.image_request])
            qr_by_item[target.index] = take(pic)
            if any(_match(pic, t)[0] == _match(pic, it.title)[0] for t in titles if t != it.title):
                issues.append(f"{pic.label('QR 이미지')} 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")

    # 5. pictures nobody took that may be a poster: the picture of an image item still without one, in card order.
    # If there are more than such items, the squares are the ones shown: likelier posters than a QR code.
    still = pictureless()
    posters = [p for p in left if not p.keys and id(p) not in undecided and poster_like(p)]
    chosen = {id(p) for p in sorted(posters, key=lambda p: p.kind != "square")[:len(still)]}
    for pic, it in zip([p for p in posters if id(p) in chosen], still):
        show(pic, it)

    # what is left over, and what is missing
    credited: set[int] = set()  # image items a leftover QR code seems to belong to
    all_groups = _title_groups([it for it in items if it.index not in img_by_item])
    shown = [it for it in image_items if it.index in img_by_item]
    asked = asking()
    for pic in list(left):
        if id(pic) in undecided:
            _, could_be, what = undecided[id(pic)]
            titles_said = ", ".join(f"'{t}'" for t in could_be)
            issues.append(f"{pic.label(what)} 를 어느 광고에 넣을지 정하지 못했습니다 ({titles_said} 중 하나로 보입니다). "
                          "직접 넣어 주세요.")
            continue
        if pic.kind == "picture":
            issues.append(f"광고 카드의 {pic.label()} 는 어떤 항목에도 쓰이지 않았습니다.")
            continue
        # a square nothing calls a QR code is as likely a poster: not called a QR code here
        what = "" if pic.kind == "square" and pic.unsaid else "QR 이미지"
        best_group = max(all_groups, key=lambda g: _match(pic, g[0].title), default=None)
        group_match = _match(pic, best_group[0].title) if best_group else (0, 0.0)
        best_shown = max(shown, key=lambda it: _match(pic, it.title), default=None)
        shown_match = _match(pic, best_shown.title) if best_shown else (0, 0.0)
        if group_match[0] > 0 and group_match >= shown_match and best_group[0].title in no_qr:
            issues.append(f"{pic.label(what)} 는 '{best_group[0].title}' 의 것으로 보이지만, QR 코드는 띄우지 "
                          "않아도 된다는 메모가 있어 넣지 않았습니다.")
        elif group_match[0] > 0 and group_match >= shown_match and not free(best_group):
            other = next(qr_by_item[it.index] for it in best_group if it.index in qr_by_item)
            issues.append(f"{pic.label(what)} 는 '{best_group[0].title}' 의 것으로 보이지만, 그 광고에는 이미 "
                          f"{pic_of[id(other)].ref} 를 넣어서 넣지 못했습니다. 필요하면 직접 넣어 주세요.")
        elif shown_match[0] > 0 or (not pic.keys and len(asked) == 1):
            owner = best_shown if shown_match[0] > 0 else asked[0]
            credited.add(owner.index)
            issues.append(f"QR 이미지 {pic.ref} 는 이미지로 띄우는 '{owner.title}' 항목의 것으로 보여 넣지 "
                          "않았습니다. 필요하면 직접 넣어 주세요.")
        else:
            issues.append(f"{pic.label(what)} 에 맞는 광고를 찾지 못해 넣지 않았습니다.")
    texts_with_qr = {by_index[i].title for i in qr_by_item}
    # pictures with no caption or file name to say what or whose they are, taken for QR codes: perhaps the poster
    shown_ids = {id(a) for a in img_by_item.values()}
    unseen = [p for p in pic_of.values() if p.kind != "picture" and not p.keys and p.unsaid
              and not p.att.caption.strip() and id(p.att) not in shown_ids]
    for it in image_items:
        # the QR code on its own text slide, else on the text part of the same item
        own_qr = [qr_by_item[i] for i in sorted(qr_by_item, key=lambda i: i != it.index)
                  if by_index[i].title == it.title]
        if it.index in img_by_item:
            if it.qr_request and it.index not in credited and it.title not in texts_with_qr:
                issues.append(f"광고 '{it.title}': QR 코드도 띄워 달라고 했지만 QR 이미지가 없습니다.")
        elif it.index in tied_items:
            issues.append(f"광고 '{it.title}': 띄울 이미지를 정하지 못했습니다. 카드의 이미지를 확인해 주세요.")
        elif own_qr and pic_of[id(own_qr[0])].unsaid:
            issues.append(f"광고 '{it.title}': 띄울 이미지를 찾지 못해 {pic_of[id(own_qr[0])].ref} 를 QR "
                          "코드로 보고 글 슬라이드에 넣었습니다. 포스터라면 직접 바꿔 주세요.")
        elif it.index in qr_by_item:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다.")
        elif unseen:
            issues.append(f"광고 '{it.title}': 띄울 이미지를 찾지 못했습니다. 캡션 없는 "
                          f"{', '.join(p.ref for p in unseen)} 는 QR 코드로 보았습니다.")
        else:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다.")
    undecided_titles = {t for _, could_be, _ in undecided.values() for t in could_be}
    for group in all_groups:
        if not free(group) or group[0].title in undecided_titles or group[0].title in no_qr:
            continue
        title = group[0].title
        if any(it.qr_request for it in group):
            issues.append(f"광고 '{title}': QR 코드를 띄워 달라고 했지만 QR 이미지가 없습니다.")
        elif any(_points_at_qr(it) for it in group):
            issues.append(f"광고 '{title}': 본문이 QR 코드를 가리키지만 QR 이미지가 없습니다.")
        elif any(_says_qr(it) for it in group):
            issues.append(f"광고 '{title}': 본문에 QR 코드 이야기가 있습니다. 화면에 QR 코드가 필요하면 직접 넣어 주세요.")
    # an item step 2 held its card back from that did not end with the card on its text part and a square as its
    # picture: it gets the card (see assign_images)
    lost = frozenset(it.index for pic, it in held if pic in left or it.index not in img_by_item
                     or pic_of[id(img_by_item[it.index])].kind != "square")
    return qr_by_item, img_by_item, issues, lost


# -- entry point -------------------------------------------------------------------------------------------
def build_ads(
    code_text: str,
    images: list[Attachment],
    ai_shortener: Callable[[str, float], str | None] | None = None,
    base_dir: Path | None = None,
) -> AdsResult:
    """The 광고 slides for a card. base_dir is the run directory the images' paths are relative to; with it,
    a picture whose caption doesn't say what it is is looked at (QR code or poster)."""
    result = AdsResult()
    items, stray = parse_ads(code_text)
    result.items = items
    if stray:
        result.issues.append("● 앞의 문장은 광고 항목이 아니어서 뺐습니다: " + " / ".join(stray)[:200])
    if not items:
        result.issues.append("광고 항목(●)이 하나도 없습니다.")
        return result
    qr_by_item, img_by_item, img_issues = assign_images(items, images, base_dir)
    for item in items:
        result.issues.extend(item.note_issues)
        if item.index not in img_by_item:  # shown as its picture: its text is not on the slide
            result.issues.extend(item.text_issues)
    result.issues.extend(img_issues)
    titles: dict[str, str] = {}
    for item in items:
        if item.notes:
            result.notes.append(f"'{item.title}': " + " / ".join(f"'{n}'" for n in item.notes))
        if item.image_request:
            image = img_by_item.get(item.index)
            if image is not None:
                result.slides.append(AdImageLayout(title=item.title, image=image, item_index=item.index))
                continue
        title = titles.get(item.title) or _fit_title(item.title, ai_shortener, result)
        titles[item.title] = title
        qr = qr_by_item.get(item.index)
        slides, issues = layout_item(item, title, qr)
        result.slides.extend(slides)
        result.issues.extend(issues)
        if qr is not None:
            result.qr_used.append((item.title, qr.name))
    return result


def _fit_title(title: str, ai_shortener, result: AdsResult) -> str:
    if ad_title_fits(title):
        return title
    short = shorten_title(title)
    if short == title and ai_shortener is not None:
        try:
            candidate = ai_shortener(title, ad_title_capacity_em())
        except Exception:  # noqa: BLE001 - AI is optional here
            candidate = None
        if candidate and ad_title_fits(candidate):
            short = candidate
    if short != title:
        result.shortened_titles.append((title, short))
        return short
    result.issues.append(f"광고 제목 '{title}' 이 한 줄에 들어가지 않을 수 있습니다. 직접 줄여 주세요.")
    return title


__all__ = [
    "AdImageLayout",
    "AdItem",
    "AdPara",
    "AdSlideLayout",
    "AdsResult",
    "assign_images",
    "build_ads",
    "image_kind",
    "display_request",
    "is_image_request",
    "layout_item",
    "parse_ads",
    "shorten_title",
    "split_long_paras",
    "strip_notes",
    "wrap_text",
]
