"""HTTP API: trigger a weekly run remotely and download its deck and report.

    POST /runs                      start a run (JSON body, all optional:
                                    {"date": "2026-12-06", "wait": false, "ai": true,
                                     "render": true, "arrangements": {"<song title>": {...}}})
    GET  /runs                      recent runs
    GET  /runs/latest               the newest run
    GET  /runs/{id}                 one run: status and report
    GET  /runs/{id}/deck            the .pptx
    GET  /runs/{id}/report.md       the report as Markdown
    GET  /runs/{id}/files/{name}    other run files (previews, service.json, …)
    GET  /healthz                   liveness (no auth)

Every endpoint except /healthz needs `Authorization: Bearer <ABAD_API_TOKEN>`. File downloads
also accept `?key=<download_key>`, a per-run random key included in run listings and
notifications, so a link can be shared without the API token.
"""

from __future__ import annotations

import hmac
import json
import logging
import re
import threading
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, load_settings
from .dates import parse_service_date, upcoming_sunday
from .pipeline import RunResult, new_run, read_status, run_pipeline, write_status

log = logging.getLogger(__name__)

RUN_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{6}-[0-9a-f]{4}$")
SAFE_FILE = re.compile(r"^[\w가-힣.\-]+$")
WEEKDAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


class RunRequest(BaseModel):
    date: str | None = Field(default=None, description="Service date (YYYY-MM-DD). Default: the coming Sunday.")
    wait: bool = Field(default=False, description="Answer only when the run has finished.")
    ai: bool | None = Field(default=None, description="Read sheet music with AI (default: ABAD_AI).")
    render: bool | None = Field(default=None, description="Render a preview (default: ABAD_RENDER).")
    arrangements: dict[str, Any] | None = Field(
        default=None, description="Hand-written arrangements by song title; these songs skip the AI step."
    )


