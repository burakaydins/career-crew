"""ATS score: weighted share of job keywords found in the CV.

A required skill counts three times as much as a plain keyword. The job title is reported on
its own and is not part of the score: a candidate cannot honestly change it.
"""

from __future__ import annotations

import re

from app.checks.leakage import job_terms, named
from app.checks.stem import has_term

# (job field, name shown to the user, weight); a term listed twice counts in the first group
GROUPS = (("required_skills", "Zorunlu", 3), ("preferred_skills", "Tercih", 2), ("keywords", "Anahtar kelime", 1))


def _weighted_terms(job: dict) -> list[tuple[str, str, int]]:
    left = {t.lower(): t for t in job_terms(job)}
    out = []
    for field, label, weight in GROUPS:
        for term in job.get(field) or []:
            if term and (first := left.pop(term.lower(), None)):
                out.append((first, label, weight))
    return out


def score(cv: str, job: dict) -> tuple[float, list[str], list[str]]:
    terms = _weighted_terms(job)
    if not terms:
        return 0.0, [], []
    matched = [t for t, _, _ in terms if named(cv, t)]
    missing = [t for t, _, _ in terms if t not in matched]
    got = sum(weight for t, _, weight in terms if t in matched)
    return round(100 * got / sum(weight for _, _, weight in terms), 1), matched, missing


def breakdown(cv: str, job: dict) -> list[dict]:
    """How many terms of each group the CV has; empty groups are left out."""
    terms = _weighted_terms(job)
    out = []
    for _, label, weight in GROUPS:
        group = [t for t, name, _ in terms if name == label]
        if group:
            out.append({"group": label, "weight": weight, "total": len(group),
                        "matched": sum(named(cv, t) for t in group)})
    return out


def title_match(cv: str, job: dict) -> bool | None:
    """Whether the CV names the posting's job title; None when the posting has none."""
    title = re.sub(r"\(.*?\)", " ", str(job.get("title") or "")).strip()
    return has_term(cv, title) if title else None


def summary(groups: list[dict], title: bool | None) -> str:
    """One line for the terminal and the web chat: "Zorunlu 3/6, Tercih 0/4, unvan yok"."""
    parts = [f"{g['group']} {g['matched']}/{g['total']}" for g in groups]
    if title is not None:
        parts.append("unvan var" if title else "unvan yok")
    return ", ".join(parts)
