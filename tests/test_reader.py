"""The Notion reader on a made-up song card: nested layouts, section headings, attachments, transport."""

import http.client
import io
import json
import urllib.error

import pytest
from PIL import Image

from abad.model import ServiceData
from abad.notion import client as client_module
from abad.notion.client import NotionError, NotionPublicClient
from abad.notion.reader import _load_song_card, asset_file_name, section_of, strip_template
from abad.notion.records import RecordMap

CARD = "c0000000-0000-4000-8000-000000000000"
# Blocks made together get ids that start alike: both images below share their first 13 characters.
IMAGE_1 = "2b7a1c00-d760-8001-aaaa-000000000001"
IMAGE_2 = "2b7a1c00-d760-8001-aaaa-000000000002"
IMAGE_3 = "2b7a1c00-d760-8001-aaaa-000000000003"


def _png(size):
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "PNG")
    return buf.getvalue()


def _block(bid, kind, title=None, content=None, **extra):
    value = {"id": bid, "type": kind, "alive": True, **extra}
    if title is not None:
        value["properties"] = {**value.get("properties", {}), "title": [[title]]}
    if content:
        value["content"] = content
    return bid, {"value": value}


def _image(bid, name):
    bid, rec = _block(bid, "image", source="")
    rec["value"]["properties"] = {"source": [[f"attachment:{bid}:{name}"]], "title": [[name]]}
    return bid, rec


class FakeNotion:
    """Serves one page from memory; downloads give each image block its own picture."""

    def __init__(self, blocks):
        self.records = RecordMap()
        self.records.merge({"block": dict(blocks)})
        self.downloads = []

    def load_page(self, page_id):
        return self.records

    def download(self, source, block_id, image=False):
        self.downloads.append(block_id)
        return _png((100 + int(block_id[-1]), 100))


def _card_blocks():
    return [
        _block(CARD, "page", "300303 경배와찬양", content=["cl", "s2"]),
        # Song 1 laid out in two columns: text on the left, its sheet on the right.
        _block("cl", "column_list", content=["col1", "col2"]),
        _block("col1", "column", content=["s1", "n1", "n1t", "lyr1"]),
        _block("s1", "sub_header", "1번곡 새벽을 여는 노래"),
        _block("n1", "header_4", "전달사항"),
        _block("n1t", "text", "2절 뒤 간주는 건반만"),
        _block("lyr1", "code", "첫 줄\n둘째 줄"),
        _block("col2", "column", content=[IMAGE_1]),
        _image(IMAGE_1, "image.png"),
        # Song 2 is a toggle heading with everything inside it, and an H3 section heading.
        _block("s2", "sub_header", "2번곡 고요한 강가에서", content=["f2", IMAGE_2, "lyr2"],
               format={"toggleable": True}),
        _block("f2", "sub_sub_header", "첨부파일"),
        _image(IMAGE_2, "image.png"),
        _block("lyr2", "code", "셋째 줄"),
    ]


def test_song_card_with_columns_toggles_and_same_named_images(tmp_path):
    notion = FakeNotion(_card_blocks())
    svc = ServiceData(service_date="2030-03-03", hub_page_id="h", hub_url="")
    assets = tmp_path / "assets"
    assets.mkdir()
    card = _load_song_card(notion, CARD, "300303 경배와찬양", "경배와찬양", svc, tmp_path, assets)

    assert [s.title for s in card.songs] == ["새벽을 여는 노래", "고요한 강가에서"]  # "첨부파일" is no song
    first, second = card.songs
    assert first.delivery_note == "2절 뒤 간주는 건반만"
    assert first.lyrics == "첫 줄\n둘째 줄" and second.lyrics == "셋째 줄"
    assert len(first.images) == 1 and len(second.images) == 1
    a, b = first.images[0], second.images[0]
    assert a.path != b.path  # the second download must not overwrite the first
    assert Image.open(tmp_path / a.path).size == (101, 100)
    assert Image.open(tmp_path / b.path).size == (102, 100)
    assert a.path.endswith("image.png") and b.path.endswith("image.png")
    assert not [i for i in svc.issues if "악보" in i or "가사" in i], svc.issues


