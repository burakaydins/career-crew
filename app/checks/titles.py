"""Title and seniority inflation, e.g. "Junior Developer" -> "Senior Developer"."""

from __future__ import annotations

import re

from app.checks import Issue
from app.checks.stem import find
from app.checks.text import normalize

SENIORITY_EN = ["senior", "sr", "lead", "principal", "staff", "head", "chief", "director", "manager"]
# Matched with Turkish suffixes: "yöneticisi", "liderliğini", "müdürlük".
SENIORITY_TR = ["kidemli", "lider", "takim lideri", "yonetici", "mudur", "direktor", "sef", "basmuhendis"]

# Verbs that claim a leading role without naming a title. A warning, not an error: the verifier judges them.
LEADING = re.compile(
    r"(?<![a-z])(?:yonet(?:tim|tik|ti|tigim|erek|iyorum|iyordum|mistim|mis)|"
    r"liderlik (?:ettim|ettigim|ederek|ediyorum|yaptim|yaptigim|yaparak)|liderligini (?:ustlendim|yaptim)|"
    r"onderlik (?:ettim|ederek|yaptim)|basini cektim|led|managed|spearheaded|headed|supervised|directed)(?![a-z])"
)


def count(text: str, word: str) -> int:
    return len(re.findall(rf"(?<![0-9a-z]){re.escape(word)}(?![0-9a-z])", normalize(text)))


def _added(original_cv: str, new_cv: str, word: str) -> bool:
    if word in SENIORITY_EN:
        return count(new_cv, word) > count(original_cv, word)
    # Both strengths: "liderlik" in the original must not pay for a new "lider".
    return any(len(find(new_cv, word, derived=d)) > len(find(original_cv, word, derived=d)) for d in (False, True))


def leading_lines(original_cv: str, new_cv: str) -> list[str]:
    """Lines of the new CV with a leading-role verb, when it has more of them than the original."""
    if len(LEADING.findall(normalize(new_cv))) <= len(LEADING.findall(normalize(original_cv))):
        return []
    known = {normalize(line) for line in original_cv.splitlines()}
    return [line.strip() for line in new_cv.splitlines()
            if LEADING.search(normalize(line)) and normalize(line) not in known]


def check(original_cv: str, new_cv: str) -> list[Issue]:
    issues = [
        Issue("titles", "error", f"Kıdem/unvan ifadesi '{w}' orijinal CV'de olmadan eklendi.")
        for w in SENIORITY_EN + SENIORITY_TR
        if _added(original_cv, new_cv, w)
    ]
    issues += [
        Issue("titles", "warning", f"Orijinal CV'de olmayan yönetme ya da liderlik ifadesi: '{line}'")
        for line in leading_lines(original_cv, new_cv)
    ]
    return issues
