"""The sheet-music request, checked against a fake client (no network, no API key)."""

import base64
import io
import json
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import ARRANGEMENT_A, SHORT_TITLE, FakeClient, _Stream, make_service
from PIL import Image

from abad.ai import (
    FALLBACK_BETA,
    MAX_EDGE,
    MAX_VISUAL_TOKENS,
    AIError,
    AIUsage,
    SheetReader,
    SongJob,
    answer_texts,
    cache_key,
    describe_song,
    fit_size,
    prepare_sheet,
    price_of,
)
from abad.lyrics import parse_lyrics


def job_for(tmp_path, index=0):
    svc = make_service(tmp_path)
    song = svc.worship.songs[index]
    return SongJob(f"worship-{index + 1}", "worship", song.number, song, parse_lyrics(song.lyrics).stanzas, tmp_path)


def images_in(call):
    return [b for b in call["messages"][0]["content"] if b["type"] == "image"]


def test_fit_size_respects_both_limits():
    for w, h in [(1654, 2339), (4000, 3000), (800, 600), (3000, 300), (1640, 2182)]:
        nw, nh = fit_size(w, h)
        assert max(nw, nh) <= MAX_EDGE
        assert math.ceil(nw / 28) * math.ceil(nh / 28) <= MAX_VISUAL_TOKENS
        assert nw <= w and nh <= h
    assert fit_size(800, 600) == (800, 600)  # small images are never upscaled


def test_prepare_sheet_adds_zoomed_halves_for_big_pages(tmp_path):
    job = job_for(tmp_path)
    parts = prepare_sheet(job.sheet_paths[0])  # 2480 × 3508: shrunk below 75 %
    assert [label for label, _, _ in parts] == ["", "위쪽 절반 확대", "아래쪽 절반 확대"]
    for _, media_type, data in parts:
        assert media_type == "image/jpeg"
        with Image.open(io.BytesIO(base64.b64decode(data))) as im:
            assert max(im.size) <= MAX_EDGE
            assert math.ceil(im.width / 28) * math.ceil(im.height / 28) <= MAX_VISUAL_TOKENS


def test_prepare_sheet_flattens_transparency(tmp_path):
    path = tmp_path / "clear.png"
    Image.new("RGBA", (300, 200), (0, 0, 0, 0)).save(path)
    ((_, _, data),) = prepare_sheet(path)
    with Image.open(io.BytesIO(base64.b64decode(data))) as im:
        assert im.mode == "RGB" and im.getpixel((10, 10)) == (255, 255, 255)


def test_request_shape(tmp_path, settings):
    client = FakeClient()
    reader = SheetReader(settings, client=client)
    arr = reader.read(job_for(tmp_path))
    assert arr.source == "ai" and arr.key == "G"
    (call,) = client.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["thinking"] == {"type": "adaptive"}
    assert call["output_config"]["effort"] == "high"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["format"]["schema"]["required"][0] == "key"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert call["max_tokens"] >= 16000
    text = call["messages"][0]["content"][0]["text"]
    assert "새벽을 여는 노래" in text and "전달사항: 2절 뒤 간주는 건반만" in text and "[4] (gap=2)" in text
    assert len(images_in(call)) == 3  # the page and its two zoomed halves
    assert reader.usage.requests == 1 and reader.usage.models == ["claude-opus-5-5"]


def test_fallbacks_can_be_turned_off_or_listed(tmp_path, settings):
    settings.ai_fallbacks = "off"
    client = FakeClient()
    SheetReader(settings, client=client).read(job_for(tmp_path))
    assert "betas" not in client.calls[0] and "fallbacks" not in client.calls[0]
    other = replace(settings, data_dir=tmp_path / "other", ai_fallbacks="claude-sonnet-5-5, claude-haiku-5-5")
    client = FakeClient()
    SheetReader(other, client=client).read(job_for(tmp_path / "b"))
    assert client.calls[0]["fallbacks"] == [{"model": "claude-sonnet-5-5"}, {"model": "claude-haiku-5-5"}]


