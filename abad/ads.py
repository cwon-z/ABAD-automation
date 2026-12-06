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
QR_REF = re.compile(  # the QR code as the way to act: "아래 QR코드로 신청", "QR을 통해", "QR 찍고", "아래 링크로"
    rf"(아래|하단|화면|옆|오른쪽|왼쪽|우측|좌측)\S*\s*({QR_PATTERN}|링크)"
    rf"|({QR_PATTERN}|링크)\s*(코드)?\s*(로|으로|를\s*통해|을\s*통해)(는|도|만)?(?![가-힣])"
    rf"|({QR_PATTERN})\S*\s*(찍|스캔|인식|촬영)",
    re.IGNORECASE,
)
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
_TIME = r"((오전|오후|아침|낮|저녁|밤|새벽)\s*)?\d{1,2}\s*(:\s*\d{2}|시(\s*\d{1,2}\s*분|\s*반)?)"
# A range may be written with a full-width tilde ("15일(금) ～ 17일(주일)", from HWP or the IME's symbol
# list). Line breaks are chosen as if it were "~"; the slide shows what was written.
TILDES = str.maketrans({"～": "~", "〜": "~", "∼": "~"})
# A tilde right after a final ending (요, 다, …) with no number after it is a tone mark, not a range:
# "기대해 주세요~ 새가족 여러분도". It is scored like "!", a sentence end.
_TONE_TILDE = re.compile(r"(?<=[다요죠네자])[~～〜∼]+(?=\s|$)(?!\s*((오전|오후|아침|낮|저녁|밤|새벽)\s*)?\d)")


def _scored(text: str) -> str:
    """The text as line breaks see it, one character for one: a range tilde as "~", a tone tilde as "!"."""
    return _TONE_TILDE.sub(lambda m: "!" * len(m.group(0)), text).translate(TILDES)


