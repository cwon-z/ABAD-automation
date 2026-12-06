from datetime import date

import pytest
from conftest import make_service

from abad.config import check_timezone, notion_page_id
from abad.dates import parse_service_date, upcoming_sunday
from abad.deck.plan import source_note
from abad.model import Cue
from abad.notion.reader import check_cue_songs, cue_song_titles
from abad.notion.records import RecordMap, mentioned_page_ids, plain_text
from abad.report import (
    Report,
    is_missing,
    other_jamak2_items,
    summary_line,
    to_markdown,
)

PAGE = "0123456789abcdef0123456789abcdef"
DASHED = "01234567-89ab-cdef-0123-456789abcdef"


@pytest.mark.parametrize("value", [
    f"https://www.notion.so/workspace/Some-Title-{PAGE}",
    f"https://www.notion.so/workspace/Some-Title-{PAGE}?pvs=4",
    f"https://example.notion.site/{PAGE}#section",
    f"https://app.notion.com/p/workspace/{PAGE}",
    PAGE,
    DASHED,
    PAGE.upper(),
])
def test_notion_page_id(value):
    assert notion_page_id(value) == DASHED


def test_notion_page_id_without_an_id():
    assert notion_page_id("") == ""
    assert notion_page_id("https://www.notion.so/no-id-here") == ""


def test_plain_text_and_mentions():
    records = RecordMap()
    records.merge({"block": {DASHED: {"value": {"id": DASHED, "type": "page",
                                                "properties": {"title": [["찬양 DB"]]}}}}})
    rich = [["참고: "], ["‣", [["p", DASHED]]], [" 날짜 "], ["‣", [["d", {"start_date": "2030-03-03"}]]]]
    assert plain_text(rich, records) == "참고: 찬양 DB 날짜 2030-03-03"
    assert mentioned_page_ids(rich) == [DASHED]
    assert plain_text(None) == "" and plain_text([["굵게", [["b"]]]]) == "굵게"


def test_service_dates():
    assert parse_service_date("2030-03-03") == date(2030, 3, 3)
    assert parse_service_date("2030.03.03") == date(2030, 3, 3)
    assert parse_service_date("300303") == date(2030, 3, 3)
    with pytest.raises(ValueError):
        parse_service_date("March")
    assert upcoming_sunday(ref=date(2030, 3, 3)) == date(2030, 3, 3)  # a Sunday is its own deck day
    assert upcoming_sunday(ref=date(2030, 2, 25)) == date(2030, 3, 3)


def test_other_jamak2_items(tmp_path):
    svc = make_service(tmp_path, ads=False)
    items = other_jamak2_items(svc)
    assert items == [
        {"cue": "예배 전 기도", "task": "BGM OFF", "content": ""},
        {"cue": "영상", "task": "영상 송출", "content": "공동체 소개 영상 (40초)"},
    ]


def test_markdown_escapes_table_cells():
    rep = Report(run_id="r", service_date="2030-03-03", status="ok", deck_file="d.pptx", slide_count=3)
    rep.songs.append({"key": "worship-1", "kind": "worship", "number": 1, "title": "A | B", "musical_key": "G",
                      "tempo": "72", "form": "V C", "intro": "4마디 | Full band", "source": "ai", "stanzas": 2,
                      "slides": 4, "lyrics_source": "code", "sheet_notes": [], "warnings": [], "repairs": []})
    md = to_markdown(rep)
    assert "| 1 | A \\| B | G | ♩=72 | 4마디 \\| Full band | 4 | ai |" in md


@pytest.mark.parametrize("content,titles", [
    ("1. 새벽을 여는 노래\n2. 빛으로 오신 주", ["새벽을 여는 노래", "빛으로 오신 주"]),
    ("1) 첫 곡\n 2 . 둘째 + 셋째", ["첫 곡", "둘째 + 셋째"]),
    ('"조용한 기도"', ["조용한 기도"]),
    ("“조용한 기도”", ["조용한 기도"]),
    ("인도: 담당자 확인", []),
    ("", []),
])
def test_cue_song_titles(content, titles):
    assert cue_song_titles(content) == titles