def test_answers_are_cached_on_disk(tmp_path, settings):
    job = job_for(tmp_path)
    first = SheetReader(settings, client=FakeClient())
    first.read(job)
    client = FakeClient()
    second = SheetReader(settings, client=client)
    arr = second.read(job)
    assert client.calls == []
    assert arr.source == "cache" and arr.key == ARRANGEMENT_A["key"]
    assert second.usage.cache_hits == 1 and second.usage.requests == 0


def test_cache_key_changes_with_the_inputs(tmp_path, settings):
    job = job_for(tmp_path)
    key = cache_key(job, settings)
    job.song.delivery_note = "다른 전달사항"
    assert cache_key(job, settings) != key
    job.song.delivery_note = "2절 뒤 간주는 건반만"
    assert cache_key(job, settings) == key
    job.song.images[0].sha256 = "0" * 64
    assert cache_key(job, settings) != key
    settings.model = "claude-sonnet-5-5"
    assert cache_key(job_for(tmp_path / "b"), settings) != key


def test_refusal_and_truncation_raise(tmp_path, settings):
    reader = SheetReader(settings, client=FakeClient(replies={}))
    with pytest.raises(AIError, match="refusal"):
        reader.read(job_for(tmp_path))

    client = FakeClient()
    original = client._stream

    def truncated(**kwargs):
        stream = original(**kwargs)
        stream.message.stop_reason = "max_tokens"
        return stream

    client.beta.messages.stream = truncated
    with pytest.raises(AIError, match="max_tokens"):
        SheetReader(settings, client=client).read(job_for(tmp_path / "b"))


def test_read_many_reports_failures_per_song(tmp_path, settings):
    jobs = [job_for(tmp_path / "a"), job_for(tmp_path / "b", index=1)]
    jobs[1].song.images = jobs[0].song.images  # give song 2 a sheet so it is sent
    reader = SheetReader(settings, client=FakeClient())
    results = reader.read_many(jobs)
    assert results["worship-1"].key == "G"
    assert isinstance(results["worship-2"], AIError)
    assert len(reader.usage.errors) == 1


def test_title_shortening_is_cached(tmp_path, settings):
    client = FakeClient()
    reader = SheetReader(settings, client=client)
    assert reader.shorten_title("아주 긴 제목", 19.1) == SHORT_TITLE
    assert client.calls[0]["output_config"]["effort"] == "low"
    again = SheetReader(settings, client=FakeClient())
    assert again.shorten_title("아주 긴 제목", 19.1) == SHORT_TITLE
    assert again.usage.requests == 0 and again.usage.cache_hits == 1


def _usage(**tokens):
    base = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    return SimpleNamespace(**{**base, **tokens})


def test_usage_cost_and_dict():
    usage = AIUsage()
    usage.add("claude-opus-5-5", _usage(input_tokens=1_000_000, output_tokens=100_000))
    assert usage.cost_usd() == pytest.approx(4.0 + 2.0)
    usage.add("claude-opus-5-5", _usage(cache_read_input_tokens=1_000_000, cache_creation_input_tokens=1_000_000))
    assert usage.cost_usd() == pytest.approx(6.0 + 0.20 + 5.0)
    data = usage.to_dict()
    assert data["estimated_cost_usd"] == pytest.approx(11.2)
    assert data["requests"] == 2 and data["fallbacks"] == 0
    assert not any(name.startswith("_") for name in data)

    unknown = AIUsage()
    unknown.add("some-unknown-model", _usage(input_tokens=10))
    assert unknown.to_dict()["estimated_cost_usd"] is None
    assert price_of("claude-opus-5-5") == (4.0, 20.0, 0.20)
    assert price_of("claude-opus-4-8-20260101") == price_of("claude-opus-4-8")
    assert price_of("claude-opus-5") != price_of("claude-opus-5-5")


def test_usage_with_a_fallback_counts_each_model():
    # A declined first attempt (billed at its own price) and the fallback model that finished.
    usage = AIUsage()
    iterations = [
        SimpleNamespace(type="message", model="claude-opus-5-5", **vars(_usage(input_tokens=1_000_000))),
        SimpleNamespace(type="fallback_message", model="claude-opus-4-8",
                        **vars(_usage(input_tokens=1_000_000, output_tokens=100_000))),
    ]
    usage.add("claude-opus-4-8", SimpleNamespace(**vars(_usage(input_tokens=2_000_000, output_tokens=100_000)),
                                                 iterations=iterations))
    assert usage.cost_usd() == pytest.approx(4.0 + 5.0 + 2.5)
    assert usage.fallbacks == 1 and usage.models == ["claude-opus-5-5", "claude-opus-4-8"]
    assert usage.input_tokens == 2_000_000 and usage.output_tokens == 100_000