class Runner:
    """Runs one pipeline at a time in a background thread."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.current: str | None = None
        self.done = threading.Event()

    def start(self, req: RunRequest) -> tuple[str, Path, threading.Event]:
        service_date = parse_service_date(req.date, self.settings.timezone)
        if not self.lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail={"error": "a run is already in progress", "run_id": self.current})
        try:
            run_id, run_dir = new_run(self.settings, service_date)
            write_status(run_dir, run_id=run_id, service_date=service_date.isoformat(), status="queued")
        except Exception:
            self.lock.release()
            raise
        self.current = run_id
        finished = threading.Event()

        def work() -> None:
            result = None
            try:
                result = run_pipeline(
                    self.settings, service_date, run_id=run_id, run_dir=run_dir,
                    overrides=req.arrangements, use_ai=req.ai, render=req.render,
                )
            except Exception:  # noqa: BLE001 - run_pipeline already records its own failures
                log.exception("run %s crashed", run_id)
                write_status(run_dir, status="failed", error="internal error (see the server log)")
            finally:
                self.current = None
                self.lock.release()
                finished.set()
            if result is not None:
                notify(self.settings, result)

        threading.Thread(target=work, name=f"run-{run_id}", daemon=True).start()
        return run_id, run_dir, finished


# -- notifications -------------------------------------------------------------------------------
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


def _send_notification(settings: Settings, result: RunResult) -> None:
    status = read_status(result.run_dir)
    lines = [result.summary]
    if settings.public_base_url and status.get("download_key"):
        base = f"{settings.public_base_url}/runs/{result.run_id}"
        key = status["download_key"]
        lines.append(f"Deck: {base}/deck?key={key}")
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
    text = "\n".join(lines)
    body = json.dumps({"text": text, "content": text[:1990]}).encode("utf-8")
    # Discord's front end turns away the default Python-urllib user agent.
    headers = {"Content-Type": "application/json", "User-Agent": f"abad-deck-builder/{__version__}"}
    req = urllib.request.Request(settings.notify_url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as res:  # noqa: S310 - URL comes from the operator's config
        res.read()


# -- weekly schedule (optional) ----------------------------------------------------------------------
def parse_weekly(spec: str) -> tuple[int, int, int]:
    m = re.match(r"^\s*(MON|TUE|WED|THU|FRI|SAT|SUN)[A-Z]*\s+(\d{1,2}):(\d{2})\s*$", spec.upper())
    if not m:
        raise ValueError(f"ABAD_WEEKLY_AT must look like 'SAT 21:00', got {spec!r}")
    hour, minute = int(m.group(2)), int(m.group(3))
    if hour > 23 or minute > 59:
        raise ValueError(f"ABAD_WEEKLY_AT needs a time from 00:00 to 23:59, got {spec!r}")
    return WEEKDAYS[m.group(1)], hour, minute


def next_weekly(spec: str, now: datetime) -> datetime:
    weekday, hour, minute = parse_weekly(spec)
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    candidate += timedelta(days=(weekday - now.weekday()) % 7)
    if candidate <= now:
        candidate += timedelta(days=7)
    return candidate


def start_scheduler(settings: Settings, runner: Runner, stop: threading.Event) -> None:
    if not settings.weekly_at:
        return
    parse_weekly(settings.weekly_at)

    def loop() -> None:
        tz = ZoneInfo(settings.timezone)
        while not stop.is_set():
            try:
                due = next_weekly(settings.weekly_at, datetime.now(tz))
                log.info("next scheduled run: %s", due.isoformat())
                while not stop.is_set() and datetime.now(tz) < due:
                    stop.wait(min(300.0, max(1.0, (due - datetime.now(tz)).total_seconds())))
                if stop.is_set():
                    return
                runner.start(RunRequest(date=upcoming_sunday(settings.timezone).isoformat()))
            except HTTPException:
                log.warning("scheduled run skipped: another run is in progress")
            except Exception:  # noqa: BLE001 - keep the schedule alive; try again next time
                log.exception("scheduled run failed to start")
                stop.wait(60.0)

    threading.Thread(target=loop, name="weekly-scheduler", daemon=True).start()


# -- app ----------------------------------------------------------------------------------------------
def _same(given: bytes, expected: str) -> bool:
    """Constant-time comparison of what a client sent with a configured secret, which may be non-ASCII
    (compare_digest refuses non-ASCII str, which would turn a wrong token into an HTTP 500)."""
    return hmac.compare_digest(given, expected.encode("utf-8"))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    if settings.notify_url and not re.match(r"^https?://", settings.notify_url, re.IGNORECASE):
        raise ValueError(f"ABAD_NOTIFY_URL must start with https:// (got {settings.notify_url[:40]!r})")
    if settings.weekly_at:
        parse_weekly(settings.weekly_at)  # a bad schedule stops the server at startup, not silently later
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    runner = Runner(settings)
    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _recover_interrupted(settings)
        start_scheduler(settings, runner, stop)
        yield
        stop.set()

    app = FastAPI(title="ABAD 자막2 deck builder", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.runner = runner

    def require_token(request: Request) -> None:
        if settings.allow_no_auth and not settings.api_token:
            return
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        # Header values arrive decoded as latin-1; encoding them back gives the bytes the client sent.
        if not settings.api_token or not token or not _same(token.encode("latin-1"), settings.api_token):
            raise HTTPException(status_code=401, detail="missing or wrong bearer token",
                                headers={"WWW-Authenticate": "Bearer"})

    def run_dir_of(run_id: str) -> Path:
        if run_id == "latest":
            runs = _list_runs(settings)
            if not runs:
                raise HTTPException(status_code=404, detail="no runs yet")
            run_id = runs[0]["run_id"]
        if not RUN_ID.match(run_id):
            raise HTTPException(status_code=404, detail="unknown run")
        path = settings.runs_dir / run_id
        if not path.is_dir():
            raise HTTPException(status_code=404, detail="unknown run")
        return path

    def allow_download(request: Request, run_dir: Path, key: str | None) -> None:
        expected = read_status(run_dir).get("download_key", "")
        if key and expected and _same(key.encode("utf-8"), expected):
            return
        require_token(request)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"ok": True, "version": __version__, "running": runner.current}

    @app.post("/runs", dependencies=[Depends(require_token)])
    def start_run(req: RunRequest | None = None) -> JSONResponse:
        req = req or RunRequest()
        try:
            run_id, run_dir, finished = runner.start(req)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if req.wait:
            finished.wait()
            return JSONResponse(_run_view(settings, run_dir, full=True))
        return JSONResponse(_run_view(settings, run_dir), status_code=202)

    @app.get("/runs", dependencies=[Depends(require_token)])
    def list_runs(limit: int = Query(20, ge=1, le=200)) -> list[dict[str, Any]]:
        return _list_runs(settings)[:limit]

    @app.get("/runs/{run_id}", dependencies=[Depends(require_token)])
    def get_run(run_id: str) -> dict[str, Any]:
        return _run_view(settings, run_dir_of(run_id), full=True)

    @app.get("/runs/{run_id}/deck")
    def get_deck(run_id: str, request: Request, key: str | None = None) -> FileResponse:
        run_dir = run_dir_of(run_id)
        allow_download(request, run_dir, key)
        deck = read_status(run_dir).get("deck")
        if not deck or not (run_dir / deck).exists():
            raise HTTPException(status_code=404, detail="this run has no deck (yet)")
        return FileResponse(run_dir / deck, filename=deck,
                            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")

    @app.get("/runs/{run_id}/report.md")
    def get_report(run_id: str, request: Request, key: str | None = None) -> PlainTextResponse:
        run_dir = run_dir_of(run_id)
        allow_download(request, run_dir, key)
        path = run_dir / "report.md"
        if not path.exists():
            raise HTTPException(status_code=404, detail="no report yet")
        return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")

    @app.get("/runs/{run_id}/files/{name}")
    def get_file(run_id: str, name: str, request: Request, key: str | None = None) -> FileResponse:
        run_dir = run_dir_of(run_id)
        allow_download(request, run_dir, key)
        if not SAFE_FILE.match(name) or name.startswith(".") or name == "status.json":
            raise HTTPException(status_code=404, detail="no such file")
        path = run_dir / name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="no such file")
        return FileResponse(path, filename=name)

    return app


def _recover_interrupted(settings: Settings) -> None:
    """A run left 'running' by a restarted container can't finish: mark it failed."""
    for run_dir in settings.runs_dir.iterdir() if settings.runs_dir.exists() else []:
        if run_dir.is_dir() and read_status(run_dir).get("status") in ("running", "queued"):
            write_status(run_dir, status="failed", error="interrupted (the server restarted)")


