from __future__ import annotations

from pathlib import Path

from .core import DEFAULT_TEXT_BYTES, analyze_text


def analyze_text_document(text: str, *, name: str = "<memory>") -> dict[str, object]:
    result = analyze_text(text)
    return {
        "version": "text-detector-report-v1",
        "name": name,
        "score": result.score,
        "risk": result.band.value,
        "risk_label": result.band_label,
        "source_guess": result.source_guess.label,
        "source_confidence": result.source_guess.confidence.value,
        "signals": [signal.title for signal in result.signals],
        "limitations": result.limitations,
    }


def analyze_text_file(path: Path | str, *, text_bytes: int = DEFAULT_TEXT_BYTES) -> dict[str, object]:
    file_path = Path(path)
    text = file_path.read_bytes()[: max(0, text_bytes)].decode("utf-8", errors="replace")
    return analyze_text_document(text, name=str(file_path))
