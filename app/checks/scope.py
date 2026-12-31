"""An achievement belongs to the job or project it happened in.

The evidence check only asks whether a quote exists somewhere in the original CV, so a
bullet could be moved from one employer to another with a perfectly real quote.
"""

from __future__ import annotations

from app.checks import Issue
from app.checks.coverage import matches
from app.checks.evidence import FUZZY_THRESHOLD, best_match_ratio
from app.checks.text import normalize
from app.pool import BULLET, Group, groups

SAME_ENTRY = 0.4  # shared share of heading words


def _words(heading: str) -> set[str]:
    return set(normalize(heading).split())


def _same_entry(heading: str, originals: list[Group]) -> Group | None:
    """The original job or project this heading stands for; None when that is not clear."""
    new = _words(heading)
    scored = sorted(((len(new & _words(g.heading)) / len(new | _words(g.heading) or {""}), i)
                     for i, g in enumerate(originals)), reverse=True)
    if not scored or scored[0][0] < SAME_ENTRY or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return originals[scored[0][1]]


def _has_line(group: Group, bullet: str) -> bool:
    wanted = normalize(bullet)
    return any(normalize(m[1]) == wanted for m in map(BULLET.match, group.lines) if m)


def check(original_cv: str, new_cv: str, claims: list[dict]) -> list[Issue]:
    originals = [g for g in groups(original_cv) if g.heading]
    issues = []
    for entry in (g for g in groups(new_cv) if g.heading):
        home = _same_entry(entry.heading, originals)
        if home is None:
            continue
        others = [g for g in originals if g is not home]
        for bullet in (m[1].strip() for m in map(BULLET.match, entry.lines) if m):
            if _has_line(home, bullet):
                continue
            source = next((g for g in others if _has_line(g, bullet)), None)
            if source is None:
                quotes = [str(c.get("evidence", "")) for c in claims if matches(bullet, str(c.get("claim", "")))]
                quotes = [q for q in quotes if len(normalize(q).split()) >= 3]
                def found(group: Group) -> bool:
                    return any(best_match_ratio(q, "\n".join(group.lines)) >= FUZZY_THRESHOLD for q in quotes)
                if not quotes or found(home):
                    continue
                source = next((g for g in others if found(g)), None)
            if source is not None:
                issues.append(Issue("scope", "error",
                                    f"Madde '{entry.heading}' altında ama kanıtı '{source.heading}' altından: '{bullet}'. "
                                    "Bir işin başarısı başka işe taşınamaz."))
    return issues
