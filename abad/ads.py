"""광고 card → slide layouts. Fully deterministic.

* Items start with ●. Details start with "- " or "* ". Other lines continue the item.
* "첨부한 이미지 띄워주세요" (and variants) turns the item into a full-screen image slide.
* Prose is reflowed sentence by sentence; list lines keep their source line breaks.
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
    estimate_em,
)

BODY_SIZES = (37.0, 36.0, 35.0, 34.0, 33.0, 32.0)
IMAGE_REQUEST = re.compile(r"(이미지|사진|포스터)\S*\s*(를|을)?\s*(띄워|띄어|보여|사용|넣어)|첨부\S*\s*(이미지|사진)")
LIST_MARK = re.compile(r"^\s*([-*•·▪︎◦]|\d+[.)])\s+")
QR_HINT = re.compile(r"QR|큐알|링크|신청|접수", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")
ORG_WORDS = ("수원성교회", "청년공동체", "청년교구", "청년부", "아바드")
QUOTES = "'\"‘’“”「」『』"

# Spans that should not be split across lines.
_DATE = r"(\d{4}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일(\s*\([^)]{1,4}\))?"
_DATE_NUM = r"\d{4}[-./]\d{1,2}[-./]\d{1,2}(\s*\([^)]{1,4}\))?"
_TIME = r"((오전|오후|아침|낮|저녁|밤|새벽)\s*)?\d{1,2}\s*(:\s*\d{2}|시(\s*\d{1,2}\s*분|\s*반)?)"
PROTECTED = [
    re.compile(rf"({_DATE}|{_DATE_NUM})(\s+{_TIME})?"),  # a date with its time: keep together if possible
    re.compile(rf"{_DATE}|{_DATE_NUM}"),  # never split the date itself, e.g. 1월 15일(화)
    re.compile(_TIME),
    re.compile(r"\d{2,3}-\d{3,4}-\d{4}"),  # phone numbers
    re.compile(r"[\d,.]+\s*(원|명|개|회|팀|분|초|시간|주|%)"),
]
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
    image_request: bool = False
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
            current = AdItem(index=len(items), title=_clean_title(stripped.lstrip("●").strip()))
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


def _build_paras(item: AdItem) -> None:
    lines = list(item.body_lines)
    kept: list[str] = []
    for line in lines:
        if IMAGE_REQUEST.search(line):
            item.image_request = True
            continue
        kept.append(line)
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
    flush_prose()
    item.paras = paras


def _continues_list(prev: str, line: str) -> bool:
    return line[0] in "(~※→)" or prev.rstrip().endswith(("~", ",", "/", "·", "-", "→"))


def _split_sentences(lines: list[str]) -> list[AdPara]:
    """Join prose lines and make one paragraph per sentence, remembering the source breaks."""
    out: list[AdPara] = []
    current: list[str] = []
    for line in lines:
        pieces = SENTENCE_END.split(line)
        for i, piece in enumerate(pieces):
            piece = piece.strip()
            if not piece:
                continue
            current.append(piece)
            ends_sentence = i < len(pieces) - 1 or re.search(r"[.!?。]$", piece)
            if ends_sentence:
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
    breaks = _break_candidates(text, source_breaks or set())
    nodes = [_Break(0, 0, 0.0)] + breaks + [_Break(len(text), len(text), 0.0)]
    n = len(nodes)
    best: list[tuple[float, int]] = [(0.0, -1)] + [(float("inf"), -1)] * (n - 1)
    for k in range(1, n):
        last = k == n - 1
        for i in range(k - 1, -1, -1):
            if best[i][0] == float("inf"):
                continue
            line = text[nodes[i].start : nodes[k].end].strip()
            if not line:
                continue
            width = estimate_em(line, GIMPO)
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
    lines: list[str] = []
    k = n - 1
    while k > 0:
        i = best[k][1]
        if i < 0:
            return [text]
        lines.append(text[nodes[i].start : nodes[k].end].strip())
        k = i
    return list(reversed(lines))


def _break_candidates(text: str, source_breaks: set[int]) -> list[_Break]:
    protected = _protected_spans(text)
    brackets = _bracket_spans(text)
    out: list[_Break] = []
    for idx, ch in enumerate(text):
        if idx == 0:
            continue
        if ch == " ":
            prev_word = text[:idx].split(" ")[-1]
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
        return 0.0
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
        # A single paragraph is too long even at 32 pt: one slide per paragraph, smallest size.
        slides = []
        for p in paras:
            wrapped = wrap_para(p, BODY_SIZES[-1], False)
            for i in range(0, len(wrapped), _max_lines(BODY_SIZES[-1])):
                slides.append(
                    AdSlideLayout(title, [wrapped[i : i + _max_lines(BODY_SIZES[-1])]], BODY_SIZES[-1], None, item.index)
                )
        if qr and slides:
            slides[0].qr = qr
        issues.append(f"광고 '{item.title}': 문단이 너무 길어 32pt로 줄이고 여러 장으로 나눴습니다. 확인해 주세요.")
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


def _qr_para(paras: list[AdPara]) -> int:
    """The paragraph whose slide gets the QR code: the first one that mentions it, else the first."""
    return next((i for i, p in enumerate(paras) if QR_HINT.search(p.text)), 0)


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


def assign_images(items: list[AdItem], images: list[Attachment]) -> tuple[dict[int, Attachment], dict[int, Attachment], list[str]]:
    issues: list[str] = []
    usable = [im for im in images if im.status == "downloaded"]
    squares = [im for im in usable if im.is_square]
    others = [im for im in usable if not im.is_square]
    qr_by_item: dict[int, Attachment] = {}
    img_by_item: dict[int, Attachment] = {}
    text_items = [it for it in items if not it.image_request]
    image_items = [it for it in items if it.image_request]

    def first_of_title(candidates: list[AdItem]) -> dict[str, AdItem]:
        seen: dict[str, AdItem] = {}
        for it in candidates:
            seen.setdefault(it.title, it)
        return seen

    # QR codes: matched by caption keyword; uncaptioned ones go to the one item that asks for 신청/링크/QR.
    for im in squares:
        best_item, best_score = None, 0
        for it in first_of_title(text_items).values():
            score = _match_score(im.caption, it.title) if im.caption else 0
            if score > best_score and it.index not in qr_by_item:
                best_item, best_score = it, score
        if best_item is None and not im.caption:
            wanting = [
                it for it in first_of_title(text_items).values()
                if it.index not in qr_by_item and any(QR_HINT.search(p.text) for p in it.paras)
            ]
            if len(wanting) == 1:
                best_item = wanting[0]
                issues.append(f"캡션 없는 QR 이미지 '{im.name}' 를 '{best_item.title}' 에 넣었습니다. 맞는지 확인해 주세요.")
        if best_item is None:
            issues.append(f"QR 이미지 '{im.name}' (캡션: '{im.caption or '없음'}') 에 맞는 광고를 찾지 못해 넣지 않았습니다.")
            continue
        qr_by_item[best_item.index] = im
    # Full-screen images: caption match first, then in order.
    remaining = list(others)
    for it in image_items:
        match = max(remaining, key=lambda im: _match_score(im.caption, it.title), default=None)
        if match is not None and match.caption and _match_score(match.caption, it.title) > 0:
            img_by_item[it.index] = match
            remaining.remove(match)
    for it in image_items:
        if it.index in img_by_item:
            continue
        uncaptioned = [im for im in remaining if not im.caption] or remaining
        if uncaptioned:
            img_by_item[it.index] = uncaptioned[0]
            remaining.remove(uncaptioned[0])
        else:
            issues.append(f"광고 '{it.title}': 띄울 이미지가 카드에 없습니다.")
    for im in remaining:
        issues.append(f"광고 카드의 이미지 '{im.name}' 는 어떤 항목에도 쓰이지 않았습니다.")
    for it in text_items:
        if it.index not in qr_by_item and any(re.search(r"QR|큐알", p.text, re.IGNORECASE) for p in it.paras):
            issues.append(f"광고 '{it.title}': 본문에 QR 언급이 있지만 QR 이미지가 없습니다.")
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
    "layout_item",
    "parse_ads",
    "shorten_title",
    "wrap_text",
]
