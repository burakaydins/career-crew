"""CV and cover letter as Word files, built only from the checked Markdown (no model call).

One column, Word's own heading and list styles and no tables or text boxes, so that
applicant tracking systems read the text in order and the user can still edit it.
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from app.markdown import BULLET, DEFAULT_THEME, RULE, THEMES, segments

FONT = "Calibri"
SIZES = {"cv": 10.5, "letter": 11.0}
# Word refuses to store these; a stray one in pasted text must not lose the whole file.
_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def render(md: str, path: Path, kind: str = "cv", theme: str = DEFAULT_THEME) -> None:
    accent, ruled = THEMES[theme]
    doc = Document()
    page = doc.sections[0]
    page.page_height, page.page_width = Mm(297), Mm(210)
    page.left_margin = page.right_margin = Mm(18)
    page.top_margin = page.bottom_margin = Mm(15)

    size = SIZES[kind]
    looks = {"Normal": (size, None), "Title": (size * 2.0, accent), "Heading 1": (size * 1.2, accent),
             "Heading 2": (size * 1.05, (0, 0, 0)), "List Bullet": (size, None)}
    for name, (points, color) in looks.items():
        style = doc.styles[name]
        style.font.name, style.font.size = FONT, Pt(points)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in [a for a in fonts.attrib if "Theme" in a]:  # theme fonts would win over ours
            del fonts.attrib[attr]
        fonts.set(qn("w:eastAsia"), FONT)
        if color is not None:
            style.font.color.rgb = RGBColor(*color)
        spacing = style.paragraph_format
        spacing.space_after = Pt(2 if name != "Normal" or kind == "cv" else 6)
        if name.startswith("Heading"):
            spacing.space_before = Pt(8 if name == "Heading 1" else 4)
    # The default template draws a line under Title, and none under headings.
    for border in doc.styles["Title"].element.iter(qn("w:pBdr")):
        border.getparent().remove(border)

    for raw in _INVALID.sub("", md).splitlines():
        line = raw.strip()
        if not line or RULE.fullmatch(line):
            continue
        if m := re.match(r"^(#+)\s+(.*)", line):
            level = len(m.group(1))
            paragraph = doc.add_paragraph(style={1: "Title", 2: "Heading 1"}.get(level, "Heading 2"))
            _runs(paragraph, m.group(2))
            if level == 2 and ruled:
                _underline(paragraph, accent)
        elif m := BULLET.match(line):
            _runs(doc.add_paragraph(style="List Bullet"), m.group(1))
        else:
            _runs(doc.add_paragraph(), line)
    doc.save(str(path))


def _runs(paragraph, text: str) -> None:
    for chunk, style in segments(text):
        run = paragraph.add_run(chunk)
        run.bold, run.italic = style == "B" or None, style == "I" or None


def _underline(paragraph, color: tuple[int, int, int]) -> None:
    properties = paragraph._p.get_or_add_pPr()
    border = properties.makeelement(qn("w:pBdr"), {})
    border.append(border.makeelement(qn("w:bottom"), {
        qn("w:val"): "single", qn("w:sz"): "6", qn("w:space"): "1", qn("w:color"): "%02X%02X%02X" % color}))
    # Word is strict about child order: pBdr comes right after pStyle.
    properties.insert(1 if properties.find(qn("w:pStyle")) is not None else 0, border)


def render_outputs(output: Path, theme: str = DEFAULT_THEME) -> list[str]:
    """cv.md and cover_letter.md in the output folder become DOCX files next to them."""
    made = []
    for md_name, kind in (("cv.md", "cv"), ("cover_letter.md", "letter")):
        src = output / md_name
        if src.is_file():
            target = src.with_suffix(".docx")
            render(src.read_text(encoding="utf-8"), target, kind, theme)
            made.append(target.name)
    return made
