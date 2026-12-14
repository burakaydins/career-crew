"""Warnings for text that reads as machine-written."""

import pytest

from app import skills
from app.checks import run_all, style
from app.checks.documents import check_letter
from app.providers import mock
from conftest import ROOT

CV = (ROOT / "examples/cv.md").read_text(encoding="utf-8")


def messages(text, original=CV, **kw):
    return [i.message for i in style.check(original, text, **kw)]


@pytest.mark.parametrize("text, expected", [
    ("Python ile çalıştım — özellikle Django ile.", "Uzun tire"),
    ("Büyük bir heyecanla başvuruyorum.", "büyük bir heyecan"),
    ("Dinamik ekibinizde yer almak isterim.", "dinamik bir ekip"),
    ("Ekibinize katma değerli işler sunarım.", "katma değer"),
    ("I am passionate about leveraging Python.", "leverage"),
    ("Spearheaded the reporting work.", "spearheaded"),
    ("Sadece kod yazmıyorum, değil yalnız bu. Sadece geliştirici değil, aynı zamanda test yazarıyım.", "sadece X değil"),
    ("Yalnızca servis yazmak değil, belgelemek de işim.", "sadece X değil"),
    ("I am not only a developer but also a tester.", "not only X"),
])
def test_traces_are_warnings(text, expected):
    issues = style.check(CV, text)
    assert any(expected in i.message for i in issues)
    assert {i.severity for i in issues} == {"warning"}


@pytest.mark.parametrize("text", [
    "Django ile sipariş takip uygulaması geliştirdim.",
    "Docker deneyimim yok. Sadece Git ve Linux biliyorum, değil mi?",
    "2021 – 2022 arasında stajyerdim.",
    mock.LETTER,
])
def test_plain_text_is_quiet(text):
    assert messages(text, prose=True) == []


def test_what_the_candidate_already_wrote_is_not_flagged():
    own = "Dinamik bir ekipte çalıştım — sadece kod değil, aynı zamanda test yazdım."
    assert messages(own, original=own) == []


def test_three_sentences_with_the_same_opening_only_matter_in_prose():
    text = "Ayrıca test yazdım. Ayrıca rapor hazırladım. Ayrıca belge yazdım."
    assert messages(text, prose=True) == ["Art arda 3 cümle 'ayrica' ile başlıyor."]
    assert messages(text) == []


def test_cv_and_letter_checks_include_style_and_the_writers_see_it():
    text = "Büyük bir heyecanla başvuruyorum."
    report = run_all(CV, CV + "\n" + text, [], mock.JOB)
    assert [i.severity for i in report.issues if i.check == "style"] == ["warning"]
    assert [i.check for i in check_letter(CV, text, mock.JOB)] == ["style"]
    state = skills.RunState(job_text="", cv_text=CV, run_dir=ROOT, checks=report)
    assert any("kalıp bir ifade" in x for x in skills.feedback_for_writer(state))