def test_cue_songs_are_checked_against_the_card(tmp_path):
    svc = make_service(tmp_path, ads=False)
    names = [s.title for s in svc.worship.songs]
    listed = "\n".join(f"{i}. {t}" for i, t in enumerate(names, 1))
    assert check_cue_songs(Cue(id="c", title="경배와 찬양", content=listed), svc.worship, "경배와 찬양") == []
    # Spacing and punctuation don't count as a difference.
    spaced = '"' + svc.prayer.songs[0].title.replace(" ", "") + '"'
    assert check_cue_songs(Cue(id="c", title="기도찬양", content=spaced), svc.prayer, "기도 찬양") == []

    fewer = check_cue_songs(Cue(id="c", title="경배와 찬양", content=f"1. {names[0]}"), svc.worship, "경배와 찬양")
    assert len(fewer) == 1 and f"큐시트 1곡: {names[0]}" in fewer[0] and f"카드 {len(names)}곡" in fewer[0]
    assert not is_missing(fewer[0])  # an extra song on the card is only a warning
    more = "\n".join([f"{i}. {t}" for i, t in enumerate(names, 1)] + [f"{len(names) + 1}. 아직 없는 노래"])
    absent = check_cue_songs(Cue(id="c", title="경배와 찬양", content=more), svc.worship, "경배와 찬양")
    assert len(absent) == 1 and "'아직 없는 노래'" in absent[0] and is_missing(absent[0])  # listed in the report as missing
    other = "\n".join(["1. 다른 노래"] + [f"{i}. {t}" for i, t in enumerate(names[1:], 2)])
    renamed = check_cue_songs(Cue(id="c", title="경배와 찬양", content=other), svc.worship, "경배와 찬양")
    assert len(renamed) == 1 and "1번째 곡 '다른 노래'" in renamed[0]
    # Nothing to compare: no row, no card, or a row that lists no songs.
    assert check_cue_songs(None, svc.worship, "경배와 찬양") == []
    assert check_cue_songs(Cue(id="c", title="경배와 찬양", content="악보 확인"), svc.worship, "경배와 찬양") == []
    assert check_cue_songs(Cue(id="c", title="경배와 찬양", content=listed), None, "경배와 찬양") == []


def test_source_note_uses_the_bare_hub_link(tmp_path):
    svc = make_service(tmp_path, ads=False)
    svc.hub_url = " https://www.notion.so/example/Page-0123456789abcdef0123456789abcdef?source=copy_link#top "
    assert source_note(svc).endswith("\nhttps://www.notion.so/example/Page-0123456789abcdef0123456789abcdef")


@pytest.mark.parametrize("zone", ["Asia/Seoul", "UTC", "Etc/GMT-9"])
def test_known_time_zones_pass(zone):
    assert check_timezone(zone) == zone


@pytest.mark.parametrize("zone", ["KST", "asia/seoul", "Asia", "", "../etc/passwd", "zone.tab"])
def test_unknown_time_zones_get_a_clear_error(zone):
    with pytest.raises(ValueError, match="ABAD_TZ must be an IANA time zone such as Asia/Seoul"):
        check_timezone(zone)


def test_the_summary_of_a_failed_run_says_why():
    rep = Report(run_id="r", service_date="2030-03-03", status="failed",
                 error="NotionError: 허브 페이지를 열 수 없습니다\nTraceback …")
    assert summary_line(rep) == "2030-03-03 자막2: failed — NotionError: 허브 페이지를 열 수 없습니다"
    rep.error = "X" * 400
    assert summary_line(rep).endswith("X" * 299 + "…")
    rep.error = ""
    assert summary_line(rep) == "2030-03-03 자막2: failed — see the report"
    ok = Report(run_id="r", service_date="2030-03-03", status="ok", slide_count=3)
    assert summary_line(ok) == "2030-03-03 자막2: ok · 3 slides · no songs"