PROTECTED = [
    re.compile(rf"{_DATE}\)?(\s+{_TIME})?"),  # a date with its time, "(12월 25일) 오후 2시" too: keep together if possible
    re.compile(_DATE),  # never split the date itself, e.g. 1월 15일(화), 2026. 12. 20.(주일)
    # the end of a range: 15일(금)~17일(주일), 오전 10시 ~ 오후 4시, 12월 1일(화) ~ 12월 20일(주일)
    re.compile(rf"~\s*({_DATE}|{_TIME}|\d{{1,2}}\s*일{_WEEKDAY})"),
    re.compile(r"\d{1,2}\s*일\s*\([^)]{1,4}\)"),  # a day with its weekday: 15일(수)부터 17일(금)까지
    re.compile(r"\d+\s*박\s*\d+\s*일"),  # 2박 3일
    re.compile(_TIME),
    re.compile(r"\d{2,3}-\d{3,4}-\d{4}"),  # phone numbers
    re.compile(r"\d[\d,.]*(\s*[만천백억](\s*\d[\d,.]*)?)*\s*(원|명|개|회|팀|분|초|시간|주|%)"),  # 3만 원, 1만 5천 원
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
    if any(core.endswith(e) for e in CONNECTIVE_ENDINGS) and not core.endswith(("에서", "로서")):  # 수양관에서: a place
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
    (96 mid-phrase, 150 before a bracket or inside a range, 24 after a bracket, 13.5 after ~며, 6 after
    a comma, 0 at a sentence end); even pieces break ties.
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
    # after a bracket is a pause to look at, but often mid-phrase ("새가족(등록 6개월 이내) | 여러분은")
    price = [3.0 if _after_bracket(text, node) and 2.0 < node.penalty <= 4.0 else p for p, node in zip(cut_pen, nodes)]
    wrapped = _wrap_path(text, nodes, ad_body_capacity_em(BODY_SIZES[0], qr)) or [0, last]
    # Each piece ends at a line end of the whole sentence's own wrap, or at one of the three best pauses
    # inside one of its lines, both the earliest and the latest three among equals: a line of a long list
    # ("떡, 빵, 귤, …") holds many equal commas, and the cut that saves a slide can be near either end.
    # Every pause would be slower and, over many generated sentences, found no better cut.
    cand_set = {0, last, *wrapped}
    for i, k in zip(wrapped, wrapped[1:]):
        pauses = [j for j in range(i + 1, k) if cut_pen[j] <= 2.0]
        cand_set.update(sorted(pauses, key=lambda j: (cut_pen[j], j))[:3])
        cand_set.update(sorted(pauses, key=lambda j: (cut_pen[j], -j))[:3])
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
            cut = 6.0 * price[b] ** 2 if b != last else 0.0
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


def _after_bracket(text: str, node: _Break) -> bool:
    before = _scored(text)[: node.end].rstrip()[-1:]
    return node.start != node.end and bool(before) and before in ")]>」』"


def _slide_cut_penalty(text: str, node: _Break) -> float:
    """What it costs to end a slide at a line break: the break's own penalty, with two exceptions.

    Ending a slide inside a range or before a bracketed phrase ("15일(금)" | "~17일(주일)", "8만원" |
    "(지원금 포함)"), which a line may do, costs more than a cut mid-phrase, so it happens only when nothing
    else fits. Right after a bracketed phrase is a pause ("…주제 강의(외부 강사 초청)" | "오후 조별 활동…"),
    like a comma, unless the space is itself inside brackets or a date.
    """
    text = _scored(text)
    before = text[: node.end].rstrip()[-1:]
    after = text[node.start :].lstrip()[:1]
    if node.start == node.end or (after and after in "~(<[「『") or (before and before in "~-"):
        return max(node.penalty, 5.0)
    if before and before in ")]>」』" and node.penalty <= 4.0:  # 4.0: a plain space, not inside anything
        return min(node.penalty, 2.0)
    return node.penalty


def _qr_para(paras: list[AdPara]) -> int:
    """The paragraph whose slide gets the QR code: the first that points at it ("아래 QR코드로 신청해 주세요"),
    else the first that names it, else the first that mentions 링크 or 신청, else the first."""
    for rx in (QR_REF, QR_WORD, QR_HINT):
        found = next((i for i, p in enumerate(paras) if _mentions(rx, p)), None)
        if found is not None:
            return found
    return 0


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
    "수련회_QR.png" → "수련회 QR". Not "IMG_2026.png" or "KakaoTalk_20261201.jpg"."""
    stem = _MADE_WORDS.sub(" ", Path(name).stem)
    return " ".join(re.findall(r"[가-힣]+(?:\s*(?:QR|qr|Qr)(?:code|코드)?)?|(?<![A-Za-z])(?:QR|qr)(?![A-Za-z])", stem))


# How or when a file was made, not what it shows: "화면 캡처 2026-12-01 151522", "스크린샷 2026-12-01 오후 3.15.22".
_MADE_WORDS = re.compile(r"화면\s*캡[처쳐]|캡[처쳐]|스크린\s*샷|오전|오후|다운로드|제목\s*없음|무제")


def _starts_a_word(key: str, title: str) -> bool:
    """Whether key begins a word of the title, spaces between its letters allowed: "수련회" and "겨울수련회"
    in '겨울 수련회', not "가족" in '새가족 환영'."""
    return bool(re.search(r"(?:^|(?<=\s))" + r"\s*".join(map(re.escape, key)), title))


def _match(pic: _Pic, title: str) -> tuple[int, float]:
    """How well a caption names an item: the letters of its words found in the title, then the share of the
    title they cover ("성탄 축제" names '성탄 축제' better than '성탄 축제 봉사자 모집')."""
    t = title.replace(" ", "")
    score = sum(len(w) for w in pic.keys if w in t)
    return score, round(score / len(t), 4) if t else 0.0


def _caption_kind(caption: str, titles: tuple[str, ...] = ()) -> str | None:
    """What a caption's own words say the picture is: "수련회 신청 QR" a QR code, "성탄 포스터" a picture.
    Words of an item's title say whose it is, not what ("가족사진 공모전")."""
    words = QR_PICTURE.sub(" QR ", caption)
    if titles:
        joined = [t.replace(" ", "") for t in titles]

        def whose(m: re.Match[str]) -> str:
            w = m.group(0)
            return " " if any(w in t or (len(w) > 2 and w[:-1] in t) for t in joined) else w

        words = re.sub(r"[가-힣]+|[A-Za-z]+", whose, words)
    qr, picture = bool(QR_WORD.search(words)), bool(PICTURE_NOUN.search(words))
    return "qr" if qr and not picture else "picture" if picture and not qr else None


def image_kind(im: Attachment, base_dir: Path | None = None, titles: tuple[str, ...] = ()) -> str:
    """"qr", "picture" or "square": by the caption's words; else by a QR code's finder patterns in the pixels
    (a file named "캡처.PNG" or "가족사진 공모전.png" can be a QR code); else, without a caption, by the file
    name's words; else by the pixels (a poster's colour) or the shape (a wide or tall picture is a poster; a
    square could be either). titles: the card's item titles, whose words say whose it is, not what."""
    said = _caption_kind(im.caption, titles)
    if said:
        return said
    seen = _pixels(im, base_dir)
    if seen == "qr":  # finder patterns beat a file name ("캡처.PNG", "가족사진 공모전.png")
        return "qr"
    named = None if im.caption.strip() else _caption_kind(_name_words(im.name), titles)
    if named:
        return named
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


def _asks_for_qr(item: AdItem) -> bool:
    """A note asks for its QR code, or its text points at it ("아래 QR코드로 신청해 주세요")."""
    return item.qr_request or _says(QR_REF, item)


def _says_qr(item: AdItem) -> bool:
    return _says(QR_WORD, item)


def _says_signup(item: AdItem) -> bool:
    return _says(QR_HINT, item)


# How strongly an item wants a QR code: a note asking for it or text pointing at it, then text naming one
# ("입장 QR코드"), then text mentioning a link or sign-up.
_QR_WANTS = (_asks_for_qr, _says_qr, _says_signup)


def _most_wanting(groups: list[list[AdItem]]) -> tuple[int, list[list[AdItem]]]:
    """The groups that want a QR code most, and how strongly (an index into _QR_WANTS)."""
    for tier, wants in enumerate(_QR_WANTS):
        found = [g for g in groups if any(wants(it) for it in g)]
        if found:
            return tier, found
    return len(_QR_WANTS), []


def _qr_target(group: list[AdItem]) -> AdItem:
    """The part of a split item that gets the QR code: the one whose text points at it ("아래 QR코드로"), else
    the one with the note asking for it, else one that names it, else one that mentions 링크 or 신청."""
    for wants in (lambda it: _says(QR_REF, it) and it.qr_request, lambda it: _says(QR_REF, it),
                  lambda it: it.qr_request, _says_qr, _says_signup):
        found = next((it for it in group if wants(it)), None)
        if found is not None:
            return found
    return group[0]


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
    caption names the item it belongs to; without a caption, the words of its file name that are in a title.
    1. Pictures and squares whose caption names an image item go to it, best match first; a square whose
       caption names a text item better is that item's QR code instead.
    2. Pictures whose caption names no item go, in order, to the image items still without one.
    3. QR codes (and squares) whose caption names an item go on its text slide, best match first; an image
       item still without a picture is shown as text and can take one.
    4. A QR code without a caption goes to the one item that wants one most (see _QR_WANTS); a square goes
       there too unless only sign-up words want it and an image item still lacks a picture.
    5. A square nobody took is the picture of an image item still without one.
    An item whose note says not to show its QR code ("QR은 안 띄워도 돼요") gets none, in any of its parts,
    and a QR code that names it best is not moved to another item. A tie is reported, not guessed, and so
    is a caption that only names one item better because it covers more of its title, every picture left
    over and every item left without.
    """
    issues: list[str] = []
    titles = tuple(it.title for it in items)
    names = [im.name for im in images]

    def keys_of(im: Attachment) -> list[str]:
        # A file name's words are a caption only where they begin a word of a title: not "스크린샷",
        # "구글폼", nor "가족" ("가족사진.png") for '새가족 환영'.
        return _keywords(im.caption) or [k for k in _keywords(_name_words(im.name))
                                         if any(_starts_a_word(k, t) for t in titles)]

    left = [
        _Pic(im, image_kind(im, base_dir, titles), keys_of(im), n, names.count(im.name) > 1)
        for n, im in enumerate(images, 1)
        if im.status == "downloaded"
    ]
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

    # 3. QR codes by caption, for text slides (an image item without its picture is shown as text)
    groups = _title_groups([it for it in items if it.index not in img_by_item and it.title not in no_qr])
    no_qr_groups = _title_groups([it for it in items if it.title in no_qr])

    def free(group: list[AdItem]) -> bool:
        return not any(it.index in qr_by_item for it in group)

    cands = []
    for pic in left:
        if pic.kind in ("qr", "square") and pic.keys and id(pic) not in undecided:
            sink = max((_match(pic, g[0].title) for g in no_qr_groups), default=(0, 0.0))
            shown_best = max((_match(pic, by_index[i].title) for i in img_by_item), default=(0, 0.0))
            for n, group in enumerate(groups):
                m = _match(pic, group[0].title)
                wants = any(w(it) for w in _QR_WANTS for it in group)
                if m[0] > 0 and not (sink[0] > 0 and sink >= m) and (wants or shown_best < m):
                    cands.append(((*m, pic.kind == "qr"), pic, n))
    pairs, ties, guessed = _match_pairs(cands)
    for pic, n in pairs:
        target = _qr_target(groups[n])
        qr_by_item[target.index] = take(pic)
        if id(pic) in guessed:
            issues.append(f"{pic.label('QR 이미지')} 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
    for pic, ns in ties:
        undecided[id(pic)] = (pic, [groups[n][0].title for n in ns], "QR 이미지")

    # 4. QR codes without a caption to go by: the item that wants one most
    unnamed = [p for p in left if p.kind in ("qr", "square") and not p.keys and id(p) not in undecided]
    asked = [it for it in image_items if it.index in img_by_item and it.qr_request]
    for pic in unnamed:
        tier, wanting = _most_wanting([g for g in groups if free(g)])
        if asked and tier > 0:
            continue  # credited to that item below
        if pic.kind == "square" and (not wanting or (
                tier == len(_QR_WANTS) - 1
                and any(it.index not in img_by_item and it.index not in tied_items for it in image_items))):
            continue  # maybe a poster: see step 5
        if len(wanting) == 1:
            target = _qr_target(wanting[0])
            qr_by_item[target.index] = take(pic)
            if pic.kind != "qr" or tier > 0 or len(unnamed) > 1 or _keywords(_name_words(pic.att.name)):
                issues.append(f"{pic.label('QR 이미지')} 를 '{target.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
        elif wanting:
            undecided[id(pic)] = (pic, [g[0].title for g in wanting], "QR 이미지")

    # 5. squares nobody took: the picture of an image item still without one
    lacking = [it for it in image_items
               if it.index not in img_by_item and it.index not in qr_by_item and it.index not in tied_items]
    for pic in [p for p in left if p.kind == "square" and not p.keys and id(p) not in undecided]:
        if not lacking:
            break
        it = lacking.pop(0)
        img_by_item[it.index] = take(pic)
        issues.append(f"{pic.label('정사각형 이미지')} 를 '{it.title}' 의 화면 이미지로 넣었습니다. 맞는지 확인해 주세요.")

    # what is left over, and what is missing
    credited: set[int] = set()  # image items a leftover QR code seems to belong to
    all_groups = _title_groups([it for it in items if it.index not in img_by_item])
    shown = [it for it in image_items if it.index in img_by_item]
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
        best_group = max(all_groups, key=lambda g: _match(pic, g[0].title), default=None)
        group_match = _match(pic, best_group[0].title) if best_group else (0, 0.0)
        best_shown = max(shown, key=lambda it: _match(pic, it.title), default=None)
        shown_match = _match(pic, best_shown.title) if best_shown else (0, 0.0)
        asking = [it for it in shown if it.qr_request]
        if group_match[0] > 0 and group_match >= shown_match and best_group[0].title in no_qr:
            issues.append(f"{pic.label('QR 이미지')} 는 '{best_group[0].title}' 의 것으로 보이지만, QR 코드는 띄우지 "
                          "않아도 된다는 메모가 있어 넣지 않았습니다.")
        elif group_match[0] > 0 and group_match >= shown_match and not free(best_group):
            other = next(qr_by_item[it.index] for it in best_group if it.index in qr_by_item)
            issues.append(f"{pic.label('QR 이미지')} 는 '{best_group[0].title}' 의 것으로 보이지만, 그 광고에는 이미 "
                          f"{pic_of[id(other)].ref} 를 넣어서 넣지 못했습니다. 필요하면 직접 넣어 주세요.")
        elif shown_match[0] > 0 or (not pic.keys and len(asking) == 1):
            owner = best_shown if shown_match[0] > 0 else asking[0]
            credited.add(owner.index)
            issues.append(f"QR 이미지 {pic.ref} 는 이미지로 띄우는 '{owner.title}' 항목의 것으로 보여 넣지 "
                          "않았습니다. 필요하면 직접 넣어 주세요.")
        else:
            issues.append(f"{pic.label('QR 이미지')} 에 맞는 광고를 찾지 못해 넣지 않았습니다.")
    texts_with_qr = {by_index[i].title for i in qr_by_item}
    for it in image_items:
        if it.index in img_by_item:
            if it.qr_request and it.index not in credited and it.title not in texts_with_qr:
                issues.append(f"광고 '{it.title}': QR 코드도 띄워 달라고 했지만 QR 이미지가 없습니다.")
        elif it.index in tied_items:
            issues.append(f"광고 '{it.title}': 띄울 이미지를 정하지 못했습니다. 카드의 이미지를 확인해 주세요.")
        elif it.index in qr_by_item:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다. QR 코드와 함께 글 슬라이드로 넣었습니다.")
        else:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다.")
    undecided_titles = {t for _, could_be, _ in undecided.values() for t in could_be}
    for group in all_groups:
        if not free(group) or group[0].title in undecided_titles or group[0].title in no_qr:
            continue
        title = group[0].title
        if any(it.qr_request for it in group):
            issues.append(f"광고 '{title}': QR 코드를 띄워 달라고 했지만 QR 이미지가 없습니다.")
        elif any(_says(QR_REF, it) for it in group):
            issues.append(f"광고 '{title}': 본문이 QR 코드를 가리키지만 QR 이미지가 없습니다.")
        elif any(_says_qr(it) for it in group):
            issues.append(f"광고 '{title}': 본문에 QR 코드 이야기가 있습니다. 화면에 QR 코드가 필요하면 직접 넣어 주세요.")
    return qr_by_item, img_by_item, issues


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
