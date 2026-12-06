"""Optional check against a real, approved deck (not stored in this public repository).

Point ABAD_GOLDEN_DIR at a folder holding:
    service.json        a run's saved Notion data (with its assets/ folder next to it)
    arrangements.json   optional: hand-checked arrangements by song title (as used for overrides)
    expected.pptx       the approved deck for that week
The deck is rebuilt without AI or Notion and compared slide by slide. A few differences can be
allowed with ABAD_GOLDEN_MAX_TEXT_DIFFS / ABAD_GOLDEN_MAX_SIZE_DIFFS (default 1 each).
"""

import json
import os
from pathlib import Path

import pytest

from abad.compare import compare_decks
from abad.pipeline import run_pipeline

GOLDEN = os.environ.get("ABAD_GOLDEN_DIR", "")
MAX_TEXT = int(os.environ.get("ABAD_GOLDEN_MAX_TEXT_DIFFS", "1"))
MAX_SIZE = int(os.environ.get("ABAD_GOLDEN_MAX_SIZE_DIFFS", "1"))

pytestmark = pytest.mark.skipif(not GOLDEN, reason="set ABAD_GOLDEN_DIR to compare with an approved deck")


def test_rebuild_matches_the_approved_deck(settings):
    folder = Path(GOLDEN)
    arrangements = folder / "arrangements.json"
    overrides = json.loads(arrangements.read_text(encoding="utf-8")) if arrangements.exists() else None
    result = run_pipeline(settings, service_json=folder / "service.json", overrides=overrides,
                          use_ai=False, render=False)
    assert result.deck_path is not None, result.error
    cmp = compare_decks(folder / "expected.pptx", result.deck_path)
    print("\n".join(cmp.lines()))
    assert cmp.slides[0] == cmp.slides[1]
    assert len(cmp.text) <= MAX_TEXT
    assert len(cmp.sizes) <= MAX_SIZE
    assert not cmp.notes and not cmp.pictures
