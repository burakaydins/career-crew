import json

import pytest
from fastapi.testclient import TestClient

from app import tracker
from app.cli import main
from app.providers.mock import MockProvider
from app.web.server import create_app


@pytest.fixture
def board(tmp_path):
    return tracker.Tracker(tmp_path / "memory")


def make_run(runs, name="2026-12-31_1200_x", url="https://example.com/ilan"):
    run = runs / name
    (run / "work").mkdir(parents=True)
    (run / "inputs").mkdir()
    (run / "work" / "state.json").write_text(json.dumps({"state": {"job": {"company": "Örnek A.Ş.", "title": "Python Geliştirici"}}}))
    (run / "inputs" / "ilan.url").write_text(url)
    return run


def test_add_change_and_delete(board):
    first = board.add(company="Örnek", position="Geliştirici")
    second = board.add(position="Analist", note="  referansla  ")
    assert [r["id"] for r in board.all()] == [second, first]
    assert board.all()[0]["note"] == "referansla" and board.all()[1]["status"] == "taslak"
    assert board.set_status(first, "gonderildi") and board.set_note(first, "İK aradı")
    assert board.all()[1]["status"] == "gonderildi" and board.all()[1]["note"] == "İK aradı"
    assert board.delete(first) and not board.delete(first)
    assert not board.set_status(99, "ret")


@pytest.mark.parametrize("values", [{}, {"company": "  "}, {"company": "x", "status": "belki"}, {"company": "x" * 3000}])
def test_bad_entries_are_refused(board, values):
    with pytest.raises(tracker.TrackerError):
        board.add(**values)


def test_from_run_and_no_double_entry(board, tmp_path):
    run = make_run(tmp_path / "runs")
    values = tracker.from_run(run)
    assert values == {"company": "Örnek A.Ş.", "position": "Python Geliştirici", "url": "https://example.com/ilan", "run_dir": run.name}
    board.add(**values)
    with pytest.raises(tracker.TrackerError, match="zaten"):
        board.add(**values)
    with pytest.raises(tracker.TrackerError):
        tracker.from_run(tmp_path / "yok")


def test_command_line(tmp_path, capsys):
    run = make_run(tmp_path / "runs")
    base = ["basvuru", "--hafiza", str(tmp_path / "memory")]
    assert main([*base, "ekle", "--klasor", str(run), "--durum", "gonderildi"]) == 0
    assert main([*base, "ekle", "--sirket", "[/kırık", "--pozisyon", "Analist"]) == 0
    assert main([*base, "listele"]) == 0
    out = capsys.readouterr().out
    assert "Gönderildi" in out and "[/kır" in out
    assert main([*base, "durum", "1", "gorusme"]) == 0
    assert main([*base, "sil", "42"]) == 1
    assert main([*base, "ekle"]) == 2


def test_web(tmp_path):
    runs = tmp_path / "runs"
    run = make_run(runs)
    app = create_app(MockProvider(0.0), runs_dir=runs, memory_dir=tmp_path / "memory")
    client = TestClient(app, base_url="http://127.0.0.1")
    first = client.post("/api/applications", json={"dir": run.name}).json()["id"]
    assert client.post("/api/applications", json={"dir": run.name}).status_code == 400
    assert client.post("/api/applications", json={"dir": ".."}).status_code == 400
    assert client.post("/api/applications", json={}).status_code == 400
    assert client.patch(f"/api/applications/{first}", json={"status": "teklif"}).status_code == 200
    assert client.patch(f"/api/applications/{first}", json={"status": "yok"}).status_code == 400
    assert client.get("/api/applications").json()[0]["status"] == "teklif"
    evil = {"origin": "http://kotu.example"}
    assert client.post("/api/applications", json={"company": "x"}, headers=evil).status_code == 403
    assert client.delete(f"/api/applications/{first}", headers=evil).status_code == 403
    assert client.delete(f"/api/applications/{first}").status_code == 200
    assert client.delete(f"/api/applications/{first}").status_code == 404
