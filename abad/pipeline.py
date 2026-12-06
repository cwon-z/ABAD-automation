"""One weekly run: Notion → sheet reading (AI) → deck → QA → report.

Every run gets its own folder under data/runs/ holding service.json (everything read from
Notion), the downloaded files, arrangements.json, plan.json, the deck, the report and previews,
so any run can be inspected or rebuilt later without Notion.
"""

from __future__ import annotations

import copy
import json
import logging
import secrets
import shutil
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .ads import AdsResult, build_ads
from .ai import SheetReader, SongJob
from .arrangement import Arrangement, fallback_arrangement, validate_and_repair
from .config import Settings
from .dates import parse_service_date
from .deck import SongPlan, build_plan, write_deck
from .lyrics import parse_lyrics
from .model import ServiceData, title_key
from .qa import QAResult, run_qa
from .report import Report, build_report, failed_line, summary_line, to_markdown

log = logging.getLogger(__name__)

STATUS_FILE = "status.json"


@dataclass
class RunResult:
    run_id: str
    run_dir: Path
    service_date: str
    status: str  # ok | warnings | failed
    deck_path: Path | None = None
    report: Report | None = None
    error: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def summary(self) -> str:
        """One line for logs and notifications; a failed run's line ends with its error."""
        return summary_line(self.report) if self.report else failed_line(self.service_date, self.error)


# -- run folders -----------------------------------------------------------------------------------
def new_run(settings: Settings, service_date: date) -> tuple[str, Path]:
    stamp = datetime.now(ZoneInfo(settings.timezone)).strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{service_date.strftime('%y%m%d')}-{secrets.token_hex(2)}"
    run_dir = settings.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_id, run_dir


def write_status(run_dir: Path, **fields: Any) -> dict[str, Any]:
    path = run_dir / STATUS_FILE
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    data.update(fields)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return data


