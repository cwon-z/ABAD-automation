"""The one AI step: reading each song's sheet music (and its handwritten notes).

* One request per song, sent in parallel; nothing else in the deck uses AI (a 광고 title that
  rule-based shortening can't fit is the only other, rare, call).
* Answers are cached on disk under a hash of everything they depend on (sheet images, lyrics,
  전달사항, prompt and model), so re-running a week costs nothing unless something changed.
* The model never writes slides. It returns where the cue slides go, bar counts, players and
  short operator notes; `arrangement.validate_and_repair` then checks that against the lyrics.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .arrangement import Arrangement
from .config import Settings
from .lyrics import Stanza
from .model import Song
from .textfit import PAPERLOGY, estimate_em

log = logging.getLogger(__name__)

PROMPT_VERSION = "2026-12-06.2"
MAX_TOKENS = 32000
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Vision limits for current models: long edge 2576 px and 4784 visual tokens,
# one token per 28×28 px patch. Images are resized client-side to fit both.
MAX_EDGE = 2576
MAX_VISUAL_TOKENS = 4784
PATCH = 28

# USD per million tokens: input, output, cache read. Cache writes (5-minute) cost 1.25 × input.
# The Opus 5 and Opus 4.8 rows are for requests that a server-side fallback finished.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def price_of(model: str) -> tuple[float, float, float] | None:
    """Prices for a model id, also for dated ids such as claude-opus-4-8-20260101 (longest match wins)."""
    names = [name for name in PRICES if model == name or model.startswith(name + "-")]
    return PRICES[max(names, key=len)] if names else None


def token_cost(model: str, usage: Any) -> float | None:
    price = price_of(model or "")
    if price is None:
        return None
    pin, pout, pread = price
    tokens = {name: int(getattr(usage, name, 0) or 0) for name in TOKEN_FIELDS}
    return (
        tokens["input_tokens"] * pin
        + tokens["cache_creation_input_tokens"] * pin * 1.25
        + tokens["cache_read_input_tokens"] * pread
        + tokens["output_tokens"] * pout
    ) / 1_000_000


def answer_texts(content: Any) -> list[str]:
    """The answer's text, to parse as JSON; then, if there is one, the text after the last model switch.

    If a model declines partway through a streamed answer and a fallback model takes over, the API
    keeps what was already written, puts a `fallback` block at the switch and the next model goes on
    from there, so normally all text blocks together are the answer. Should they not parse together,
    the text after the last switch is tried on its own.
    """
    blocks = list(content or [])

    def text_of(part: list[Any]) -> str:
        return "".join(getattr(b, "text", "") or "" for b in part if getattr(b, "type", "") == "text")

    texts = [text_of(blocks)]
    switches = [i for i, b in enumerate(blocks) if getattr(b, "type", "") == "fallback"]
    if switches:
        after = text_of(blocks[switches[-1] + 1:])
        if after and after != texts[0]:
            texts.append(after)
    return texts

ARRANGEMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["key", "tempo", "form", "sheet_notes", "intro", "title_note", "items", "warnings"],
    "properties": {
        "key": {"type": "string"},
        "tempo": {"type": "string"},
        "form": {"type": "string"},
        "sheet_notes": {"type": "array", "items": {"type": "string"}},
        "intro": {
            "type": "object",
            "additionalProperties": False,
            "required": ["bars", "players"],
            "properties": {"bars": {"type": "integer"}, "players": {"type": "string"}},
        },
        "title_note": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["type", "stanza", "section", "bars", "players", "note"],
                "properties": {
                    "type": {"type": "string", "enum": ["lyrics", "interlude", "outro"]},
                    "stanza": {"type": "integer"},
                    "section": {"type": "string"},
                    "bars": {"type": "integer"},
                    "players": {"type": "string"},
                    "note": {"type": "string"},
                },
            },
        },
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
}

TITLE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title"],
    "properties": {"title": {"type": "string"}},
}

SYSTEM_PROMPT = """\
You prepare the lyric-prompter slides for one song of a Korean church youth service. Another \
program builds the slides; you decide, from the song's sheet music, the order of the slides, \
where the instrumental cue slides go, and short notes for the slide operator.

