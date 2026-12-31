"""Code checks on the cover letter and the interview notes."""

import datetime as dt
import json

import pytest

from app import persist
from app.checks.documents import check_interview, check_letter, claims_nothing
from app.orchestrator import Orchestrator, RunPaused, create_run_dir
from app.providers import mock
from app.providers.base import AgentResult, RateLimited
from conftest import ROOT

ILAN = (ROOT / "examples/ilan.md").read_text(encoding="utf-8")
CV = (ROOT / "examples/cv.md").read_text(encoding="utf-8")
JOB = mock.JOB
FABRICATED = mock.LETTER.replace("Görüşme fırsatı", "Docker ile 5 yıl çalıştım ve ekibin lideri oldum. Görüşme fırsatı")


def errors(issues):
    return [i for i in issues if i.severity == "error"]


def test_mock_letter_and_interview_have_no_errors_or_figures():
    assert errors(check_letter(CV, mock.LETTER, JOB)) == []
    assert check_interview(CV, ILAN, mock.INTERVIEW) == []


def test_fabricated_letter_is_caught():
    assert {i.check for i in errors(check_letter(CV, FABRICATED, JOB))} == {"leakage", "dates", "titles"}


@pytest.mark.parametrize("sentence", [
    "Docker ile henüz profesyonel bir deneyimim yok.",
    "Docker kullanmadım.",
    "Docker ile üretim ortamında çalışmadım.",
    "Kubernetes öğrenmek istiyorum.",
    "İlandaki mikroservis sorumluluğu ilgimi çekiyor.",
    "I have no experience with Docker yet.",
    "I would like to learn Kubernetes.",
    "İlanınızda mikroservis mimarisinde çalışacak, kod incelemesine katılacak bir geliştirici arandığını okudum.",
    "İlanda Docker istendiğini gördüm.",
    "Projelerimde Docker kullanmadım.",
    "İlandaki Docker konusunu işimde kullanmayı öğrenmek istiyorum.",
    "İlanda Docker yer alıyor, bu konu ilgimi çekiyor.",
])
def test_admitted_gaps_are_only_warnings(sentence):
    issues = check_letter(CV, sentence, JOB)
    assert errors(issues) == [] and issues


@pytest.mark.parametrize("sentence", [
    "Docker ile servisler geliştirdim.",
    "Docker konusunda uzmanım ve daha fazlasını öğrenmek istiyorum.",
    "Docker bilgimle ekibinize katkı vermek istiyorum.",
    "İlandaki Docker işlerini daha önce yaptım.",
    "Şüphe yok ki Docker konusunda deneyimliyim.",
    "I have built services with Docker and want to learn more.",
    "İlandaki becerilerden Docker günlük işimin içinde yer alıyor.",
    "İlanda aradığınız Docker becerisine sahibim.",
    "İlandaki Docker, her gün kullandığım bir araç.",
    "İlanınızdaki Docker gereksinimlerinin tamamı bu işin içinde.",
    "İlandaki Docker kısmını okudum, ben de Docker ile servis geliştirdim.",
    "Docker from your posting is part of my daily work.",
    "Kubernetes deneyimim yok ama Docker ile üretim ortamı kurdum.",
])
def test_claims_are_not_excused(sentence):
    assert errors(check_letter(CV, sentence, JOB))


def test_claim_next_to_an_admission_is_not_excused():
    assert not claims_nothing("Docker deneyimim yok, Python ile 3 yıl çalıştım.")


def test_greeting_date_company_and_applied_position_are_not_claims():
    job = {**JOB, "title": "Senior Backend Developer (Python)", "company": "Hayali 360 Teknoloji"}
    letter = ("4 Aralık 2026\n\nSayın İşe Alım Müdürü,\n\n"
              "Hayali 360 Teknoloji'deki Senior Backend Developer pozisyonu için başvuruyorum.\n")
    assert errors(check_letter(CV, letter, job)) == []
    assert errors(check_letter(CV, "Senior Backend Developer olarak çalıştım.", job))


