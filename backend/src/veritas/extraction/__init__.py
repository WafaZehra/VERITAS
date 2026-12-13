"""Stage 5: LLM extraction of requirements and notes, with mechanically verified evidence."""

from .extract import ExtractionResult, RejectedItem, extract_requirements
from .llm import ClaudeClient, LLMClient, LLMError, OpenAICompatClient, make_llm_client
from .notes import generate_notes
from .pipeline import ProcessingResult, process_document

__all__ = [
    "ClaudeClient",
    "ExtractionResult",
    "LLMClient",
    "LLMError",
    "OpenAICompatClient",
    "ProcessingResult",
    "RejectedItem",
    "extract_requirements",
    "generate_notes",
    "make_llm_client",
    "process_document",
]
