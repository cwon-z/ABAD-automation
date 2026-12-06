"""A whole weekly run with a stand-in for Notion (and for Claude where noted)."""

import json

from conftest import LONG_TITLE, SHORT_TITLE, FakeClient, fake_fetch
from pptx import Presentation

from abad.ai import SheetReader
from abad.pipeline import read_status, run_pipeline
from abad.report import summary_line


def slide_texts(path):
    out = []
    for slide in Presentation(str(path)).slides:
        parts = [p.text for sh in slide.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs if p.text]
        out.append(" / ".join(parts))
    return out


def test_run_without_ai(settings):
    result = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), use_ai=False, render=False)
    assert result.status == "warnings", result.error
    assert result.deck_path.name == "300303_자막2.pptx" and result.deck_path.exists()
    files = {p.name for p in result.run_dir.iterdir()}
    assert {"service.json", "arrangements.json", "plan.json", "report.json", "report.md", "status.json",
            "run.log"} <= files
    rep = json.loads((result.run_dir / "report.json").read_text(encoding="utf-8"))
    assert [s["source"] for s in rep["songs"]] == ["fallback", "fallback", "fallback"]
    assert any("악보 이미지가 없습니다" in m for m in rep["missing"])
    assert [i["cue"] for i in rep["other_jamak2"]] == ["예배 전 기도", "영상"]
    assert rep["other_jamak2"][1]["content"] == "공동체 소개 영상 (40초)"
    assert any(LONG_TITLE in w for w in rep["warnings"])  # no AI: the long 광고 title is left to a person
    # the Interlude slide guessed from a double blank line is a warning to check, not a missing item
    interlude = ("새벽을 여는 노래: 4번째 단락 「넓은 들판 위로 바람 불어올 때」 앞에 Interlude 슬라이드를 넣었습니다 "
                 "(가사의 빈 줄 두 개). 마디 수를 확인해 주세요.")
    assert interlude in rep["warnings"] and not any("Interlude" in m for m in rep["missing"])
    assert [sum("Interlude 슬라이드" in w for w in s["warnings"]) for s in rep["songs"]] == [1, 0, 0]
    assert "AI disabled" in rep["ai"]["note"]
    status = read_status(result.run_dir)
    assert status["status"] == "warnings" and status["deck"] == result.deck_path.name and status["download_key"]
    md = (result.run_dir / "report.md").read_text(encoding="utf-8")
    for heading in ("## Songs", "## Repeats added", "## Shortened 광고 titles",
                    "## Missing lyrics, images or QR codes", "## Other [자막2] items in the 큐시트", "## QA"):
        assert heading in md


def test_run_with_ai(settings):
    client = FakeClient()  # reads song 1; declines the prayer song; song 2 has no sheet
    reader = SheetReader(settings, client=client)
    result = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), reader=reader, use_ai=True, render=False)
    rep = result.report
    assert [s["source"] for s in rep.songs] == ["ai", "fallback", "fallback"]
    assert rep.songs[0]["musical_key"] == "G" and rep.songs[0]["intro"] == "4마디 | Full band"
    assert len(rep.repeats_added) == 2
    assert rep.repeats_added[0].startswith("새벽을 여는 노래: 3번째 단락") and "악보에 따라" in rep.repeats_added[0]
    # song 2 has no sheet; its "x2" mark in the lyrics is followed and said so
    assert rep.repeats_added[1].startswith("고요한 강가에서: 2번째 단락") and "반복 표시에 따라" in rep.repeats_added[1]
    assert rep.shortened_titles == [{"original": LONG_TITLE, "shortened": SHORT_TITLE}]
    assert any("AI로 읽지 못했습니다" in w for w in rep.songs[2]["warnings"])
    assert any("악보 이미지가 없어" in w for w in rep.songs[1]["warnings"])
    assert rep.qa["ok"], rep.qa["problems"]
    assert rep.ai["requests"] == 3  # song 1, prayer song (declined), the 광고 title
    assert len(client.song_calls()) == 2

    texts = slide_texts(result.deck_path)
    assert "찬양 1 | 새벽을 여는 노래 / Intro 4마디 | Full band" in texts
    assert "Interlude 8마디 / 건반" in texts
    assert "Outro 4마디" in texts
    start = texts.index("찬양 1 | 새벽을 여는 노래 / Intro 4마디 | Full band")
    assert texts[start + 8] == "우리 함께 노래해 / 끝없는 그 사랑을"  # the repeat from the sheet
    notes = [s.notes_slide.notes_text_frame.text for s in Presentation(str(result.deck_path)).slides]
    assert notes[start].endswith("G · ♩=72.")


