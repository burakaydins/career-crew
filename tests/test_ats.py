"""Weighted ATS score, its breakdown and the job title line."""

from app import persist, report, skills
from app.checks import ats, leakage, run_all
from app.providers import mock
from conftest import ROOT

CV = (ROOT / "examples/cv.md").read_text(encoding="utf-8")
JOB = {"title": "Backend Developer (Python)", "required_skills": ["Python", "Docker"],
       "preferred_skills": ["AWS"], "keywords": ["pytest", "python"]}


def test_required_skills_weigh_three_times_a_keyword():
    score, matched, missing = ats.score(CV, JOB)
    assert (matched, missing) == (["Python", "pytest"], ["Docker", "AWS"])
    assert score == round(100 * (3 + 1) / (3 + 3 + 2 + 1), 1)  # "python" again is not counted twice


def test_breakdown_and_title():
    assert [(g["group"], g["matched"], g["total"]) for g in ats.breakdown(CV, JOB)] == [
        ("Zorunlu", 1, 2), ("Tercih", 0, 1), ("Anahtar kelime", 1, 1)]
    assert ats.title_match(CV, JOB) is False
    assert ats.title_match("Backend Developer olarak çalıştım.", JOB) is True
    assert ats.title_match(CV, {}) is None
    assert ats.summary(ats.breakdown(CV, JOB), False) == "Zorunlu 1/2, Tercih 0/1, Anahtar kelime 1/1, unvan yok"


def test_report_shows_the_groups():
    state = skills.RunState(job_text="", cv_text=CV, run_dir=ROOT, job=mock.JOB, cv=CV,
                            checks=run_all(CV, CV, [], mock.JOB))
    text = report.build(state)
    assert "| Zorunlu | 3 |" in text and "**İlan unvanı CV'de:**" in text


def test_checks_survive_saving_and_old_state_still_loads():
    checks = run_all(CV, CV, [], JOB)
    saved = persist._checks_to(checks)
    assert persist._checks_from(saved) == checks
    del saved["ats_groups"], saved["title_match"]
    old = persist._checks_from(saved)
    assert old.ats_groups == [] and old.title_match is None


def test_sql_work_named_with_the_database_counts():
    job = {"required_skills": ["SQL sorgu optimizasyonu"]}
    assert ats.score(CV, job)[0] == 100.0
    assert leakage.check(CV, "SQL sorgu optimizasyonu yaptım.", job) == []
    apart = "Beceriler: PostgreSQL\n- MongoDB üzerinde sorgu optimizasyonu yaptım."
    assert ats.score(apart, job)[0] == 0.0 and leakage.check(apart, "SQL sorgu optimizasyonu", job)


def test_sentences_copied_from_the_posting_are_not_scored():
    job = {"required_skills": ["Python", "Ability to quickly learn and unlearn new things every day"]}
    pct, matched, missing = ats.score("Python developer", job)
    assert (pct, matched, missing) == (100.0, ["Python"], [])


def test_fit_lists_categories_and_leaves_out_what_the_posting_does_not_ask():
    job = {"title": "Android Intern", "required_skills": ["Python", "Docker"], "soft_skills": ["communication"],
           "education": ["Software Engineering", "Mathematics"]}
    rows = {r["label"]: r for r in ats.fit("Python developer\nSoftware Engineering student", job)}
    assert list(rows) == ["Teknik beceriler", "Unvan", "Eğitim koşulu", "Kişisel beceriler"]
    assert (rows["Teknik beceriler"]["value"], rows["Teknik beceriler"]["note"]) == ("1/2", "CV'de yok: Docker")
    assert rows["Eğitim koşulu"]["ok"] is True
    assert {r["label"]: r for r in ats.fit("Law student", job)}["Eğitim koşulu"]["ok"] is None


def test_health_reads_the_cv_itself():
    rows = {r["label"]: r for r in ats.health("a@b.com\n+90 544 111 22 33\n## EDUCATION\n## PROJECTS\n- 98 tests\n## SKILLS\nx")}
    assert [rows[k]["ok"] for k in ("E-posta", "Telefon", "Bölüm başlıkları", "Sayıyla anlatılan madde")] == [True] * 4
    assert rows["Uzunluk"]["ok"] is None


def test_a_soft_skill_the_original_lacks_is_still_leakage():
    issues = leakage.check("Python developer", "Python developer with leadership", {"soft_skills": ["leadership"]})
    assert [i.severity for i in issues] == ["error"]
