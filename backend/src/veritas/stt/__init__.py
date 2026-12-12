"""Stage 4: speech-to-text behind a swappable interface."""

from .assemblyai import AssemblyAITranscriber
from .base import SpeechToText, SpeechToTextError

__all__ = ["AssemblyAITranscriber", "SpeechToText", "SpeechToTextError"]
