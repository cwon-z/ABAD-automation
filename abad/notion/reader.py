"""Turns the Notion hub into ServiceData: cue sheet, song cards, 광고 card, files."""

from __future__ import annotations

import hashlib
import io
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

from ..config import Settings, notion_page_id
from ..dates import title_date_patterns
from ..model import AdCard, Attachment, Cue, ServiceData, Song, SongCard, title_key
from .client import NotionError, NotionPublicClient
from .records import RecordMap, block_text, mentioned_page_ids, plain_text, property_text

log = logging.getLogger(__name__)

HEADING_TYPES = {"header", "sub_header", "sub_sub_header"}  # a song: "1번곡 제목" (H1–H3)
SUBHEADING_TYPES = {"header_4"}  # 전달사항 / 첨부파일 (these are recognised by name at any level)
# The card template's instructions. They are real text in the card (not Notion placeholder text), so
# whatever a leader types next to them in the same block must be kept.
TEMPLATE_TEXT = re.compile(
    r"아바드에\s*전달하실\s*사항을\s*작성해\s*주세요[.!]?"
    r"|(<\s*가사\s*>\s*)?txt\s*파일을\s*넣으시거나,?(\s*텍스트로\s*작성해\s*주세요[.!]?)?"
    r"|(<\s*악보\s*>\s*)?이미지를\s*캡처하여\s*첨부해\s*주세요[.!]?",
    re.IGNORECASE,
)


def strip_template(text: str) -> str:
    """A text block without the template's instructions; lines without them are kept as they are."""
    lines = []
    for line in text.split("\n"):
        if TEMPLATE_TEXT.search(line):
            line = TEMPLATE_TEXT.sub("", line).strip()
            if not line:
                continue
        lines.append(line)
    return "\n".join(lines).strip("\n")


def notion_url(page_id: str) -> str:
    return "https://app.notion.com/p/" + page_id.replace("-", "")