# What you get
- The song: its title and whether it is one of the 경배와 찬양 songs or the 기도찬양 (the \
prayer song after the sermon).
- 전달사항: a message from the worship team. Where it disagrees with the sheet, it wins.
- The lyrics, already split into numbered stanzas. Each stanza becomes one or more slides. \
"gap=2" means the lyrics file has an extra blank line before that stanza, which usually marks \
an instrumental break there. A stanza may also show a section label or a repeat mark (x2) found \
in the lyrics file.
- The sheet music. Its top usually has the form ("road map") in print, e.g. \
"Intro(8) - V1 V1 P.c C - Inter1(4) - V2 P.c C Inter2(8) - B B B B - C C - Outro(8)", with \
small printed hints under it ("물고 Inter": go straight from the end of the chorus into the \
interlude; Build; Max; "1도로 끊기": end on the I chord) and handwritten notes (who plays or \
sings: 인도자 Solo, 싱어 in, 악기 in, Full Band, 피아노+신디, 드럼; dynamics such as >>, Max). \
Lines like "Intro, Inter1, Outro: 첫 줄" say which bars are played. "C,B: 도돌이표 포함 x" means \
the repeat signs of C and B are not taken again. Section labels (V, P.c, C, C2, B) sit at the \
left of the staves; the key comes from the key signature and chords; the tempo is "♩ = N".

# What you return (JSON matching the schema)
- key: e.g. "B♭", "A♭", "F", "F#m" (use ♭ and ♯ for flats and sharps).
- tempo: the BPM number only, e.g. "82"; "" if none is written.
- form: the road map as written on the sheet.
- sheet_notes: other things written on the sheet worth passing on, one short Korean line each.
- intro.bars: the intro length in bars: Intro(8) → 8, Int(2+8) → 10, "(+1)" adds one bar; 0 if \
there is no intro. intro.players: who plays it, short. "Full band" when the sheet says Full or \
Full Band, or doesn't restrict it; otherwise the instruments as written, joined with " + " (e.g. \
"피아노 + 신디"). For Int(2+8) with "only 드럼" and then "악기 in": "드럼 2 + 악기 8".
- title_note: for the title slide. Start with "KEY · ♩=TEMPO." (just "KEY." without a tempo), \
then the points that hold for the whole song: which bars the intro and interludes use, chord \
loops, which repeat signs are not taken, and anything in the 전달사항 that applies to the \
whole song. For the 기도찬양 the title slide shows no intro line, so put the intro in the \
title_note too (e.g. "F. Intro 4마디 후 V 시작.").
- items: the slides after the title slide, in performance order:
  - {"type": "lyrics", "stanza": k} for the lyric stanzas.
  - {"type": "interlude", "bars": n, "players": …} where the band plays between sung parts \
(Inter, Interlude, 간주). players only if the sheet says who plays that interlude (for example \
it is listed under "Full Band"); otherwise "".
  - {"type": "outro", "bars": n, "players": …} where the form has an Outro or Ending, normally \
last. If the sheet or the 전달사항 has a part sung after it (e.g. "Outro 후 목소리로 두 번"), put \
those stanzas after the outro item.
  - section: the section the stanza or cue belongs to (V1, V2, P.c, C, C2, B, Inter1, Outro …).
  - stanza is 0 for interlude and outro items; bars and players are 0 and "" for lyrics.
- warnings: what you couldn't read or what doesn't add up, short Korean lines. Empty if none.

# Matching stanzas to the form
The lyrics are written out in singing order, so stanza k is the k-th sung part. Use every stanza \
from 1 to N exactly once, in order. A stanza can be one pass of a section or more (for example, \
two stanzas can each cover two of four B passes). Place each interlude by following the form: \
"V1 V1 P.c C - Inter1(4)" puts the interlude after the stanzas of that first C. The gap=2 hints \
usually agree with the form; if they don't, trust the sheet and add a warning.

Only repeat a stanza (use a stanza number again) when the form clearly sings a part more times \
than the lyrics contain, and then add a warning saying what you repeated and why. Never drop or \
reorder stanzas.

