"""The rendered .pptx: slide order, text, styles and pictures (spec §2-§3)."""

import zipfile

import pytest
from conftest import HUB_URL, LONG_TITLE, SERVICE_DATE, make_service
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

from abad.ads import build_ads
from abad.arrangement import fallback_arrangement, validate_and_repair
from abad.deck import SongPlan, build_plan, write_deck
from abad.deck.writer import AD_QR_BOX, SLIDE_H, SLIDE_W, image_label_size, picture_source
from abad.lyrics import parse_lyrics
import abad.qa as qa_module
from abad.qa import _install_fonts, check_deck, render_preview
from abad.textfit import pretendard_em

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


@pytest.fixture
def deck(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir)
    songs = []
    for kind, card in (("worship", svc.worship), ("prayer", svc.prayer)):
        for i, song in enumerate(card.songs, 1):
            stanzas = parse_lyrics(song.lyrics).stanzas
            arr = validate_and_repair(fallback_arrangement(stanzas, "test"), stanzas)
            songs.append(SongPlan(f"{kind}-{i}", kind, song.number or i, song, stanzas, arr))
    ads = build_ads(svc.ads.code_text, svc.ads.images, ai_shortener=lambda t, c: "겨울 연합 수련회 신청 안내")
    plan = build_plan(svc, songs, ads, settings, run_dir)
    path = write_deck(plan, settings, run_dir / "deck.pptx")
    return path, plan


def texts(slide) -> list[str]:
    out = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            out.extend(p.text for p in shape.text_frame.paragraphs if p.text)
    return out


def test_slide_order(deck):
    path, plan = deck
    prs = Presentation(str(path))
    got = [" / ".join(texts(s)) for s in prs.slides]
    assert got == [
        "예배 전 기도",
        "경배와 찬양",
        "찬양 1 | 새벽을 여는 노래",
        "새벽을 깨우는 작은 노래 / 그 빛을 따라 걸어가리",
        "넓은 들판 위로 바람 불어올 때 / 나의 노래도 함께 흐르네",
        "우리 함께 노래해 / 끝없는 그 사랑을",
        "Interlude",
        "넓은 들판 위로 바람 불어올 때 / 나의 노래도 함께 흐르네",
        "우리 함께 노래해 / 끝없는 그 사랑을",
        "영원히 영원히",
        "찬양 2 | 고요한 강가에서",
        "고요한 강가에 앉아 / 흐르는 물소리 듣네",
        "작은 돌 하나 손에 쥐고 / 오늘을 감사하네",
        "작은 돌 하나 손에 쥐고 / 오늘을 감사하네",  # marked "x2" and no sheet read: shown twice
        "기도 바로 시작해주세요!",
        "올해의 주제 | BETTER THAN NOW",
        "새가족 환영 / 처음 오신 분들을 환영합니다. / 예배 후 로비 안내 데스크에서 새가족 등록을\x0b도와드립니다.",
        "겨울 수련회 신청 / - 일시 : 2030년 1월 15일(화) 오후 7시 30분 / - 장소 : 본당 2층 / - 회비 : 80,000원",
        "겨울 수련회 신청 / 아래 QR 코드로 1월 10일까지\x0b신청해 주세요.",
        "청년부 사진 공모전",
        "겨울 연합 수련회 신청 안내 / 수련회 참가를 원하시는 분들은 이번 주까지\x0b신청서를 내 주세요.",
        "올해의 주제 | BETTER THAN NOW",
        "기도찬양 | 조용한 기도",
        "조용히 무릎 꿇고 / 마음을 드리네",
        "이 시간 여기에서 / 새 힘을 얻네",
        "물 이외 모든 음료 반입금지",
    ]
    assert len(prs.slides) == len(plan.slides)


def test_every_slide_has_the_source_note(deck):
    path, _ = deck
    for slide in Presentation(str(path)).slides:
        notes = slide.notes_slide.notes_text_frame.text
        assert notes.startswith(f"출처: {SERVICE_DATE} 아바드 주일 자료\n{HUB_URL}")


