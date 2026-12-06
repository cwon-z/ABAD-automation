"""Normalized weekly service data. It is saved as service.json in every run so a
deck can be rebuilt later without Notion."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, get_args, get_origin, get_type_hints


def title_key(title: str) -> str:
    """A song title for matching: without a "N번곡" prefix, spaces, punctuation or letter case."""
    title = re.sub(r"^\s*\d+\s*번\s*곡\s*[.:)\-]?\s*", "", str(title))
    return re.sub(r"[\W_]+", "", title).lower()


@dataclass
class Attachment:
    kind: str  # "image" | "file"
    name: str  # file name shown in Notion
    block_id: str
    source: str = ""  # "attachment:<uuid>:<name>" or an external URL; "" for an empty slot
    caption: str = ""
    path: str = ""  # path relative to the run directory, once downloaded
    sha256: str = ""
    width: int = 0
    height: int = 0
    status: str = "pending"  # pending | downloaded | empty | failed: <reason>

    @property
    def is_square(self) -> bool:
        if not self.width or not self.height:
            return False
        return abs(self.width - self.height) / max(self.width, self.height) < 0.04


@dataclass
class Song:
    heading: str  # e.g. "1번곡 새벽을 여는 노래"
    title: str  # "새벽을 여는 노래"
    number: int = 0  # N from "N번곡", 0 if absent
    block_id: str = ""
    delivery_note: str = ""  # 전달사항 (template placeholder removed)
    images: list[Attachment] = field(default_factory=list)
    files: list[Attachment] = field(default_factory=list)
    code_lyrics: str = ""
    file_lyrics: str = ""
    lyrics: str = ""  # the text used for the slides
    lyrics_source: str = "none"  # code | file | none


@dataclass
class SongCard:
    page_id: str
    title: str
    category: str  # 경배와찬양 | 기도찬양
    url: str = ""
    date_property: str = ""
    songs: list[Song] = field(default_factory=list)


@dataclass
class AdCard:
    page_id: str
    title: str
    url: str = ""
    code_text: str = ""
    images: list[Attachment] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)


@dataclass
class Cue:
    id: str
    title: str  # 순서
    content: str = ""  # 내용
    responsible: str = ""  # 담당
    remarks: str = ""  # 비고
    db_page_ids: list[str] = field(default_factory=list)
    order_key: str = ""


@dataclass
class ServiceData:
    service_date: str  # YYYY-MM-DD
    hub_page_id: str
    hub_url: str
    fetched_at: str = ""
    source: str = "notion-public"
    cues: list[Cue] = field(default_factory=list)
    worship: SongCard | None = None
    prayer: SongCard | None = None
    ads: AdCard | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def yymmdd(self) -> str:
        return self.service_date[2:4] + self.service_date[5:7] + self.service_date[8:10]

    def cue(self, *names: str) -> Cue | None:
        wanted = {_norm(n) for n in names}
        for cue in self.cues:
            if _norm(cue.title) in wanted:
                return cue
        return None

    # -- persistence -------------------------------------------------------
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    def save(self, path: Path) -> None:
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ServiceData":
        return from_dict(cls, json.loads(Path(path).read_text(encoding="utf-8")))


def _norm(text: str) -> str:
    return "".join(text.split())


def from_dict(cls: Any, data: Any) -> Any:
    """Rebuild nested dataclasses from plain JSON data."""
    if data is None:
        return None
    if is_dataclass(cls):
        hints = get_type_hints(cls)
        kwargs = {}
        for f in fields(cls):
            if f.name in data:
                kwargs[f.name] = _convert(hints[f.name], data[f.name])
        return cls(**kwargs)
    return data


def _convert(tp: Any, value: Any) -> Any:
    if value is None:
        return None
    origin = get_origin(tp)
    if origin is list:
        (item_tp,) = get_args(tp)
        return [_convert(item_tp, v) for v in value]
    if origin is not None:  # Optional[X] / X | None
        for arg in get_args(tp):
            if arg is not type(None):
                return _convert(arg, value)
    if is_dataclass(tp):
        return from_dict(tp, value)
    return value
