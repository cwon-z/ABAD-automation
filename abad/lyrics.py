"""Lyrics → numbered stanzas (one blank-line-separated block = one slide)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
SECTION_LABEL = re.compile(
    r"^\s*[\[(<]?\s*(v(erse)?|p\.?\s?c|pre[- ]?chorus|c(horus)?|b(ridge)?|int(ro)?|inter(lude)?|out(ro)?|ending|tag|"
    r"refrain|후렴|간주|전주|후주|브릿지|브리지)\s*\d*\s*[\])>]?\s*:?\s*$",
    re.IGNORECASE,
)
REPEAT_MARK = re.compile(r"\s*[\[(]?\s*(?<![A-Za-z])[xX×]\s*\d+\s*[\])]?\s*$")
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

    pending_label = ""
    stray: list[str] = []
    for gap, lines in blocks:
        label, repeat = pending_label, ""
        pending_label = ""
        kept: list[str] = []
        for line in lines:
            if SECTION_LABEL.match(line):
                label = line.strip("[]()<>: ").strip()
                out.notes.append(f"구간 표시 줄 '{line}' 은(는) 슬라이드에서 뺐습니다.")
                continue
            if has_hangul and STRAY_LATIN.match(line):
                stray.append(line)
                continue
            m = REPEAT_MARK.search(line)
            if m and line[: m.start()].strip():
                repeat = m.group(0).strip()
                line = line[: m.start()].rstrip()
            elif m:
                repeat = line.strip()
                continue
            kept.append(line)
        if not kept:
            if label:
                pending_label = label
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
            out.notes.append(f"{st.index}번째 단락에 반복 표시 '{st.repeat_mark}' 가 있습니다 (악보 기준으로 반복 처리).")
    return out


def chunk_lines(lines: list[str], size: int = 2) -> list[list[str]]:
    """A stanza longer than two lines becomes several slides of at most two lines."""
    if len(lines) <= size:
        return [lines]
    return [lines[i : i + size] for i in range(0, len(lines), size)]
