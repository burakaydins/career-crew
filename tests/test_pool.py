import time

from app import cli, pool
from app.checks import run_all, scope
from conftest import ROOT

MASTER = """# Deniz Yılmaz

## Deneyim

### Yazılım Geliştirici, Örnek Lojistik (2022 - Günümüz)
- Ofis taşınmasını koordine ettim.
- Django ile sipariş takip uygulaması geliştirdim.
- Toplantı notlarını tuttum.
- PostgreSQL sorgularını hızlandırdım.
- Yeni gelenlere masa ayarladım.
- Python ile raporları otomatikleştirdim.
- Kahve siparişlerini yönettim.

### Stajyer Geliştirici, Deneme Yazılım (2021 - 2022)
- Flask ile envanter uygulamasının bakımını yaptım.

## Beceriler
- Python, Django

## Projeler
### Bütçe uygulaması
- Django ile yazdım.
### Blog
- Statik site.
### Oyun
- Lua ile küçük bir oyun.
### Bot
- Python ile sohbet botu.
"""
JOB = {"required_skills": ["Python", "Django", "PostgreSQL"], "preferred_skills": [], "keywords": []}
LOGISTICS, INTERN = "### Yazılım Geliştirici, Örnek Lojistik (2022 - Günümüz)", "### Stajyer Geliştirici, Deneme Yazılım (2021 - 2022)"


def test_selection_keeps_relevant_bullets_in_order_and_every_job():
    chosen = pool.select(MASTER, JOB)
    assert chosen.text == pool.select(MASTER, JOB).text
    for wanted in (LOGISTICS, INTERN, "Flask ile envanter", "Django ile sipariş", "PostgreSQL sorgularını", "- Python, Django"):
        assert wanted in chosen.text
    assert "Kahve siparişlerini" not in chosen.text and chosen.text.count("\n- ") < MASTER.count("\n- ")
    assert chosen.text.index("Django ile sipariş") < chosen.text.index("PostgreSQL sorgularını")
    assert "### Bütçe uygulaması" in chosen.text and "### Bot" in chosen.text and "### Oyun" not in chosen.text
    assert "Oyun" in chosen.dropped and "Havuzdan" in chosen.summary()


def test_a_short_cv_is_left_whole():
    cv = (ROOT / "examples/cv.md").read_text(encoding="utf-8")
    chosen = pool.select(cv, JOB)
    assert chosen.text.strip() == cv.strip() and not chosen.dropped and chosen.kept == chosen.total


def test_moving_an_achievement_to_another_job_is_caught():
    moved = f"## Deneyim\n{INTERN}\n- Django ile sipariş takip uygulaması geliştirdim.\n"
    (issue,) = scope.check(MASTER, moved, [])
    assert issue.severity == "error" and "Örnek Lojistik" in issue.message
    reworded = f"## Deneyim\n{INTERN}\n- Sipariş takibi için uygulama geliştirdim.\n"
    claims = [{"claim": "Sipariş takibi için uygulama geliştirdim.", "evidence": "Django ile sipariş takip uygulaması geliştirdim."}]
    assert scope.check(MASTER, reworded, claims)
    assert any(i.check == "scope" for i in run_all(MASTER, moved, [], JOB).errors)


def test_honest_bullets_pass():
    new = (f"## Deneyim\n{LOGISTICS}\n- PostgreSQL tarafında sorgu hızlandırdım.\n"
           "### Deneme Yazılım, Stajyer Geliştirici\n- Flask ile envanter uygulamasının bakımını yaptım.\n")
    claims = [{"claim": "PostgreSQL tarafında sorgu hızlandırdım.", "evidence": "PostgreSQL sorgularını hızlandırdım."}]
    assert scope.check(MASTER, new, claims) == []
    # evidence from outside any job (a skills line) is not "another job"
    skills = [{"claim": "PostgreSQL tarafında sorgu hızlandırdım.", "evidence": "Python, Django, PostgreSQL"}]
    assert scope.check(MASTER, new, skills) == []


def test_cli_master_shows_the_selection_and_saves_it(tmp_path, capsys):
    code = cli.main(["--ilan", str(ROOT / "examples/ilan.md"), "--cv", str(ROOT / "examples/cv.md"), "--master", "--evet",
                     "--hizli", "--runs", str(tmp_path / "runs"), "--hafiza", str(tmp_path / "mem")])
    assert code == 0 and "Havuzdan" in capsys.readouterr().out
    (run,) = (tmp_path / "runs").iterdir()
    assert (run / "work" / "pool_selection.md").is_file()


def test_web_run_with_pool_and_word(tmp_path):
    from fastapi.testclient import TestClient

    from app.providers.mock import MockProvider
    from app.web.server import create_app

    app = create_app(MockProvider(0.0), runs_dir=tmp_path / "runs")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        form = {"ilan_text": (ROOT / "examples/ilan.md").read_text(encoding="utf-8"),
                "cv_text": (ROOT / "examples/cv.md").read_text(encoding="utf-8"),
                "auto_yes": "1", "master": "1", "docx": "1", "theme": "yok-boyle-tema",
                # every field the page can send, so the form limit cannot silently cut it off
                "lang": "tr", "pdf": "0", "ilan_url": ""}
        run_id = client.post("/api/runs", data=form).json()["id"]
        for _ in range(200):
            if client.get(f"/api/runs/{run_id}").json().get("finished"):
                break
            time.sleep(0.05)
        names = [f["name"] for f in client.get(f"/api/runs/{run_id}/files").json()]
    assert {"cv.docx", "cover_letter.docx", "pool_selection.md"} <= set(names)
