"""ATS score: weighted share of job keywords found in the CV.

A required skill counts three times as much as a plain keyword. The job title is reported on
its own and is not part of the score: a candidate cannot honestly change it.
"""

from __future__ import annotations

import re

from app.checks.leakage import job_terms, named
from app.checks.stem import has_term
from app.checks.text import normalize

# (job field, name shown to the user, weight); a term listed twice counts in the first group
GROUPS = (("required_skills", "Zorunlu", 3), ("preferred_skills", "Tercih", 2), ("keywords", "Anahtar kelime", 1))


# A longer entry is a sentence from the posting ("Ability to quickly learn and unlearn"), not a
# term: no CV repeats it word for word, so counting it would only drag the score down.
MAX_TERM_WORDS = 5


def _weighted_terms(job: dict) -> list[tuple[str, str, int]]:
    left = {t.lower(): t for t in job_terms(job)}
    out = []
    for field, label, weight in GROUPS:
        for term in job.get(field) or []:
            if term and (first := left.pop(term.lower(), None)) and len(first.split()) <= MAX_TERM_WORDS:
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


# ---- report card: the same facts, by category, instead of one percentage ---------------

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+?\d(?:[\s().-]?\d){9,}")
SECTIONS = (("Deneyim ya da projeler", ("deneyim", "experience", "proje", "project")),
            ("Eğitim", ("egitim", "education")),
            ("Beceriler", ("beceri", "yetenek", "yetkinlik", "skill")))
WORDS = (150, 900)


def _row(label: str, value: str, ok: bool | None, note: str = "") -> dict:
    """ok: True fine, False missing, None "look at it yourself"."""
    return {"label": label, "value": value, "ok": ok, "note": note}


def _counted(label: str, cv: str, terms: list[str]) -> dict:
    missing = [t for t in terms if not named(cv, t)]
    return _row(label, f"{len(terms) - len(missing)}/{len(terms)}", not missing,
                f"CV'de yok: {', '.join(missing)}" if missing else "")


def fit(cv: str, job: dict) -> list[dict]:
    """How the CV meets the posting, category by category. A category the posting does not
    speak about is left out."""
    terms = _weighted_terms(job)
    rows = []
    if technical := [t for t, group, _ in terms if group != GROUPS[2][1]]:
        rows.append(_counted("Teknik beceriler", cv, technical))
    if (title := title_match(cv, job)) is not None:
        rows.append(_row("Unvan", "var" if title else "yok", title, "" if title else f"İlandaki unvan: {job['title']}"))
    if accepted := [str(x) for x in job.get("education") or [] if str(x).strip()]:
        found = [x for x in accepted if has_term(cv, x)]
        rows.append(_row("Eğitim koşulu", "bölüm uyuyor" if found else "kontrol et", True if found else None,
                         "Sınıf ve mezuniyet koşulunu kendin kontrol et." if found else f"İlanın istediği: {', '.join(accepted)}"))
    if soft := list(dict.fromkeys(str(x) for x in job.get("soft_skills") or [] if str(x).strip())):
        rows.append(_counted("Kişisel beceriler", cv, soft))
    if other := [t for t, group, _ in terms if group == GROUPS[2][1]]:
        rows.append(_counted("Diğer kelimeler", cv, other))
    return rows


def health(cv: str) -> list[dict]:
    """Things a CV scanner looks at whatever the posting says."""
    headings = [normalize(line.lstrip("#")) for line in cv.splitlines() if line.startswith("#")]
    bullets = [line for line in cv.splitlines() if line.lstrip().startswith("- ")]
    numbered = [b for b in bullets if re.search(r"\d", b)]
    absent = [name for name, keys in SECTIONS if not any(k in h for h in headings for k in keys)]
    words = len(cv.split())
    rows = [_row("E-posta", "var" if _EMAIL.search(cv) else "yok", bool(_EMAIL.search(cv))),
            _row("Telefon", "var" if _PHONE.search(cv) else "yok", bool(_PHONE.search(cv))),
            _row("Bölüm başlıkları", "eksik" if absent else "tamam", not absent, ", ".join(absent))]
    if bullets:
        rows.append(_row("Sayıyla anlatılan madde", f"{len(numbered)}/{len(bullets)}", len(numbered) * 3 >= len(bullets),
                         "" if len(numbered) * 3 >= len(bullets) else "Gerçek rakamın olan maddelerde yaz."))
    fine = WORDS[0] <= words <= WORDS[1]
    rows.append(_row("Uzunluk", f"{words} kelime", True if fine else None,
                     "" if fine else f"Genelde {WORDS[0]}-{WORDS[1]} kelime yeterli."))
    return rows
