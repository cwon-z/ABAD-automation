"""Render a DeckPlan to .pptx with python-pptx, reproducing the reference deck's XML.

Every slide uses the default template's "Title Only" layout on a black background. Prompter
text goes in the title placeholder (spec §3a); 광고 slides put the background picture first,
then the title placeholder, then the body text box (spec §3b).
"""

from __future__ import annotations

import io
import math
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml import parse_xml

from ..config import Settings
from ..textfit import pretendard_em
from .plan import AdTextSlide, DeckPlan, ImageSlide, PrompterSlide

EMU_PER_IN = 914400
SLIDE_W, SLIDE_H = 12192000, 6858000
TITLE_ONLY_LAYOUT = 5

PROMPTER_FONT, PROMPTER_COLOR = "Pretendard", "FFFF00"
PROMPTER_INSET = 84673  # 0.0926 in
CONTENT_BOX = (0, 1721358, SLIDE_W, 3429000)  # x 0, y 1.8825 in, 13.333 × 3.75 in
FULL_BOX = (0, 0, SLIDE_W, SLIDE_H)
IMAGE_LABEL_SIZE = 16.0

AD_TITLE_FONT, AD_TITLE_COLOR = "Paperlogy 8 ExtraBold", "EEEADD"
AD_BODY_FONT, AD_BODY_COLOR = "GimpoGothic", "007A82"
AD_TITLE_BOX = (330098, 0, 11531498, 1175004)  # x 0.361, y 0, 12.611 × 1.285 in
AD_BODY_BOX = (330098, 1175004, 11531498, 5397703)  # x 0.361, y 1.285, 12.611 × 5.903 in
AD_BODY_QR_WIDTH = 8787384  # 9.61 in
AD_BODY_INSET_LR = 365760  # 0.4 in
AD_BODY_QR_RIGHT_INSET = 91440  # 0.1 in
AD_QR_BOX = (9301277, 2776576, 2194560, 2194560)  # 2.4 in square at x 10.172, y 3.037 in

NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
_BAD_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _text(value: str) -> str:
    return escape(_BAD_XML_CHARS.sub("", value))


def _sz(size_pt: float) -> int:
    return int(round(size_pt * 100))


def _rpr(size_pt: float, color: str, font: str) -> str:
    f = _text(font)
    return (
        f'<a:rPr sz="{_sz(size_pt)}" b="1" lang="ko-KR" altLang="en-US">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="{f}"/><a:ea typeface="{f}"/><a:cs typeface="{f}"/></a:rPr>'
    )


def _ppr(align: str, line_pct: int, space_before: int) -> str:
    return (
        f'<a:pPr algn="{align}" marL="0" indent="0"><a:lnSpc><a:spcPct val="{line_pct}"/></a:lnSpc>'
        f'<a:spcBef><a:spcPts val="{space_before}"/></a:spcBef><a:spcAft><a:spcPts val="0"/></a:spcAft>'
        "<a:buNone/></a:pPr>"
    )


def _para(lines: list[str], size: float, color: str, font: str, align: str, line_pct: int, space_before: int) -> str:
    runs = "<a:br/>".join(f"<a:r>{_rpr(size, color, font)}<a:t>{_text(line)}</a:t></a:r>" for line in lines)
    return f"<a:p>{_ppr(align, line_pct, space_before)}{runs}<a:endParaRPr sz=\"{_sz(size)}\" lang=\"ko-KR\"/></a:p>"


def _txbody(body_pr: str, paragraphs: list[str], size: float) -> str:
    if not paragraphs:
        paragraphs = [f'<a:p><a:endParaRPr sz="{_sz(size)}" lang="ko-KR"/></a:p>']
    return f"<p:txBody {NS}>{body_pr}<a:lstStyle/>{''.join(paragraphs)}</p:txBody>"


def prompter_txbody(lines: list[str], size: float) -> str:
    body_pr = (
        f'<a:bodyPr wrap="none" anchor="ctr" lIns="{PROMPTER_INSET}" tIns="{PROMPTER_INSET}" '
        f'rIns="{PROMPTER_INSET}" bIns="{PROMPTER_INSET}"><a:noAutofit/></a:bodyPr>'
    )
    paras = [_para([line], size, PROMPTER_COLOR, PROMPTER_FONT, "ctr", 110000, 0) for line in lines]
    return _txbody(body_pr, paras, size)