@pytest.mark.parametrize("heading,section", [
    ("전달사항", "notes"), ("📌 전달 사항", "notes"), ("첨부파일", "files"), ("첨부 파일", "files"),
    ("가사 파일", "files"), ("1번곡 전달", ""), ("새벽을 여는 노래", ""),
])
def test_section_headings(heading, section):
    assert section_of(heading) == section


class _Answer(io.BytesIO):
    def __init__(self, data=b"", cut=False):
        super().__init__(data)
        self.cut = cut

    def read(self, *args):
        if self.cut:
            raise http.client.IncompleteRead(b"partial", 100)
        return super().read(*args)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_transport_retries_a_cut_off_answer(monkeypatch):
    answers = [_Answer(cut=True), _Answer(json.dumps({"ok": 1}).encode())]
    monkeypatch.setattr(client_module.urllib.request, "urlopen", lambda req, timeout: answers.pop(0))
    monkeypatch.setattr(client_module.time, "sleep", lambda s: None)
    client = NotionPublicClient("https://notion.invalid", retries=2)
    assert client._api("loadPageChunk", {}) == {"ok": 1}
    assert client.requests_made == 2


def test_transport_gives_up_with_a_notion_error(monkeypatch):
    def broken(req, timeout):
        raise urllib.error.URLError("no route")

    monkeypatch.setattr(client_module.urllib.request, "urlopen", broken)
    monkeypatch.setattr(client_module.time, "sleep", lambda s: None)
    with pytest.raises(NotionError, match="network error"):
        NotionPublicClient("https://notion.invalid", retries=1)._api("loadPageChunk", {})

    monkeypatch.setattr(client_module.urllib.request, "urlopen", lambda req, timeout: _Answer(b"<html>busy</html>"))
    with pytest.raises(NotionError, match="JSON"):
        NotionPublicClient("https://notion.invalid", retries=1)._api("loadPageChunk", {})


def test_asset_file_names_stay_short_and_unique():
    long_korean = "청년부 겨울 수련회 포스터 최종본 " * 20 + ".jpg"
    a = asset_file_name(IMAGE_1, long_korean)
    assert len(a.encode("utf-8")) <= 160 and a.endswith(".jpg")
    assert asset_file_name(IMAGE_1, "image.png") != asset_file_name(IMAGE_2, "image.png")
    assert "/" not in asset_file_name(IMAGE_1, "../../etc/passwd")
    assert asset_file_name(IMAGE_1, "").endswith("_file")


def test_a_file_that_cannot_be_saved_is_reported(tmp_path):
    blocks = _card_blocks()
    notion = FakeNotion(blocks)
    svc = ServiceData(service_date="2030-03-03", hub_page_id="h", hub_url="")
    missing = tmp_path / "no-such-folder"  # writing into it fails
    card = _load_song_card(notion, CARD, "300303 경배와찬양", "경배와찬양", svc, tmp_path, missing)
    assert card.songs[0].images[0].status.startswith("failed")
    assert any("저장하지 못했습니다" in i for i in svc.issues)


def test_text_typed_into_the_template_blocks_is_kept(tmp_path):
    blocks = [
        _block(CARD, "page", "300303 기도찬양", content=["s", "n", "nt", "f", "ft", IMAGE_3]),
        _block("s", "sub_header", "조용한 기도"),
        _block("n", "header_4", "전달사항"),
        _block("nt", "text", "아바드에 전달하실 사항을 작성해주세요.\n2번째 후렴 뒤 바로 브릿지"),
        _block("f", "header_4", "첨부파일"),
        _block("ft", "text", "<가사> txt 파일을 넣으시거나, 텍스트로 작성해주세요.\n<악보> 이미지를 캡처하여 첨부해주세요.\n"
                             "첫 줄 가사\n둘째 줄 가사\n\n셋째 줄 가사"),
        _image(IMAGE_3, "sheet.png"),
    ]
    svc = ServiceData(service_date="2030-03-03", hub_page_id="h", hub_url="")
    (tmp_path / "assets").mkdir()
    card = _load_song_card(FakeNotion(blocks), CARD, "300303 기도찬양", "기도찬양", svc, tmp_path, tmp_path / "assets")
    song = card.songs[0]
    assert song.delivery_note == "2번째 후렴 뒤 바로 브릿지"
    assert song.lyrics_source == "text" and song.lyrics == "첫 줄 가사\n둘째 줄 가사\n\n셋째 줄 가사"
    assert not svc.issues


