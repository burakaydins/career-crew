"""New numbers and percentages that do not exist in the original CV."""

from __future__ import annotations

import re

from app.checks import Issue
from app.checks.spelled import to_digits
from app.checks.text import normalize

NUMBER = re.compile(r"(?<![0-9a-z])%?\s?(\d+(?:[.,]\d+)?)\s?%?(?!\d)(\s*(?:yil|yillik|years?|yrs))?")


def numbers(text: str, *, skip_years_claims: bool = False) -> set[str]:
    found = set()
    for value, years_suffix in NUMBER.findall(to_digits(normalize(text))):
        if skip_years_claims and years_suffix:
            continue  # "N yıl" is handled by the dates check
        found.add(value.replace(",", "."))
    return found


# Results claimed without any digit.
MULTIPLIERS = (
    re.compile(r"(?<![a-z])(?:yariya|yari yariya|yariladi[a-z]*|halved|halving)(?![a-z])"),
    re.compile(r"(?<![a-z])(?:(?:ikiye|uce|dorde) katla[a-z]*|katladi[a-z]*|doubled|doubling|tripled|tripling|quadrupled)(?![a-z])"),
)


def check(original_cv: str, new_cv: str) -> list[Issue]:
    new = numbers(new_cv, skip_years_claims=True) - numbers(original_cv)
    issues = [Issue("numbers", "error", f"'{n}' rakamı orijinal CV'de yok.") for n in sorted(new)]
    original = normalize(original_cv)
    for pattern in MULTIPLIERS:
        if pattern.search(original):
            continue
        issues += [Issue("numbers", "error", f"Orijinal CV'de olmayan bir artış ya da azalış iddiası: '{line.strip()}'")
                   for line in new_cv.splitlines() if pattern.search(normalize(line))]
    return issues
