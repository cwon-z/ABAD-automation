import pytest
from conftest import ARRANGEMENT_A, LYRICS_A

from abad.arrangement import ArrItem, Arrangement, fallback_arrangement, validate_and_repair
from abad.lyrics import parse_lyrics
from abad.report import is_missing

STANZAS = parse_lyrics(LYRICS_A).stanzas  # 5 stanzas; stanza 4 follows a double blank line


def kinds(arr: Arrangement) -> list[str]:
    return [f"{it.type}:{it.stanza}" if it.type == "lyrics" else it.type for it in arr.items]


def test_ai_form_is_parsed_and_kept():
    arr = validate_and_repair(Arrangement.from_dict(ARRANGEMENT_A), STANZAS)
    assert arr.key == "G" and arr.intro_bars == 4 and arr.intro_players == "Full band"
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3", "interlude", "lyrics:4", "lyrics:5", "lyrics:3", "outro"]
    assert arr.repairs == []
    assert len(arr.added_repeats) == 1 and "3번째 단락" in arr.added_repeats[0]


def test_skipped_and_missing_stanzas_are_put_back_in_order():
    arr = Arrangement(items=[ArrItem("lyrics", 1), ArrItem("lyrics", 3), ArrItem("outro", bars=2)])
    arr = validate_and_repair(arr, STANZAS)
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3", "lyrics:4", "lyrics:5", "outro"]
    assert len(arr.repairs) == 2


def test_reused_stanza_with_identical_text_maps_onto_the_written_repeat():
    stanzas = parse_lyrics("가나다\n라마바\n\n후렴 노래\n함께 불러\n\n가나다\n라마바").stanzas
    arr = Arrangement(items=[ArrItem("lyrics", 1), ArrItem("lyrics", 2), ArrItem("lyrics", 1)])
    arr = validate_and_repair(arr, stanzas)
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3"]
    assert arr.added_repeats == []


def test_cue_slides_are_tidied():
    arr = Arrangement(items=[
        ArrItem("interlude", bars=4, players="Full band"),  # before the first lyric: becomes the intro
        ArrItem("lyrics", 1), ArrItem("lyrics", 2),
        ArrItem("outro", bars=2),  # mid-song outro: becomes an interlude
        ArrItem("interlude", bars=8),  # merged with the previous one
        ArrItem("lyrics", 3), ArrItem("lyrics", 4), ArrItem("lyrics", 5),
        ArrItem("interlude", bars=4),  # after the last lyric: becomes the outro
        ArrItem("bridge"),  # unknown type: dropped
    ])
    arr = validate_and_repair(arr, STANZAS)
    assert arr.intro_bars == 4 and arr.intro_players == "Full band"
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "interlude", "lyrics:3", "lyrics:4", "lyrics:5", "outro"]
    assert arr.items[2].bars == 2


def test_out_of_range_stanza_is_dropped():
    arr = validate_and_repair(Arrangement(items=[ArrItem("lyrics", 9)]), STANZAS)
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3", "lyrics:4", "lyrics:5"]
    assert any("9번째" in r for r in arr.repairs)


def test_fallback_puts_an_interlude_at_double_blank_lines():
    arr = validate_and_repair(fallback_arrangement(STANZAS, "테스트"), STANZAS)
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3", "interlude", "lyrics:4", "lyrics:5"]
    assert arr.source == "fallback" and arr.warnings == [
        "테스트",
        ("4번째 단락 「넓은 들판 위로 바람 불어올 때」 앞에 Interlude 슬라이드를 넣었습니다 (가사의 빈 줄 두 개). "
         "마디 수를 확인해 주세요."),
    ]
    assert not any(is_missing(w) for w in arr.warnings[1:])  # reported as a warning to check


def test_round_trip_through_dict():
    arr = validate_and_repair(Arrangement.from_dict(ARRANGEMENT_A), STANZAS)
    again = Arrangement.from_dict(arr.to_dict())
    assert again.to_dict() == arr.to_dict()


def test_junk_values_are_tolerated():
    arr = Arrangement.from_dict({"intro": {"bars": "4.0"}, "items": [{"type": "LYRICS", "stanza": "2"}, "x", None]})
    assert arr.intro_bars == 4
    assert kinds(arr) == ["lyrics:2"]


# -- review fixes ---------------------------------------------------------------------------------------
def test_fallback_follows_repeat_marks_and_says_so():
    stanzas = parse_lyrics("가나다\n라마바\n\n후렴 노래\n함께 불러 x2\n\n끝 노래").stanzas
    arr = validate_and_repair(fallback_arrangement(stanzas, "악보 없음"), stanzas)
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:2", "lyrics:3"]
    assert len(arr.added_repeats) == 1 and "반복 표시에 따라" in arr.added_repeats[0]
    assert arr.warnings == ["악보 없음"]  # no Interlude slide, so nothing more to check


def test_fallback_puts_an_interlude_at_a_break_label():
    stanzas = parse_lyrics("가나다\n라마바\n\n간주\n\n후렴 노래\n함께 불러\n\n[Interlude]\n\n끝 노래").stanzas
    arr = validate_and_repair(fallback_arrangement(stanzas, "악보 없음"), stanzas)
    assert kinds(arr) == ["lyrics:1", "interlude", "lyrics:2", "interlude", "lyrics:3"]
    assert all(it.section == "" for it in arr.items if it.type == "lyrics")
    assert arr.warnings[1:] == [  # one per Interlude slide
        "2번째 단락 「후렴 노래」 앞에 Interlude 슬라이드를 넣었습니다 (가사의 '간주' 표시). 마디 수를 확인해 주세요.",
        "3번째 단락 「끝 노래」 앞에 Interlude 슬라이드를 넣었습니다 (가사의 'Interlude' 표시). 마디 수를 확인해 주세요.",
    ]
    assert not any(is_missing(w) for w in arr.warnings)


@pytest.mark.parametrize("data", ["Int(8)", ["lyrics"], 8, None, {"items": "1,2,3"}])
def test_malformed_arrangements_are_refused_with_a_clear_error(data):
    with pytest.raises(ValueError):
        Arrangement.from_dict(data)


def test_odd_fields_in_an_arrangement_are_tolerated():
    arr = Arrangement.from_dict({"intro": 8, "sheet_notes": "한 줄 메모", "warnings": 3})
    assert arr.intro_bars == 0 and arr.items == [] and arr.sheet_notes == ["한 줄 메모"] and arr.warnings == []
    arr = validate_and_repair(arr, STANZAS)  # no items: every stanza in order
    assert kinds(arr) == ["lyrics:1", "lyrics:2", "lyrics:3", "lyrics:4", "lyrics:5"]


def _outro_before_last_lyric(source, section=""):
    items = [ArrItem("lyrics", 1), ArrItem("lyrics", 2), ArrItem("lyrics", 3),
             ArrItem("outro", bars=4, section=section), ArrItem("lyrics", 4), ArrItem("lyrics", 5)]
    return validate_and_repair(Arrangement(source=source, items=items), STANZAS)


def test_an_outro_sung_over_afterwards_is_kept_when_written_by_hand_or_read_as_outro():
    expected = ["lyrics:1", "lyrics:2", "lyrics:3", "outro", "lyrics:4", "lyrics:5"]
    assert kinds(_outro_before_last_lyric("override")) == expected
    assert kinds(_outro_before_last_lyric("ai", section="Outro")) == expected
    assert kinds(_outro_before_last_lyric("ai"))[3] == "interlude"  # no sign it's really the outro
