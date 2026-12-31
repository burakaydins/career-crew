import pytest
from fpdf import FPDF

from app.inputs import read_document
from app.pdf import FONTS, render
from app.providers.mock import CV_ROUND_2

LEFT = ["Beceriler", "Python ve Django", "PostgreSQL", "REST API", "Git", "Linux", "Diller", "Türkçe, İngilizce"]
RIGHT = ["Deneyim", "Geliştirici, Örnek Lojistik şirketinde", "Sipariş takip uygulamasını geliştirdim ve sürdürdüm",
         "REST API uç noktaları yazıp belgelendirdim", "PostgreSQL sorgularını hızlandırma işinde yer aldım",
         "Haftalık raporları Python ile otomatikleştirdim", "Eğitim", "Bilgisayar Mühendisliği, Örnek Üniversitesi"]


def page(draw):
    pdf = FPDF(format="A4")
    pdf.add_font("D", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_page()
    pdf.set_font("D", "", 9)
    draw(pdf)
    return pdf


def test_two_columns_are_read_one_after_the_other(tmp_path):
    def draw(pdf):
        pdf.text(15, 18, "Deniz Yılmaz, İstanbul")  # a header above both columns
        for i, (left, right) in enumerate(zip(LEFT, RIGHT)):  # drawn row by row, as many templates do
            pdf.text(15, 30 + 9 * i, left)  # the sidebar has its own line spacing
            pdf.text(75, 30 + 7 * i, right)
    page(draw).output(str(tmp_path / "cv.pdf"))
    text = read_document(tmp_path / "cv.pdf")
    plain = [l.lstrip("# ") for l in text.splitlines() if l.strip()]
    assert plain == ["Deniz Yılmaz, İstanbul", *LEFT, *RIGHT]


@pytest.mark.parametrize("date_x, job_x", [(160, 15), (15, 50)])
def test_dates_in_their_own_column_stay_with_their_job(tmp_path, date_x, job_x):
    jobs = [f"Geliştirici olarak {n}. şirkette uzun süre çalıştım" for n in range(1, 9)]

    def draw(pdf):
        for i, job in enumerate(jobs):
            pdf.text(job_x, 30 + 14 * i, job)
            pdf.text(date_x, 30 + 14 * i, f"20{10 + i} - 20{11 + i}")
            pdf.text(job_x, 37 + 14 * i, "Bu işte küçük bir ekiple birlikte çalıştım")
    page(draw).output(str(tmp_path / "cv.pdf"))
    lines = read_document(tmp_path / "cv.pdf").splitlines()
    assert all(any(job in line and f"20{11 + i}" in line for line in lines) for i, job in enumerate(jobs))


def test_a_one_column_cv_reads_as_before(tmp_path):
    from pypdf import PdfReader

    from app.columns import two_columns

    render(CV_ROUND_2, tmp_path / "cv.pdf")
    assert all(two_columns(p) is None for p in PdfReader(tmp_path / "cv.pdf").pages)
