"""Turkish suffixes, spelled-out numbers and role words: the fabrications that used to slip through."""

import pytest

from app.checks import ats, dates, leakage, numbers, run_all, titles
from app.checks.spelled import to_digits
from app.checks.stem import find, has_term
from app.checks.text import normalize
from app.providers import mock

ORIGINAL = "## Deneyim\n- Django ile web uygulaması geliştirdim.\n"
JOB = {"required_skills": ["Docker", "mikroservis"]}


def errors(issues):
    return [i for i in issues if i.severity == "error"]


@pytest.mark.parametrize("line", [
    "- Mikroservisler tasarladım.",
    "- Mikroservislerle çalıştım.",
    "- Mikroservisleştirme çalışması yaptım.",
    "- Servisleri Dockerize ettim.",
    "- Servisleri Dockerleştirdim.",
    "- Dockerized services.",
    "- Docker'da servis çalıştırdım.",
])
def test_suffixed_job_terms_are_leakage(line):
    assert errors(leakage.check(ORIGINAL, ORIGINAL + line, JOB))


@pytest.mark.parametrize("text,term", [
    ("javascript", "java"), ("teslim ettim", "test"), ("restoran", "rest"), ("SwiftUI", "Swift"),
    ("scalable", "Scala"), ("PostgreSQL", "Post"), ("gitar", "Git"),
])
def test_other_words_are_not_suffixed_forms(text, term):
    assert find(text, term, derived=True) == []


@pytest.mark.parametrize("form", ["mikroservisler", "mikroservislerde", "mikroservisleri", "mikroservisin",
                                  "mikroservisimiz", "mikroservisteki", "mikroservisle", "microservices"])
def test_inflected_original_counts_as_present(form):
    term = "microservice" if form.startswith("micro") else "mikroservis"
    assert has_term(form, term)


def test_derived_form_in_the_original_does_not_prove_the_term():
    assert not has_term("Dockerize", "Docker")
    # ...but copying that very word stays clean, and the bare term is still leakage.
    original = ORIGINAL + "- Servisleri Dockerize ettim."
    assert leakage.check(original, original, JOB) == []
    assert errors(leakage.check(ORIGINAL + "- Dockerize planı.", ORIGINAL + "- Docker uzmanıyım.", JOB))


def test_inflected_original_allows_the_bare_term():
    original = ORIGINAL + "- Mikroservislerde hata ayıkladım."
    assert leakage.check(original, ORIGINAL + "- Mikroservis hata ayıklama.", JOB) == []


def test_ats_counts_inflected_terms():
    assert ats.score("Mikroservislerle çalıştım.", JOB)[0] == 50.0


@pytest.mark.parametrize("text,expected", [
    ("beş yıllık", "5 yillik"), ("on beş yıl", "15 yil"), ("yirmi kişilik", "20 kisilik"),
    ("bir yıl", "1 yil"), ("iki katına", "2 katina"), ("altı ay", "6 ay"), ("five years", "5 years"),
])
def test_spelled_numbers_become_digits(text, expected):
    assert to_digits(normalize(text)) == expected


@pytest.mark.parametrize("text", ["bir proje", "iki ayrı sistem", "on time delivery", "one of the projects",
                                  "yedi ve sekiz", "yüz yüze görüşme"])
def test_ordinary_words_are_not_numbers(text):
    assert to_digits(normalize(text)) == normalize(text)


@pytest.mark.parametrize("line", ["Beş yıllık deneyimim var.", "I have five years of experience."])
def test_spelled_experience_is_checked(line):
    assert errors(dates.check("3 yıllık deneyim", line))
    assert dates.check("5 yıllık deneyim", line) == []


@pytest.mark.parametrize("line", ["Hızı iki katına çıkardım.", "Süreyi yarıya indirdim.", "Satışı ikiye katladım.",
                                  "Doubled the throughput.", "Üç kişilik ekipte çalıştım."])
def test_spelled_results_are_errors(line):
    assert errors(numbers.check(ORIGINAL, ORIGINAL + line))
    assert numbers.check(ORIGINAL + line, ORIGINAL + line) == []


@pytest.mark.parametrize("line", ["Takım yöneticisi olarak çalıştım.", "Liderliğini üstlendim.",
                                  "Takım liderliği yaptım.", "Müdür yardımcılığı yaptım.", "Kıdemliyim."])
def test_suffixed_titles_are_errors(line):
    assert errors(titles.check(ORIGINAL, ORIGINAL + line))
    assert titles.check(ORIGINAL + line, ORIGINAL + line) == []


def test_derived_title_word_in_original_does_not_pay_for_the_title():
    assert errors(titles.check("Liderlik topluluğu üyesi", "Takım lideri"))


@pytest.mark.parametrize("line", ["- Ekibi yönettim.", "- Led the migration.", "- Projede liderlik ettim."])
def test_leading_verbs_are_warnings(line):
    issues = titles.check(ORIGINAL, ORIGINAL + line)
    assert [i for i in issues if i.severity == "warning" and line.strip() in i.message]
    assert titles.check(ORIGINAL + line, ORIGINAL + line) == []


def test_management_as_a_noun_is_not_a_leading_verb():
    assert titles.check(ORIGINAL, ORIGINAL + "- Veritabanı yönetimi dersi aldım.") == []


def test_example_cv_and_mock_rounds_stay_clean(example_cv):
    assert run_all(example_cv, mock.CV_ROUND_2, mock.CLAIMS_ROUND_2, mock.JOB).issues == []
    for check in (leakage.check(example_cv, example_cv, mock.JOB), numbers.check(example_cv, example_cv),
                  titles.check(example_cv, example_cv), dates.check(example_cv, example_cv)):
        assert check == []


def test_years_claim_without_any_support_in_the_original_is_an_error():
    for line in ("Beş yıllık deneyimim var.", "5 years of experience."):
        assert errors(dates.check(ORIGINAL, ORIGINAL + line))