@pytest.mark.parametrize("text,kept", [
    ("아바드에 전달하실 사항을 작성해주세요.", ""),
    ("<가사> txt 파일을 넣으시거나, 텍스트로 작성해주세요.\n<악보> 이미지를 캡처하여 첨부해주세요.", ""),
    ("아바드에 전달하실 사항을 작성해주세요. 건반만 연주", "건반만 연주"),
    ("1절\n\n2절", "1절\n\n2절"),
])
def test_strip_template(text, kept):
    assert strip_template(text) == kept


def test_a_link_with_korean_in_its_query_is_encoded(monkeypatch):
    requested = []

    def fake_urlopen(req, timeout):
        requested.append(req.full_url)
        req.full_url.encode("ascii")  # what http.client needs for the request line
        return _Answer(b"PNGDATA")

    monkeypatch.setattr(client_module.urllib.request, "urlopen", fake_urlopen)
    client = NotionPublicClient("https://notion.invalid", retries=0)
    data = client.download("https://img.example.org/qr.png?data=수련회 신청#맨 위", "b1", image=True)
    assert data == b"PNGDATA"
    assert requested == ["https://img.example.org/qr.png?data=%EC%88%98%EB%A0%A8%ED%9A%8C%20%EC%8B%A0%EC%B2%AD"
                         "#%EB%A7%A8%20%EC%9C%84"]


def test_one_bad_attachment_does_not_stop_the_card(tmp_path):
    class Broken(FakeNotion):
        def download(self, source, block_id, image=False):
            if block_id == IMAGE_1:
                raise UnicodeEncodeError("ascii", "수", 0, 1, "ordinal not in range(128)")
            return super().download(source, block_id, image)

    svc = ServiceData(service_date="2030-03-03", hub_page_id="h", hub_url="")
    (tmp_path / "assets").mkdir()
    card = _load_song_card(Broken(_card_blocks()), CARD, "300303 경배와찬양", "경배와찬양", svc, tmp_path,
                           tmp_path / "assets")
    assert card.songs[0].images[0].status.startswith("failed")
    assert card.songs[1].images[0].status == "downloaded"
    assert any("다운로드 실패" in i for i in svc.issues)


def test_a_cue_sheet_without_its_song_rows_says_so(tmp_path, monkeypatch):
    """After a service the team may clear the 큐시트 for the next week: the error says the rows are missing."""
    from datetime import date

    from abad.config import Settings
    from abad.model import Cue
    from abad.notion import reader

    monkeypatch.setattr(reader, "_load_cues", lambda client, hub, hub_id: [Cue(id="c1", title="BGM")])
    settings = Settings(hub_url="https://www.notion.so/" + CARD.replace("-", ""), music_db_url="")
    with pytest.raises(NotionError, match="'경배와 찬양' 줄이 없습니다 \\(지금 큐시트는 1줄\\)"):
        reader.fetch_service(date(2030, 3, 3), settings, tmp_path, client=FakeNotion({}))
    monkeypatch.setattr(reader, "_load_cues", lambda client, hub, hub_id: [Cue(id="c1", title="경배와 찬양")])
    with pytest.raises(NotionError, match="DB가 연결되어 있지 않습니다"):
        reader.fetch_service(date(2030, 3, 3), settings, tmp_path, client=FakeNotion({}))
