"""Every bullet in the new CV must be backed by a claim, so layer 1 cannot be skipped
by simply leaving a bullet out of claims.json.

Two kinds of bullet prove themselves and need none: a line copied unchanged from the original
CV, and a skills or languages line that only regroups items the original already has."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.checks import Issue
from app.checks.leakage import SKILLS_HEADING
from app.checks.stem import has_term
from app.checks.text import normalize

BULLET = re.compile(r"^\s*[-*]\s+(.+)$", re.MULTILINE)
MATCH_THRESHOLD = 0.85
MAX_ITEM_WORDS = 4  # longer than this is a sentence, and a sentence needs a quote
LANGUAGE_HEADING = re.compile(r"^#{2,3}\s*(diller|yabanci dil|languages)")
# A group label ("**iOS:**") is not checked against the original, so it must not carry a level.
LEVEL = re.compile(r"(?<![a-z])(ileri|uzman[a-z]*|usta|derin|hakim|profesyonel|deneyimli|anadil|akici|"
                   r"advanced|expert|proficient|senior|fluent|native|strong|professional|mastery)(?![a-z])")
_LABEL = re.compile(r"^([^:,;|]{1,40}):\s+")


def bullets(cv: str) -> list[str]:
    return [b.strip() for b in BULLET.findall(cv) if b.strip()]


def _bare(line: str) -> str:
    return normalize(re.sub(r"^\s*(?:#+|[-*•])\s+", "", line))


def _list_bullets(cv: str) -> list[str]:
    """Bullets that sit under a skills or languages heading."""
    out, inside = [], False
    for line in cv.splitlines():
        if line.startswith("#"):
            heading = "## " + normalize(line.lstrip("#"))
            inside = bool(SKILLS_HEADING.match(heading) or LANGUAGE_HEADING.match(heading))
        elif inside:
            out += bullets(line)
    return out


def _regroups_known_items(bullet: str, original_cv: str) -> bool:
    text = re.sub(r"[*_`]", "", bullet).strip()
    if label := _LABEL.match(text):
        added = set(LEVEL.findall(normalize(label[1]))) - set(LEVEL.findall(normalize(original_cv)))
        if added:
            return False
        text = text[label.end():]
    items = [x.strip(" .") for x in re.split(r"[,;|•]", text) if x.strip(" .")]
    return bool(items) and all(
        len(x.split()) <= MAX_ITEM_WORDS and has_term(original_cv, x) for x in items)


def self_evident(original_cv: str, new_cv: str) -> list[str]:
    """Bullets of the new CV that the original proves by itself."""
    lines = {_bare(line) for line in original_cv.splitlines()} - {""}
    lists = set(_list_bullets(new_cv))
    return [b for b in bullets(new_cv)
            if _bare(b) in lines or (b in lists and _regroups_known_items(b, original_cv))]


def matches(a: str, b: str) -> bool:
    a, b = normalize(a), normalize(b)
    return bool(a) and (a == b or SequenceMatcher(None, a, b).ratio() >= MATCH_THRESHOLD)


def is_covered(bullet: str, claims: list[dict]) -> bool:
    return any(matches(bullet, str(c.get("claim", ""))) for c in claims)


def check(new_cv: str, claims: list[dict], original_cv: str = "") -> list[Issue]:
    proven = set(self_evident(original_cv, new_cv)) if original_cv else set()
    return [
        Issue("coverage", "error", f"Madde kanıta bağlanmamış (claims.json'da yok): '{b}'")
        for b in bullets(new_cv)
        if b not in proven and not is_covered(b, claims)
    ]
