import json

import httpx
import pytest

from veritas.stt import AssemblyAITranscriber, SpeechToTextError


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _make(handler, **kw):
    return AssemblyAITranscriber("test-key", client=_client(handler), sleep=lambda _s: None, **kw)


@pytest.fixture
def audio(tmp_path):
    p = tmp_path / "meeting.wav"
    p.write_bytes(b"fake audio bytes")
    return str(p)


def _happy_handler(final):
    polls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "test-key"
        if request.url.path == "/v2/upload":
            return httpx.Response(200, json={"upload_url": "https://cdn/x"})
        if request.url.path == "/v2/transcript" and request.method == "POST":
            body = json.loads(request.content)
            assert body["speaker_labels"] is True
            assert body["audio_url"] == "https://cdn/x"
            return httpx.Response(200, json={"id": "t1"})
        polls["n"] += 1
        if polls["n"] < 3:
            return httpx.Response(200, json={"status": "processing"})
        return httpx.Response(200, json=final)

    return handler


def test_turns_with_speakers_and_times(audio):
    final = {
        "status": "completed",
        "utterances": [
            {"speaker": "A", "text": " We need login. ", "start": 0, "end": 1500},
            {"speaker": "B", "text": "And reports.", "start": 1600, "end": 2400},
        ],
    }
    turns = _make(_happy_handler(final)).transcribe(audio)
    assert [(t.speaker, t.text, t.start_ms, t.end_ms) for t in turns] == [
        ("Speaker A", "We need login.", 0, 1500),
        ("Speaker B", "And reports.", 1600, 2400),
    ]


def test_speaker_names_mapping(audio):
    utterance = {"speaker": "A", "text": "Hi.", "start": 0, "end": 1}
    final = {"status": "completed", "utterances": [utterance]}
    turns = _make(_happy_handler(final), speaker_names={"A": "Sara"}).transcribe(audio)
    assert turns[0].speaker == "Sara"


def test_falls_back_to_plain_text_when_no_utterances(audio):
    final = {"status": "completed", "text": "just one voice", "utterances": None}
    turns = _make(_happy_handler(final)).transcribe(audio)
    assert [(t.speaker, t.text) for t in turns] == [("Speaker", "just one voice")]


def test_no_speech_is_an_error(audio):
    final = {"status": "completed", "text": "", "utterances": []}
    with pytest.raises(SpeechToTextError, match="no speech"):
        _make(_happy_handler(final)).transcribe(audio)


def test_job_error_is_reported(audio):
    final = {"status": "error", "error": "bad audio"}
    with pytest.raises(SpeechToTextError, match="bad audio"):
        _make(_happy_handler(final)).transcribe(audio)


def test_http_error_is_wrapped(audio):
    def handler(request):
        return httpx.Response(401, text="unauthorized")

    with pytest.raises(SpeechToTextError, match="401"):
        _make(handler).transcribe(audio)


def test_times_out_when_never_completed(audio):
    def handler(request):
        if request.url.path == "/v2/upload":
            return httpx.Response(200, json={"upload_url": "u"})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "t1"})
        return httpx.Response(200, json={"status": "processing"})

    stt = _make(handler, poll_interval=1.0, timeout=3.0)
    with pytest.raises(SpeechToTextError, match="timed out"):
        stt.transcribe(audio)


def test_missing_file_and_missing_key(monkeypatch):
    with pytest.raises(SpeechToTextError, match="not found"):
        _make(lambda r: httpx.Response(200)).transcribe("nope.wav")
    monkeypatch.delenv("ASSEMBLYAI_API_KEY", raising=False)
    with pytest.raises(SpeechToTextError, match="ASSEMBLYAI_API_KEY"):
        AssemblyAITranscriber()
