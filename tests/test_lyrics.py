from conftest import LYRICS_A, LYRICS_B, LYRICS_C

from abad.lyrics import chunk_lines, parse_lyrics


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
