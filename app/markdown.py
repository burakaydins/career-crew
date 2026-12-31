"""The small Markdown subset the CV and letter use, shared by the PDF and DOCX writers."""

from __future__ import annotations

import re

INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)")
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")
RULE = re.compile(r"\s*(-{3,}|\*{3,}|_{3,})\s*")

# name -> (accent colour, line under section headings). All single column, so ATS parsers read them in order.
THEMES = {"klasik": ((31, 78, 140), True), "sade": ((0, 0, 0), True), "modern": ((15, 110, 105), False)}
DEFAULT_THEME = "klasik"


def segments(text: str) -> list[tuple[str, str]]:
    """Splits a line into (text, style) pieces; style is "B", "I" or ""."""
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append((part[2:-2], "B"))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append((part[1:-1], "I"))
        else:
            out.append((part, ""))
    return out
