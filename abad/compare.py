"""Compare two decks slide by slide: text, font sizes, notes and pictures.

    python -m abad compare reference.pptx built.pptx

Useful to check a built deck against a hand-made (or previously approved) one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


@dataclass
class SlideInfo:
    text: list[str] = field(default_factory=list)  # one entry per paragraph, line breaks as " / "
    sizes: list[float] = field(default_factory=list)  # font size of every run, in pt
    notes: str = ""
    pictures: list[str] = field(default_factory=list)  # picture descriptions


@dataclass
class Comparison:
    slides: tuple[int, int]
    text: list[str] = field(default_factory=list)
    sizes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    pictures: list[str] = field(default_factory=list)

    @property
    def same(self) -> bool:
        return self.slides[0] == self.slides[1] and not (self.text or self.sizes or self.notes or self.pictures)

    def lines(self) -> list[str]:
        out = [f"slides: {self.slides[0]} vs {self.slides[1]}"]
        for title, items in (("text", self.text), ("font sizes", self.sizes), ("notes", self.notes),
                             ("pictures", self.pictures)):
            out.append(f"{title}: {len(items)} difference(s)")
            out.extend(f"  {x}" for x in items)
        return out


def read_slides(path: Path) -> list[SlideInfo]:
    slides = []
    for slide in Presentation(str(path)).slides:
        info = SlideInfo()
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                info.pictures.append(shape._element.nvPicPr.cNvPr.get("descr", ""))
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                if para.text.strip():
                    info.text.append(para.text.replace("\x0b", " / "))
                info.sizes.extend(run.font.size.pt for run in para.runs if run.font.size is not None)
        if slide.has_notes_slide:
            info.notes = slide.notes_slide.notes_text_frame.text
        slides.append(info)
    return slides


def compare_decks(expected: Path, actual: Path, size_tolerance: float = 0.5) -> Comparison:
    a, b = read_slides(expected), read_slides(actual)
    result = Comparison(slides=(len(a), len(b)))
    for i, (x, y) in enumerate(zip(a, b), 1):
        if x.text != y.text:
            result.text.append(f"slide {i}: {x.text} vs {y.text}")
        if len(x.sizes) != len(y.sizes) or any(abs(p - q) > size_tolerance for p, q in zip(x.sizes, y.sizes)):
            result.sizes.append(f"slide {i}: {sorted(set(x.sizes))} vs {sorted(set(y.sizes))}")
        if x.notes.strip() != y.notes.strip():
            result.notes.append(f"slide {i}: {x.notes.strip()[:80]!r} vs {y.notes.strip()[:80]!r}")
        if len(x.pictures) != len(y.pictures):
            result.pictures.append(f"slide {i}: {x.pictures} vs {y.pictures}")
    return result


__all__ = ["Comparison", "compare_decks", "read_slides"]
