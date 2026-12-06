"""The run report (spec §4.3): report.json for machines, report.md for people."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .ads import AdImageLayout, AdsResult
from .deck.plan import AdTextSlide, DeckPlan, PrompterSlide, SongPlan
from .model import ServiceData
from .qa import QAResult

# Cue-sheet rows whose [자막2] work is this deck itself.
BUILT_HERE = {"경배와찬양", "광고", "기도찬양"}
JAMAK2 = re.compile(r"\[\s*자막\s*2\s*\]\s*(.*)")


@dataclass
class Report:
    run_id: str
    service_date: str
    status: str  # ok | warnings | failed
    deck_file: str = ""
    slide_count: int = 0
    songs: list[dict[str, Any]] = field(default_factory=list)
    repeats_added: list[str] = field(default_factory=list)
    shortened_titles: list[dict[str, str]] = field(default_factory=list)
    ads_notes: list[str] = field(default_factory=list)  # notes to the media team on the 광고 card, followed
    missing: list[str] = field(default_factory=list)
    other_jamak2: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ads: list[dict[str, Any]] = field(default_factory=list)
    qa: dict[str, Any] = field(default_factory=dict)
    ai: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def other_jamak2_items(svc: ServiceData) -> list[dict[str, str]]:
    items = []
    for cue in svc.cues:
        if "".join(cue.title.split()) in BUILT_HERE:
            continue
        for line in cue.remarks.splitlines():
            m = JAMAK2.search(line)
            if m:
                items.append({"cue": cue.title, "task": m.group(1).strip(), "content": cue.content.strip()})
    return items


def is_missing(issue: str) -> bool:
    return bool(re.search(r"없습니다|찾지 못|실패|못했|열 수 없|비어", issue))


def build_report(
    run_id: str,
    svc: ServiceData,
    songs: list[SongPlan],
    ads: AdsResult | None,
    plan: DeckPlan,
    qa: QAResult | None,
    ai: dict[str, Any],
    deck_file: str,
) -> Report:
    rep = Report(run_id=run_id, service_date=svc.service_date, status="ok", deck_file=deck_file,
                 slide_count=len(plan.slides))
    for sp in songs:
        arr = sp.arrangement
        slides = sum(1 for s in plan.slides if isinstance(s, PrompterSlide) and s.song == sp.key)
        rep.songs.append({
            "key": sp.key,
            "kind": sp.kind,
            "number": sp.number,
            "title": sp.song.title,
            "musical_key": arr.key,
            "tempo": arr.tempo,
            "form": arr.form,
            "intro": (f"{arr.intro_bars}마디" + (f" | {arr.intro_players}" if arr.intro_players else ""))
            if arr.intro_bars else "",
            "source": arr.source,
            "stanzas": len(sp.stanzas),
            "slides": slides,
            "lyrics_source": sp.song.lyrics_source,
            "sheet_notes": arr.sheet_notes,
            "warnings": arr.warnings,
            "repairs": arr.repairs,
        })
        rep.repeats_added.extend(f"{sp.song.title}: {r}" for r in arr.added_repeats)
        rep.warnings.extend(f"{sp.song.title}: {w}" for w in arr.warnings + arr.repairs)
    if ads is not None:
        rep.shortened_titles = [{"original": a, "shortened": b} for a, b in ads.shortened_titles]
        rep.ads_notes = list(ads.notes)
        for layout in ads.slides:
            if isinstance(layout, AdImageLayout):
                rep.ads.append({"title": layout.title, "image": layout.image.name if layout.image else ""})
        for s in plan.slides:
            if isinstance(s, AdTextSlide):
                rep.ads.append({"title": s.title, "size": s.size, "lines": sum(len(p) for p in s.paragraphs),
                                "qr": bool(s.qr_path)})
    issues = list(svc.issues) + (list(ads.issues) if ads else [])
    rep.missing = [i for i in issues if is_missing(i)]
    rep.warnings = [i for i in issues if not is_missing(i)] + rep.warnings
    rep.missing, rep.warnings = _dedupe(rep.missing), _dedupe(rep.warnings)
    rep.other_jamak2 = other_jamak2_items(svc)
    rep.qa = qa.to_dict() if qa else {}
    rep.ai = ai
    if qa and not qa.ok:
        rep.warnings.extend(f"QA: {p}" for p in qa.problems)
    if rep.missing or rep.warnings or rep.repeats_added or rep.shortened_titles:
        rep.status = "warnings"
    return rep


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    return [x for x in items if not (x in seen or seen.add(x))]


def _bullets(items: list[str], empty: str = "없음") -> str:
    return "\n".join(f"- {x}" for x in items) if items else f"- {empty}"


def to_markdown(rep: Report) -> str:
    out = [f"# {rep.service_date} 자막2 — {rep.status.upper()}", ""]
    if rep.error:
        out += ["## Error", "", f"```\n{rep.error}\n```", ""]
    if rep.deck_file:
        out += [f"**Deck:** `{rep.deck_file}` ({rep.slide_count} slides)", ""]
    out += ["## Songs", "", "| # | Song | Key | Tempo | Intro | Slides | Read by |", "|---|---|---|---|---|---|---|"]
    for s in rep.songs:
        label = "기도찬양" if s["kind"] == "prayer" else str(s["number"])
        tempo = f"♩={s['tempo']}" if s["tempo"] else ""
        cells = [label, s["title"], s["musical_key"] or "?", tempo, s["intro"], str(s["slides"]), s["source"]]
        out.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    out.append("")
    for s in rep.songs:
        out.append(f"**{s['title']}** — form: `{s['form'] or '(not read)'}`")
        for n in s["sheet_notes"]:
            out.append(f"  - {n}")
    out += ["", "## Repeats added", "", _bullets(rep.repeats_added)]
    out += ["", "## Shortened 광고 titles", "",
            _bullets([f"{t['original']} → {t['shortened']}" for t in rep.shortened_titles])]
    out += ["", "## Notes on the 광고 card (followed, not shown)", "", _bullets(rep.ads_notes)]
    out += ["", "## Missing lyrics, images or QR codes", "", _bullets(rep.missing)]
    out += ["", "## Other [자막2] items in the 큐시트", ""]
    if rep.other_jamak2:
        for item in rep.other_jamak2:
            content = f" — {item['content'].replace(chr(10), ' / ')}" if item["content"] else ""
            out.append(f"- **{item['cue']}**: {item['task']}{content}")
    else:
        out.append("- 없음")
    out += ["", "## Warnings", "", _bullets(rep.warnings)]
    qa = rep.qa or {}
    if qa:
        out += ["", "## QA", "", f"- {'passed' if qa.get('ok') else 'problems found'}: " + "; ".join(qa.get("checks", []))]
        out += [f"- {p}" for p in qa.get("problems", [])]
        if qa.get("render_note"):
            out.append(f"- preview: {qa['render_note']}" + (f" ({', '.join(qa['previews'])})" if qa.get("previews") else ""))
    ai = rep.ai or {}
    if ai:
        cost = ai.get("estimated_cost_usd")
        out += ["", "## AI usage", "",
                f"- requests: {ai.get('requests', 0)}, cache hits: {ai.get('cache_hits', 0)}, "
                f"model: {', '.join(ai.get('models', [])) or ai.get('model', '-')}",
                f"- tokens: in {ai.get('input_tokens', 0)} (+cache read {ai.get('cache_read_input_tokens', 0)}, "
                f"write {ai.get('cache_creation_input_tokens', 0)}), out {ai.get('output_tokens', 0)}"
                + (f" — about ${cost:.2f}" if isinstance(cost, (int, float)) else "")]
        out += [f"- error: {e}" for e in ai.get("errors", [])]
        if ai.get("note"):
            out.append(f"- {ai['note']}")
    return "\n".join(out) + "\n"


def failed_line(service_date: str, error: str) -> str:
    """The summary of a run that failed: its date and the first line of the error."""
    lines = error.strip().splitlines()
    reason = lines[0].strip() if lines else "see the report"
    if len(reason) > 300:
        reason = reason[:299] + "…"
    return f"{service_date} 자막2: failed — {reason}"


def summary_line(rep: Report) -> str:
    if rep.status == "failed":  # a failed run has no slides or songs to list; say why it failed
        return failed_line(rep.service_date, rep.error)
    songs = ", ".join(f"{s['title']} ({s['musical_key'] or '?'})" for s in rep.songs) or "no songs"
    bits = [f"{rep.service_date} 자막2: {rep.status}", f"{rep.slide_count} slides", songs]
    if rep.missing:
        bits.append(f"{len(rep.missing)} missing")
    if rep.warnings:
        bits.append(f"{len(rep.warnings)} warnings")
    return " · ".join(bits)


__all__ = ["Report", "build_report", "failed_line", "other_jamak2_items", "summary_line", "to_markdown"]