def test_unknown_technology_in_a_letter_is_a_warning():
    issues = check_letter(CV, "GraphQL ile servis yazdım.", JOB)
    assert [i.severity for i in issues] == ["warning"] and "GraphQL" in issues[0].message


def test_new_figures_in_interview_notes_are_warnings():
    issues = check_interview(CV, ILAN, "## 1. Soru?\n- İpucu: raporlama süresini %70 azalttığını anlat.\n")
    assert issues and not errors(issues) and any("70" in i.message for i in issues)


def test_slashed_posting_term_is_reported_once():
    messages = [i.message for i in check_letter(CV, "Kubernetes ve CI/CD araçlarıyla çalışmadım.", JOB)]
    assert [m for m in messages if "'CI" in m or "'CD" in m] == [m for m in messages if "'CI/CD'" in m]
    assert any("'CI'" in i.message for i in check_letter(CV, "CI kurulumunu biliyorum.", JOB))


@pytest.mark.parametrize("line", [
    "- Tarihlere göre (2021'den bu yana) yaklaşık 4-5 yıl, süreyi tutarlı anlat.",
    "- Dates suggest roughly 4 to 5 years.",
])
def test_length_counted_from_the_cv_dates_is_not_a_new_figure(line):
    assert check_interview(CV, ILAN, line, today=dt.date(2026, 12, 4)) == []


def test_length_beyond_the_cv_dates_is_still_flagged_in_good_turkish():
    messages = [i.message for i in check_interview(CV, ILAN, "- 8 yıl de. Süreyi %70 azalttım de.",
                                                   today=dt.date(2026, 12, 4))]
    assert any("'8 yıl'" in m and "CV ve ilan ile" in m for m in messages)
    assert "Mülakat notunda: '70' rakamı CV'de ve ilanda yok." in messages


@pytest.mark.parametrize("answer", [
    "Monolitik Django uygulamalarıyla deneyimim var.",
    "Konteyner kavramlarını ve temel kullanımı anlıyorum, ancak deneyimim yok.",
    "Testlerimi yerelde yazıp çalıştırıyorum.",
    "Git üzerinden pull request açma pratiğim var.",
    "Şu an Dockerfile yazımını öğreniyorum.",
    "I have been reading about containers.",
])
def test_claims_in_a_suggested_answer_are_warnings(answer):
    for notes in (f'- **Dürüst cevap:** "{answer}"', f"- **Dürüst cevap:** {answer}"):
        found = [i for i in check_interview(CV, ILAN, notes) if i.check == "claims"]
        assert len(found) == 1 and found[0].severity == "warning"


@pytest.mark.parametrize("notes", [
    '**Dürüst cevap:** "Docker ile çalışmadım. Öğrenmeyi planlıyorum."',
    '**Dürüst cevap:** "Kubernetes kullanmadım, önce Docker ile başlayacağım. [Varsa denemenizi ekleyin]"',
    '**Dürüst cevap:** "Docker ile üretim ortamında çalışmadım; okunabilirliği önemsiyorum."',
    '**Honest answer:** "I have no experience with Docker. I plan to learn it."',
    '- **Cevap ipucu:** "PostgreSQL veritabanında sorgu optimizasyonu çalışmalarında yer aldım." cümlesine dayanın.',
    '- **Neden sorulabilir:** İlanda "SQL sorgu optimizasyonu" zorunlu; sorular "Nasıl ölçtün ve ne yaptın?" olabilir.',
])
def test_gaps_plans_and_quotes_of_the_cv_are_not_claims(notes):
    assert [i for i in check_interview(CV, ILAN, notes) if i.check == "claims"] == []


