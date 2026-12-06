"""A song's arrangement: the slides it gets, in order, with cue slides and operator notes.

The AI step (abad.ai) reads the sheet music and proposes an arrangement. `validate_and_repair`
then checks it against the lyrics, so the deck always shows every stanza in order whatever
the model returned. Without AI, `fallback_arrangement` builds one from the lyrics alone.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .lyrics import BREAK_LABEL, Stanza, repeat_count

ITEM_TYPES = ("lyrics", "interlude", "outro")


@dataclass
class ArrItem:
    type: str  # lyrics | interlude | outro
    stanza: int = 0  # 1-based stanza number for lyrics items
    section: str = ""  # V1, P.c, C, B … as read from the sheet
    bars: int = 0  # interlude / outro length
    players: str = ""  # who plays an interlude / outro, if the sheet says
    note: str = ""  # speaker note for this slide (Korean)


@dataclass
class Arrangement:
    key: str = ""
    tempo: str = ""
    form: str = ""
    intro_bars: int = 0
    intro_players: str = ""
    title_note: str = ""
    items: list[ArrItem] = field(default_factory=list)
    sheet_notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source: str = "ai"  # ai | cache | override | fallback
    added_repeats: list[str] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "Arrangement":
        """Accepts this class's own dict form and the AI's JSON form ({"intro": {...}}).

        Raises ValueError for anything else, such as a hand-written override that is not an object
        or whose "items" is not a list. Missing items are fine: every stanza is then shown in order.
        """
        if not isinstance(data, dict):
            raise ValueError(f"an arrangement must be a JSON object, not {type(data).__name__}")
        items = data.get("items")
        if items is None:
            items = []
        if not isinstance(items, list):
            raise ValueError('"items" must be a list')
        intro = data.get("intro")
        intro = intro if isinstance(intro, dict) else {}
        arr = cls(
            key=_s(data.get("key")),
            tempo=_s(data.get("tempo")),
            form=_s(data.get("form")),
            intro_bars=_i(data.get("intro_bars", intro.get("bars", 0))),
            intro_players=_s(data.get("intro_players", intro.get("players", ""))),
            title_note=_s(data.get("title_note")),
            sheet_notes=[_s(x) for x in _list(data.get("sheet_notes")) if _s(x)],
            warnings=[_s(x) for x in _list(data.get("warnings")) if _s(x)],
            source=_s(data.get("source")) or "ai",
            added_repeats=[_s(x) for x in _list(data.get("added_repeats"))],
            repairs=[_s(x) for x in _list(data.get("repairs"))],
        )
        for raw in items:
            if not isinstance(raw, dict):
                continue
            arr.items.append(
                ArrItem(
                    type=_s(raw.get("type")).lower(),
                    stanza=_i(raw.get("stanza")),
                    section=_s(raw.get("section")),
                    bars=_i(raw.get("bars")),
                    players=_s(raw.get("players")),
                    note=_s(raw.get("note")),
                )
            )
        return arr


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value] if isinstance(value, str) else []


def _s(value: Any) -> str:
    return re.sub(r"[ \t]+", " ", str(value)).strip() if value is not None else ""


def _i(value: Any) -> int:
    try:
        return max(0, int(round(float(value))))
    except (TypeError, ValueError):
        return 0


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


# -- validation --------------------------------------------------------------------------------
def validate_and_repair(arr: Arrangement, stanzas: list[Stanza]) -> Arrangement:
    """Make the arrangement safe to build: every stanza once, in order; sane cue slides.

    A stanza the model skipped is put back in place; a stanza it reused is either mapped onto a
    later stanza with the same words (the lyrics already contain that repeat) or kept and
    reported as a repeat added from the sheet.
    """
    n = len(stanzas)
    text = {s.index: _norm(s.text) for s in stanzas}
    first_line = {s.index: s.lines[0] if s.lines else "" for s in stanzas}
    out: list[ArrItem] = []
    next_new = 1
    for item in arr.items:
        if item.type not in ITEM_TYPES:
            arr.repairs.append(f"알 수 없는 항목 '{item.type}' 을(를) 뺐습니다.")
            continue
        if item.type != "lyrics":
            item.stanza = 0
            out.append(item)
            continue
        s = item.stanza
        if not 1 <= s <= n:
            arr.repairs.append(f"가사에 없는 {s}번째 단락을 가리켜서 뺐습니다.")
            continue
        if s > next_new:
            skipped = list(range(next_new, s))
            out.extend(ArrItem("lyrics", k) for k in skipped)
            arr.repairs.append(f"빠진 가사 단락 {_ranges(skipped)}번을 순서대로 넣었습니다.")
            next_new = s
        if s == next_new:
            out.append(item)
            next_new += 1
        elif next_new <= n and text[next_new] == text[s]:
            item.stanza = next_new  # the lyrics already spell this repeat out
            out.append(item)
            next_new += 1
        else:
            out.append(item)
            why = "가사의 반복 표시에 따라" if arr.source == "fallback" else "악보에 따라"
            arr.added_repeats.append(f"{s}번째 단락 「{first_line[s]}」 을(를) {why} 한 번 더 넣었습니다.")
    if next_new <= n:
        rest = list(range(next_new, n + 1))
        tail: list[ArrItem] = []
        while out and out[-1].type == "outro":
            tail.insert(0, out.pop())
        out.extend(ArrItem("lyrics", k) for k in rest)
        out.extend(tail)
        arr.repairs.append(f"빠진 가사 단락 {_ranges(rest)}번을 끝에 넣었습니다.")
    arr.items = _tidy_cues(out, arr)
    return arr


def _tidy_cues(items: list[ArrItem], arr: Arrangement) -> list[ArrItem]:
    lyric_positions = [i for i, it in enumerate(items) if it.type == "lyrics"]
    if not lyric_positions:
        return [it for it in items if it.type == "lyrics"]
    first, last = lyric_positions[0], lyric_positions[-1]
    result: list[ArrItem] = []
    for i, item in enumerate(items):
        if item.type == "lyrics":
            result.append(item)
            continue
        if i < first:
            if not arr.intro_bars and item.bars:
                arr.intro_bars, arr.intro_players = item.bars, arr.intro_players or item.players
                arr.repairs.append("첫 가사 앞의 간주를 인트로로 옮겼습니다.")
            else:
                arr.repairs.append("첫 가사 앞의 간주 슬라이드를 뺐습니다 (인트로와 겹침).")
            continue
        if i > last and item.type == "interlude":
            item.type = "outro"
            arr.repairs.append("마지막 가사 뒤의 간주를 아웃트로로 바꿨습니다.")
        elif i < last and item.type == "outro" and not _deliberate_outro(item, arr):
            item.type = "interlude"
            arr.repairs.append("곡 중간의 아웃트로를 간주로 바꿨습니다.")
        if result and result[-1].type == item.type:
            prev = result[-1]
            prev.bars = prev.bars or item.bars
            prev.players = prev.players or item.players
            prev.note = " ".join(x for x in (prev.note, item.note) if x)
            arr.repairs.append("연속된 간주 슬라이드를 하나로 합쳤습니다.")
            continue
        if result and result[-1].type == "outro":
            arr.repairs.append("아웃트로 뒤의 슬라이드를 뺐습니다.")
            continue
        result.append(item)
    return result


def _deliberate_outro(item: ArrItem, arr: Arrangement) -> bool:
    """An outro with lyrics after it is kept when it was written by hand or read as Out/Outro/Ending
    from the sheet: the sheet can say "Outro 후 목소리로 두 번" (sung again after the outro)."""
    return arr.source == "override" or bool(re.search(r"out|ending|후주", item.section, re.IGNORECASE))


def _ranges(nums: list[int]) -> str:
    if not nums:
        return ""
    parts, start, prev = [], nums[0], nums[0]
    for n in nums[1:] + [None]:  # type: ignore[list-item]
        if n is not None and n == prev + 1:
            prev = n
            continue
        parts.append(f"{start}" if start == prev else f"{start}–{prev}")
        if n is not None:
            start = prev = n
    return ", ".join(parts)


# -- without AI ----------------------------------------------------------------------------------
def fallback_arrangement(stanzas: list[Stanza], reason: str) -> Arrangement:
    """Every stanza in order, as the lyrics file lays it out.

    A double blank line or a "간주"/"Interlude" label marks an instrumental break, so it becomes an
    Interlude slide (bar count unknown without the sheet), and a warning asks to check it. A stanza
    marked "x2" is shown that many times; validate_and_repair lists each extra pass under the
    repeats added.
    """
    arr = Arrangement(source="fallback", warnings=[reason])
    for st in stanzas:
        is_break = bool(BREAK_LABEL.match(st.label))
        if arr.items and (st.gap_before >= 2 or is_break):
            arr.items.append(ArrItem("interlude", note="악보를 읽지 못해 마디 수를 모릅니다. 확인해 주세요."))
            why = f"가사의 '{st.label}' 표시" if is_break else "가사의 빈 줄 두 개"
            first = st.lines[0] if st.lines else ""
            arr.warnings.append(f"{st.index}번째 단락 「{first}」 앞에 Interlude 슬라이드를 넣었습니다 ({why}). "
                                "마디 수를 확인해 주세요.")
        section = "" if is_break else st.label
        times = repeat_count(st.repeat_mark) if st.repeat_mark else 1
        arr.items.extend(ArrItem("lyrics", st.index, section=section) for _ in range(times))
    return arr


__all__ = ["ArrItem", "Arrangement", "fallback_arrangement", "validate_and_repair"]