def read_status(run_dir: Path) -> dict[str, Any]:
    try:
        return json.loads((run_dir / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def prune_runs(settings: Settings) -> None:
    if settings.keep_runs <= 0 or not settings.runs_dir.exists():
        return
    runs = sorted((p for p in settings.runs_dir.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
    for old in runs[settings.keep_runs :]:
        if read_status(old).get("status") == "running":
            continue
        shutil.rmtree(old, ignore_errors=True)


# -- overrides ---------------------------------------------------------------------------------------
def load_overrides(
    settings: Settings, service_date: date, extra: dict[str, Any] | None, song_titles: list[str] | None = None
) -> tuple[dict[str, Arrangement], list[str]]:
    """Hand-written arrangements by song title (data/overrides/<YYMMDD>.json and/or the API body),
    keyed by title_key, and a problem for each one that can't be used: unreadable, or (when
    song_titles is given) for no song this week. Songs without a usable one go through the usual steps."""
    merged: dict[str, Any] = {}
    problems: list[str] = []
    path = settings.data_dir / "overrides" / f"{service_date.strftime('%y%m%d')}.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            data = None
            problems.append(f"직접 작성한 배치 파일 {path.name} 을(를) 읽지 못해 쓰지 않았습니다: {exc}")
        if isinstance(data, dict):
            merged.update(data)
        elif data is not None:
            problems.append(f"직접 작성한 배치 파일 {path.name} 은(는) 곡 제목별 JSON 객체여야 합니다. 쓰지 않았습니다.")
    if isinstance(extra, dict):
        merged.update(extra)
    out: dict[str, Arrangement] = {}
    for title, value in merged.items():
        try:
            arr = Arrangement.from_dict(value)
        except ValueError as exc:
            problems.append(f"{title}: 직접 작성한 배치를 쓸 수 없어 평소대로 배치했습니다 ({exc}).")
            continue
        arr.source = "override"
        if song_titles is not None and title_key(title) not in {title_key(t) for t in song_titles}:
            problems.append(f"직접 작성한 배치 '{title}' 와(과) 제목이 맞는 곡이 이번 주에 없어 쓰지 않았습니다. "
                            f"이번 주 곡: {', '.join(song_titles) or '없음'}.")
            continue
        out[title_key(title)] = arr
    return out, problems


# -- the run ---------------------------------------------------------------------------------------
def run_pipeline(
    settings: Settings,
    service_date: date | str | None = None,
    *,
    run_id: str | None = None,
    run_dir: Path | None = None,
    service_json: Path | None = None,
    overrides: dict[str, Any] | None = None,
    use_ai: bool | None = None,
    render: bool | None = None,
    reader: SheetReader | None = None,
    fetch: Callable[..., ServiceData] | None = None,
) -> RunResult:
    if service_json is not None:
        service_date = parse_service_date(ServiceData.load(service_json).service_date)
    elif not isinstance(service_date, date):
        service_date = parse_service_date(service_date, settings.timezone)
    if run_dir is None or run_id is None:
        run_id, run_dir = new_run(settings, service_date)
    use_ai = settings.ai_enabled if use_ai is None else use_ai
    render = settings.render if render is None else render
    handler = logging.FileHandler(run_dir / "run.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger("abad").addHandler(handler)
    started = datetime.now(ZoneInfo(settings.timezone)).isoformat(timespec="seconds")
    write_status(run_dir, run_id=run_id, service_date=service_date.isoformat(), status="running", started=started,
                 download_key=read_status(run_dir).get("download_key") or secrets.token_urlsafe(18))
    try:
        result = _run(settings, service_date, run_id, run_dir, service_json, overrides, use_ai, render, reader, fetch)
    except Exception as exc:  # noqa: BLE001 - every failure ends in a report
        log.exception("run %s failed", run_id)
        error = f"{exc.__class__.__name__}: {exc}"
        rep = Report(run_id=run_id, service_date=service_date.isoformat(), status="failed", error=error)
        (run_dir / "report.json").write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        (run_dir / "report.md").write_text(to_markdown(rep) + "\n```\n" + traceback.format_exc() + "```\n",
                                           encoding="utf-8")
        result = RunResult(run_id, run_dir, service_date.isoformat(), "failed", report=rep, error=error)
    finally:
        logging.getLogger("abad").removeHandler(handler)
        handler.close()
    finished = datetime.now(ZoneInfo(settings.timezone)).isoformat(timespec="seconds")
    write_status(run_dir, status=result.status, finished=finished, error=result.error,
                 deck=result.deck_path.name if result.deck_path else "", summary=result.summary)
    prune_runs(settings)
    return result


def _run(
    settings: Settings,
    service_date: date,
    run_id: str,
    run_dir: Path,
    service_json: Path | None,
    overrides: dict[str, Any] | None,
    use_ai: bool,
    render: bool,
    reader: SheetReader | None,
    fetch: Callable[..., ServiceData] | None,
) -> RunResult:
    # 1. Notion (or a saved service.json)
    if service_json is not None:
        svc = ServiceData.load(service_json)
        src_dir = Path(service_json).resolve().parent
        if src_dir != run_dir.resolve() and (src_dir / "assets").exists():
            shutil.copytree(src_dir / "assets", run_dir / "assets", dirs_exist_ok=True)
    else:
        if fetch is None:
            from .notion import fetch_service as fetch
        write_status(run_dir, stage="reading Notion")
        svc = fetch(service_date, settings, run_dir)
    svc.save(run_dir / "service.json")

    # 2. songs and their arrangements
    write_status(run_dir, stage="reading sheet music")
    song_plans, ai_info, reader = _arrange_songs(settings, svc, run_dir, overrides, use_ai, reader)

    # 3. 광고
    ads: AdsResult | None = None
    if svc.ads is not None:
        shortener = None
        if reader is not None:
            shortener = reader.shorten_title
        ads = build_ads(svc.ads.code_text, svc.ads.images, ai_shortener=shortener, base_dir=run_dir)
    if reader is not None:
        ai_info.update(reader.usage.to_dict())

    # 4. deck
    write_status(run_dir, stage="building the deck")
    plan = build_plan(svc, song_plans, ads, settings, run_dir)
    (run_dir / "plan.json").write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    deck_path = write_deck(plan, settings, run_dir / f"{svc.yymmdd}_자막2.pptx")

    # 5. QA and report
    write_status(run_dir, stage="checking the deck")
    qa: QAResult = run_qa(deck_path, plan, run_dir, render, settings.fonts_dir)
    rep = build_report(run_id, svc, song_plans, ads, plan, qa, ai_info, deck_path.name)
    (run_dir / "report.json").write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    (run_dir / "report.md").write_text(to_markdown(rep), encoding="utf-8")
    return RunResult(run_id, run_dir, svc.service_date, rep.status, deck_path=deck_path, report=rep)


def _arrange_songs(
    settings: Settings,
    svc: ServiceData,
    run_dir: Path,
    overrides: dict[str, Any] | None,
    use_ai: bool,
    reader: SheetReader | None,
) -> tuple[list[SongPlan], dict[str, Any], SheetReader | None]:
    titles = [song.title for card in (svc.worship, svc.prayer) if card is not None for song in card.songs]
    by_title, problems = load_overrides(settings, parse_service_date(svc.service_date), overrides, titles)
    svc.issues.extend(problems)
    jobs: list[SongJob] = []
    plans: list[SongPlan] = []
    for kind, card in (("worship", svc.worship), ("prayer", svc.prayer)):
        if card is None:
            continue
        for i, song in enumerate(card.songs, 1):
            parsed = parse_lyrics(song.lyrics)
            svc.issues.extend(f"{song.title}: {n}" for n in parsed.notes)
            number = song.number or i
            plans.append(SongPlan(f"{kind}-{i}", kind, number, song, parsed.stanzas, Arrangement()))
            jobs.append(SongJob(f"{kind}-{i}", kind, number, song, parsed.stanzas, run_dir))

    ai_info: dict[str, Any] = {"model": settings.model, "effort": settings.effort}
    ai_jobs = []
    for job in jobs:
        if title_key(job.song.title) in by_title:
            continue
        if job.stanzas and job.sheet_paths:
            ai_jobs.append(job)
    have_ai = use_ai and (reader is not None or settings.has_ai_credentials)
    if not use_ai:
        ai_info["note"] = "AI disabled for this run: songs were laid out from the lyrics only."
    elif not have_ai:
        ai_info["note"] = "ANTHROPIC_API_KEY is not set: songs were laid out from the lyrics only."
    if not have_ai:
        reader = None
    elif reader is None:
        reader = SheetReader(settings)  # the API client is only created on the first request
    results = reader.read_many(ai_jobs) if reader is not None and ai_jobs else {}

    arrangements: dict[str, Any] = {}
    for sp, job in zip(plans, jobs):
        override = by_title.get(title_key(sp.song.title))
        if override is not None:
            arr = copy.deepcopy(override)
        elif isinstance(results.get(job.key), Arrangement):
            arr = results[job.key]  # type: ignore[assignment]
        elif not sp.stanzas:
            arr = Arrangement(source="none", warnings=["가사가 없어 제목 슬라이드만 넣었습니다."])
        else:
            if isinstance(results.get(job.key), Exception):
                reason = f"악보를 AI로 읽지 못했습니다 ({results[job.key]}). 가사만으로 배치했습니다."
            elif not job.sheet_paths:
                reason = "악보 이미지가 없어 가사만으로 배치했습니다."
            else:
                reason = ai_info.get("note", "가사만으로 배치했습니다.")
            arr = fallback_arrangement(sp.stanzas, reason)
        sp.arrangement = validate_and_repair(arr, sp.stanzas)
        arrangements[sp.key] = {"title": sp.song.title, **sp.arrangement.to_dict()}
    (run_dir / "arrangements.json").write_text(json.dumps(arrangements, ensure_ascii=False, indent=1), encoding="utf-8")
    return plans, ai_info, reader


__all__ = ["RunResult", "new_run", "read_status", "run_pipeline", "write_status"]
