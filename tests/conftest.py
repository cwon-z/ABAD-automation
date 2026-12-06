"""Shared test fixtures.

Everything here is synthetic: the lyrics and announcements are invented and the images are drawn
on the fly, so the tests run anywhere and the repository holds no real service data.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from PIL import Image, ImageDraw

from abad.config import Settings
from abad.model import AdCard, Attachment, Cue, ServiceData, Song, SongCard

HUB_URL = "https://www.notion.so/example/Example-Hub-0123456789abcdef0123456789abcdef"
SERVICE_DATE = "2030-03-03"  # a Sunday

LYRICS_A = """새벽을 깨우는 작은 노래
그 빛을 따라 걸어가리

넓은 들판 위로 바람 불어올 때
나의 노래도 함께 흐르네

우리 함께 노래해
끝없는 그 사랑을


넓은 들판 위로 바람 불어올 때
나의 노래도 함께 흐르네

우리 함께 노래해
끝없는 그 사랑을
영원히 영원히
"""

LYRICS_B = """V1
고요한 강가에 앉아
흐르는 물소리 듣네

a
작은 돌 하나 손에 쥐고
오늘을 감사하네 x2
"""

LYRICS_C = """[Verse]
조용히 무릎 꿇고
마음을 드리네

[Chorus]
이 시간 여기에서
새 힘을 얻네
"""

LONG_TITLE = "청년부 '함께 걷는 겨울' 연합 수련회 참가 신청 및 회비 납부 안내"

ADS = f"""● 새가족 환영
처음 오신 분들을 환영합니다. 예배 후 로비 안내 데스크에서 새가족 등록을 도와드립니다.

● 겨울 수련회 신청
- 일시 : 2030년 1월 15일(화) 오후 7시 30분
- 장소 : 본당 2층
- 회비 : 80,000원
아래 QR 코드로 1월 10일까지 신청해 주세요.

● 청년부 사진 공모전
첨부한 이미지 띄워주세요

● {LONG_TITLE}
수련회 참가를 원하시는 분들은 이번 주까지 신청서를 내 주세요.
"""


# -- environment -----------------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never see the developer's ABAD_* settings or a real API key."""
    for name in list(os.environ):
        if name.startswith("ABAD_") or name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", hub_url=HUB_URL, render=False, ai_enabled=False, keep_runs=0)


