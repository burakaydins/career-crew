"""Builds output/report.md from run state. Plain code, no LLM."""

from __future__ import annotations

from app.checks import ats
from app.checks.leakage import SKILLS_HEADING, skills_items
from app.checks.stem import has_term
from app.checks.text import normalize
from app.skills import RunState


def _outside_skills(cv: str) -> list[str]:
    out, inside = [], False
    for line in cv.splitlines():
        if line.startswith("#"):
            inside = bool(SKILLS_HEADING.match("## " + normalize(line.lstrip("#"))))
        elif not inside and line.strip().startswith("- "):
            out.append(line.strip())
    return out


def changes(original: str, new: str) -> tuple[list[str], list[str]]:
    a, b = _outside_skills(original), _outside_skills(new)
    # Set difference, not a line diff: a bullet that only moved is not a change.
    added = [x for x in b if normalize(x) not in {normalize(y) for y in a}]
    removed = [x for x in a if normalize(x) not in {normalize(y) for y in b}]
    # Skills are compared item by item: regrouping the same skills is not a change.
    old_skills, new_skills = skills_items(original), skills_items(new)
    added += [f"- Beceri: {x}" for x in dict.fromkeys(new_skills) if not has_term(original, x)]
    removed += [f"- Beceri: {x}" for x in dict.fromkeys(old_skills) if not has_term(new, x)]
    return added, removed


def build(s: RunState) -> str:
    job, checks = s.job, s.checks
    best = s.best or {}
    lines = [f"# Başvuru Raporu: {job.get('title', '')}", ""]
    if job.get("company"):
        lines += [f"**Şirket:** {job['company']}", ""]
    if s.plateau:
        lines += ["> ⚠️ Puan hedefin (80) altında kaldı ve iki temiz turda artmadı, döngü erken durduruldu. "
                  "Kalan eksikler orijinal CV'de yok. Bu deneyimler gerçekten varsa orijinal CV'ye ekleyip yeniden çalıştırın.", ""]
    elif not s.converged:
        lines += ["> ⚠️ Döngü hedefe ulaşmadı (uydurma yok + puan ≥ 80). En iyi sürüm kullanıldı. "
                  "Göndermeden önce aşağıdaki sorunları kendiniz düzeltin.", ""]

    lines += ["## Skorlar", "",
              "| | Değer |", "|---|---|",
              f"| İşveren puanı | {best.get('score', 0)} / 100 |",
              f"| ATS (önce) | %{checks.ats_before if checks else 0} |",
              f"| ATS (sonra) | %{checks.ats_after if checks else 0} |",
              f"| Doğrulayıcı | {'Onay' if best.get('decision') == 'approve' else 'Ret'} |",
              f"| Tur sayısı | {len(s.rounds)} |", ""]

    lines += ["## Turlar", "", "| Tur | Kod hatası | Doğrulayıcı | Puan |", "|---|---|---|---|"]
    for r in s.rounds:
        decision = "Onay" if r["decision"] == "approve" else "Ret"
        lines.append(f"| {r['iteration']} | {r['errors']} | {decision} | {r['score']} |")
    lines.append("")

    if checks:
        lines += ["## ATS Anahtar Kelimeleri", ""]
        if checks.ats_groups:
            lines += ["| Grup | Ağırlık | CV'de geçen |", "|---|---|---|"]
            lines += [f"| {g['group']} | {g['weight']} | {g['matched']} / {g['total']} |" for g in checks.ats_groups]
            lines.append("")
        if checks.title_match is not None:
            lines += [f"**İlan unvanı CV'de:** {'geçiyor' if checks.title_match else 'geçmiyor'} (skora dahil değil)", ""]
        lines += [f"**Geçenler:** {', '.join(checks.matched_keywords) or '-'}", "",
                  f"**Eksikler:** {', '.join(checks.missing_keywords) or '-'}", "",
                  "Eksik kelimeler CV'nize eklenmedi, çünkü orijinal CV'de karşılıkları yok.", ""]
        if checks.issues:
            lines += ["## Açık Sorunlar", ""]
            lines += [f"- **{i.check}** ({i.severity}): {i.message}" for i in checks.issues]
            lines.append("")

    for heading, rows in (("İlan Uyumu", ats.fit(s.cv, job)), ("CV Sağlığı", ats.health(s.cv))):
        if rows:
            lines += [f"## {heading}", "", "| Başlık | Durum | Not |", "|---|---|---|"]
            mark = {True: "✓", False: "–", None: "?"}
            lines += [f"| {r['label']} | {mark[r['ok']]} {r['value']} | {r['note'].replace('|', '/')} |" for r in rows]
            lines.append("")

    if s.missing:
        lines += ["## İşe Alım Müdürünün Eksikleri", ""] + [f"- {m}" for m in s.missing] + [""]

    for doc, heading in (("letter", "Ön Yazı Kontrolü"), ("interview", "Mülakat Notu Kontrolü")):
        if found := s.doc_issues.get(doc):
            lines += [f"## {heading}", ""]
            lines += [f"- **{i['check']}** ({i['severity']}): {i['message']}" for i in found] + [""]

    added, removed = changes(s.cv_text, s.cv)
    lines += ["## Değişiklikler", ""]
    lines += [f"- ➕ {x[2:]}" for x in added] + [f"- ➖ {x[2:]}" for x in removed]
    if not added and not removed:
        lines.append("- Maddelerde değişiklik yok, yalnızca sıralama ve bölümler.")
    lines += ["", "---", "", "Yapay zekâ çıktıları hatalı olabilir. Başvurmadan önce her şeyi kendiniz kontrol edin.", ""]
    return "\n".join(lines)
