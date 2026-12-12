"""AssemblyAI provider (hosted API, speaker labels on).

Flow: upload the file -> create a transcript job with ``speaker_labels`` -> poll until it is
``completed`` -> read ``utterances`` (speaker letter, text, start/end in milliseconds).
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import httpx

from veritas.domain.transcript import Turn

from .base import SpeechToTextError

BASE_URL = "https://api.assemblyai.com"


class AssemblyAITranscriber:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        client: httpx.Client | None = None,
        speech_models: list[str] | None = None,
        speaker_names: Mapping[str, str] | None = None,
        poll_interval: float = 3.0,
        timeout: float = 900.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        key = api_key or os.environ.get("ASSEMBLYAI_API_KEY")
        if not key:
            raise SpeechToTextError("ASSEMBLYAI_API_KEY is not set")
        self._client = client or httpx.Client(timeout=60.0)
        self._headers = {"authorization": key}
        self._speech_models = speech_models or ["assemblyai-stt-3-7", "universal-2"]
        self._names = dict(speaker_names or {})  # e.g. {"A": "Sara", "B": "Omar"}
        self._poll_interval = poll_interval
        self._timeout = timeout
        self._sleep = sleep

    # ------------------------------------------------------------------ public
    def transcribe(self, audio_path: str) -> list[Turn]:
        path = Path(audio_path)
        if not path.is_file():
            raise SpeechToTextError(f"audio file not found: {audio_path}")
        upload_url = self._upload(path)
        transcript_id = self._submit(upload_url)
        result = self._wait(transcript_id)
        return self._to_turns(result)

    # ------------------------------------------------------------------ steps
    def _upload(self, path: Path) -> str:
        with path.open("rb") as f:
            resp = self._request("POST", "/v2/upload", content=f)
        url = resp.get("upload_url")
        if not url:
            raise SpeechToTextError("upload response had no upload_url")
        return url

    def _submit(self, upload_url: str) -> str:
        body = {
            "audio_url": upload_url,
            "speaker_labels": True,
            "speech_models": self._speech_models,
        }
        resp = self._request("POST", "/v2/transcript", json=body)
        tid = resp.get("id")
        if not tid:
            raise SpeechToTextError("transcript response had no id")
        return tid

    def _wait(self, transcript_id: str) -> dict:
        waited = 0.0
        while True:
            resp = self._request("GET", f"/v2/transcript/{transcript_id}")
            status = resp.get("status")
            if status == "completed":
                return resp
            if status == "error":
                raise SpeechToTextError(f"transcription failed: {resp.get('error')}")
            if waited >= self._timeout:
                raise SpeechToTextError("timed out waiting for the transcript")
            self._sleep(self._poll_interval)
            waited += self._poll_interval

    def _to_turns(self, result: dict) -> list[Turn]:
        utterances = result.get("utterances") or []
        if utterances:
            return [
                Turn(
                    speaker=self._label(u.get("speaker")),
                    text=(u.get("text") or "").strip(),
                    start_ms=u.get("start"),
                    end_ms=u.get("end"),
                )
                for u in utterances
                if (u.get("text") or "").strip()
            ]
        text = (result.get("text") or "").strip()
        if not text:
            raise SpeechToTextError("no speech was detected in the audio")
        return [Turn(speaker=self._label(None), text=text)]  # single block, speaker unknown

    # ------------------------------------------------------------------ helpers
    def _label(self, letter: str | None) -> str:
        if letter is None:
            return "Speaker"
        return self._names.get(letter, f"Speaker {letter}")

    def _request(self, method: str, path: str, **kwargs) -> dict:  # type: ignore[no-untyped-def]
        try:
            resp = self._client.request(method, BASE_URL + path, headers=self._headers, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            raise SpeechToTextError(
                f"AssemblyAI returned {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise SpeechToTextError(f"could not reach AssemblyAI: {exc}") from exc