# --------------------------------------------------------------------------------------
def fetch_service(
    service_date: date,
    settings: Settings,
    run_dir: Path,
    client: NotionPublicClient | None = None,
) -> ServiceData:
    if not settings.hub_page_id:
        raise NotionError("ABAD_HUB_URL is not set (the link of the public 아바드 주일 자료 Notion page)")
    client = client or NotionPublicClient(settings.notion_base)
    svc = ServiceData(
        service_date=service_date.isoformat(),
        hub_page_id=settings.hub_page_id,
        hub_url=settings.hub_url,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    hub = client.load_page(settings.hub_page_id)
    svc.cues = _load_cues(client, hub, settings.hub_page_id)
    log.info("큐시트: %d rows", len(svc.cues))

    pats = title_date_patterns(service_date)
    worship_cue = svc.cue("경배와 찬양", "경배와찬양")
    prayer_cue = svc.cue("기도 찬양", "기도찬양")
    ads_cue = svc.cue("광고")

    music_db = _db_page(worship_cue) or _db_page(prayer_cue) or notion_page_id(settings.music_db_url)
    ads_db = _db_page(ads_cue) or notion_page_id(settings.ads_db_url)
    if not music_db:
        if worship_cue is None and prayer_cue is None:  # e.g. a 큐시트 cleared for the next week
            raise NotionError(
                f"큐시트에 '경배와 찬양' 줄이 없습니다 (지금 큐시트는 {len(svc.cues)}줄). 이번 주 큐시트가 채워진 뒤 "
                "다시 실행해 주세요 (or set ABAD_MUSIC_DB_URL)"
            )
        raise NotionError("큐시트의 '경배와 찬양' 줄에 DB가 연결되어 있지 않습니다 (or set ABAD_MUSIC_DB_URL)")
    music_cards = _find_cards(
        client,
        music_db,
        {
            "worship": rf"^\s*{pats['yymmdd']}\s*경배\s*(와|&|and)?\s*찬양",
            "prayer": rf"^\s*{pats['yymmdd']}\s*기도\s*찬양",
        },
        searches=[pats["yymmdd"]],
    )
    ad_cards = (
        _find_cards(
            client,
            ads_db,
            {"ads": rf"^\s*({pats['iso']}|{pats['yymmdd']})\s*주일\s*광고"},
            searches=[service_date.isoformat(), pats["yymmdd"]],
        )
        if ads_db
        else {}
    )

    assets_dir = run_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    for key, category in (("worship", "경배와찬양"), ("prayer", "기도찬양")):
        found = music_cards.get(key, [])
        label = f"{pats['yymmdd']} {category}"
        if not found:
            svc.issues.append(f"카드 없음: '{label}' 카드를 찾지 못했습니다 (찬양 DB).")
            continue
        if len(found) > 1:
            svc.issues.append(f"'{label}' 카드가 {len(found)}개 있습니다. 가장 최근에 수정된 카드를 사용했습니다.")
        page_id, title, date_prop = found[0]
        card = _load_song_card(client, page_id, title, category, svc, run_dir, assets_dir)
        card.date_property = date_prop
        setattr(svc, key, card)

    found_ads = ad_cards.get("ads", [])
    if not found_ads:
        svc.issues.append(f"카드 없음: '{service_date.isoformat()} 주일광고' 카드를 찾지 못했습니다 (광고 DB).")
    else:
        if len(found_ads) > 1:
            svc.issues.append(f"주일광고 카드가 {len(found_ads)}개 있습니다. 가장 최근에 수정된 카드를 사용했습니다.")
        page_id, title, _ = found_ads[0]
        svc.ads = _load_ad_card(client, page_id, title, svc, run_dir, assets_dir)
    svc.issues.extend(check_cue_songs(worship_cue, svc.worship, "경배와 찬양"))
    svc.issues.extend(check_cue_songs(prayer_cue, svc.prayer, "기도 찬양"))
    log.info("Notion requests: %d", client.requests_made)
    return svc


# -- 큐시트 song list vs. the card ----------------------------------------------------------------
_NUMBERED = re.compile(r"^\s*\d+\s*[.)]\s*(.+?)\s*$")
_QUOTED = re.compile(r"[\"“”'‘’「」『』]\s*(.+?)\s*[\"“”'‘’「」『』]")


def cue_song_titles(content: str) -> list[str]:
    """Song titles a 큐시트 row lists: numbered lines ("1. 제목"), else quoted titles ("제목").

    Anything else (a plain note, an empty cell) lists no songs, and nothing is compared.
    """
    numbered = [m.group(1) for line in content.split("\n") if (m := _NUMBERED.match(line))]
    return numbered or [m.group(1) for m in _QUOTED.finditer(content)]


def check_cue_songs(cue: Cue | None, card: SongCard | None, label: str) -> list[str]:
    """Compare the songs the 큐시트 lists with the song headings on the card; return issues to report.

    A song the 큐시트 lists but the card lacks is worded "…없습니다", so the report files it under
    missing; other differences are warnings.
    """
    if cue is None or card is None or not card.songs:
        return []
    listed = cue_song_titles(cue.content)
    if not listed:
        return []
    on_card = [song.title for song in card.songs]
    counts = f"(큐시트 {len(listed)}곡: {', '.join(listed)} / 카드 {len(on_card)}곡: {', '.join(on_card)})"
    if len(listed) > len(on_card):
        keys = {title_key(t) for t in on_card}
        absent = [t for t in listed if title_key(t) not in keys] or listed[len(on_card):]
        return [f"큐시트 '{label}' 줄의 곡 {', '.join(repr(t) for t in absent)} 이(가) '{card.title}' 카드에 없습니다. "
                f"카드에 있는 곡만 넣었습니다 {counts}."]
    if len(listed) < len(on_card):
        return [f"'{card.title}' 카드에는 큐시트 '{label}' 줄보다 곡이 많습니다. 카드 기준으로 만들었습니다 {counts}."]
    return [f"큐시트 '{label}' {i}번째 곡 '{a}'이(가) 카드의 '{b}'와(과) 다릅니다. 카드 기준으로 만들었습니다."
            for i, (a, b) in enumerate(zip(listed, on_card), 1) if title_key(a) != title_key(b)]


# -- cue sheet ---------------------------------------------------------------------------
def _load_cues(client: NotionPublicClient, hub: RecordMap, hub_id: str) -> list[Cue]:
    candidates = []
    heading = ""
    for bid in hub.descendant_ids(hub_id):
        block = hub.block(bid)
        kind = block.get("type")
        if kind in HEADING_TYPES:
            heading = block_text(block)
        if kind not in ("collection_view", "collection_view_page"):
            continue
        for vid in block.get("view_ids") or []:
            view = hub.view(vid)
            cid = (view.get("format", {}).get("collection_pointer") or {}).get("id") or block.get("collection_id")
            if not cid:
                continue
            score = (2 if ("예배 순서" in heading or "큐시트" in heading) else 0) + (1 if view.get("type") == "table" else 0)
            candidates.append((score, cid, vid, view))
    candidates.sort(key=lambda c: -c[0])
    tried = set()
    for _, cid, vid, view in candidates:
        if cid in tried:
            continue
        tried.add(cid)
        sort = (view.get("query2") or {}).get("sort")
        ids, rec = client.query_collection(cid, vid, sort=sort)
        schema = rec.collection(cid).get("schema", {})
        names = {p.get("name", "").strip(): pid for pid, p in schema.items()}
        if not {"순서", "비고"} <= names.keys() or not ({"내용", "담당"} & names.keys()):
            continue
        cues = []
        for row_id in ids:
            row = rec.block(row_id)
            if not row:
                continue
            props = row.get("properties", {})
            db_prop = names.get("DB") or names.get("db")
            cues.append(
                Cue(
                    id=row_id,
                    title=property_text(row, names["순서"], rec).strip(),
                    content=_clean_multiline(property_text(row, names.get("내용", ""), rec)),
                    responsible=_clean_multiline(property_text(row, names.get("담당", ""), rec)),
                    remarks=_clean_multiline(property_text(row, names["비고"], rec)),
                    db_page_ids=mentioned_page_ids(props.get(db_prop)) if db_prop else [],
                    order_key=property_text(row, names["번호"], rec).strip() if "번호" in names else "",
                )
            )
        return cues
    raise NotionError("큐시트 (예배 순서) table was not found on the hub page")


def _clean_multiline(text: str) -> str:
    return "\n".join(line.strip() for line in text.replace("\r\n", "\n").split("\n")).strip()


def _db_page(cue: Cue | None) -> str:
    return cue.db_page_ids[0] if cue and cue.db_page_ids else ""


# -- card discovery ----------------------------------------------------------------------
def _find_cards(
    client: NotionPublicClient, db_page_id: str, patterns: dict[str, str], searches: list[str]
) -> dict[str, list[tuple[str, str, str]]]:
    """Cards are matched by title (the 날짜 property is sometimes a day off)."""
    page = client.load_page(db_page_id)
    views: list[tuple[str, str]] = []
    root = page.block(db_page_id)
    blocks = [db_page_id] + list(page.descendant_ids(db_page_id))
    for bid in blocks:
        block = page.block(bid) if bid != db_page_id else root
        if block.get("type") in ("collection_view", "collection_view_page"):
            for vid in block.get("view_ids") or []:
                view = page.view(vid)
                cid = (view.get("format", {}).get("collection_pointer") or {}).get("id") or block.get("collection_id")
                if cid:
                    views.append((cid, vid))
    found: dict[str, dict[str, tuple[str, str, str, int]]] = {k: {} for k in patterns}
    for cid, vid in views[:1] or []:
        for search in [""] + searches:
            ids, rec = client.query_collection(cid, vid, search=search)
            schema = rec.collection(cid).get("schema", {})
            date_pid = next((pid for pid, p in schema.items() if p.get("type") == "date" or p.get("name") == "날짜"), None)
            for pid in ids:
                row = rec.block(pid)
                title = rec.page_title(pid).strip()
                for key, pattern in patterns.items():
                    if re.search(pattern, title):
                        date_val = plain_text(row.get("properties", {}).get(date_pid), rec) if date_pid else ""
                        found[key][pid] = (pid, title, date_val, int(row.get("last_edited_time") or 0))
            if all(found.values()):
                break
    if not views:
        log.warning("no database view found on page %s", db_page_id)
    return {
        key: [(p, t, d) for p, t, d, _ in sorted(vals.values(), key=lambda v: -v[3])]
        for key, vals in found.items()
    }


# -- song cards --------------------------------------------------------------------------
def _load_song_card(
    client: NotionPublicClient,
    page_id: str,
    title: str,
    category: str,
    svc: ServiceData,
    run_dir: Path,
    assets_dir: Path,
) -> SongCard:
    rec = client.load_page(page_id)
    card = SongCard(page_id=page_id, title=title, category=category, url=notion_url(page_id))
    song: Song | None = None
    section = ""
    text_lyrics: list[str] = []

    def finish(s: Song | None) -> None:
        if s is None:
            return
        extra = "\n".join(text_lyrics).strip()
        _choose_lyrics(s, extra, svc, card)
        card.songs.append(s)

    # Every block in document order, also those inside columns, toggles and toggle headings.
    for bid in rec.descendant_ids(page_id):
        block = rec.block(bid)
        kind = block.get("type")
        text = block_text(block, rec)
        if kind in HEADING_TYPES or kind in SUBHEADING_TYPES:
            named = section_of(text)
            if named:  # 전달사항 / 첨부파일, at any heading level
                section = named if song is not None else section
                continue
            if kind in HEADING_TYPES:
                finish(song)
                text_lyrics = []
                m = re.match(r"^\s*(\d+)\s*번\s*곡\s*[.:)\-]?\s*(.*)$", text)
                number, song_title = (int(m.group(1)), m.group(2).strip()) if m else (0, text.strip())
                song = Song(heading=text.strip(), title=song_title, number=number, block_id=bid)
                section = ""
            continue
        if song is None:
            continue
        if kind == "text":
            text = strip_template(text)
            if not text.strip():
                continue
            if section == "notes":
                song.delivery_note = (song.delivery_note + "\n" + text).strip()
            elif section == "files":
                text_lyrics.append(text)
        elif kind == "code":
            song.code_lyrics = (song.code_lyrics + "\n\n" + text).strip("\n") if song.code_lyrics else text
        elif kind in ("image", "file", "pdf"):
            att = _attachment(block, bid, rec)
            if kind == "image":
                song.images.append(att)
            else:
                song.files.append(att)
            _download(client, att, run_dir, assets_dir, svc, f"{card.title} / {song.heading}")
            if kind == "file" and att.status == "downloaded" and att.name.lower().endswith(".txt"):
                raw = (run_dir / att.path).read_bytes()
                song.file_lyrics = _decode_text(raw)
        elif kind in ("bulleted_list", "numbered_list", "quote", "callout", "toggle") and section == "notes":
            song.delivery_note = (song.delivery_note + "\n" + text).strip()
    finish(song)
    if not card.songs:
        svc.issues.append(f"'{title}' 카드에 곡 제목(N번곡 …)이 없습니다.")
    return card


def section_of(heading: str) -> str:
    """'notes' for a 전달사항 heading, 'files' for 첨부파일 (or 파일 / 가사), '' for anything else."""
    key = re.sub(r"[\W_]+", "", heading)
    if re.match(r"^\d+번곡", key):
        return ""
    if key.startswith("전달"):
        return "notes"
    if key.startswith(("첨부", "파일", "가사")):
        return "files"
    return ""


def _choose_lyrics(song: Song, text_lyrics: str, svc: ServiceData, card: SongCard) -> None:
    code, file_text = song.code_lyrics.strip(), song.file_lyrics.strip()
    where = f"{card.title} / {song.heading}"
    if code:
        song.lyrics, song.lyrics_source = song.code_lyrics, "code"
        if file_text and _norm_lyrics(code) != _norm_lyrics(file_text):
            svc.issues.append(f"{where}: 코드 블록 가사와 .txt 가사가 다릅니다. 코드 블록을 사용했습니다.")
    elif file_text:
        song.lyrics, song.lyrics_source = song.file_lyrics, "file"
    elif text_lyrics:
        song.lyrics, song.lyrics_source = text_lyrics, "text"
    else:
        song.lyrics_source = "none"
        svc.issues.append(f"{where}: 가사가 없습니다 (코드 블록·.txt 모두 없음).")
    if not any(im.status == "downloaded" for im in song.images):
        svc.issues.append(f"{where}: 악보 이미지가 없습니다.")


def _norm_lyrics(text: str) -> str:
    return "\n".join(line.strip() for line in text.replace("\ufeff", "").replace("\r\n", "\n").split("\n") if line.strip())


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return raw.decode(enc).replace("\r\n", "\n")
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# -- 광고 card ------------------------------------------------------------------------------
def _load_ad_card(
    client: NotionPublicClient, page_id: str, title: str, svc: ServiceData, run_dir: Path, assets_dir: Path
) -> AdCard:
    rec = client.load_page(page_id)
    card = AdCard(page_id=page_id, title=title, url=notion_url(page_id))
    codes = []
    for bid in rec.descendant_ids(page_id):
        block = rec.block(bid)
        kind = block.get("type")
        text = block_text(block, rec)
        if kind == "code":
            codes.append(text)
        elif kind == "image":
            att = _attachment(block, bid, rec)
            card.images.append(att)
            _download(client, att, run_dir, assets_dir, svc, card.title)
        elif kind in ("file", "embed", "pdf", "video"):
            name = _attachment(block, bid, rec).name
            card.ignored.append(f"{kind}: {name}" if name else kind)
        elif kind == "text" and text.strip():
            card.ignored.append(f"text: {text.strip()[:80]}")
    card.code_text = "\n\n".join(codes)
    if not card.code_text.strip():
        svc.issues.append(f"'{title}' 카드에 광고 코드 블록이 없습니다.")
    return card


# -- attachments ---------------------------------------------------------------------------
def _attachment(block: dict, bid: str, rec: RecordMap) -> Attachment:
    props = block.get("properties", {})
    source = plain_text(props.get("source")) or (block.get("format") or {}).get("display_source", "") or ""
    name = plain_text(props.get("title")) or (source.rsplit(":", 1)[-1] if source else "")
    caption = plain_text(props.get("caption"), rec).strip()
    return Attachment(
        kind="image" if block.get("type") == "image" else "file",
        name=name.strip(),
        block_id=bid,
        source=source,
        caption=caption,
        status="pending" if source else "empty",
    )


def asset_file_name(block_id: str, name: str) -> str:
    """A safe, unique file name: the whole block id (blocks made together often share the first
    characters of their ids), then the original name, cut to stay far below the 255-byte limit of
    most file systems (a Korean letter takes 3 bytes)."""
    safe = re.sub(r"[^\w.\-]+", "_", name or "file").strip("._") or "file"
    stem, dot, ext = safe.rpartition(".")
    if not dot or not stem or len(ext) > 10:
        stem, ext = safe, ""
    suffix = f".{ext}" if ext else ""
    stem = stem.encode("utf-8")[: 120 - len(suffix.encode("utf-8"))].decode("utf-8", "ignore")
    return f"{block_id.replace('-', '')}_{stem}{suffix}"


def _download(
    client: NotionPublicClient, att: Attachment, run_dir: Path, assets_dir: Path, svc: ServiceData, where: str
) -> None:
    if not att.source:
        att.status = "empty"
        return
    try:
        data = client.download(att.source, att.block_id, image=att.kind == "image")
    except Exception as exc:  # noqa: BLE001 - one bad attachment must not stop the week's run
        att.status = f"failed: {exc}"
        svc.issues.append(f"{where}: '{att.name}' 다운로드 실패 ({exc}).")
        return
    path = assets_dir / asset_file_name(att.block_id, att.name)
    try:
        path.write_bytes(data)
    except OSError as exc:
        att.status = f"failed: could not save ({exc.__class__.__name__})"
        svc.issues.append(f"{where}: '{att.name}' 파일을 저장하지 못했습니다 ({exc.__class__.__name__}).")
        return
    att.path = str(path.relative_to(run_dir))
    att.sha256 = hashlib.sha256(data).hexdigest()
    att.status = "downloaded"
    if att.kind == "image":
        try:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                att.width, att.height = im.size
        except Exception as exc:  # noqa: BLE001 - any decoder error
            att.status = f"failed: not a readable image ({exc.__class__.__name__})"
            svc.issues.append(f"{where}: '{att.name}' 이미지를 열 수 없습니다.")