def test_second_run_uses_the_cache(settings):
    run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), reader=SheetReader(settings, client=FakeClient()),
                 use_ai=True, render=False)
    client = FakeClient()
    result = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), reader=SheetReader(settings, client=client),
                          use_ai=True, render=False)
    assert [s["source"] for s in result.report.songs] == ["cache", "fallback", "fallback"]
    assert result.report.shortened_titles  # served from the cache too
    assert len(client.calls) == 1  # only the prayer song, whose refusal is not cached


def test_overrides_skip_the_ai(settings):
    overrides = {"새벽을 여는  노래": {"key": "A", "intro": {"bars": 2, "players": "건반"},
                                    "items": [{"type": "lyrics", "stanza": k} for k in range(1, 6)]}}
    client = FakeClient()
    result = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), reader=SheetReader(settings, client=client),
                          overrides=overrides, use_ai=True, render=False)
    assert result.report.songs[0]["source"] == "override" and result.report.songs[0]["musical_key"] == "A"
    assert len(client.song_calls()) == 1  # only the prayer song


def test_rebuild_from_saved_service_json(settings):
    first = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), use_ai=False, render=False)
    again = run_pipeline(settings, service_json=first.run_dir / "service.json", use_ai=False, render=False)
    assert again.status == first.status
    assert slide_texts(again.deck_path) == slide_texts(first.deck_path)


def test_a_failing_fetch_still_writes_a_report(settings):
    def broken(service_date, settings_, run_dir):
        raise RuntimeError("Notion is down")

    result = run_pipeline(settings, "2030-03-03", fetch=broken, use_ai=False, render=False)
    assert result.status == "failed" and "Notion is down" in result.error
    assert read_status(result.run_dir)["status"] == "failed"
    assert "Notion is down" in (result.run_dir / "report.md").read_text(encoding="utf-8")
    # the summary (status, notifications, trigger.sh) says why, not "0 slides · no songs"
    assert summary_line(result.report) == "2030-03-03 자막2: failed — RuntimeError: Notion is down"
    assert result.summary == read_status(result.run_dir)["summary"] == summary_line(result.report)


def test_old_runs_are_pruned(settings):
    settings.keep_runs = 2
    for _ in range(3):
        run_pipeline(settings, "2030-03-03", fetch=fake_fetch(ads=False), use_ai=False, render=False)
    assert len(list(settings.runs_dir.iterdir())) == 2


def test_unusable_or_unmatched_overrides_are_reported_not_fatal(settings):
    overrides = {
        "1번곡 새벽을 여는 노래": {"key": "A"},  # the heading as written in Notion still matches
        "고요한 강가에서": "Int(8)",  # not an arrangement: reported, the song is laid out as usual
        "이번 주에 없는 노래": {"items": []},  # matches no song: reported
    }
    (settings.data_dir / "overrides").mkdir(parents=True)
    (settings.data_dir / "overrides" / "300303.json").write_text('["not", "an", "object"]', encoding="utf-8")
    result = run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), overrides=overrides, use_ai=False, render=False)
    rep = result.report
    assert result.status == "warnings" and result.deck_path is not None
    assert [s["source"] for s in rep.songs] == ["override", "fallback", "fallback"]
    assert rep.songs[0]["musical_key"] == "A"
    problems = " ".join(rep.warnings)
    assert "고요한 강가에서: 직접 작성한 배치를 쓸 수 없어" in problems
    assert "'이번 주에 없는 노래'" in problems and "이번 주 곡:" in problems
    assert "300303.json" in problems