class Letters(mock.MockProvider):
    """Writes the given letters in turn: first for write_letter, then for revise_letter."""

    def __init__(self, first, revised=mock.LETTER, limit_on_revise=False):
        super().__init__()
        self.letters = {"write_letter": first, "revise_letter": revised}
        self.limit, self.calls, self.prompts = limit_on_revise, [], {}

    def run(self, request):
        if request.skill == "revise_letter" and self.limit:
            self.limit = False
            raise RateLimited("kullanım limiti doldu")
        self.calls.append(request.skill)
        self.prompts[request.skill] = request.user_prompt
        if request.skill in self.letters:
            return AgentResult(message="Ön yazı hazır.", files={"cover_letter.md": self.letters[request.skill]})
        return super().run(request)


def run(tmp_path, provider):
    run_dir = create_run_dir(tmp_path / "runs", ROOT / "examples/ilan.md", ROOT / "examples/cv.md")
    return run_dir, Orchestrator(provider, run_dir, ILAN, CV, ask=lambda g, s: None)


def events(run_dir):
    return [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]


def test_clean_letter_is_not_revised(tmp_path):
    provider = Letters(mock.LETTER)
    run_dir, orch = run(tmp_path, provider)
    orch.run()
    assert "revise_letter" not in provider.calls
    assert [e["data"]["doc"] for e in events(run_dir) if e["type"] == "doc_checks"] == ["letter", "interview"]


def test_fabricated_letter_gets_one_revision_with_the_findings(tmp_path):
    provider = Letters(FABRICATED)
    run_dir, orch = run(tmp_path, provider)
    state = orch.run()
    assert provider.calls.count("revise_letter") == 1
    assert "sızıntı" in provider.prompts["revise_letter"]
    assert "5 yıl çalıştım" not in (run_dir / "output/cover_letter.md").read_text()
    assert not [i for i in state.doc_issues["letter"] if i["severity"] == "error"]
    assert "5 yıl çalıştım" in (run_dir / "work/cover_letter_v1.md").read_text()


def test_errors_left_after_the_revision_are_reported(tmp_path):
    provider = Letters(FABRICATED, revised=FABRICATED)
    run_dir, orch = run(tmp_path, provider)
    orch.run()
    assert provider.calls.count("revise_letter") == 1
    assert "## Ön Yazı Kontrolü" in (run_dir / "output/report.md").read_text()
    assert any("düzeltmeden sonra" in e["data"].get("text", "") for e in events(run_dir) if e["type"] == "warning")


def test_worse_revision_is_discarded(tmp_path):
    worse = FABRICATED + "\nKubernetes ve AWS kümelerini %90 hızlandırdım.\n"
    run_dir, orch = run(tmp_path, Letters(FABRICATED, revised=worse))
    orch.run()
    assert (run_dir / "output/cover_letter.md").read_text() == FABRICATED.strip() + "\n"


def test_limit_during_the_revision_resumes_with_the_revision(tmp_path):
    run_dir, orch = run(tmp_path, Letters(FABRICATED, limit_on_revise=True))
    with pytest.raises(RunPaused):
        orch.run()
    second = Letters(FABRICATED)
    Orchestrator.resume(run_dir, second, ask=lambda g, s: None).run()
    assert second.calls[0] == "revise_letter" and "write_letter" not in second.calls
    assert persist.read(run_dir)["state"]["doc_issues"]["interview"] == []


def test_state_from_an_earlier_version_still_loads(tmp_path):
    run_dir, orch = run(tmp_path, Letters(mock.LETTER))
    orch.run()
    data = persist.read(run_dir)
    del data["state"]["doc_issues"]
    assert persist.restore(run_dir, data)[0].doc_issues == {}


def test_interview_dates_and_question_numbers_are_not_new_figures():
    from app.checks.documents import check_interview

    notes = "Today is 2026-12-31. Use the example from question 7. 3. soru da benzer."
    assert not [i for i in check_interview("Python developer", "Python", notes) if i.check == "numbers"]