def test_prompter_style(deck):
    path, _ = deck
    slide = Presentation(str(path)).slides[3]
    assert slide.background.fill.fore_color.rgb == (0, 0, 0)
    title = slide.shapes.title
    assert (title.left, title.top, title.width, title.height) == (0, 1721358, SLIDE_W, 3429000)
    body = title._element.txBody
    assert body.find(f"{A}bodyPr").get("wrap") == "none"
    for rpr in body.iter(f"{A}rPr"):
        assert rpr.get("b") == "1"
        assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "FFFF00"
        assert rpr.find(f"{A}latin").get("typeface") == "Pretendard"
        assert float(rpr.get("sz")) / 100 <= 69.33


def test_ad_slide_structure(deck):
    path, _ = deck
    prs = Presentation(str(path))
    slide = next(s for s in prs.slides if "아래 QR 코드로 1월 10일까지" in " ".join(texts(s)))
    tree = slide.shapes._spTree
    first = tree[2]  # after nvGrpSpPr and grpSpPr: the background is drawn first
    assert etree.QName(first).localname == "pic"
    names = [sh.name for sh in slide.shapes]
    assert names[0] == "광고 배경"
    assert "광고 본문" in names and "QR" in names
    qr = next(sh for sh in slide.shapes if sh.name == "QR")
    assert (qr.left, qr.top, qr.width, qr.height) == AD_QR_BOX
    assert qr._element.nvPicPr.cNvPr.get("descr") == "겨울 수련회 신청 QR"
    body = next(sh for sh in slide.shapes if sh.name == "광고 본문")
    assert body.width == Emu(8787384)  # narrower next to the QR code
    rpr = next(body._element.txBody.iter(f"{A}rPr"))
    assert rpr.find(f"{A}latin").get("typeface") == "GimpoGothic"
    assert rpr.find(f"{A}solidFill/{A}srgbClr").get("val") == "007A82"
    assert rpr.get("sz") == "3700"
    title_rpr = next(slide.shapes.title._element.txBody.iter(f"{A}rPr"))
    assert title_rpr.find(f"{A}latin").get("typeface") == "Paperlogy 8 ExtraBold"
    assert title_rpr.get("sz") == "4550"


def test_image_slides(deck):
    path, _ = deck
    prs = Presentation(str(path))
    poster = next(s for s in prs.slides if texts(s) == ["청년부 사진 공모전"])
    pic = next(sh for sh in poster.shapes if sh.shape_type == 13)
    assert (pic.left, pic.top, pic.width, pic.height) == (0, 0, SLIDE_W, SLIDE_H)  # 16:9: full bleed
    assert pic._element.nvPicPr.cNvPr.get("descr") == "poster.png"
    theme = next(s for s in prs.slides if texts(s) == ["올해의 주제 | BETTER THAN NOW"])
    assert any(sh.shape_type == 13 for sh in theme.shapes)


def test_package(deck):
    path, plan = deck
    with zipfile.ZipFile(path) as zf:
        assert not [n for n in zf.namelist() if n.endswith("/")]
    prs = Presentation(str(path))
    assert prs.slide_width == SLIDE_W and prs.slide_height == SLIDE_H
    assert prs.core_properties.title == f"{SERVICE_DATE} 아바드 주일예배 자막2"
    qa = check_deck(path, plan)
    assert qa.ok, qa.problems


def test_long_title_without_ai_is_flagged_by_qa(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir)
    ads = build_ads(svc.ads.code_text, svc.ads.images)
    plan = build_plan(svc, [], ads, settings, run_dir)
    path = write_deck(plan, settings, run_dir / "deck.pptx")
    qa = check_deck(path, plan)
    assert not qa.ok
    assert any(LONG_TITLE in p for p in qa.problems)


def test_no_ads_means_one_theme_slide(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir, ads=False)
    plan = build_plan(svc, [], None, settings, run_dir)
    kinds = [getattr(s, "kind", s.type) for s in plan.slides]
    assert kinds == ["section", "section", "section", "theme", "closing"]


def test_control_characters_are_stripped(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir, ads=False)
    svc.worship.songs[0].title = "제목\x07 테스트"
    stanzas = parse_lyrics("가사\x01 한 줄").stanzas
    sp = SongPlan("worship-1", "worship", 1, svc.worship.songs[0], stanzas,
                  validate_and_repair(fallback_arrangement(stanzas, "t"), stanzas))
    plan = build_plan(svc, [sp], None, settings, run_dir)
    path = write_deck(plan, settings, run_dir / "deck.pptx")
    got = [" / ".join(texts(s)) for s in Presentation(str(path)).slides]
    assert "찬양 1 | 제목 테스트" in got and "가사 한 줄" in got


