import pytest
from conftest import LYRICS_A, LYRICS_B, LYRICS_C

from abad.lyrics import chunk_lines, parse_lyrics, repeat_count


def test_stanzas_and_gaps():
    parsed = parse_lyrics(LYRICS_A)
    assert [len(s.lines) for s in parsed.stanzas] == [2, 2, 2, 2, 3]
    assert [s.gap_before for s in parsed.stanzas] == [0, 1, 1, 2, 1]
    assert parsed.stanzas[0].lines[0] == "새벽을 깨우는 작은 노래"
    assert parsed.notes == []


def test_labels_stray_letters_and_repeat_marks_are_removed():
    parsed = parse_lyrics(LYRICS_B)
    assert [s.lines for s in parsed.stanzas] == [
        ["고요한 강가에 앉아", "흐르는 물소리 듣네"],
        ["작은 돌 하나 손에 쥐고", "오늘을 감사하네"],
    ]
    assert parsed.stanzas[0].label == "V1"
    assert parsed.stanzas[1].repeat_mark == "x2"
    notes = " ".join(parsed.notes)
    assert "V1" in notes and "'a'" in notes and "x2" in notes


def test_bracketed_labels_attach_to_the_next_stanza():
    parsed = parse_lyrics(LYRICS_C)
    assert [s.label for s in parsed.stanzas] == ["Verse", "Chorus"]
    assert all("[" not in line for s in parsed.stanzas for line in s.lines)


def test_windows_newlines_zero_width_and_empty_input():
    parsed = parse_lyrics("첫 줄\u200b\r\n둘째 줄\r\n\r\n셋째 줄")
    assert [s.lines for s in parsed.stanzas] == [["첫 줄", "둘째 줄"], ["셋째 줄"]]
    assert parse_lyrics("").stanzas == []
    assert parse_lyrics("  \n\n ").stanzas == []


def test_chunk_lines():
    assert chunk_lines(["a", "b"]) == [["a", "b"]]
    assert chunk_lines(["a", "b", "c"]) == [["a", "b"], ["c"]]
    assert chunk_lines(["a", "b", "c", "d", "e"]) == [["a", "b"], ["c", "d"], ["e"]]


@pytest.mark.parametrize("text,label,repeat", [
    ("Chorus x2\n푸른 하늘 아래\n함께 걸어가", "Chorus", "x2"),
    ("[Chorus] x2\n푸른 하늘 아래\n함께 걸어가", "Chorus", "x2"),
    ("V1 (x2)\n푸른 하늘 아래\n함께 걸어가", "V1", "(x2)"),
    ("후렴 x2\n푸른 하늘 아래\n함께 걸어가", "후렴", "x2"),
    ("1절\n푸른 하늘 아래\n함께 걸어가", "1절", ""),
    ("[2절]\n푸른 하늘 아래\n함께 걸어가", "2절", ""),
    ("푸른 하늘 아래\n함께 걸어가 2x", "", "2x"),
    ("푸른 하늘 아래\n함께 걸어가 (반복)", "", "(반복)"),
])
def test_labels_with_repeat_marks_and_verse_numbers_stay_off_the_slides(text, label, repeat):
    (stanza,) = parse_lyrics(text).stanzas
    assert stanza.lines == ["푸른 하늘 아래", "함께 걸어가"]
    assert stanza.label == label and stanza.repeat_mark == repeat


def test_a_repeat_mark_on_its_own_belongs_to_the_stanza_above():
    parsed = parse_lyrics("첫 줄\n둘째 줄\n\nx2\n\n셋째 줄")
    assert [(s.lines, s.repeat_mark) for s in parsed.stanzas] == [(["첫 줄", "둘째 줄"], "x2"), (["셋째 줄"], "")]
    parsed = parse_lyrics("후렴 x3\n\n첫 줄\n둘째 줄")  # a label with a mark heads the next stanza
    assert [(s.label, s.repeat_mark) for s in parsed.stanzas] == [("후렴", "x3")]
    assert repeat_count("x3") == 3 and repeat_count("(반복)") == 2 and repeat_count("2번 반복") == 2


def test_a_lyric_that_ends_in_a_word_like_repeat_is_kept():
    (stanza,) = parse_lyrics("오늘도 하루를 반복\n내일도 걸어가").stanzas
    assert stanza.lines == ["오늘도 하루를 반복", "내일도 걸어가"] and stanza.repeat_mark == ""
