"""The ordered slide list for one week's deck. No PowerPoint code here: `writer` renders it.

Order (spec §2): 예배 전 기도 → 경배와 찬양 → songs → 기도 바로 시작해주세요! → theme →
광고 → theme → 기도찬양 → closing. No blank slides.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Union
from urllib.parse import urlsplit

from ..ads import AdImageLayout, AdsResult, AdSlideLayout
from ..arrangement import Arrangement
from ..config import Settings
from ..lyrics import Stanza, chunk_lines
from ..model import ServiceData, Song
from ..textfit import (
    LYRIC_MAX,
    PRAYER_START_SIZE,
    SECTION_SIZE,
    SONG_TITLE_MAX,
    fit_prompter_size,
)

PRAYER_START_TEXT = "기도 바로 시작해주세요!"


@dataclass
class PrompterSlide:
    lines: list[str]
    size: float
    full: bool = False  # section slides use a full-slide text box
    notes: str = ""
    kind: str = "lyrics"  # section | song_title | prayer_title | lyrics | interlude | outro
    song: str = ""
    type: str = "prompter"


@dataclass
class AdTextSlide:
    title: str
    paragraphs: list[list[str]]
    size: float
    qr_path: str = ""
    qr_descr: str = ""
    notes: str = ""
    type: str = "ad"


@dataclass
class ImageSlide:
    image_path: str
    name: str
    descr: str
    notes: str = ""
    kind: str = "image"  # theme | closing | ad_image
    type: str = "image"


Slide = Union[PrompterSlide, AdTextSlide, ImageSlide]


@dataclass
class SongPlan:
    key: str  # worship-1 … / prayer-1
    kind: str  # worship | prayer
    number: int
    song: Song
    stanzas: list[Stanza]
    arrangement: Arrangement


@dataclass
class DeckPlan:
    service_date: str
    title: str
    subject: str
    slides: list[Slide] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def source_note(svc: ServiceData) -> str:
    # The bare page link, as in the reference deck: Notion's "Copy link" adds ?source=copy_link.
    link = urlsplit(svc.hub_url.strip())._replace(query="", fragment="").geturl()
    return f"출처: {svc.service_date} 아바드 주일 자료\n{link}"


def build_plan(
    svc: ServiceData,
    songs: list[SongPlan],
    ads: AdsResult | None,
    settings: Settings,
    run_dir: Path,
) -> DeckPlan:
    src = source_note(svc)

    def note(extra: str = "") -> str:
        extra = extra.strip()
        return f"{src}\n{extra}" if extra else src

    plan = DeckPlan(
        service_date=svc.service_date,
        title=f"{svc.service_date} 아바드 주일예배 자막2",
        subject="경배와 찬양 · 광고 · 기도찬양",
    )
    add = plan.slides.append

    add(PrompterSlide(["예배 전 기도"], SECTION_SIZE, full=True, notes=note(), kind="section"))
    add(PrompterSlide(["경배와 찬양"], SECTION_SIZE, full=True, notes=note(), kind="section"))
    for sp in (s for s in songs if s.kind == "worship"):
        _song_slides(plan, sp, note)
    add(PrompterSlide([PRAYER_START_TEXT], PRAYER_START_SIZE, full=True, notes=note(), kind="section"))

    theme = ImageSlide(str(settings.asset("theme.jpeg")), settings.theme_name, "theme.jpeg", note(), "theme")
    add(theme)
    ad_slides = _ad_slides(ads, run_dir, note) if ads else []
    if ad_slides:
        plan.slides.extend(ad_slides)
        add(ImageSlide(**{**asdict(theme)}))
    for sp in (s for s in songs if s.kind == "prayer"):
        _song_slides(plan, sp, note)
    add(ImageSlide(str(settings.asset("closing.jpeg")), settings.closing_name, "closing.jpeg", note(), "closing"))
    return plan


def _song_slides(plan: DeckPlan, sp: SongPlan, note) -> None:
    arr, song = sp.arrangement, sp.song
    add = plan.slides.append
    if sp.kind == "prayer":
        lines = [f"기도찬양 | {song.title}"]
        title_note = arr.title_note
        if arr.intro_bars and not re.search(r"intro|인트로", title_note, re.IGNORECASE):
            intro = f"Intro {arr.intro_bars}마디" + (f" ({arr.intro_players})" if arr.intro_players else "")
            title_note = f"{intro}. {title_note}".strip()
        add(PrompterSlide(lines, fit_prompter_size(lines, SONG_TITLE_MAX), notes=note(title_note),
                          kind="prayer_title", song=sp.key))
    else:
        lines = [f"찬양 {sp.number} | {song.title}"]
        if arr.intro_bars:
            lines.append(f"Intro {arr.intro_bars}마디" + (f" | {arr.intro_players}" if arr.intro_players else ""))
        add(PrompterSlide(lines, fit_prompter_size(lines, SONG_TITLE_MAX), notes=note(arr.title_note),
                          kind="song_title", song=sp.key))
    by_index = {st.index: st for st in sp.stanzas}
    for item in arr.items:
        if item.type == "lyrics":
            stanza = by_index.get(item.stanza)
            if stanza is None:
                continue
            for k, chunk in enumerate(chunk_lines(stanza.lines)):
                add(PrompterSlide(chunk, fit_prompter_size(chunk, LYRIC_MAX), notes=note(item.note if k == 0 else ""),
                                  kind="lyrics", song=sp.key))
        elif item.type == "interlude":
            lines = [f"Interlude {item.bars}마디" if item.bars else "Interlude"]
            if item.players:
                lines.append(item.players)
            add(PrompterSlide(lines, fit_prompter_size(lines, LYRIC_MAX), notes=note(item.note),
                              kind="interlude", song=sp.key))
        elif item.type == "outro":
            lines = [f"Outro {item.bars}마디" if item.bars else "Outro"]
            extra = item.note
            if item.players and item.players not in extra:
                extra = f"{item.players}. {extra}".strip()
            add(PrompterSlide(lines, fit_prompter_size(lines, LYRIC_MAX), notes=note(extra),
                              kind="outro", song=sp.key))


def _ad_slides(ads: AdsResult, run_dir: Path, note) -> list[Slide]:
    out: list[Slide] = []
    for layout in ads.slides:
        if isinstance(layout, AdImageLayout):
            if layout.image is None:
                continue
            out.append(ImageSlide(str(run_dir / layout.image.path), layout.title, layout.image.name, note(), "ad_image"))
        elif isinstance(layout, AdSlideLayout):
            qr_path = str(run_dir / layout.qr.path) if layout.qr else ""
            out.append(
                AdTextSlide(
                    title=layout.title,
                    paragraphs=layout.paragraphs,
                    size=layout.size,
                    qr_path=qr_path,
                    qr_descr=f"{layout.title} QR" if layout.qr else "",
                    notes=note(),
                )
            )
    return out


__all__ = [
    "AdTextSlide",
    "DeckPlan",
    "ImageSlide",
    "PRAYER_START_TEXT",
    "PrompterSlide",
    "SongPlan",
    "build_plan",
    "source_note",
]
