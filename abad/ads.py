"""광고 card → slide layouts. Deterministic, except that a title too long for its line may be passed
to an optional shortener (the AI) when the rules here can't shorten it.

* Items start with ●. Details start with "-", "*" or "1.". Other lines continue the item.
* Notes to the people running the slides are taken out of the text and followed:
  "첨부한 이미지 띄워주세요" (and variants) turns the item into a full-screen image slide, and
  "QR코드 화면에 띄워 주세요" puts the item's QR code on its text slide.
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
from typing import Callable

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
_QR_WORD = r"(?<![A-Za-z])QR(?=code|[^A-Za-z]|$)|큐알"  # "QR코드", "QR code", "QRcode", "큐알"
QR_WORD = re.compile(_QR_WORD, re.IGNORECASE)
QR_HINT = re.compile(rf"{_QR_WORD}|링크|신청|접수", re.IGNORECASE)
URL = re.compile(r"(https?://|www\.)\S+|[\w.-]+\.(com|net|org|kr|gle|ly|me|io|co|page|link)(/\S*)?", re.IGNORECASE)

# -- notes to the people running the slides ------------------------------------------------------------
# "첨부한 이미지 띄워주세요", "(이미지를 띄워주세요)", "포스터 화면에 띄워 주시기 바랍니다": show the item as its
# picture. "QR코드 화면에 띄워 주세요": put its QR code on its text slide. A note is a bracketed aside or a
# sentence of its own, and only the note is removed: "1월 10일까지 신청해 주세요. (QR코드 띄워 주세요)" keeps
# the sign-up. Only 띄우다 asked of someone counts, so these stay on the slide: "포토존 사진을 보여주시면 …",
# "화면에 띄워 주시는 QR코드로 신청해 주세요", "인증 사진을 찍어 단체방에 띄워 주세요", "다음 주에 띄워 드립니다".
PICTURE_NOUN = re.compile(r"이미지|사진|포스터|웹\s*자보|자보|배너|홍보물|전단|카드\s*뉴스|그림|썸네일", re.IGNORECASE)
ATTACHMENT_NOUN = re.compile(r"첨부|파일")  # "첨부 파일 띄워주세요": the item's picture
_DISPLAY_STEM = re.compile(r"띄[워어우]")
# "띄워 주세요", "띄워주시길 바랍니다", "띄워 줄래요?", "띄워 줄 수 있나요", "띄워줬으면", "띄워 놓아 주세요".
# The word after 띄워 and the word after that are captured for _is_request.
DISPLAY_VERB = re.compile(r"띄[워어우](?:\s*(?:놓아|놔|두어|둬))?\s*(주\S*|줘\S*|줬\S*|줄\S*|준\S*)(?:\s+(\S+))?")
# "띄워서 광고해 주세요", "띄우고 광고는 생략해 주세요", "띄우기 부탁드립니다", "띄워 부탁드립니다".
DISPLAY_THEN_ASK = re.compile(
    r"띄(?:워서|우고|우기)(?=[\s.,!?]|$).*?(주세요|주시기|주십시오|주실|부탁|바랍니다)|띄[워어]\s*(?:부탁|요청)"
)
# "띄워 주시는/주신/주는/줄 …" describes the noun after it ("화면에 띄워 주시는 수련회 안내를 보시고 …"), unless
# that noun is 수/것 on its own ("띄워 줄 수 있나요", "띄워 주시는 것이 좋겠습니다"). "띄워 줄 거예요" only says so.
_ADNOMINAL = re.compile(r"주시?(는|던)|주신|주실|준|줄")
_MODAL_NOUN = re.compile(r"(수|것|줄)(이|가|을|를|도|은|는|만)?[.,!?~…]*")
# Places a picture can be sent other than the screen. "단체방에 띄워 주세요" and "휴대폰에 QR코드를 띄워 주세요"
# speak to the congregation. Only the place just before 띄워 counts: "밴드 모집 포스터 띄워 주세요" asks for it.
ELSEWHERE = re.compile(
    r"단톡|카톡|카카오|톡방|단체방|공지방|대화방|채팅|SNS|인스타|페이스북|페북|유튜브|게시판|밴드|홈페이지|블로그|카페"
    r"|휴대폰|핸드폰|스마트폰|폰|모바일|문자|메일",
    re.IGNORECASE,
)
SCREEN_WORD = re.compile(r"화면|스크린|모니터|프로젝터|슬라이드|자막|PPT|피피티", re.IGNORECASE)
# A word ending like this ties the 에 before it to its own verb: "단톡방에 올린 포스터 띄워 주세요".
_VERB_ADNOMINAL = re.compile(r"(린|낸|된|던|한|든|쓴|찍은|받은|만든|붙인|넣은)$")
_QR_PICTURE = re.compile(rf"({_QR_WORD})\s*(코드)?\s*(이미지|사진|그림|파일)", re.IGNORECASE)  # the QR code itself
_QR_ALONGSIDE = re.compile(
    rf"({_QR_WORD})\S*?\s*(와|과|랑|이랑|하고|및|[,/&])|(와|과|랑|이랑|하고|및|[,/&])\s*({_QR_WORD})", re.IGNORECASE
)
# "포스터 첨부했습니다", "이미지 첨부해 드립니다", "QR 보내 드렸습니다": said to the operators alongside a display
# note. "사진은 행사 후에 올려 드립니다" is a promise to the congregation and stays.
_ATTACHMENT_NOTE = re.compile(r"(첨부\S*(\s+드\S*)?|(올렸|보냈)\S*|(올려|보내)\s*드렸\S*)$")
_BRACKETED = re.compile(r"[(（\[]([^()（）\[\]]*)[)）\]]")
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")
ORG_WORDS = ("수원성교회", "청년공동체", "청년교구", "청년부", "아바드")
QUOTES = "'\"‘’“”「」『』"

# Spans that should not be split across lines.
_WEEKDAY = r"(\s*\([^)]{1,4}\))?"
_DATE = (
    r"((\d{4}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일"  # 2026년 12월 20일
    r"|\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-20
    r"|(\d{4}\s*\.\s*)?\d{1,2}\s*\.\s*\d{1,2}\s*\.?"  # 2026. 12. 20.  12.20
    r"|(\d{4}/)?\d{1,2}/\d{1,2})"  # 12/20
    + _WEEKDAY
)
DOTTED_DATE = re.compile(r"(\d{4}\s*\.\s*)?\d{1,2}\s*\.\s*\d{1,2}\s*\.?")
_TIME = r"((오전|오후|아침|낮|저녁|밤|새벽)\s*)?\d{1,2}\s*(:\s*\d{2}|시(\s*\d{1,2}\s*분|\s*반)?)"
PROTECTED = [
    re.compile(rf"{_DATE}(\s+{_TIME})?"),  # a date with its time: keep together if possible
    re.compile(_DATE),  # never split the date itself, e.g. 1월 15일(화), 2026. 12. 20.(주일)
    re.compile(rf"~\s*\d{{1,2}}\s*일{_WEEKDAY}"),  # the end of a range such as 15일(금)~17일(주일)
    re.compile(r"\d{1,2}\s*일\s*\([^)]{1,4}\)"),  # a day with its weekday: 15일(수)부터 17일(금)까지
    re.compile(r"\d+\s*박\s*\d+\s*일"),  # 2박 3일
    re.compile(_TIME),
    re.compile(r"\d{2,3}-\d{3,4}-\d{4}"),  # phone numbers
    re.compile(r"\d[\d,.]*(\s*[만천백억](\s*\d[\d,.]*)?)*\s*(원|명|개|회|팀|분|초|시간|주|%)"),  # 3만 원, 1만 5천 원
]
# A source line that ends one of these is a finished statement: "…환영합니다", "…해 주세요", "…있다".
_FINAL_ENDING = re.compile(r"(니다|[습입됩합십]니까|(?<![보마바])다|(?<![필중주수])요|죠|시오)$")
_TRAILING_MARKS = re.compile(r"[\s.!?…)\]}>\"'”’」』\u2600-\u27bf\U0001f300-\U0001faff]+$")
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
    paras: list[AdPara] = field(default_factory=list)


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


# -- parsing -----------------------------------------------------------------------------------
def parse_ads(code_text: str) -> tuple[list[AdItem], list[str]]:
    items: list[AdItem] = []
    stray: list[str] = []
    current: AdItem | None = None
    for raw in code_text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("●"):
            title, kinds = _title_notes(_clean_title(stripped.lstrip("●").strip()))
            current = AdItem(index=len(items), title=title, image_request="image" in kinds, qr_request="qr" in kinds)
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
    """The line without its notes to the people running the slides, and what they ask to show.

    The kinds are "image" (show the item as its picture) and "qr" (put its QR code on its text slide).
    A line with no note comes back unchanged. context is the line before it: a bare "띄워 주세요" on a line
    of its own shows what that line names ("포스터 첨부했습니다" / "띄워 주세요").
    """
    if not _DISPLAY_STEM.search(line):
        return line, set()
    kinds: set[str] = set()
    outside = _BRACKETED.sub(" ", line)

    def aside(m: re.Match[str]) -> str:
        found = _note_kinds(m.group(1), (outside, context))
        kinds.update(found)
        return " " if found else m.group(0)

    sentences = _note_sentences(_BRACKETED.sub(aside, line))
    kept = []
    for k, sentence in enumerate(sentences):
        found = _note_kinds(sentence, (*sentences[max(k - 1, 0) : k], *sentences[k + 1 : k + 2], context))
        kinds.update(found)
        if not found:
            kept.append(sentence)
    if not kinds:
        return line, kinds
    return re.sub(r"\s+", " ", " ".join(x for x in kept if not _is_attachment_note(x))).strip(), kinds


def display_request(line: str) -> str:
    """"image" if the line holds a note asking to show the item's picture, else "qr" if one asks for its
    QR code, else ""."""
    kinds = strip_notes(line)[1]
    return "image" if "image" in kinds else "qr" if "qr" in kinds else ""


def is_image_request(line: str) -> bool:
    return display_request(line) == "image"


def _note_kinds(text: str, neighbours: tuple[str, ...] = ()) -> set[str]:
    """What one sentence or aside asks the operators to show: {"image"}, {"qr"}, both, or nothing.

    A request that names nothing to show ("띄워 주세요", "화면에 띄워 주세요") shows what the first of its
    neighbours names, else (when it says where) the item's picture. One with an object of its own
    ("풍선을 하늘에 띄워 주세요") is not a note.
    """
    words = URL.sub(" ", text)
    verb_at = _display_at(words)
    if verb_at < 0:
        return set()
    found = _noun_kinds(words)
    if not found and not re.search(r"\S[을를](?=\s|$)", words[:verb_at]):
        found = next((k for k in (_noun_kinds(URL.sub(" ", x)) for x in neighbours) if k), set())
        if not found and SCREEN_WORD.search(words[:verb_at]):
            found = {"image"}
    return found


def _noun_kinds(words: str) -> set[str]:
    """What the words name to show: a picture ("포스터", "첨부 이미지"), a QR code, or both."""
    qr = bool(QR_WORD.search(words))
    rest = _QR_PICTURE.sub(" QR ", words)  # "QR 이미지" is the QR code, not a poster
    if PICTURE_NOUN.search(rest):
        return {"image", "qr"} if qr and _QR_ALONGSIDE.search(rest) else {"image"}
    if qr:
        return {"qr"}
    return {"image"} if ATTACHMENT_NOUN.search(rest) else set()


def _display_at(words: str) -> int:
    """Where the first 띄우다 that asks to show something on the screen starts, or -1."""
    return next(
        (m.start() for m in _DISPLAY_STEM.finditer(words)
         if _is_request(words[m.start() :]) and not _shown_elsewhere(words, m.start())),
        -1,
    )


def _is_request(tail: str) -> bool:
    """Whether the 띄우다 at the start of tail asks someone to show something."""
    verb = DISPLAY_VERB.match(tail)
    if verb:
        word = verb.group(1).rstrip(".,!?~…)]}」』'\"")
        return not _ADNOMINAL.fullmatch(word) or bool(_MODAL_NOUN.fullmatch(verb.group(2) or "-"))
    return bool(DISPLAY_THEN_ASK.match(tail))


def _shown_elsewhere(words: str, verb_at: int) -> bool:
    """Whether the words just before 띄워 send the picture somewhere other than the screen ("단체방에 …")."""
    for word in reversed(words[:verb_at].split()[-3:]):
        place = re.match(r"(.+?)(에다가|에다|에)$", word)
        if place:
            return bool(ELSEWHERE.search(place.group(1))) and not SCREEN_WORD.search(place.group(1))
        if _VERB_ADNOMINAL.search(word):
            return False  # "단톡방에 올린 포스터 띄워 주세요": that 에 goes with 올린
    return False


def _note_sentences(text: str) -> list[str]:
    """A line cut into sentences: after . ! ? (not inside 2026. 12. 20.) and after a word that ends a statement."""
    cuts = {m.start() for m in _sentence_ends(text)}
    cuts.update(m.end() for m in re.finditer(r"\S+(?=\s)", text) if ends_statement(m.group()))
    out, start = [], 0
    for cut in sorted(cuts) + [len(text)]:
        piece = text[start:cut].strip()
        if piece:
            out.append(piece)
        start = cut
    return out


def _is_attachment_note(sentence: str) -> bool:
    """"포스터 첨부했습니다", "QR 파일 첨부해 드립니다": a word to the operators about the attachment."""
    core = _TRAILING_MARKS.sub("", sentence)
    return bool(
        _ATTACHMENT_NOTE.search(core)
        and ends_statement(core)
        and (PICTURE_NOUN.search(core) or QR_WORD.search(core) or "파일" in core)
    )


def _title_notes(title: str) -> tuple[str, set[str]]:
    """A ● title without a note written after it: "성경 읽기표 (이미지를 띄워주세요)", "성탄 발표회 - 포스터 띄워주세요"."""
    if not _DISPLAY_STEM.search(title):
        return title, set()
    kinds: set[str] = set()
    outside = _BRACKETED.sub(" ", title)

    def aside(m: re.Match[str]) -> str:
        found = _note_kinds(m.group(1), (outside,))
        kinds.update(found)
        return " " if found else m.group(0)

    rest = _BRACKETED.sub(aside, title).strip()
    while True:  # the last part after a dash, slash or colon, then the one before it, and so on
        tail = re.fullmatch(r"(.+)(?:\s+[-–—/|]\s+|\s*[:：]\s+)(.+)", rest)
        if not tail or not (found := _note_kinds(tail.group(2), (tail.group(1),))):
            break
        kinds.update(found)
        rest = tail.group(1).strip()
    rest = _clean_title(rest)
    return (rest, kinds) if rest else (title, set())


def _build_paras(item: AdItem) -> None:
    kept: list[str] = []
    context = item.title
    for line in item.body_lines:
        text, kinds = strip_notes(line, context)
        item.image_request |= "image" in kinds
        item.qr_request |= "qr" in kinds
        context = line if line.strip() else context
        if kinds and not text.strip():
            continue  # the whole line was a note
        kept.append(text)
    if item.image_request or item.qr_request:  # "포스터 첨부했습니다" on its own line goes with the note
        kept = [line for line in (_without_attachment_notes(x) for x in kept) if line is not None]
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


def _without_attachment_notes(line: str) -> str | None:
    """The line without sentences about the attachment; None if nothing is left. Blank lines stay."""
    if not line.strip():
        return line
    sentences = _note_sentences(line)
    rest = [x for x in sentences if not _is_attachment_note(x)]
    if len(rest) == len(sentences):
        return line
    return " ".join(rest) or None


def _continues_list(prev: str, line: str) -> bool:
    return line[0] in "(~※→)" or prev.rstrip().endswith(("~", ",", "/", "·", "-", "→"))


def ends_statement(line: str) -> bool:
    """Whether a source line finishes a statement, so the next line starts a new paragraph.

    Announcements often leave out the final period ("…준비 바랍니다", "…해 주세요"). A line that stops
    mid-sentence ("…공영주차장(시청, 도서관)을", "…가지고 오실 때") carries on into the next one.
    """
    core = _TRAILING_MARKS.sub("", line)
    if not core or core.endswith((",", "~", "/", "·", "-", ":")):
        return False
    return bool(_FINAL_ENDING.search(core))


def is_heading(line: str) -> bool:
    """A short label on a line of its own, such as "참여 방법"."""
    words = line.split()
    if not 1 <= len(words) <= 3 or len(line) > 16 or re.search(r"[.,:;~/·\-→(]$", line):
        return False
    last = words[-1]
    return not last.endswith(_OPEN_ENDINGS) and not _TIME_WORDS.search(last) and not ends_statement(line)


def _sentence_ends(line: str) -> list[re.Match[str]]:
    """Where a sentence ends inside a line: after . ! ? and a space, but not inside 2026. 12. 20."""
    dates = [(m.start(), m.end()) for m in DOTTED_DATE.finditer(line)]
    return [m for m in SENTENCE_END.finditer(line) if not any(s <= m.start() - 1 < e for s, e in dates)]


def _ends_with_stop(piece: str) -> bool:
    if not re.search(r"[.!?。]$", piece):
        return False
    return not any(m.end() == len(piece) and piece.endswith(".") for m in DOTTED_DATE.finditer(piece))


def _split_sentences(lines: list[str]) -> list[AdPara]:
    """Join prose lines and make one paragraph per sentence, remembering the source breaks."""
    out: list[AdPara] = []
    current: list[str] = []
    for line in lines:
        cuts = _sentence_ends(line)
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
    return [_Break(0, 0, 0.0)] + _break_candidates(text, source_breaks) + [_Break(len(text), len(text), 0.0)]


def _wrap_path(text: str, nodes: list[_Break], capacity_em: float) -> list[int] | None:
    """The cheapest line breaks as node indices, first and last node included (None if there are none)."""
    n = len(nodes)
    widths = em_prefix(text, GIMPO)
    best: list[tuple[float, int]] = [(0.0, -1)] + [(float("inf"), -1)] * (n - 1)
    for k in range(1, n):
        last = k == n - 1
        for i in range(k - 1, -1, -1):
            if best[i][0] == float("inf"):
                continue
            a, b = nodes[i].start, nodes[k].end  # the line is text[a:b] without spaces at either end
            while a < b and text[a].isspace():
                a += 1
            while b > a and text[b - 1].isspace():
                b -= 1
            if a == b:
                continue
            width = (widths[b] - widths[a]) / 100  # == estimate_em(text[a:b]), without measuring it again
            if width > capacity_em:
                if i == k - 1:  # an unbreakable piece wider than the box
                    cost = best[i][0] + LINE_COST + 10_000
                    if cost < best[k][0]:
                        best[k] = (cost, i)
                break  # going further left only makes the line longer
            cost = best[i][0] + LINE_COST
            if not last:
                slack = (capacity_em - width) / capacity_em
                cost += nodes[k].penalty + SLACK_WEIGHT * slack * slack
            elif i > 0 and width < 0.2 * capacity_em:
                cost += 5.0  # avoid a one-word last line
            if cost < best[k][0]:
                best[k] = (cost, i)
    path = [n - 1]
    while path[-1] > 0:
        i = best[path[-1]][1]
        if i < 0:
            return None
        path.append(i)
    return list(reversed(path))


def _break_candidates(text: str, source_breaks: set[int]) -> list[_Break]:
    protected = _protected_spans(text)
    brackets = _bracket_spans(text)
    out: list[_Break] = []
    for idx, ch in enumerate(text):
        if idx == 0:
            continue
        if ch == " ":
            prev_word = text[text.rfind(" ", 0, idx) + 1 : idx]
            nxt = text[idx + 1 : idx + 2]
            pen = _space_penalty(prev_word, nxt)
            if idx in source_breaks:
                pen = min(pen, 0.0)
            out.append(_Break(idx, idx + 1, pen + _inside_penalty(idx, protected, brackets)))
        elif ch in "(<[「『~" and text[idx - 1] not in " (<[":
            pen = 0.5 if ch == "~" else 1.5
            out.append(_Break(idx, idx, pen + _inside_penalty(idx, protected, brackets)))
    return out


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
    if any(core.endswith(e) for e in CONNECTIVE_ENDINGS):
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


def _inside_penalty(pos: int, protected: list[tuple[int, int]], brackets: list[tuple[int, int]]) -> float:
    pen = 0.0
    # An extra line is better than a split date, time, phone number or amount. Spans nest (a date
    # inside "date + time"), so breaking between a date and its time costs less than inside either.
    pen += 2 * LINE_COST * sum(1 for s, e in protected if s < pos < e)
    if any(s < pos < e for s, e in brackets):
        pen += 50.0
    return pen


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
    """
    out: list[AdPara] = []
    per = _max_lines(BODY_SIZES[0])
    for k, p in enumerate(paras):
        qr = k == qr_para
        if _fit_group([p], qr) is not None:
            out.append(p)
            continue
        pieces = _cut_prose(p, qr) if p.kind == "prose" else None
        if pieces is None:
            lines = wrap_para(p, BODY_SIZES[0], qr)
            count = -(-len(lines) // per)
            step = -(-len(lines) // count)
            pieces = [
                AdPara(p.kind, [" ".join(lines[i : i + step])] if p.kind == "prose" else lines[i : i + step])
                for i in range(0, len(lines), step)
            ]
        out.extend(pieces)
    return out


def _cut_prose(para: AdPara, qr: bool) -> list[AdPara] | None:
    """Cut a sentence too long for one slide into pieces of at most five lines at 37 pt, one per slide.

    A slide that ends mid-phrase ("…오후 체육" | "대회와 …") reads worse than one more slide, so each cut
    goes where a reader pauses: the author's own line break, a sentence end, a comma, a connective
    ending (~며, ~고), never inside a date or brackets, even if that takes another slide. An extra
    slide costs what it costs in best_grouping (10); a cut costs 6 × _slide_cut_penalty squared
    (about 96 mid-phrase, 13.5 after ~며, 6 after a comma, 0 at a sentence end); even pieces break ties.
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
    cut_pen = [_slide_cut_penalty(text, node) for node in nodes]
    wrapped = _wrap_path(text, nodes, ad_body_capacity_em(BODY_SIZES[0], qr)) or [0, last]
    # Each piece ends at a line end of the whole sentence's own wrap, or at one of the three best pauses
    # inside one of its lines. More would only slow a long list ("떡, 빵, 귤, …") without a better cut.
    cand_set = {0, last, *wrapped}
    for i, k in zip(wrapped, wrapped[1:]):
        pauses = sorted((cut_pen[j], j) for j in range(i + 1, k) if cut_pen[j] <= 2.0)
        cand_set.update(j for _, j in pauses[:3])
    cands = sorted(cand_set)

    def piece(a: int, b: int) -> AdPara:
        start, end = nodes[a].start, nodes[b].end
        cuts = [start] + sorted(x for x in source_breaks if start < x < end) + [end]
        return AdPara("prose", [f for f in (text[x:y].strip() for x, y in zip(cuts, cuts[1:])) if f])

    best: dict[int, tuple[float, int]] = {0: (0.0, -1)}
    for bi in range(1, len(cands)):
        b = cands[bi]
        for a in reversed(cands[:bi]):
            if a not in best:
                continue
            n = len(wrap_para(piece(a, b), BODY_SIZES[0], qr))
            if n > per:
                break  # starting further back only makes the piece longer
            cut = 6.0 * cut_pen[b] ** 2 if b != last else 0.0
            cost = best[a][0] + 10.0 + cut + 0.2 * (per - n) ** 2
            if cost < best.get(b, (float("inf"), -1))[0]:
                best[b] = (cost, a)
    if last not in best:
        return None
    path = [last]
    while path[-1] != 0:
        path.append(best[path[-1]][1])
    path.reverse()
    return [piece(a, b) for a, b in zip(path, path[1:])]


def _slide_cut_penalty(text: str, node: _Break) -> float:
    """What it costs to end a slide at a line break: the break's own penalty, except that a slide never
    ends inside a range or before a bracketed phrase ("15일(금)" | "~17일(주일)", "8만원" | "(지원금 포함)"),
    which a line may do."""
    before = text[: node.end].rstrip()[-1:]
    after = text[node.start :].lstrip()[:1]
    if node.start == node.end or (after and after in "~(<[「『") or (before and before in "~-"):
        return max(node.penalty, 4.0)
    return node.penalty


def _qr_para(paras: list[AdPara]) -> int:
    """The paragraph whose slide gets the QR code: the first one that mentions it, else the first."""
    return next((i for i, p in enumerate(paras) if _mentions(QR_HINT, p)), 0)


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
def _keywords(caption: str) -> list[str]:
    words = re.findall(r"[0-9A-Za-z가-힣]+", caption)
    return [w for w in words if len(w) >= 2 and w not in ("QR", "qr", "코드", "이미지", "사진")]


def _match_score(caption: str, title: str) -> int:
    t = title.replace(" ", "")
    return sum(len(w) for w in _keywords(caption) if w in t)


def _title_groups(items: list[AdItem]) -> list[list[AdItem]]:
    """Text items in order, with an item whose title repeats the one before it (a deliberate split) grouped."""
    groups: list[list[AdItem]] = []
    for it in items:
        if groups and groups[-1][0].title == it.title:
            groups[-1].append(it)
        else:
            groups.append([it])
    return groups


def _says(rx: re.Pattern[str], item: AdItem) -> bool:
    return any(_mentions(rx, p) for p in item.paras)


def _asks_for_qr(item: AdItem) -> bool:
    return item.qr_request


def _says_qr(item: AdItem) -> bool:
    return _says(QR_WORD, item)


def _says_signup(item: AdItem) -> bool:
    return _says(QR_HINT, item)


# How strongly an item wants a QR code: a note asking for it, then its text naming one ("QR코드로 신청"),
# then its text mentioning a link or sign-up.
_QR_WANTS = (_asks_for_qr, _says_qr, _says_signup)


def _wants_qr(item: AdItem) -> bool:
    return any(wants(item) for wants in _QR_WANTS)


def _qr_target(group: list[AdItem]) -> AdItem:
    """The part of a split item that gets the QR code: the one whose text names it, else the one with the
    note asking for it, else one that mentions 링크 or 신청, else the first."""
    for wants in (_says_qr, _asks_for_qr, _says_signup):
        found = next((it for it in group if wants(it)), None)
        if found is not None:
            return found
    return group[0]


def assign_images(items: list[AdItem], images: list[Attachment]) -> tuple[dict[int, Attachment], dict[int, Attachment], list[str]]:
    """Which QR code goes with which text item, and which picture with which "이미지 띄워주세요" item.

    1. An image item takes the picture whose caption names it, whatever its shape (posters can be square),
       unless the picture is a square whose caption names a text item better (a QR code for it).
    2. A captioned square is a QR code for the item its caption names.
    3. An image item still without a picture takes the next wide one, uncaptioned first.
    4. An uncaptioned square goes to the one item that wants a QR code most (see _QR_WANTS), or, when no
       item wants one, to an image item still without a picture. Anything left over is reported.
    """
    issues: list[str] = []
    remaining = [im for im in images if im.status == "downloaded"]
    qr_by_item: dict[int, Attachment] = {}
    img_by_item: dict[int, Attachment] = {}
    groups = _title_groups([it for it in items if not it.image_request])
    image_items = [it for it in items if it.image_request]

    def take(im: Attachment) -> Attachment:
        remaining.remove(im)
        return im

    def has_qr(group: list[AdItem]) -> bool:
        return any(it.index in qr_by_item for it in group)

    def best_group(im: Attachment) -> tuple[int, list[AdItem] | None]:
        """The text item the caption names best, with its score; ties go to the earlier item."""
        scored = [(_match_score(im.caption, g[0].title), -n, g) for n, g in enumerate(groups) if not has_qr(g)]
        best = max(scored, key=lambda x: x[:2], default=None)
        return (best[0], best[2]) if best is not None and best[0] > 0 else (0, None)

    def meant_for_text(im: Attachment, score: int) -> bool:
        """Whether a square whose caption scores `score` for an image item is rather a text item's QR code."""
        text_score, group = best_group(im)
        return group is not None and (text_score > score or (text_score == score and any(map(_wants_qr, group))))

    for it in image_items:
        scored = []
        for n, im in enumerate(remaining):
            score = _match_score(im.caption, it.title)
            if score > 0 and not (im.is_square and meant_for_text(im, score)):
                scored.append((score, not im.is_square, -n, im))
        best = max(scored, key=lambda x: x[:3], default=None)
        if best is not None:
            img_by_item[it.index] = take(best[3])
    for im in [im for im in remaining if im.is_square and im.caption]:
        _, group = best_group(im)
        if group is not None:
            qr_by_item[_qr_target(group).index] = take(im)
    for it in image_items:
        if it.index in img_by_item:
            continue
        wide = [im for im in remaining if not im.is_square]
        pick = next((im for im in wide if not im.caption), wide[0] if wide else None)
        if pick is not None:
            img_by_item[it.index] = take(pick)
    undecided: dict[str, list[list[AdItem]]] = {}
    for im in [im for im in remaining if im.is_square and not im.caption]:
        open_groups = [g for g in groups if not has_qr(g)]
        wanting = next((w for w in ([g for g in open_groups if any(map(wants, g))] for wants in _QR_WANTS) if w), [])
        if len(wanting) == 1:
            target = _qr_target(wanting[0])
            qr_by_item[target.index] = take(im)
            issues.append(f"캡션 없는 QR 이미지 '{im.name}' 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
            continue
        if wanting:
            undecided[im.name] = wanting
            continue
        lacking = [it for it in image_items if it.index not in img_by_item]
        if lacking:
            img_by_item[lacking[0].index] = take(im)
            issues.append(f"캡션 없는 정사각형 이미지 '{im.name}' 를 '{lacking[0].title}' 의 화면 이미지로 넣었습니다. "
                          "맞는지 확인해 주세요.")
    for it in image_items:
        if it.index not in img_by_item:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다.")
    left_for_image_items: set[int] = set()
    for im in remaining:
        if not im.is_square:
            issues.append(f"광고 카드의 이미지 '{im.name}' 는 어떤 항목에도 쓰이지 않았습니다.")
            continue
        owner = max(((_match_score(im.caption, it.title), -n, it) for n, it in enumerate(image_items)),
                    key=lambda x: x[:2], default=None)
        if owner is not None and owner[0] > 0 and not meant_for_text(im, owner[0]):
            left_for_image_items.add(owner[2].index)
            issues.append(f"QR 이미지 '{im.name}' 는 이미지로 띄우는 '{owner[2].title}' 항목의 것으로 보여 넣지 "
                          "않았습니다. 필요하면 직접 넣어 주세요.")
        elif im.name in undecided:
            names = ", ".join(f"'{g[0].title}'" for g in undecided[im.name])
            issues.append(f"캡션 없는 QR 이미지 '{im.name}' 를 어느 광고에 넣을지 정하지 못했습니다 ({names} 중 하나로 "
                          "보입니다). 직접 넣어 주세요.")
        else:
            issues.append(f"QR 이미지 '{im.name}' (캡션: '{im.caption or '없음'}') 에 맞는 광고를 찾지 못해 넣지 않았습니다.")
    for it in image_items:
        if it.qr_request and it.index not in left_for_image_items:
            issues.append(f"광고 '{it.title}': QR 코드도 띄워 달라고 했지만, 이미지로 띄우는 항목이라 QR 코드는 따로 넣지 "
                          "않았습니다. 확인해 주세요.")
    for g in groups:
        if has_qr(g):
            continue
        if any(_asks_for_qr(it) for it in g):
            issues.append(f"광고 '{g[0].title}': QR 코드를 띄워 달라고 했지만 QR 이미지가 없습니다.")
        elif any(_says_qr(it) for it in g):
            issues.append(f"광고 '{g[0].title}': 본문에 QR 언급이 있지만 QR 이미지가 없습니다.")
    return qr_by_item, img_by_item, issues


# -- entry point -------------------------------------------------------------------------------------------
def build_ads(
    code_text: str,
    images: list[Attachment],
    ai_shortener: Callable[[str, float], str | None] | None = None,
) -> AdsResult:
    result = AdsResult()
    items, stray = parse_ads(code_text)
    result.items = items
    if stray:
        result.issues.append("● 앞의 문장은 광고 항목이 아니어서 뺐습니다: " + " / ".join(stray)[:200])
    if not items:
        result.issues.append("광고 항목(●)이 하나도 없습니다.")
        return result
    qr_by_item, img_by_item, img_issues = assign_images(items, images)
    result.issues.extend(img_issues)
    titles: dict[str, str] = {}
    for item in items:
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
    "display_request",
    "is_image_request",
    "layout_item",
    "parse_ads",
    "shorten_title",
    "split_long_paras",
    "strip_notes",
    "wrap_text",
]
