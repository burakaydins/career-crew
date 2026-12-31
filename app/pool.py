"""Master CV pool: everything the candidate has ever done, from which code picks the
bullets that fit one posting before the writer sees it.

The pool as a whole stays the "original CV" for every check. Selection is deterministic:
jobs are never dropped (that would open date gaps), each keeps its most relevant bullets in
their own order, and only surplus projects are left out entirely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.checks import ats
from app.checks.leakage import SKILLS_HEADING, named
from app.checks.text import normalize

MAX_BULLETS = 5   # per job or project
MAX_PROJECTS = 3
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$")
ENTRY = re.compile(r"^(?:#{3,}\s+(.+)|\*\*(.+)\*\*)\s*$")
PROJECTS = re.compile(r"^(proje|projeler|projects|kisisel projeler|personal projects)\b")
LANGUAGES = re.compile(r"^(diller|yabanci dil|languages)")


@dataclass
class Group:
    """The lines of one job or project (heading None: a section's lines outside any entry)."""
    section: str
    heading: str | None
    lines: list[str] = field(default_factory=list)


def groups(cv: str) -> list[Group]:
    out = [Group("", None)]
    for line in cv.splitlines():
        if line.startswith("## "):
            out.append(Group(normalize(line[3:]), None, [line]))
        elif m := ENTRY.match(line):
            out.append(Group(out[-1].section, (m[1] or m[2]).strip(), [line]))
        else:
            out[-1].lines.append(line)
    return out


@dataclass
class Selection:
    text: str
    kept: int
    total: int
    dropped: list[str]  # bullets and project headings left out

    def summary(self) -> str:
        head = f"Havuzdan ilana göre {self.kept}/{self.total} madde seçildi."
        if not self.dropped:
            return head
        shown = "; ".join(self.dropped[:8]) + (f"; ve {len(self.dropped) - 8} tane daha" if len(self.dropped) > 8 else "")
        return f"{head} Dışarıda kalanlar: {shown}"


def _relevance(line: str, terms: list[tuple[str, str, int]]) -> int:
    return sum(weight for term, _, weight in terms if named(line, term))


def select(cv: str, job: dict) -> Selection:
    terms = ats._weighted_terms(job)
    parts = groups(cv)
    projects = [g for g in parts if g.heading is not None and PROJECTS.match(g.section)]
    # sorted() is stable: equally relevant projects stay in the order the candidate wrote them.
    surplus = sorted(projects, key=lambda g: -sum(_relevance(l, terms) for l in g.lines))[MAX_PROJECTS:]

    lines, dropped, kept, total = [], [], 0, 0
    for g in parts:
        bullets = [i for i, line in enumerate(g.lines) if BULLET.match(line)]
        listing = SKILLS_HEADING.match("## " + g.section) or LANGUAGES.match(g.section)
        total += len(bullets)
        if any(g is s for s in surplus):
            dropped.append(g.heading)
            continue
        keep = set(bullets if listing else sorted(bullets, key=lambda i: -_relevance(g.lines[i], terms))[:MAX_BULLETS])
        kept += len(keep)
        for i, line in enumerate(g.lines):
            if i in keep or i not in bullets:
                lines.append(line)
            else:
                dropped.append(BULLET.match(line)[1])
    return Selection("\n".join(lines).strip() + "\n", kept, total, dropped)