def _list_runs(settings: Settings) -> list[dict[str, Any]]:
    if not settings.runs_dir.exists():
        return []
    dirs = sorted((p for p in settings.runs_dir.iterdir() if p.is_dir() and RUN_ID.match(p.name)),
                  key=lambda p: p.name, reverse=True)
    return [_run_view(settings, d) for d in dirs]


def _run_view(settings: Settings, run_dir: Path, full: bool = False) -> dict[str, Any]:
    status = read_status(run_dir)
    run_id = run_dir.name
    view: dict[str, Any] = {
        "run_id": run_id,
        "service_date": status.get("service_date"),
        "status": status.get("status", "unknown"),
        "stage": status.get("stage", ""),
        "started": status.get("started"),
        "finished": status.get("finished"),
        "summary": status.get("summary", ""),
        "error": status.get("error", ""),
        "deck": status.get("deck", ""),
    }
    key = status.get("download_key", "")
    prefix = f"{settings.public_base_url}/runs/{run_id}" if settings.public_base_url else f"/runs/{run_id}"
    if view["deck"]:
        view["deck_url"] = f"{prefix}/deck?key={key}"
        view["report_url"] = f"{prefix}/report.md?key={key}"
    if full:
        report = run_dir / "report.json"
        if report.exists():
            try:
                view["report"] = json.loads(report.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        view["files"] = sorted(p.name for p in run_dir.iterdir() if p.is_file() and p.name != "status.json")
    return view


__all__ = ["RunRequest", "Runner", "create_app", "next_weekly", "notify", "parse_weekly"]