# Notes (Korean)
Write each note like a stage manager's cue: short and factual, full sentences ending in a \
period. Put it on the slide where the thing happens; most lyric slides have no note (""). Cover: \
who sings when it isn't everyone (인도자 솔로, 싱어 in), dynamics (점점 크게, 최대 강도(Max), \
작게), "물고" transitions into an interlude or outro, held notes ("C(+1)"), how the song ends \
(rit., 1도 화음으로 끊기), which passes a stanza covers when a section repeats, and anything \
from the 전달사항 at the slide it concerns (e.g. 카메라 요청). Interlude and outro notes say what \
is played. Examples:
- "첫 번째 V1은 인도자 솔로."
- "후렴 끝을 물고 첫 간주로 연결."
- "Inter1. 악보 첫 줄을 연주."
- "Inter2. 25~28마디를 두 번 연주."
- "브리지 첫 두 번. 네 번에 걸쳐 점점 크게(build)."
- "두 번의 후렴을 최대 강도(Max)로."
- "C(+1). 마지막 음을 한 마디 더 유지한 후 다음 V로."
- "마지막 후렴 끝에서 rit. 후 1도 화음으로 끊기."
- "Full band. 악보 첫 줄. 마지막에 1도 화음으로 끊기."
- title_note: "B♭ · ♩=82. 인트로, 첫 간주, 아웃트로는 악보 첫 줄. C와 B는 도돌이표를 별도로 \
반복하지 않음."
When the 전달사항 contradicts the sheet, follow the 전달사항 and say so at that slide, e.g. \
"전달사항 우선. 이 P.c의 악보에는 인도자 Solo라고 적혀 있으나 실제로는 솔로 없음."
Don't copy lyrics into notes, and don't add anything that isn't on the sheet or in the 전달사항.
"""


class AIError(RuntimeError):
    pass


@dataclass
class AIUsage:
    requests: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    models: list[str] = field(default_factory=list)
    fallbacks: int = 0  # requests that a fallback model finished
    errors: list[str] = field(default_factory=list)
    _cost: float = 0.0
    _cost_known: bool = True
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def add(self, model: str, usage: Any) -> None:
        # With a server-side fallback, usage.iterations has one entry per model that ran (each billed at
        # its own model's price); without one there are no iterations and the top-level counts are used.
        parts = [it for it in (getattr(usage, "iterations", None) or [])
                 if getattr(it, "type", "") in ("message", "fallback_message")]
        priced = [(getattr(it, "model", None) or model, it) for it in parts] or [(model, usage)]
        with self._lock:
            self.requests += 1
            if any(getattr(it, "type", "") == "fallback_message" for it in parts):
                self.fallbacks += 1
            for part_model, part in priced:
                if part_model and part_model not in self.models:
                    self.models.append(part_model)
                for name in TOKEN_FIELDS:
                    setattr(self, name, getattr(self, name) + int(getattr(part, name, 0) or 0))
                cost = token_cost(part_model, part)
                if cost is None:
                    self._cost_known = False
                else:
                    self._cost += cost

    def cost_usd(self) -> float | None:
        """Estimated cost of the requests so far, or None if one used a model without a known price."""
        with self._lock:
            return self._cost if self._cost_known else None

    def to_dict(self) -> dict[str, Any]:
        # Not dataclasses.asdict: it would try to deep-copy the lock.
        with self._lock:
            data = {f.name: copy.copy(getattr(self, f.name)) for f in fields(self) if not f.name.startswith("_")}
        cost = self.cost_usd()
        data["estimated_cost_usd"] = round(cost, 4) if cost is not None else None
        return data


@dataclass
class SongJob:
    key: str  # worship-1 … / prayer-1
    kind: str  # worship | prayer
    number: int
    song: Song
    stanzas: list[Stanza]
    run_dir: Path

    @property
    def sheet_paths(self) -> list[Path]:
        return [self.run_dir / im.path for im in self.song.images if im.status == "downloaded" and im.path]


# -- images -------------------------------------------------------------------------------------
def _tokens(w: int, h: int) -> int:
    return math.ceil(w / PATCH) * math.ceil(h / PATCH)


def fit_size(w: int, h: int) -> tuple[int, int]:
    """Largest size (aspect kept, never upscaled) within the model's edge and token limits."""
    scale = min(1.0, MAX_EDGE / max(w, h), math.sqrt(MAX_VISUAL_TOKENS * PATCH * PATCH / (w * h)))
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    while _tokens(nw, nh) > MAX_VISUAL_TOKENS:
        scale *= 0.99
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    return nw, nh


