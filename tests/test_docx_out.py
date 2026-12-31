import pytest
from docx import Document
from pypdf import PdfReader

from app import cli, docx_out, pdf
from app.inputs import read_input
from app.markdown import THEMES
from app.providers.mock import CV_ROUND_2, MockProvider
from conftest import ROOT

TURKISH = "ığşüöçİĞŞÜÖÇ"
CV = f"# İlker Şahin\n\nİstanbul · mail\n\n## Deneyim\n\n### Geliştirici, Örnek\n\n**Kalın** ve *eğik* {TURKISH}.\n\n- Madde: {TURKISH}\n---\n"


def texts(path):
    return [p.text for p in Document(str(path)).paragraphs]


@pytest.mark.parametrize("theme", THEMES)
def test_every_line_is_read_back_in_order(tmp_path, theme):
    out = tmp_path / "cv.docx"
    docx_out.render(CV, out, theme=theme)
    assert texts(out) == ["İlker Şahin", "İstanbul · mail", "Deneyim", "Geliştirici, Örnek",
                          f"Kalın ve eğik {TURKISH}.", f"Madde: {TURKISH}"]
    styles = [p.style.name for p in Document(str(out)).paragraphs]
    assert styles == ["Title", "Normal", "Heading 1", "Heading 2", "Normal", "List Bullet"]
    pdf.render(CV, tmp_path / "cv.pdf", theme=theme)
    assert TURKISH in PdfReader(tmp_path / "cv.pdf").pages[0].extract_text()


def test_all_bullets_of_a_real_cv_survive(tmp_path):
    docx_out.render(CV_ROUND_2, tmp_path / "cv.docx")
    # our own reader accepts the file we wrote and still sees headings and bullets
    back = read_input(tmp_path / "cv.docx", MockProvider(0.0), "cv")
    assert "## " in back and "\n- " in back
    bullets = [l for l in CV_ROUND_2.splitlines() if l.startswith("- ")]
    made = [p for p in Document(str(tmp_path / "cv.docx")).paragraphs if p.style.name == "List Bullet"]
    assert len(made) == len(bullets) > 0


def test_control_characters_do_not_break_the_file(tmp_path):
    docx_out.render("# A\x00\x0c\n\nmerhaba\x1f\n", tmp_path / "x.docx")
    assert texts(tmp_path / "x.docx") == ["A", "merhaba"]


def test_cli_docx_and_theme(tmp_path):
    code = cli.main(["--ilan", str(ROOT / "examples/ilan.md"), "--cv", str(ROOT / "examples/cv.md"), "--evet", "--hizli",
                     "--docx", "--tema", "sade", "--runs", str(tmp_path / "runs"), "--hafiza", str(tmp_path / "mem")])
    assert code == 0
    (run,) = (tmp_path / "runs").iterdir()
    assert any("Yılmaz" in t for t in texts(run / "output" / "cv.docx"))
    assert (run / "output" / "cover_letter.docx").is_file() and not list((run / "output").glob("*.pdf"))
