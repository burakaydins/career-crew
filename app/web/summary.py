"""What the result screen shows, computed by code from a run's saved state (no model call)."""

from __future__ import annotations

from pathlib import Path

from app import persist
from app.checks import ats
from app.checks.leakage import named

DOC_LABELS = {"letter": "Ön yazı", "interview": "Mülakat notu"}


def _evidence(cv: str, term: str) -> str:
    """The CV line that shows the term: a bullet says where it was used, a heading says least."""
    lines = [line.strip() for line in cv.splitlines() if line.strip() and named(line, term)]
    rank = lambda l: 0 if l.startswith(("- ", "* ", "• ")) else 2 if l.startswith("#") else 1
    best = min(lines, key=rank) if lines else ""
    return best.lstrip("#-*• ").replace("**", "")


def build(run_dir: Path) -> dict:
    """Raises persist.StateError when the folder has no readable state."""
    state, _ = persist.restore(run_dir, persist.read(run_dir))
    cv = state.cv
    requirements = [{"term": term, "group": group, "found": named(cv, term), "line": _evidence(cv, term)}
                    for term, group, _ in ats._weighted_terms(state.job)]
    findings = [{"doc": "CV", "severity": i.severity, "message": i.message} for i in (state.checks.issues if state.checks else [])]
    for doc, issues in state.doc_issues.items():
        findings += [{"doc": DOC_LABELS.get(doc, doc), "severity": i["severity"], "message": i["message"]} for i in issues]
    if state.verdict.get("decision") != "approve":
        findings += [{"doc": "CV", "severity": "error", "message": f"Doğrulayıcı: {x}"} for x in state.verdict.get("issues", [])]
    findings.sort(key=lambda f: f["severity"] != "error")  # stable: errors first, each in its own order
    return {
        "dir": run_dir.name,
        "title": str(state.job.get("title") or ""), "company": str(state.job.get("company") or ""),
        "score": state.score, "converged": state.converged,
        "ats_before": state.checks.ats_before if state.checks else None,
        "ats_after": state.checks.ats_after if state.checks else None,
        "requirements": requirements, "findings": findings,
        "fit": ats.fit(cv, state.job), "health": ats.health(cv),
    }