def _encode(im: Image.Image) -> tuple[str, str]:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90, optimize=True)
    return "image/jpeg", base64.standard_b64encode(buf.getvalue()).decode("ascii")


def prepare_sheet(path: Path) -> list[tuple[str, str, str]]:
    """(label, media_type, base64) parts for one sheet page. A page that had to be shrunk a lot is
    also sent as two zoomed halves so small handwriting stays legible."""
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(bg, im)
        im = im.convert("RGB")
    w, h = im.size
    nw, nh = fit_size(w, h)
    parts = [("", *_encode(im if (nw, nh) == (w, h) else im.resize((nw, nh), Image.LANCZOS)))]
    if nw / w < 0.75:
        for label, box in (("위쪽 절반 확대", (0, 0, w, h // 2 + h // 20)), ("아래쪽 절반 확대", (0, h // 2 - h // 20, w, h))):
            half = im.crop(box)
            hw, hh = fit_size(*half.size)
            parts.append((label, *_encode(half.resize((hw, hh), Image.LANCZOS) if (hw, hh) != half.size else half)))
    return parts


# -- request -------------------------------------------------------------------------------------
def describe_song(job: SongJob) -> str:
    song = job.song
    if job.kind == "prayer":
        head = f"Song: 「{song.title}」 — the 기도찬양 (prayer song)."
    else:
        head = f"Song: 「{song.title}」 — 경배와 찬양 song {job.number}."
    lines = [head, "", f"전달사항: {song.delivery_note.strip() or '(없음)'}", "", f"Lyrics ({len(job.stanzas)} stanzas):"]
    for st in job.stanzas:
        meta = [f"gap={st.gap_before}"]
        if st.label:
            meta.append(f"label={st.label}")
        if st.repeat_mark:
            meta.append(f"repeat mark={st.repeat_mark}")
        lines.append(f"[{st.index}] ({', '.join(meta)})")
        lines.extend(st.lines)
    return "\n".join(lines)


def cache_key(job: SongJob, settings: Settings) -> str:
    payload = {
        "prompt": PROMPT_VERSION,
        "schema": hashlib.sha256(json.dumps(ARRANGEMENT_SCHEMA, sort_keys=True).encode()).hexdigest(),
        "model": settings.model,
        "effort": settings.effort,
        "song": describe_song(job),
        "images": [im.sha256 for im in job.song.images if im.status == "downloaded"],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class SheetReader:
    def __init__(self, settings: Settings, client: Any = None):
        self.settings = settings
        self.usage = AIUsage()
        self._client = client
        self.cache_dir = settings.cache_dir / "arrangements"

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(max_retries=3, timeout=600.0)
        return self._client

    def _request_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        value = self.settings.ai_fallbacks.strip()
        if value.lower() in ("", "off", "none", "false", "0"):
            return kwargs
        if self.settings.model.startswith("claude-haiku"):
            return kwargs  # Haiku has no server-side fallback; a list of models would be rejected
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default" if value.lower() == "default" else [
            {"model": m.strip()} for m in value.split(",") if m.strip()
        ]
        return kwargs

    def _call(self, content: list[dict], schema: dict, effort: str, max_tokens: int, system: str) -> tuple[dict, str]:
        with self.client.beta.messages.stream(
            model=self.settings.model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            **self._request_kwargs(),
        ) as stream:
            message = stream.get_final_message()
        self.usage.add(getattr(message, "model", "") or self.settings.model, getattr(message, "usage", None))
        if message.stop_reason == "refusal":
            raise AIError("the model declined this request (stop_reason=refusal)")
        if message.stop_reason == "max_tokens":
            raise AIError(f"the answer was cut off at max_tokens={max_tokens}")
        error: json.JSONDecodeError | None = None
        for text in answer_texts(message.content):
            try:
                return json.loads(text), getattr(message, "model", "") or self.settings.model
            except json.JSONDecodeError as exc:
                error = error or exc
        raise AIError(f"the answer was not valid JSON ({error or 'no text'})")

    # -- songs ------------------------------------------------------------------------------
    def read(self, job: SongJob) -> Arrangement:
        key = cache_key(job, self.settings)
        cached = self._cache_get(key)
        if cached is not None:
            try:
                arr = Arrangement.from_dict(cached.get("arrangement"))
            except ValueError:
                log.warning("ignoring an unreadable cache entry for %s", job.song.title)
            else:
                with self.usage._lock:
                    self.usage.cache_hits += 1
                arr.source = "cache"
                return arr
        content: list[dict[str, Any]] = [{"type": "text", "text": describe_song(job)}]
        sheets = job.sheet_paths
        content.append({"type": "text", "text": f"Sheet music: {len(sheets)} page(s) follow."})
        for page, path in enumerate(sheets, 1):
            for label, media_type, data in prepare_sheet(path):
                caption = f"Page {page}" + (f" ({label})" if label else "")
                content.append({"type": "text", "text": caption})
                content.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
        content.append({"type": "text", "text": "Return the arrangement for this song as JSON."})
        data, served_by = self._call(content, ARRANGEMENT_SCHEMA, self.settings.effort, MAX_TOKENS, SYSTEM_PROMPT)
        try:
            arr = Arrangement.from_dict(data)
        except ValueError as exc:
            raise AIError(f"the answer was not an arrangement ({exc})") from None
        self._cache_put(key, {"arrangement": data, "model": served_by, "song": job.song.title})
        arr.source = "ai"
        return arr

    def read_many(self, jobs: list[SongJob]) -> dict[str, Arrangement | Exception]:
        results: dict[str, Arrangement | Exception] = {}
        if not jobs:
            return results

        def run(job: SongJob) -> tuple[str, Arrangement | Exception]:
            try:
                return job.key, self.read(job)
            except Exception as exc:  # noqa: BLE001 - reported per song, the deck is still built
                log.exception("AI failed for %s", job.song.title)
                with self.usage._lock:
                    self.usage.errors.append(f"{job.song.title}: {exc}")
                return job.key, exc

        with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
            for key, value in pool.map(run, jobs):
                results[key] = value
        return results

    # -- 광고 titles ------------------------------------------------------------------------------
    def shorten_title(self, title: str, capacity_em: float) -> str | None:
        """A shorter 광고 title that fits in capacity_em (Paperlogy em), or None.

        An answer that is still too wide gets one retry with its measured width; only an answer
        that fits is returned and cached.
        """
        key = hashlib.sha256(
            json.dumps(["title", PROMPT_VERSION, self.settings.model, title, round(capacity_em, 2)],
                       ensure_ascii=False).encode()
        ).hexdigest()
        cached = self._cache_get(key)
        if cached is not None:
            short = str(cached.get("title", "")).strip()
            if short and estimate_em(short, PAPERLOGY) <= capacity_em:
                with self.usage._lock:
                    self.usage.cache_hits += 1
                return short
        prompt = (
            "This is the title of an announcement slide for a Korean church youth service. It must fit "
            f"on one line: at most {capacity_em:.1f} width units, where a Korean syllable is 1 unit, a capital "
            "letter 0.72, a digit 0.62, a lower-case letter 0.6, a space 0.28 and punctuation about 0.35. "
            f"The title now measures {estimate_em(title, PAPERLOGY):.1f} units. Shorten it, keeping the meaning "
            "and the key words people will look for; drop organisation names, quotes and filler first. "
            f"Reply with the shortened title only.\n\nTitle: {title}"
        )
        retry = ""
        for _ in range(2):
            data, served_by = self._call([{"type": "text", "text": prompt + retry}], TITLE_SCHEMA, "low", 4000,
                                         "You shorten Korean slide titles.")
            short = str(data.get("title", "") if isinstance(data, dict) else "").strip()
            width = estimate_em(short, PAPERLOGY)
            if short and width <= capacity_em:
                self._cache_put(key, {"title": short, "model": served_by, "original": title})
                return short
            retry = (f"\n\nAn earlier answer, “{short}”, measures {width:.1f} units, over the "
                     f"{capacity_em:.1f}-unit limit. Make it shorter.")
        return None

    # -- cache --------------------------------------------------------------------------------------
    def _cache_get(self, key: str) -> dict | None:
        path = self.cache_dir / f"{key}.json"
        if not path.exists():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def _cache_put(self, key: str, value: dict) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        value = {**value, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "prompt_version": PROMPT_VERSION}
        tmp = self.cache_dir / f"{key}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.cache_dir / f"{key}.json")


__all__ = ["AIError", "AIUsage", "SheetReader", "SongJob", "cache_key", "describe_song", "fit_size", "prepare_sheet"]