# -- images ----------------------------------------------------------------------------------------
def _sheet(size: tuple[int, int]) -> Image.Image:
    im = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(im)
    w, h = size
    for top in range(h // 10, h - 40, h // 9):
        for k in range(5):
            y = top + k * 12
            draw.line([(40, y), (w - 40, y)], fill="black", width=2)
    return im


def qr_image(size: int = 330, seed: int = 7, modules: int = 25, quiet: int = 4,
             dark: tuple[int, int, int] = (0, 0, 0)) -> Image.Image:
    """A QR-code-like symbol: a finder pattern in three corners, timing patterns and random data
    modules, in a white margin `quiet` modules wide. Not a readable code, but drawn like one."""
    rng = random.Random(seed)
    n = modules
    cells = [[rng.random() < 0.5 for _ in range(n)] for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # 7 × 7 finder patterns, each in a light border
        for r in range(max(r0 - 1, 0), min(r0 + 8, n)):
            for c in range(max(c0 - 1, 0), min(c0 + 8, n)):
                cells[r][c] = max(abs(r - r0 - 3), abs(c - c0 - 3)) in (0, 1, 3)
    for k in range(8, n - 8):
        cells[6][k] = cells[k][6] = k % 2 == 0
    im = Image.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(im)
    step = size / (n + 2 * quiet)
    for r in range(n):
        for c in range(n):
            if cells[r][c]:
                x, y = (c + quiet) * step, (r + quiet) * step
                draw.rectangle([x, y, x + step - 1, y + step - 1], fill=dark)
    return im


def poster_image(size: tuple[int, int], seed: int = 1) -> Image.Image:
    """A colourful poster: a coloured ground with shapes and a dark band of "text"."""
    rng = random.Random(seed)
    w, h = size
    im = Image.new("RGB", size, (rng.randrange(20, 80), rng.randrange(60, 140), rng.randrange(140, 220)))
    draw = ImageDraw.Draw(im)
    for _ in range(6):
        x, y, r = rng.randrange(w), rng.randrange(h), rng.randrange(min(w, h) // 10, min(w, h) // 3)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(rng.randrange(200, 256), rng.randrange(120, 220), 40))
    draw.rectangle([w // 10, h * 7 // 10, w * 9 // 10, h * 8 // 10], fill=(250, 250, 250))
    return im


def _qr(size: int) -> Image.Image:
    return qr_image(size)


def _poster(size: tuple[int, int]) -> Image.Image:
    return poster_image(size)


def make_attachment(run_dir: Path, name: str, image: Image.Image, caption: str = "") -> Attachment:
    assets = run_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    path = assets / name
    image.save(path)
    data = path.read_bytes()
    return Attachment(
        kind="image",
        name=name,
        block_id=hashlib.md5(name.encode()).hexdigest(),
        source=f"attachment:{name}",
        caption=caption,
        path=str(path.relative_to(run_dir)),
        sha256=hashlib.sha256(data).hexdigest(),
        width=image.width,
        height=image.height,
        status="downloaded",
    )


# -- service data ------------------------------------------------------------------------------------
def make_service(run_dir: Path, *, ads: bool = True, sheets: bool = True) -> ServiceData:
    svc = ServiceData(
        service_date=SERVICE_DATE,
        hub_page_id="01234567-89ab-cdef-0123-456789abcdef",
        hub_url=HUB_URL,
        fetched_at="2030-03-01T12:00:00+09:00",
        source="test",
    )
    svc.cues = [
        Cue(id="c1", title="예배 전 기도", remarks="[자막2] BGM OFF"),
        Cue(id="c2", title="경배와 찬양", remarks="[자막2] 가사"),
        Cue(id="c3", title="영상", content="공동체 소개 영상 (40초)", remarks="[자막2] 영상 송출"),
        Cue(id="c4", title="광고", remarks="[자막2] 광고 슬라이드"),
        Cue(id="c5", title="기도찬양", remarks="[자막2] 가사"),
    ]
    sheet_a = [make_attachment(run_dir, "sheet_a.png", _sheet((2480, 3508)))] if sheets else []  # A4, 300 dpi
    sheet_c = [make_attachment(run_dir, "sheet_c.png", _sheet((1200, 900)))] if sheets else []
    songs = [
        Song(heading="1번곡 새벽을 여는 노래", title="새벽을 여는 노래", number=1, block_id="s1",
             delivery_note="2절 뒤 간주는 건반만", images=sheet_a, code_lyrics=LYRICS_A, lyrics=LYRICS_A,
             lyrics_source="code"),
        Song(heading="2번곡 고요한 강가에서", title="고요한 강가에서", number=2, block_id="s2",
             code_lyrics=LYRICS_B, lyrics=LYRICS_B, lyrics_source="code"),
    ]
    svc.worship = SongCard(page_id="w1", title=f"{SERVICE_DATE} 경배와 찬양", category="경배와찬양", songs=songs)
    svc.prayer = SongCard(
        page_id="p1", title=f"{SERVICE_DATE} 기도찬양", category="기도찬양",
        songs=[Song(heading="조용한 기도", title="조용한 기도", block_id="s3", images=sheet_c,
                    code_lyrics=LYRICS_C, lyrics=LYRICS_C, lyrics_source="code")],
    )
    svc.issues.append(f"{svc.worship.title} / 2번곡 고요한 강가에서: 악보 이미지가 없습니다.")
    if ads:
        svc.ads = AdCard(
            page_id="a1",
            title=f"{SERVICE_DATE} 광고",
            code_text=ADS,
            images=[
                make_attachment(run_dir, "qr_camp.png", _qr(330), caption="수련회 신청 QR"),
                make_attachment(run_dir, "poster.png", _poster((1600, 900))),
            ],
        )
    return svc


def fake_fetch(**kwargs: Any) -> Callable[..., ServiceData]:
    """A stand-in for abad.notion.fetch_service that writes the synthetic week into the run folder."""

    def fetch(service_date, settings, run_dir):  # noqa: ANN001 - same signature as fetch_service
        return make_service(run_dir, **kwargs)

    return fetch


# -- a fake Claude client ------------------------------------------------------------------------------
ARRANGEMENT_A = {
    "key": "G",
    "tempo": "72",
    "form": "Intro V1 V2 C | Interlude | V2 C C Outro",
    "sheet_notes": ["2절 뒤 간주 8마디 (건반)", "마지막 후렴 D.S."],
    "intro": {"bars": 4, "players": "Full band"},
    "title_note": "G · ♩=72.",
    "items": [
        {"type": "lyrics", "stanza": 1, "section": "V1", "bars": 0, "players": "", "note": ""},
        {"type": "lyrics", "stanza": 2, "section": "V2", "bars": 0, "players": "", "note": ""},
        {"type": "lyrics", "stanza": 3, "section": "C", "bars": 0, "players": "", "note": ""},
        {"type": "interlude", "stanza": 0, "section": "", "bars": 8, "players": "건반", "note": "전달사항 우선: 건반만."},
        {"type": "lyrics", "stanza": 4, "section": "V2", "bars": 0, "players": "", "note": ""},
        {"type": "lyrics", "stanza": 5, "section": "C", "bars": 0, "players": "", "note": ""},
        {"type": "lyrics", "stanza": 3, "section": "C", "bars": 0, "players": "", "note": "D.S. 표시에 따라 후렴 한 번 더."},
        {"type": "outro", "stanza": 0, "section": "", "bars": 4, "players": "Full band", "note": ""},
    ],
    "warnings": [],
}
SHORT_TITLE = "겨울 연합 수련회 신청·회비 안내"


class FakeClient:
    """Answers `client.beta.messages.stream(...)` like the Anthropic SDK, from canned replies."""

    def __init__(self, replies: dict[str, dict | str] | None = None, title: str = SHORT_TITLE):
        self.replies = replies if replies is not None else {"새벽을 여는 노래": ARRANGEMENT_A}
        self.title = title
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kwargs: Any) -> "_Stream":
        self.calls.append(kwargs)
        first = kwargs["messages"][0]["content"][0]["text"]
        m = re.search(r"Song: 「(.+?)」", first)
        if m is None:  # a 광고 title request
            return _Stream(_message(json.dumps({"title": self.title}, ensure_ascii=False)))
        reply = self.replies.get(m.group(1), "refusal")
        if reply == "refusal":
            return _Stream(_message("", stop_reason="refusal"))
        return _Stream(_message(json.dumps(reply, ensure_ascii=False)))

    def song_calls(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if "Song: 「" in c["messages"][0]["content"][0]["text"]]


class _Stream:
    def __init__(self, message: SimpleNamespace):
        self.message = message

    def __enter__(self) -> "_Stream":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def get_final_message(self) -> SimpleNamespace:
        return self.message


def _message(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        model="claude-opus-5-5",
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1200, output_tokens=800, cache_read_input_tokens=0,
                              cache_creation_input_tokens=3000),
    )
