"""Lyrics → numbered stanzas (one blank-line-separated block = one slide)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
SECTION_LABEL = re.compile(
    r"^\s*[\[(<]?\s*(v(erse)?|p\.?\s?c|pre[- ]?chorus|c(horus)?|b(ridge)?|int(ro)?|inter(lude)?|out(ro)?|ending|tag|"
    r"refrain|후렴|간주|전주|후주|브릿지|브리지|\d+\s*절)\s*\d*\s*[\])>]?\s*:?\s*$",
    re.IGNORECASE,
)
# "x2", "(x2)", "2x", "×3", "2번 반복", "(반복)" at the end of a line, or "반복" on a line of its own.
REPEAT_MARK = re.compile(
    r"(^|\s)[\[(]?\s*([x×]\s*\d+|\d+\s*[x×]|\d+\s*(번|회)\s*반복)\s*[\])]?\s*$"
    r"|(^|\s)[\[(]\s*반복\s*[\])]\s*$|^\s*반복\s*$",
    re.IGNORECASE,
)
BREAK_LABEL = re.compile(r"^(간주|inter(lude)?)\s*\d*$", re.IGNORECASE)
STRAY_LATIN = re.compile(r"^[A-Za-z]$")


@dataclass
class Stanza:
    index: int  # 1-based
    lines: list[str]
    gap_before: int = 1  # blank lines before this stanza (2+ often marks an instrumental break)
    label: str = ""  # a section label written in the lyrics, if any
    repeat_mark: str = ""  # "x2" written after the stanza, if any

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass
class ParsedLyrics:
    stanzas: list[Stanza] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # cleanups worth reporting


def parse_lyrics(text: str) -> ParsedLyrics:
    out = ParsedLyrics()
    if not text or not text.strip():
        return out
    text = text.translate(ZERO_WIDTH).replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    raw_lines = [line.rstrip() for line in text.split("\n")]
    has_hangul = any("가" <= ch <= "힣" for ch in text)

    blocks: list[tuple[int, list[str]]] = []
    current: list[str] = []
    gap = 0
    for line in raw_lines:
        if line.strip() == "":
            if current:
                blocks.append((gap, current))
                current, gap = [], 0
            gap += 1
            continue
        current.append(line.strip())
    if current:
        blocks.append((gap, current))

    pending_label, pending_repeat = "", ""
    stray: list[str] = []
    for gap, lines in blocks:
        label, repeat = pending_label, pending_repeat
        pending_label = pending_repeat = ""
        kept: list[str] = []
        for line in lines:
            m = REPEAT_MARK.search(line)
            mark = m.group(0).strip() if m else ""
            rest = line[: m.start()].strip() if m else line
            if rest and SECTION_LABEL.match(rest):
                # "Chorus", "[후렴] x2", "1절:" — a label line; any repeat mark on it belongs to this stanza
                label = rest.strip("[]()<>: ").strip()
                repeat = repeat or mark
                out.notes.append(f"구간 표시 줄 '{line}' 은(는) 슬라이드에서 뺐습니다.")
                continue
            if has_hangul and STRAY_LATIN.match(line):
                stray.append(line)
                continue
            if mark and not rest:  # a line that is only "x2"
                if not kept and not label and out.stanzas:
                    out.stanzas[-1].repeat_mark = out.stanzas[-1].repeat_mark or mark  # it ends the stanza above
                else:
                    repeat = mark
                continue
            if mark:
                repeat, line = mark, rest
            kept.append(line)
        if not kept:
            if label:  # a label (and maybe a repeat mark) on its own: it heads the next stanza
                pending_label, pending_repeat = label, repeat
            continue
        out.stanzas.append(
            Stanza(index=len(out.stanzas) + 1, lines=kept, gap_before=max(gap, 1), label=label, repeat_mark=repeat)
        )
    if stray:
        shown = ", ".join(sorted({f"'{x}'" for x in stray}))
        out.notes.append(f"가사 중 의미 없는 한 글자 줄 {len(stray)}개({shown})를 뺐습니다.")
    if out.stanzas:
        out.stanzas[0].gap_before = 0
    for st in out.stanzas:
        if st.repeat_mark:
            out.notes.append(f"{st.index}번째 단락에 반복 표시 '{st.repeat_mark}' 가 있습니다.")
    return out


def repeat_count(mark: str) -> int:
    """How many times a repeat mark asks for its stanza in all: "x3" → 3, "반복" → 2."""
    m = re.search(r"\d+", mark)
    return max(2, min(int(m.group()), 8)) if m else 2


def chunk_lines(lines: list[str], size: int = 2) -> list[list[str]]:
    """A stanza longer than two lines becomes several slides of at most two lines."""
    if len(lines) <= size:
        return [lines]
    return [lines[i : i + size] for i in range(0, len(lines), size)]
