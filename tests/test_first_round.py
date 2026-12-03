"""Noise of the first CV round: bullets the original proves by itself need no claim, and
nothing that adds to the original gets through that door."""

import pytest

from app.checks import coverage, evidence, run_all
from app.providers import mock

ORIGINAL = """## Deneyim
- Django ile sipariş uygulaması geliştirdim.

## Eğitim
- Örnek Üniversitesi, Bilgisayar Mühendisliği (2017 - 2021)

## Beceriler
Swift, SwiftUI, UIKit, Git, Xcode

## Diller
- Türkçe, İngilizce
"""


def cv(*lines, heading="Beceriler"):
    return f"## {heading}\n" + "\n".join(lines) + "\n"


@pytest.mark.parametrize("new", [
    cv("- Örnek Üniversitesi, Bilgisayar Mühendisliği (2017 - 2021)", heading="Eğitim"),
    cv("- Django ile sipariş uygulaması geliştirdim.", heading="Deneyim"),
    cv("- **iOS:** Swift, SwiftUI, UIKit", "- **Araçlar:** Git, Xcode"),
    cv("- Diller: Türkçe, İngilizce", heading="Diller"),
])
def test_self_evident_bullets_need_no_claim(new):
    assert coverage.check(new, [], ORIGINAL) == []
    assert evidence.check(ORIGINAL, [], new) == []


def test_short_quote_for_a_self_evident_bullet_is_ignored():
    new = cv("- Diller: Türkçe, İngilizce", heading="Diller")
    claims = [{"claim": "Diller: Türkçe, İngilizce", "evidence": "Türkçe, İngilizce"}]
    assert evidence.check(ORIGINAL, claims, new) == []


@pytest.mark.parametrize("new", [
    cv("- iOS: Swift, Kotlin"),                                  # an item the original lacks
    cv("- İleri düzey: Swift, UIKit"),                           # a level added in the label
    cv("- Expert in: Swift, UIKit"),
    cv("- Swift (ileri), UIKit"),                                # a level added to an item
    cv("- Swift ile büyük ölçekli sistemler kurdum"),            # a sentence under Skills
    cv("- Swift, UIKit", heading="Deneyim"),                     # regrouping only counts in lists
    cv("- Django ile sipariş uygulaması geliştirdim ve yönettim.", heading="Deneyim"),
])
def test_additions_still_need_a_claim(new):
    assert coverage.check(new, [], ORIGINAL)
    assert evidence.check(ORIGINAL, [], new)


def test_a_claim_that_extends_a_proven_line_is_still_judged():
    new = cv("- Django ile sipariş uygulaması geliştirdim.", heading="Deneyim")
    claims = [{"claim": "Django ile sipariş uygulaması geliştirdim ve yönettim.", "evidence": "Django ekibi"}]
    assert evidence.check(ORIGINAL, claims, new)


def test_mock_first_round_still_fails_on_its_fabrications(example_cv):
    report = run_all(example_cv, mock.CV_ROUND_1, mock.CLAIMS_ROUND_1, mock.JOB)
    assert {i.check for i in report.errors} == {"evidence", "leakage", "dates", "numbers"}
    assert len(report.errors) == 5