def ad_title_txbody(title: str, size: float) -> str:
    body_pr = '<a:bodyPr wrap="none" anchor="ctr" lIns="0" tIns="0" rIns="0" bIns="0"><a:noAutofit/></a:bodyPr>'
    return _txbody(body_pr, [_para([title], size, AD_TITLE_COLOR, AD_TITLE_FONT, "l", 100000, 0)], size)


def ad_body_txbody(paragraphs: list[list[str]], size: float, qr: bool) -> str:
    right = AD_BODY_QR_RIGHT_INSET if qr else AD_BODY_INSET_LR
    bottom = int(0.625 * size * 12700)  # 0.625 × font size (pt), in EMU
    body_pr = (
        f'<a:bodyPr wrap="square" anchor="ctr" lIns="{AD_BODY_INSET_LR}" tIns="0" rIns="{right}" '
        f'bIns="{bottom}"><a:noAutofit/></a:bodyPr>'
    )
    paras = [
        _para(lines, size, AD_BODY_COLOR, AD_BODY_FONT, "l", 150000, 0 if i == 0 else 1200)
        for i, lines in enumerate(paragraphs)
    ]
    return _txbody(body_pr, paras, size)


# -- slides -----------------------------------------------------------------------------------
class DeckWriter:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.prs = Presentation()
        self.prs.slide_width = SLIDE_W
        self.prs.slide_height = SLIDE_H
        self.layout = self.prs.slide_layouts[TITLE_ONLY_LAYOUT]

    def _new_slide(self, notes: str):
        slide = self.prs.slides.add_slide(self.layout)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(0, 0, 0)
        if notes:
            slide.notes_slide.notes_text_frame.text = _BAD_XML_CHARS.sub("", notes)
        return slide

    @staticmethod
    def _set_title(slide, box: tuple[int, int, int, int], txbody_xml: str) -> None:
        title = slide.shapes.title
        title.left, title.top, title.width, title.height = box
        sp = title._element
        sp.replace(sp.txBody, parse_xml(txbody_xml))

    @staticmethod
    def _name_picture(pic, name: str, descr: str) -> None:
        c_nv_pr = pic._element.nvPicPr.cNvPr
        c_nv_pr.set("name", _BAD_XML_CHARS.sub("", name))
        c_nv_pr.set("descr", _BAD_XML_CHARS.sub("", descr))

    def add_prompter(self, s: PrompterSlide) -> None:
        slide = self._new_slide(s.notes)
        self._set_title(slide, FULL_BOX if s.full else CONTENT_BOX, prompter_txbody(s.lines, s.size))

    def add_image(self, s: ImageSlide) -> None:
        slide = self._new_slide(s.notes)
        source, size = picture_source(Path(s.image_path))
        box = _fit_box(size)
        # The slide's name sits in the title, hidden behind the picture. It gets the picture's box and a
        # size that fits it, so a narrow (letterboxed) poster doesn't show its ends on the black bars.
        self._set_title(slide, box, prompter_txbody([s.name], image_label_size(s.name, box[2])))
        pic = slide.shapes.add_picture(source, *box)
        self._name_picture(pic, s.name, s.descr)

    def add_ad(self, s: AdTextSlide) -> None:
        slide = self._new_slide(s.notes)
        self._set_title(slide, AD_TITLE_BOX, ad_title_txbody(s.title, 45.5))
        bg = slide.shapes.add_picture(str(self.settings.asset("ad_bg.png")), 0, 0, SLIDE_W, SLIDE_H)
        self._name_picture(bg, "광고 배경", "ad_bg.png")
        tree = slide.shapes._spTree
        tree.remove(bg._element)
        tree.insert(2, bg._element)  # after nvGrpSpPr and grpSpPr: drawn first, behind everything
        x, y, w, h = AD_BODY_BOX
        has_qr = bool(s.qr_path)
        body = slide.shapes.add_textbox(x, y, AD_BODY_QR_WIDTH if has_qr else w, h)
        body._element.nvSpPr.cNvPr.set("name", "광고 본문")
        body._element.replace(body._element.txBody, parse_xml(ad_body_txbody(s.paragraphs, s.size, has_qr)))
        if has_qr:
            qr = slide.shapes.add_picture(picture_source(Path(s.qr_path))[0], *AD_QR_BOX)
            self._name_picture(qr, "QR", s.qr_descr)

    def render(self, plan: DeckPlan) -> None:
        for s in plan.slides:
            if isinstance(s, PrompterSlide):
                self.add_prompter(s)
            elif isinstance(s, AdTextSlide):
                self.add_ad(s)
            elif isinstance(s, ImageSlide):
                self.add_image(s)
        props = self.prs.core_properties
        props.title = plan.title
        props.subject = plan.subject
        props.author = "아바드 자막2"
        props.last_modified_by = "abad-deck-builder"
        props.keywords = ""
        props.comments = ""
        props.revision = 1
        now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
        props.created = now
        props.modified = now

    def save(self, path: Path) -> None:
        buf = io.BytesIO()
        self.prs.save(buf)
        path.write_bytes(_without_dir_entries(buf.getvalue()))


