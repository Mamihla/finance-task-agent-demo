"""Analyst-card render helpers."""

from __future__ import annotations


def normalize_signal(direction: str) -> tuple[str, str]:
    normalized = str(direction or "").strip().lower()
    mapping = {
        "positive": ("positive", "??"),
        "??": ("positive", "??"),
        "negative": ("negative", "??"),
        "??": ("negative", "??"),
        "neutral": ("neutral", "??"),
        "??": ("neutral", "??"),
        "mixed": ("mixed", "??"),
        "????": ("mixed", "??"),
        "??": ("mixed", "??"),
        "low": ("mixed", "??"),
    }
    return mapping.get(normalized, ("mixed", "??"))


__all__ = ["normalize_signal"]
