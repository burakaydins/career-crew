"""Reads a two-column PDF page column by column instead of line by line across both.

pypdf gives text in the order the file draws it, which for many CV templates mixes the
sidebar into the main text. This looks at where each piece of text starts and splits the
page only when the two columns are unmistakable; otherwise the usual reading is kept.
"""

from __future__ import annotations

MIN_LINES = 6        # per column: fewer is a date column or a header, not a column of text
MIN_SHARE = 0.2      # of the page width, where the gutter may start and end
MAX_CROSSING = 0.05  # share of pieces allowed to run over the gutter


def two_columns(page) -> str | None:
    """The page as left column then right column, or None when it is not clearly two columns."""
    pieces: list[tuple[float, float, float, str]] = []  # (x, y, size, text)

    def visit(text, cm, tm, font, size):
        if not text.strip():
            return
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        pieces.append((x, y, abs(size * (tm[3] or 1) * (cm[3] or 1)) or 10.0, text))

    page.extract_text(visitor_text=visit)
    width = float(page.mediabox.width)
    if len(pieces) < 2 * MIN_LINES or width <= 0:
        return None

    gutter = _gutter(pieces, width)
    if gutter is None:
        return None
    left = [p for p in pieces if p[0] < gutter]
    right = [p for p in pieces if p[0] >= gutter]
    left_lines, right_lines = _lines(left), _lines(right)
    if len(left_lines) < MIN_LINES or len(right_lines) < MIN_LINES:
        return None
    if _annotates(left_lines, right_lines) or _annotates(right_lines, left_lines):
        return None
    return "\n".join(line for _, line in left_lines) + "\n\n" + "\n".join(line for _, line in right_lines)


def _annotates(side, other) -> bool:
    """Dates or labels beside their entries are one column with two alignments: nearly every
    such piece is short and sits on the same baseline as a line on the other side. Splitting
    those would cut each date off its job."""
    short = sum(len(line.split()) <= 3 for _, line in side)
    paired = sum(any(abs(y - o) < 2 for o, _ in other) for y, _ in side)
    return paired > 0.8 * len(side) and short > 0.5 * len(side)


def _gutter(pieces, width: float) -> float | None:
    """An x where a column starts, with (almost) nothing to its left running past it."""
    starts: dict[int, int] = {}
    for x, *_ in pieces:
        starts[round(x)] = starts.get(round(x), 0) + 1
    for x in sorted(starts, key=lambda k: -starts[k]):
        if not MIN_SHARE * width <= x <= (1 - MIN_SHARE) * width or starts[x] < MIN_LINES:
            continue
        # half a font size per character is a safe low estimate of a piece's width
        crossing = sum(px < x - 2 and px + len(text.strip()) * size * 0.42 > x for px, _, size, text in pieces)
        if crossing <= MAX_CROSSING * len(pieces):
            return x - 2
    return None


def _lines(pieces) -> list[tuple[float, str]]:
    """Pieces on the same baseline joined left to right, top of the page first."""
    lines: list[tuple[float, list]] = []
    for piece in sorted(pieces, key=lambda p: (-p[1], p[0])):
        if lines and abs(lines[-1][0] - piece[1]) < 2:
            lines[-1][1].append(piece)
        else:
            lines.append((piece[1], [piece]))
    out = []
    for y, parts in lines:
        text = ""
        for x, _, _, chunk in sorted(parts, key=lambda p: p[0]):
            text += (" " if text and not text.endswith(" ") and not chunk.startswith(" ") else "") + chunk.replace("\n", " ")
        out.append((y, " ".join(text.split())))
    return out
