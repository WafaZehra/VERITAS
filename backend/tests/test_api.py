from fastapi.testclient import TestClient

from veritas.api import create_app
from veritas.domain.transcript import Turn
from veritas.extraction import LLMError
from veritas.storage import Repository, make_engine
from veritas.stt import SpeechToTextError

TEXT = "Omar: Patients must be able to book online.\nSara: Payment can wait until version two.\n"


class FakeSTT:
    def __init__(self, names=None, fail=False):
        self.names, self.fail = names or {}, fail

    def transcribe(self, audio_path):
        if self.fail:
            raise SpeechToTextError("bad audio")
        return [
            Turn(
                self.names.get("A", "Speaker A"), "Patients must be able to book online.", 500, 3000
            ),
            Turn(self.names.get("B", "Speaker B"), "Payment can wait.", 3100, 4200),
        ]


class FakeLLM:
    name = "fake"

    def __init__(self, fail=False):
        self.fail, self.calls = fail, 0

    def complete_json(self, system, user):
        self.calls += 1
        if self.fail:
            raise LLMError("rate limited")
        if self.calls == 1:
            return {
                "requirements": [
                    {
                        "statement": "Patients shall book online.",
                        "kind": "functional",
                        "priority": "must",
                        "quotes": ["Patients must be able to book online."],
                        "ambiguities": [{"kind": "missing_info", "description": "which channel?"}],
                    },
                    {"statement": "Invented.", "kind": "functional", "quotes": ["never said"]},
                ]
            }
        return {"summary": "Short.", "decisions": ["Payment later"], "action_items": [],
                "customer_needs": ["Online booking"]}


def make_client(tmp_path, *, stt_fail=False, llm_fail=False, llm_factory=None, stt_factory=None):
    repo = Repository(make_engine("sqlite://"))
    app = create_app(
        repo,
        stt_factory=stt_factory or (lambda names: FakeSTT(names, fail=stt_fail)),
        llm_factory=llm_factory or (lambda: FakeLLM(fail=llm_fail)),
        upload_dir=tmp_path / "uploads",
    )
    return TestClient(app), repo


def post_audio(client, meeting="mt-1", content=b"audio-bytes", names="Noor,Wafa"):
    return client.post(
        f"/meetings/{meeting}/recording",
        files={"file": ("meeting.m4a", content, "audio/mp4")},
        data={"project_id": "pr-1", "project_name": "Clinic", "title": "Kickoff",
              "speaker_names": names},
    )


def test_health(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/health").json() == {"status": "ok"}


def test_audio_job_end_to_end(tmp_path):
    client, repo = make_client(tmp_path)
    resp = post_audio(client)
    assert resp.status_code == 202
    job = client.get(f"/jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "done" and job["meeting_id"] == "mt-1" and job["error"] is None
    result = job["result"]
    assert [(s["speaker"], s["start"], s["end"]) for s in result["segments"]] == [
        ("Noor", 0.5, 3.0),
        ("Wafa", 3.1, 4.2),
    ]
    [req] = result["requirements"]
    assert req["statement"] == "Patients shall book online." and req["priority"] == "must"
    assert req["ambiguities"][0]["kind"] == "missing_info"
    [ev] = req["evidence"]
    assert ev["speakers"] == ["Noor"]
    assert result["text"][ev["char_start"] : ev["char_end"]] == ev["quote"]
    assert result["notes"]["decisions"] == ["Payment later"]
    assert result["notes"]["markdown"].startswith("## Summary")
    assert [r["reason"] for r in result["rejected"]] == ["quote not found in the transcript"]
    assert result["has_audio"] is True and result["analysis_error"] is None
    assert repo.get_project("pr-1").name == "Clinic"
    assert (tmp_path / "uploads").is_dir()


def test_document_can_be_read_again(tmp_path):
    client, _ = make_client(tmp_path)
    job_id = post_audio(client).json()["job_id"]
    doc_id = client.get(f"/jobs/{job_id}").json()["result"]["document_id"]
    again = client.get(f"/documents/{doc_id}").json()
    assert len(again["requirements"]) == 1 and again["notes"]["summary"] == "Short."
    assert again["rejected"] == []  # rejections are only reported with the job
    assert client.get("/documents/doc_missing").status_code == 404


def test_text_job_and_two_meetings_in_one_project(tmp_path):
    client, _ = make_client(tmp_path, llm_factory=lambda: FakeLLM())
    body = {"project_id": "pr-1", "project_name": "Clinic", "title": "Typed", "text": TEXT}
    first = client.post("/meetings/mt-1/text", json=body).json()["job_id"]
    second = client.post("/meetings/mt-2/text", json=body).json()["job_id"]
    for job_id in (first, second):
        job = client.get(f"/jobs/{job_id}").json()
        assert job["status"] == "done"
        assert job["result"]["has_audio"] is False
        assert [s["speaker"] for s in job["result"]["segments"]] == ["Omar", "Sara"]
        assert len(job["result"]["requirements"]) == 1  # only this document's requirement


def test_transcript_survives_when_the_llm_fails(tmp_path):
    client, _ = make_client(tmp_path, llm_fail=True)
    job = client.get(f"/jobs/{post_audio(client).json()['job_id']}").json()
    assert job["status"] == "done"
    assert job["result"]["analysis_error"] == "rate limited"
    assert len(job["result"]["segments"]) == 2 and job["result"]["requirements"] == []


def test_transcription_failure_is_reported(tmp_path):
    client, _ = make_client(tmp_path, stt_fail=True)
    job = client.get(f"/jobs/{post_audio(client).json()['job_id']}").json()
    assert job["status"] == "failed" and job["error"] == "bad audio" and job["result"] is None


def test_missing_keys_return_503_before_saving_anything(tmp_path):
    def no_key(*_args):
        raise LLMError("GEMINI_API_KEY is not set")

    client, _ = make_client(tmp_path, llm_factory=no_key)
    resp = post_audio(client)
    assert resp.status_code == 503 and "GEMINI_API_KEY" in resp.json()["detail"]
    assert not (tmp_path / "uploads").exists()

    def no_stt(_names):
        raise SpeechToTextError("ASSEMBLYAI_API_KEY is not set")

    client, _ = make_client(tmp_path, stt_factory=no_stt)
    assert "ASSEMBLYAI_API_KEY" in post_audio(client).json()["detail"]


def test_bad_inputs(tmp_path):
    client, _ = make_client(tmp_path)
    assert post_audio(client, content=b"").status_code == 400
    body = {"project_id": "p", "title": "t", "text": "   "}
    assert client.post("/meetings/m/text", json=body).status_code == 400
    assert client.get("/jobs/job_nope").status_code == 404


def test_cors_allows_the_vite_dev_server(tmp_path):
    client, _ = make_client(tmp_path)
    resp = client.options(
        "/meetings/m/text",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
