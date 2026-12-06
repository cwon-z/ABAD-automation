"""Checks on the finished deck (spec §4.1) and an optional rendered preview.

Structural checks reopen the .pptx and measure every text line. The preview renders each slide
with LibreOffice (PDF → PNG) into contact sheets for a quick look; 광고 text is drawn with a
substitute font unless GimpoGothic / Paperlogy are installed in the container.
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image
from pptx import Presentation

from .config import ASSETS_DIR
from .deck.plan import AdTextSlide, DeckPlan, ImageSlide, PrompterSlide
from .textfit import (
    PROMPTER_MAX_WIDTH_IN,
    ad_body_capacity_em,
    ad_title_fits,
    estimate_em,
    prompter_width_in,
)

log = logging.getLogger(__name__)

QR_MIN_PX = 240  # 2.4 in on screen: below ~100 px/in a QR code starts to blur


@dataclass
class QAResult:
    ok: bool = True
    checks: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    previews: list[str] = field(default_factory=list)  # contact-sheet file names in the run dir
    render_note: str = ""

    def fail(self, message: str) -> None:
        self.ok = False
        self.problems.append(message)

    def to_dict(self) -> dict:
        return asdict(self)


def check_deck(deck_path: Path, plan: DeckPlan) -> QAResult:
    qa = QAResult()
    prs = Presentation(str(deck_path))
    slides = list(prs.slides)
    if len(slides) != len(plan.slides):
        qa.fail(f"슬라이드 수가 계획({len(plan.slides)})과 다릅니다: {len(slides)}")
    with zipfile.ZipFile(deck_path) as zf:
        if any(n.endswith("/") for n in zf.namelist()):
            qa.fail("pptx 안에 폴더 항목이 있습니다.")
    for i, (slide, spec) in enumerate(zip(slides, plan.slides), 1):
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        if not notes.startswith("출처:"):
            qa.fail(f"{i}번 슬라이드: 노트에 출처가 없습니다.")
        if isinstance(spec, PrompterSlide):
            _check_prompter(qa, i, spec)
        elif isinstance(spec, AdTextSlide):
            _check_ad(qa, i, spec)
        elif isinstance(spec, ImageSlide):
            pics = [sh for sh in slide.shapes if sh.shape_type == 13]
            if not pics:
                qa.fail(f"{i}번 슬라이드: 이미지가 없습니다 ({spec.name}).")
    qa.checks.append(f"{len(slides)}장, 노트·글자 폭·줄 수·QR 확인")
    return qa


def _check_prompter(qa: QAResult, i: int, spec: PrompterSlide) -> None:
    if spec.kind == "lyrics" and len(spec.lines) > 2:
        qa.fail(f"{i}번 슬라이드: 가사가 {len(spec.lines)}줄입니다 (최대 2줄).")
    for line in spec.lines:
        width = prompter_width_in(line, spec.size)
        if width > PROMPTER_MAX_WIDTH_IN + 0.01:
            qa.fail(f"{i}번 슬라이드: '{line}' 이(가) {width:.2f}in 로 너무 깁니다.")


def _check_ad(qa: QAResult, i: int, spec: AdTextSlide) -> None:
    if not ad_title_fits(spec.title):
        qa.fail(f"{i}번 슬라이드: 광고 제목 '{spec.title}' 이(가) 한 줄을 넘을 수 있습니다.")
    lines = [line for para in spec.paragraphs for line in para]
    limit = 5 if spec.size >= 35 else 6
    if len(lines) > limit:
        qa.fail(f"{i}번 슬라이드: 광고 본문이 {len(lines)}줄입니다 ({spec.size:g}pt 최대 {limit}줄).")
    cap = ad_body_capacity_em(spec.size, bool(spec.qr_path))
    for line in lines:
        if estimate_em(line) > cap + 1e-6:
            qa.fail(f"{i}번 슬라이드: '{line}' 이(가) 상자 폭을 넘을 수 있습니다.")
    if spec.qr_path:
        try:
            with Image.open(spec.qr_path) as im:
                if min(im.size) < QR_MIN_PX:
                    qa.fail(f"{i}번 슬라이드: QR 이미지가 {im.size[0]}×{im.size[1]}px 로 작아 흐릴 수 있습니다.")
        except OSError:
            qa.fail(f"{i}번 슬라이드: QR 이미지를 열 수 없습니다.")


# -- preview -------------------------------------------------------------------------------------
def _install_fonts(home: Path, extra_fonts: Path | None) -> None:
    """Make the deck's fonts visible to LibreOffice through the temporary HOME (~/.fonts):
    the bundled Pretendard, plus any font files in ABAD_FONTS_DIR (e.g. GimpoGothic, Paperlogy)."""
    fonts = home / ".fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    sources = [ASSETS_DIR / "fonts"] + ([extra_fonts] if extra_fonts and extra_fonts.is_dir() else [])
    for src in sources:
        try:
            files = list(src.iterdir())
        except OSError as exc:
            log.warning("can't read fonts in %s: %s", src, exc)
            continue
        for f in files:
            if f.suffix.lower() in (".otf", ".ttf", ".ttc"):
                try:
                    shutil.copy2(f, fonts / f.name)
                except OSError as exc:  # an unreadable font or a broken link: skip just that one
                    log.warning("skipping font %s: %s", f.name, exc)


def render_preview(
    deck_path: Path, out_dir: Path, timeout: int = 300, extra_fonts: Path | None = None
) -> tuple[list[str], str]:
    """Render slides with LibreOffice and tile them into contact sheets. Returns (files, note).

    The preview is optional: any failure is returned as a note and never fails the run.
    """
    try:
        return _render_preview(deck_path, out_dir, timeout, extra_fonts)
    except Exception as exc:  # noqa: BLE001 - the deck is already built; only the preview is lost
        log.warning("preview failed", exc_info=True)
        return [], f"preview failed: {exc.__class__.__name__}: {exc}"


def _render_preview(deck_path: Path, out_dir: Path, timeout: int, extra_fonts: Path | None) -> tuple[list[str], str]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")
    if not soffice or not pdftoppm:
        return [], "LibreOffice/pdftoppm not installed: preview skipped"
    with tempfile.TemporaryDirectory(prefix="abad-render-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        _install_fonts(tmp_path, extra_fonts)
        profile = (tmp_path / "profile").as_uri()
        env = {**os.environ, "HOME": tmp}
        try:
            subprocess.run(
                [soffice, f"-env:UserInstallation={profile}", "--headless", "--norestore",
                 "--convert-to", "pdf", "--outdir", tmp, str(deck_path)],
                check=True, capture_output=True, timeout=timeout, env=env,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            return [], f"preview failed: {exc.__class__.__name__}"
        pdf = tmp_path / (deck_path.stem + ".pdf")
        if not pdf.exists():
            return [], "preview failed: no PDF produced"
        try:
            subprocess.run([pdftoppm, "-r", "36", "-png", str(pdf), str(tmp_path / "s")],
                           check=True, capture_output=True, timeout=timeout)
        except (subprocess.SubprocessError, OSError) as exc:
            return [], f"preview failed: {exc.__class__.__name__}"
        pages = sorted(tmp_path.glob("s-*.png"), key=lambda p: int(re.findall(r"(\d+)\.png$", p.name)[0]))
        return _contact_sheets(pages, out_dir), f"{len(pages)} slides rendered"


def _contact_sheets(pages: list[Path], out_dir: Path, cols: int = 6, per_sheet: int = 48) -> list[str]:
    from PIL import ImageDraw

    files = []
    for sheet_no in range(math.ceil(len(pages) / per_sheet)):
        chunk = pages[sheet_no * per_sheet : (sheet_no + 1) * per_sheet]
        with Image.open(chunk[0]) as first:
            tw, th = first.size
        rows = math.ceil(len(chunk) / cols)
        pad, label = 6, 14
        sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + pad + label) + pad), (40, 40, 40))
        draw = ImageDraw.Draw(sheet)
        for k, page in enumerate(chunk):
            r, c = divmod(k, cols)
            x, y = pad + c * (tw + pad), pad + r * (th + pad + label)
            with Image.open(page) as im:
                sheet.paste(im.convert("RGB"), (x, y + label))
            draw.text((x, y), str(sheet_no * per_sheet + k + 1), fill=(220, 220, 220))
        name = f"preview-{sheet_no + 1}.png"
        sheet.save(out_dir / name, optimize=True)
        files.append(name)
    return files


def run_qa(deck_path: Path, plan: DeckPlan, run_dir: Path, render: bool, extra_fonts: Path | None = None) -> QAResult:
    qa = check_deck(deck_path, plan)
    if render:
        qa.previews, qa.render_note = render_preview(deck_path, run_dir, extra_fonts=extra_fonts)
    else:
        qa.render_note = "preview disabled"
    return qa


__all__ = ["QAResult", "check_deck", "render_preview", "run_qa"]