def test_answer_after_a_fallback_switch():
    whole = json.dumps(ARRANGEMENT_A, ensure_ascii=False)
    text = SimpleNamespace
    switch = SimpleNamespace(type="fallback")
    # The fallback model went on from where the first one stopped: the parts join into the answer.
    joined = [text(type="text", text=whole[:40]), switch, text(type="text", text=whole[40:])]
    assert json.loads(answer_texts(joined)[0]) == ARRANGEMENT_A
    # The fallback model started over: the text after the switch is the answer.
    restarted = [text(type="text", text=whole[:40]), switch, text(type="thinking"), text(type="text", text=whole)]
    texts = answer_texts(restarted)
    assert len(texts) == 2 and json.loads(texts[1]) == ARRANGEMENT_A
    assert answer_texts([]) == [""]


def test_reader_parses_an_answer_finished_by_a_fallback_model(tmp_path, settings):
    whole = json.dumps(ARRANGEMENT_A, ensure_ascii=False)
    client = FakeClient()
    message = SimpleNamespace(
        model="claude-opus-4-8", stop_reason="end_turn",
        content=[SimpleNamespace(type="text", text=whole[:25]), SimpleNamespace(type="fallback"),
                 SimpleNamespace(type="text", text=whole)],
        usage=_usage(input_tokens=100, output_tokens=50),
    )
    client.beta.messages.stream = lambda **kwargs: _Stream(message)
    reader = SheetReader(settings, client=client)
    arr = reader.read(job_for(tmp_path))
    assert arr.source == "ai" and arr.key == ARRANGEMENT_A["key"]
    assert reader.usage.models == ["claude-opus-4-8"]


def test_fallback_setting_forms(settings):
    def kwargs_for(**changes):
        return SheetReader(replace(settings, **changes), client=FakeClient())._request_kwargs()

    assert kwargs_for(ai_fallbacks="Default") == {"betas": [FALLBACK_BETA], "fallbacks": "default"}
    assert kwargs_for(ai_fallbacks=" off ") == {}
    assert kwargs_for(ai_fallbacks="claude-opus-5, claude-opus-4-8")["fallbacks"] == [
        {"model": "claude-opus-5"}, {"model": "claude-opus-4-8"}]
    assert kwargs_for(ai_fallbacks="claude-opus-5", model="claude-haiku-5-5") == {}


def test_describe_song_marks_prayer_songs(tmp_path):
    svc = make_service(tmp_path)
    song = svc.prayer.songs[0]
    job = SongJob("prayer-1", "prayer", 0, song, parse_lyrics(song.lyrics).stanzas, tmp_path)
    text = describe_song(job)
    assert "기도찬양" in text and "label=Verse" in text and "전달사항: (없음)" in text


