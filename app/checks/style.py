"""Traces of machine writing in text that goes to the employer. Warnings only.

Nothing is rewritten here: text that passed the fabrication checks must not change
afterwards. What the candidate's own CV already says is theirs and is never flagged.
"""

from __future__ import annotations

import re

from app.checks import Issue
from app.checks.phrases import EN, FRAMES, TR
from app.checks.text import normalize

_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
_LONG_DASH = "—"
REPEATS = 3  # sentences in a row opening with the same word


def _sentences(text: str) -> list[str]:
    return [s for s in (normalize(part) for part in _SENTENCES.split(text)) if s]


def _repeated_opening(text: str) -> str | None:
    """The word that opens REPEATS consecutive sentences of one paragraph."""
    for paragraph in re.split(r"\n\s*\n", text):
        openings = [s.split()[0] for s in _sentences(paragraph)]
        for i in range(len(openings) - REPEATS + 1):
            if len(set(openings[i:i + REPEATS])) == 1:
                return openings[i]
    return None


def check(original_cv: str, text: str, *, prose: bool = False) -> list[Issue]:
    """`prose` adds the rules that only make sense for running text, not for CV bullets."""
    found = []
    if _LONG_DASH in text and _LONG_DASH not in original_cv:
        found.append("Uzun tire (—) kullanılmış; virgül ya da nokta daha doğal durur.")
    original, new = normalize(original_cv), _sentences(text)
    for label, pattern in TR + EN:
        if not pattern.search(original) and any(pattern.search(s) for s in new):
            found.append(f"'{label}' kalıp bir ifade; yerine somut bir şey yazın.")
    original_sentences = _sentences(original_cv)
    for label, pattern in FRAMES:
        if not any(map(pattern.search, original_sentences)) and any(map(pattern.search, new)):
            found.append(f"'{label}' kalıbı yapay duruyor; düz bir cümle kurun.")
    if prose and (word := _repeated_opening(text)):
        found.append(f"Art arda {REPEATS} cümle '{word}' ile başlıyor.")
    return [Issue("style", "warning", message) for message in found]