def test_picture_source_converts_what_powerpoint_cannot_embed(tmp_path):
    png = tmp_path / "a.png"
    Image.new("RGB", (40, 30), "red").save(png)
    assert picture_source(png) == (str(png), (40, 30))  # embedded unchanged

    webp = tmp_path / "a.webp"
    Image.new("RGBA", (40, 30), (0, 0, 255, 128)).save(webp, "WEBP")
    source, size = picture_source(webp)
    assert size == (40, 30) and Image.open(source).format == "PNG"

    rotated = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90° clockwise to view"
    Image.new("RGB", (40, 30), "green").save(rotated, "JPEG", exif=exif.tobytes())
    source, size = picture_source(rotated)
    assert size == (30, 40) and Image.open(source).format == "JPEG"

    mpo = tmp_path / "iphone.jpg"
    Image.new("RGB", (40, 30), "white").save(mpo, "MPO", save_all=True, append_images=[Image.new("RGB", (40, 30))])
    assert Image.open(mpo).format == "MPO"
    source, size = picture_source(mpo)
    assert size == (40, 30) and Image.open(source).format == "JPEG"


def test_webp_ad_images_do_not_break_the_deck(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir)
    for att in svc.ads.images:  # every 광고 image (posters and QR codes) as WebP
        old = run_dir / att.path
        new = old.with_suffix(".webp")
        Image.open(old).save(new, "WEBP")
        att.path, att.name = str(new.relative_to(run_dir)), new.name
    ads = build_ads(svc.ads.code_text, svc.ads.images, ai_shortener=lambda t, c: "겨울 연합 수련회 신청 안내")
    plan = build_plan(svc, [], ads, settings, run_dir)
    prs = Presentation(str(write_deck(plan, settings, run_dir / "deck.pptx")))
    pictures = [sh for s in prs.slides for sh in s.shapes if sh.shape_type == 13]
    assert any(p._element.nvPicPr.cNvPr.get("descr", "").endswith(".webp") for p in pictures)


def test_the_hidden_label_of_a_narrow_poster_stays_behind_it(tmp_path, settings):
    run_dir = tmp_path / "run"
    svc = make_service(run_dir)
    title = "겨울 수련회 홍보 영상 상영과 온라인 생중계 함께 보기 안내"
    poster = next(att for att in svc.ads.images if att.name == "poster.png")
    Image.new("RGB", (1080, 1920), "navy").save(run_dir / poster.path)  # phone format, 9:16
    poster.width, poster.height = 1080, 1920
    svc.ads.code_text = f"● {title}\n- 첨부한 이미지 띄워주세요."
    poster.caption = ""
    ads = build_ads(svc.ads.code_text, [poster])
    plan = build_plan(svc, [], ads, settings, run_dir)
    prs = Presentation(str(write_deck(plan, settings, run_dir / "deck.pptx")))
    slide = next(s for s in prs.slides if texts(s) == [title])
    pic = next(sh for sh in slide.shapes if sh.shape_type == 13)
    label = slide.shapes.title
    assert pic.width < SLIDE_W / 2  # letterboxed
    assert (label.left, label.top, label.width, label.height) == (pic.left, pic.top, pic.width, pic.height)
    size = label.text_frame.paragraphs[0].runs[0].font.size.pt
    assert size < 16 and pretendard_em(title) * size / 72 < Emu(pic.width).inches
    assert image_label_size("짧은 이름", SLIDE_W) == 16.0  # a full-slide picture keeps the usual label


def test_a_preview_failure_never_fails_the_run(tmp_path, monkeypatch):
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / "Broken.ttf").symlink_to(tmp_path / "missing.ttf")
    _install_fonts(tmp_path / "home", fonts)  # a dangling link is skipped
    assert (tmp_path / "home" / ".fonts" / "Pretendard-Bold.otf").exists()

    def boom(*args, **kwargs):
        raise PermissionError("/fonts")

    monkeypatch.setattr(qa_module, "_render_preview", boom)
    files, note = render_preview(tmp_path / "deck.pptx", tmp_path)
    assert files == [] and note.startswith("preview failed: PermissionError")
