"""Run notifications: a short summary POSTed to ABAD_NOTIFY_URL after every run, from the HTTP API
(abad.server) or the command line (`python -m abad run`).

Download links need ABAD_PUBLIC_BASE_URL: the deck's when the run built one, the report's whenever
it wrote one. They carry the run's download key, so they work without the API token.
"""

from __future__ import annotations

import json
import logging
import urllib.request

from . import __version__
from .config import Settings
from .pipeline import RunResult, read_status

log = logging.getLogger(__name__)


def notify(settings: Settings, result: RunResult) -> None:
    """POST a short summary to ABAD_NOTIFY_URL: `text` for Slack and n8n, `content` for Discord.

    Never raises: a notification that can't be sent is logged, and the run keeps its status.
    """
    if not settings.notify_url:
        return
    try:
        _send_notification(settings, result)
    except Exception as exc:  # noqa: BLE001 - a failed notification must not fail the run
        log.warning("notification failed: %s", exc)


def notification_text(settings: Settings, result: RunResult) -> str:
    """The summary line, download links, and what a person should check."""
    status = read_status(result.run_dir)
    lines = [result.summary]
    key = status.get("download_key")
    if settings.public_base_url and key:
        base = f"{settings.public_base_url}/runs/{result.run_id}"
        deck = status.get("deck")
        if deck and (result.run_dir / deck).exists():  # a failed run has no deck: no link to a 404
            lines.append(f"Deck: {base}/deck?key={key}")
        if (result.run_dir / "report.md").exists():
            lines.append(f"Report: {base}/report.md?key={key}")
    rep = result.report
    if rep is not None:
        for title in ("missing", "repeats_added"):
            for item in getattr(rep, title)[:10]:
                lines.append(f"• {item}")
        for t in rep.shortened_titles:
            lines.append(f"• 광고 제목 줄임: {t['original']} → {t['shortened']}")
        for item in rep.other_jamak2:
            lines.append(f"• [자막2] {item['cue']}: {item['task']}")
    return "\n".join(lines)


def _send_notification(settings: Settings, result: RunResult) -> None:
    text = notification_text(settings, result)
    body = json.dumps({"text": text, "content": text[:1990]}).encode("utf-8")
    # Discord's front end turns away the default Python-urllib user agent.
    headers = {"Content-Type": "application/json", "User-Agent": f"abad-deck-builder/{__version__}"}
    req = urllib.request.Request(settings.notify_url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as res:  # noqa: S310 - URL comes from the operator's config
        res.read()
    log.info("notification sent for run %s", result.run_id)


__all__ = ["notification_text", "notify"]