# -- through the real SDK, against a stand-in for the API -------------------------------------------
def _sse(events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode()


def _stream_events(blocks, model="claude-opus-5-5", usage=None):
    events = [{"type": "message_start", "message": {
        "id": "msg_test", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 1500, "output_tokens": 1, "cache_creation_input_tokens": 0,
                  "cache_read_input_tokens": 0}}}]
    for i, block in enumerate(blocks):
        if block["type"] == "text":
            events.append({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
            text = block["text"]
            for k in range(0, len(text), 50):
                events.append({"type": "content_block_delta", "index": i,
                               "delta": {"type": "text_delta", "text": text[k:k + 50]}})
        else:
            events.append({"type": "content_block_start", "index": i, "content_block": block})
        events.append({"type": "content_block_stop", "index": i})
    events.append({"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                   "usage": usage or {"output_tokens": 700}})
    events.append({"type": "message_stop"})
    return events


def _sdk_client(events, seen):
    import anthropic
    import httpx2 as httpx

    def handler(request):
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(events))

    return anthropic.Anthropic(api_key="test-key", base_url="https://api.anthropic.invalid", max_retries=0,
                               http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_request_through_the_sdk(tmp_path, settings):
    seen = []
    events = _stream_events([{"type": "text", "text": json.dumps(ARRANGEMENT_A, ensure_ascii=False)}])
    reader = SheetReader(settings, client=_sdk_client(events, seen))
    arr = reader.read(job_for(tmp_path))
    assert arr.source == "ai" and arr.key == ARRANGEMENT_A["key"]

    request = seen[0]
    body = json.loads(request.content)
    assert request.url.path == "/v1/messages"
    assert FALLBACK_BETA in request.headers["anthropic-beta"]
    assert body["model"] == settings.model and body["stream"] is True
    assert body["thinking"] == {"type": "adaptive"} and body["fallbacks"] == "default"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    images = [b for b in body["messages"][0]["content"] if b["type"] == "image"]
    assert images and all(b["source"]["type"] == "base64" for b in images)
    assert reader.usage.input_tokens == 1500 and reader.usage.output_tokens == 700


def test_answer_finished_by_a_fallback_model_through_the_sdk(tmp_path, settings):
    whole = json.dumps(ARRANGEMENT_A, ensure_ascii=False)
    switch = {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-4-8"},
              "trigger": {"type": "refusal", "category": None}}
    usage = {"output_tokens": 700, "iterations": [
        {"type": "message", "model": "claude-opus-5-5", "input_tokens": 1500, "output_tokens": 30,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1530, "output_tokens": 670,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}]}
    for blocks in (
        [{"type": "text", "text": whole[:30]}, switch, {"type": "text", "text": whole[30:]}],  # went on
        [{"type": "text", "text": whole[:30]}, switch, {"type": "text", "text": whole}],  # started over
    ):
        reader = SheetReader(replace(settings, data_dir=tmp_path / f"d{len(blocks[2]['text'])}"),
                             client=_sdk_client(_stream_events(blocks, usage=usage), []))
        arr = reader.read(job_for(tmp_path))
        assert arr.key == ARRANGEMENT_A["key"]
        assert reader.usage.fallbacks == 1 and "claude-opus-4-8" in reader.usage.models
        assert reader.usage.cost_usd() == pytest.approx((1500 * 4 + 30 * 20 + 1530 * 5 + 670 * 25) / 1e6)


class _TitleClient(FakeClient):
    """Answers 광고 title requests from a list, one answer per request."""

    def __init__(self, answers):
        super().__init__()
        self.answers = list(answers)

    def _stream(self, **kwargs):
        self.title = self.answers.pop(0)
        return super()._stream(**kwargs)


def test_a_title_answer_that_does_not_fit_gets_one_retry_and_only_a_fit_is_cached(tmp_path, settings):
    too_wide = "WINTER RETREAT 2027 REGISTRATION"  # 16 "syllables" by a naive count, 21.3 em measured
    client = _TitleClient([too_wide, "겨울 수련회 신청"])
    reader = SheetReader(settings, client=client)
    assert reader.shorten_title("ABAD WINTER RETREAT 2027 REGISTRATION 안내", 19.1) == "겨울 수련회 신청"
    assert len(client.calls) == 2
    retry = client.calls[1]["messages"][0]["content"][0]["text"]
    assert too_wide in retry and "units" in retry

    client = _TitleClient([too_wide, too_wide])
    reader = SheetReader(settings, client=client)
    assert reader.shorten_title("ANOTHER VERY LONG ENGLISH TITLE FOR THE SLIDE", 19.1) is None
    again = SheetReader(settings, client=_TitleClient(["짧은 제목"]))
    assert again.shorten_title("ANOTHER VERY LONG ENGLISH TITLE FOR THE SLIDE", 19.1) == "짧은 제목"  # nothing cached


def test_unreadable_cache_entries_are_ignored(tmp_path, settings):
    reader = SheetReader(settings, client=FakeClient())
    job = job_for(tmp_path)
    key = cache_key(job, settings)
    reader.cache_dir.mkdir(parents=True, exist_ok=True)
    for bad in ('["a list"]', '{"arrangement": "Int(8)"}', "{not json"):
        (reader.cache_dir / f"{key}.json").write_text(bad, encoding="utf-8")
        arr = reader.read(job)
        assert arr.source == "ai"
        (reader.cache_dir / f"{key}.json").unlink()