PPTX_FORMATS = {"PNG", "JPEG", "GIF", "BMP", "TIFF"}  # what PowerPoint (and python-pptx) can embed


def picture_source(path: Path) -> tuple[str | io.BytesIO, tuple[int, int]]:
    """The picture to embed and its size in pixels.

    PNG, JPEG, GIF, BMP and TIFF files are embedded as they are. Other formats (WebP, iPhone
    multi-picture JPEGs, …) are converted, as is a photo that EXIF says to rotate.
    """
    with Image.open(path) as im:
        fmt = im.format or ""
        rotation = im.getexif().get(0x0112, 1) if fmt in ("JPEG", "MPO") else 1
        if fmt in PPTX_FORMATS and rotation in (0, 1):
            return str(path), im.size
        im.seek(0)
        out = ImageOps.exif_transpose(im)
        buf = io.BytesIO()
        if fmt in ("JPEG", "MPO"):
            out.convert("RGB").save(buf, "JPEG", quality=95)
        else:
            if out.mode not in ("1", "L", "LA", "P", "RGB", "RGBA"):
                out = out.convert("RGBA" if "A" in out.mode else "RGB")
            out.save(buf, "PNG")
        buf.seek(0)
        return buf, out.size


def image_label_size(name: str, box_width: int) -> float:
    """IMAGE_LABEL_SIZE, or smaller if the name would be wider than box_width (EMU) at that size."""
    usable_in = max(box_width - 2 * PROMPTER_INSET, 0) / 914400
    width_em = pretendard_em(name) or 0.01
    return min(IMAGE_LABEL_SIZE, max(1.0, math.floor(usable_in * 72 / width_em * 0.95 * 10) / 10))


def _fit_box(size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Largest box with the image's aspect ratio that fits the slide, centered (black around)."""
    w, h = size
    if not w or not h:
        return 0, 0, SLIDE_W, SLIDE_H
    scale = min(SLIDE_W / w, SLIDE_H / h)
    bw, bh = int(round(w * scale)), int(round(h * scale))
    if abs(bw - SLIDE_W) <= SLIDE_W * 0.005 and abs(bh - SLIDE_H) <= SLIDE_H * 0.005:
        return 0, 0, SLIDE_W, SLIDE_H  # 16:9 (or within 0.5 %): full bleed
    return (SLIDE_W - bw) // 2, (SLIDE_H - bh) // 2, bw, bh


def _without_dir_entries(data: bytes) -> bytes:
    """The spec asks for a zip without folder entries (`zip -d file.pptx '*/'`)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    if not any(info.filename.endswith("/") for info in src.infolist()):
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            if not info.filename.endswith("/"):
                dst.writestr(info, src.read(info.filename))
    return out.getvalue()


def write_deck(plan: DeckPlan, settings: Settings, path: Path) -> Path:
    writer = DeckWriter(settings)
    writer.render(plan)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".pptx", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        writer.save(tmp_path)
        Presentation(str(tmp_path))  # must reopen cleanly
        tmp_path.chmod(0o644)  # temp files start as 0600; the deck should be as readable as the other run files
        shutil.move(str(tmp_path), path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return path


__all__ = ["DeckWriter", "ad_body_txbody", "ad_title_txbody", "prompter_txbody", "write_deck"]
