"""Runtime settings, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

PACKAGE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = PACKAGE_DIR / "assets"

_NOTION_ID = re.compile(r"([0-9a-f]{32})(?:[?#].*)?$|([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.I)


def notion_page_id(value: str) -> str:
    """Page id (dashed UUID) from a Notion link or a bare id; "" if there is none."""
    value = value.strip()
    m = _NOTION_ID.search(value.split("?")[0].split("#")[0]) or _NOTION_ID.search(value)
    if not m:
        return ""
    raw = (m.group(1) or m.group(2)).replace("-", "").lower()
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def check_timezone(name: str) -> str:
    """name, if it is a time zone this system knows; otherwise a ValueError saying what ABAD_TZ needs."""
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError) as exc:  # an unknown zone raises ZoneInfoNotFoundError, a KeyError
        raise ValueError(f"ABAD_TZ must be an IANA time zone such as Asia/Seoul (got {name[:40]!r})") from exc
    return name


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None or value.strip() == "" else value.strip()


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("ABAD_DATA_DIR", "./data")).resolve())
    # The public "아바드 주일 자료" Notion page (its link is also quoted in every slide's notes).
    hub_url: str = field(default_factory=lambda: _env("ABAD_HUB_URL"))
    # Only needed if a cue-sheet row's DB column is ever empty: the song / 광고 database pages.
    music_db_url: str = field(default_factory=lambda: _env("ABAD_MUSIC_DB_URL"))
    ads_db_url: str = field(default_factory=lambda: _env("ABAD_ADS_DB_URL"))
    notion_base: str = field(default_factory=lambda: _env("ABAD_NOTION_BASE", "https://app.notion.com"))
    timezone: str = field(default_factory=lambda: _env("ABAD_TZ", "Asia/Seoul"))
    # Static images (ad_bg.png, theme.jpeg, closing.jpeg). A mounted folder overrides the bundled copies.
    assets_dir: Path | None = field(
        default_factory=lambda: Path(_env("ABAD_ASSETS_DIR")).resolve() if _env("ABAD_ASSETS_DIR") else None
    )
    # Names shown on the theme / closing image slides (the images themselves: ABAD_ASSETS_DIR).
    theme_name: str = field(default_factory=lambda: _env("ABAD_THEME_NAME", "올해의 주제 | BETTER THAN NOW"))
    closing_name: str = field(default_factory=lambda: _env("ABAD_CLOSING_NAME", "물 이외 모든 음료 반입금지"))
    # AI: reads the sheet music, and shortens a 광고 title the rules can't fit. Without a key the deck
    # is still built, with lyrics only.
    ai_enabled: bool = field(default_factory=lambda: _env_bool("ABAD_AI", True))
    model: str = field(default_factory=lambda: _env("ABAD_MODEL", "claude-opus-5-5"))
    effort: str = field(default_factory=lambda: _env("ABAD_EFFORT", "high"))
    # Server-side refusal fallback ("default" lets the API pick; "off" disables it).
    ai_fallbacks: str = field(default_factory=lambda: _env("ABAD_AI_FALLBACKS", "default"))
    # HTTP API
    api_token: str = field(default_factory=lambda: _env("ABAD_API_TOKEN"))
    allow_no_auth: bool = field(default_factory=lambda: _env_bool("ABAD_ALLOW_NO_AUTH", False))
    public_base_url: str = field(default_factory=lambda: _env("ABAD_PUBLIC_BASE_URL").rstrip("/"))
    notify_url: str = field(default_factory=lambda: _env("ABAD_NOTIFY_URL"))
    # Optional built-in weekly schedule, e.g. "SAT 21:00" (in ABAD_TZ). Empty = only remote triggers.
    weekly_at: str = field(default_factory=lambda: _env("ABAD_WEEKLY_AT"))
    # Render every slide with LibreOffice for the QA contact sheet. Font files put in
    # ABAD_FONTS_DIR (e.g. GimpoGothic, Paperlogy) make the preview match the operator's PC.
    render: bool = field(default_factory=lambda: _env_bool("ABAD_RENDER", True))
    fonts_dir: Path | None = field(
        default_factory=lambda: Path(_env("ABAD_FONTS_DIR")).resolve() if _env("ABAD_FONTS_DIR") else None
    )
    keep_runs: int = field(default_factory=lambda: int(_env("ABAD_KEEP_RUNS", "30")))

    @property
    def hub_page_id(self) -> str:
        return notion_page_id(self.hub_url)

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    def asset(self, name: str) -> Path:
        """Path of a static image, preferring the override folder."""
        if self.assets_dir is not None:
            candidate = self.assets_dir / name
            if candidate.exists():
                return candidate
        return ASSETS_DIR / "images" / name

    @property
    def has_ai_credentials(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def load_settings() -> Settings:
    return Settings()
