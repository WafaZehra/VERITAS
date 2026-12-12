"""The interface every speech-to-text provider implements.

The rest of VERITAS only knows this Protocol, so the provider (AssemblyAI today) can be swapped
without touching ingestion, extraction or the API.
"""

from __future__ import annotations

from typing import Protocol

from veritas.domain.transcript import Turn


class SpeechToTextError(Exception):
    """The provider could not transcribe the audio (network, bad file, job failed, timeout)."""


class SpeechToText(Protocol):
    def transcribe(self, audio_path: str) -> list[Turn]:
        """Transcribe a recording into speaker turns, in order."""
        ...
