"""A local list of job applications, in one SQLite file next to the lessons.

It is the user's own bookkeeping: nothing here is sent anywhere and nothing here ever
goes into an agent prompt. Applications are added only when the user asks.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from contextlib import closing
from pathlib import Path

FILE = "applications.db"
STATUSES = ("taslak", "gonderildi", "gorusme", "teklif", "ret")
LABELS = {"taslak": "Taslak", "gonderildi": "Gönderildi", "gorusme": "Görüşme", "teklif": "Teklif", "ret": "Ret"}
FIELDS = ("company", "position", "url", "note", "run_dir")
MAX_LENGTH = 2_000


class TrackerError(RuntimeError):
    pass


class Tracker:
    def __init__(self, directory: Path) -> None:
        self.path = Path(directory) / FILE

    def _query(self, sql: str, args: tuple = ()) -> tuple[list[dict], int]:
        """Runs one statement; returns the rows and the new row id or the number of rows changed."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute(
                    "CREATE TABLE IF NOT EXISTS applications (id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, "
                    "position TEXT NOT NULL, url TEXT NOT NULL, status TEXT NOT NULL, date TEXT NOT NULL, "
                    "note TEXT NOT NULL, run_dir TEXT NOT NULL)")
                cursor = db.execute(sql, args)
                rows = [dict(r) for r in cursor.fetchall()]
                return rows, cursor.lastrowid if sql.startswith("INSERT") else cursor.rowcount
        except (sqlite3.Error, OSError) as e:
            raise TrackerError(f"Başvuru listesi açılamadı ({self.path}): {e}") from e

    def all(self) -> list[dict]:
        return self._query("SELECT * FROM applications ORDER BY id DESC")[0]

    def add(self, *, company: str = "", position: str = "", url: str = "", note: str = "", run_dir: str = "",
            status: str = "taslak") -> int:
        values = {"company": company, "position": position, "url": url, "note": note, "run_dir": run_dir}
        values = {k: _clean(v) for k, v in values.items()}
        if not values["company"] and not values["position"]:
            raise TrackerError("Şirket ya da pozisyon gerekli")
        _check_status(status)
        if values["run_dir"] and self._query("SELECT id FROM applications WHERE run_dir = ?", (values["run_dir"],))[0]:
            raise TrackerError("Bu çalıştırma zaten listede")
        return self._query(
            f"INSERT INTO applications ({', '.join(FIELDS)}, status, date) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*(values[k] for k in FIELDS), status, dt.date.today().isoformat()))[1]

    def set_status(self, app_id: int, status: str) -> bool:
        _check_status(status)
        # The date follows the status: "when did I send it" is the question the list answers.
        return self._query("UPDATE applications SET status = ?, date = ? WHERE id = ?",
                           (status, dt.date.today().isoformat(), app_id))[1] > 0

    def set_note(self, app_id: int, note: str) -> bool:
        return self._query("UPDATE applications SET note = ? WHERE id = ?", (_clean(note), app_id))[1] > 0

    def delete(self, app_id: int) -> bool:
        return self._query("DELETE FROM applications WHERE id = ?", (app_id,))[1] > 0


def _clean(value) -> str:
    text = str(value or "").strip()
    if len(text) > MAX_LENGTH:
        raise TrackerError(f"Metin çok uzun (en fazla {MAX_LENGTH} karakter)")
    return text


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise TrackerError(f"Bilinmeyen durum: {status} (seçenekler: {', '.join(STATUSES)})")


def from_run(run_dir: Path) -> dict:
    """Company, position and posting address of a finished or paused run."""
    try:
        state = json.loads((run_dir / "work" / "state.json").read_text(encoding="utf-8"))
        job = state["state"]["job"]
        url_file = run_dir / "inputs" / "ilan.url"
        return {"company": str(job.get("company") or ""), "position": str(job.get("title") or ""),
                "url": url_file.read_text(encoding="utf-8").strip() if url_file.is_file() else "",
                "run_dir": run_dir.name}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise TrackerError(f"Bu klasörden ilan bilgisi okunamadı: {run_dir}") from e
