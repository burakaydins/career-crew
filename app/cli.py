"""Terminal interface: `career-crew --ilan ilan.md --cv cv.md --mod mock`."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.prompt import Confirm, Prompt
from rich.table import Table

from app import interview, pool, replay, tracker
from app.markdown import DEFAULT_THEME, THEMES
from app.events import Event, EventBus
from app.fetch import FetchError, fetch_job, is_url
from app.inputs import ACCEPTED, InputError, read_input
from app.memory import DEFAULT_DIR, LessonStore, MemoryError_
from app.orchestrator import Orchestrator, RunFailed, RunPaused, create_run_dir
from app.persist import StateError
from app.providers.base import ProviderError
from app.registry import DEFAULT_LANG, LANGUAGES, Registry
from app.skills import RunState

console = Console(highlight=False)

STATUS = {
    "analyze_job": "ilanı okuyor",
    "tailor_cv": "CV'yi uyarlıyor",
    "verify": "doğruluyor",
    "score": "puanlıyor",
    "write_letter": "ön yazıyı yazıyor",
    "revise_letter": "ön yazıyı düzeltiyor",
    "prepare_interview": "mülakat sorularını hazırlıyor",
    "extract_lessons": "ders adaylarını çıkarıyor",
    "ask_question": "soruyu hazırlıyor",
    "evaluate_answer": "cevabı değerlendiriyor",
}

COLLAPSE_AFTER = 5  # a long list of code findings is shown as the first 3 plus a count
EXIT_PAUSED = 75  # EX_TEMPFAIL: not an error, run again later with --devam


MODES = ["mock", "claude-code", "api", "openai", "gemini", "ollama"]
GEMINI_NOTICE = ("Gemini'nin ücretsiz katmanında gönderdiğiniz içerik Google tarafından ürün geliştirmede kullanılabilir "
                 "ve insanlarca incelenebilir. CV kişisel veridir: https://ai.google.dev/gemini-api/terms")


def add_provider_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--mod", default="mock", choices=MODES, help="Model sağlayıcısı (varsayılan: mock)")
    p.add_argument("--model", help="openai, gemini, ollama modlarında model adı (ya da CAREER_CREW_MODEL)")
    p.add_argument("--base-url", help="openai, gemini, ollama modlarında başka bir sunucu adresi; anahtar CAREER_CREW_API_KEY")


def provider_options(args: argparse.Namespace) -> dict:
    """Only what was given: the other modes take no options."""
    return {k: v for k, v in (("model", args.model), ("base_url", args.base_url)) if v}


def provider_flags(args: argparse.Namespace) -> str:
    """The provider options again, for the command that resumes a run."""
    flags = f"--mod {args.mod}"
    if args.model:
        flags += f" --model {args.model}"
    if args.base_url:
        flags += f" --base-url {args.base_url}"
    return flags


def make_provider(mode: str, mock_delay: float, model: str | None = None, base_url: str | None = None):
    if mode in ("openai", "gemini", "ollama"):
        from app.providers.openai_compat import OpenAICompatProvider
        if mode == "gemini" and not base_url:
            console.print(f"[yellow]{GEMINI_NOTICE}[/]")
        return OpenAICompatProvider(mode, model, base_url)
    if model or base_url:
        raise ProviderError("--model ve --base-url yalnızca openai, gemini ve ollama modlarında kullanılır")
    if mode == "mock":
        from app.providers.mock import MockProvider
        return MockProvider(delay=mock_delay)
    if mode == "claude-code":
        from app.providers.claude_code import ClaudeCodeProvider
        return ClaudeCodeProvider()
    from app.providers.api import ApiProvider
    return ApiProvider()


class Renderer:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry

    def name(self, agent: str | None) -> str:
        if agent == "code":
            return "[bold white]🧮 Kod kontrolü[/]"
        card = self.registry.cards.get(agent or "")
        return f"[bold {card.color}]{card.displayName}[/]" if card else str(agent)

    def plain_name(self, agent: str | None) -> str:
        card = self.registry.cards.get(agent or "")
        return card.displayName if card else str(agent)

    def __call__(self, e: Event) -> None:
        d = e.data
        match e.type:
            case "run_started":
                console.rule(f"[bold]career-crew[/] · mod: {d['provider']}")
                console.print(f"[dim]Çalıştırma klasörü: {d['run_dir']}[/]")
            case "run_resumed":
                console.rule(f"[bold]career-crew[/] · devam · mod: {d['provider']}")
                console.print(f"[dim]{d['skipped']} adım zaten tamamdı, atlanıyor. Klasör: {d['run_dir']}[/]")
            case "run_paused":
                console.print(f"{self.name(e.agent)}: [yellow]limit doldu, süreç duraklatıldı[/]")
            case "pdf":
                console.print(f"{self.name('code')}: PDF hazır: {', '.join(d['files'])}")
            case "docx":
                console.print(f"{self.name('code')}: DOCX hazır: {', '.join(d['files'])}")
            case "lessons_proposed":
                pass  # shown after the run, together with the question
            case "loop_iteration":
                console.rule(f"[dim]CV turu {d['iteration']}/{d['max']}[/]", style="dim")
            case "task_started":
                console.print(f"[dim]… {self.plain_name(e.agent)} {STATUS.get(d['skill'], 'çalışıyor')}[/]")
            case "agent_message":
                console.print(f"{self.name(e.agent)}: {d['text']}")
            case "job_fetched":
                saved = f" Okunan metin: {d['path']}" if d.get("path") else ""
                console.print(f"🌐 İlan sayfadan okundu ({len(d['text'].split())} kelime).{saved}", markup=False)
            case "checks":
                errs = d["errors"]
                head = "Sorun yok." if not errs else f"{len(errs)} sorun:"
                console.print(f"{self.name('code')}: {head} ATS %{d['ats_before']} → %{d['ats_after']}")
                if detail := d.get("ats_detail"):  # absent in runs recorded before weighting
                    console.print(f"   [dim]{detail}[/]")
                shown = errs if len(errs) <= COLLAPSE_AFTER else errs[:3]
                for msg in shown:
                    console.print(f"   [red]✗[/] {msg}")
                if len(shown) < len(errs):
                    console.print(f"   [dim]… ve {len(errs) - len(shown)} sorun daha (tamamı events.jsonl içinde, düzeltmesi CV Yazarı'nda)[/]")
                for msg in d["warnings"][:COLLAPSE_AFTER]:
                    console.print(f"   [yellow]![/] {msg}")
                if len(d["warnings"]) > COLLAPSE_AFTER:
                    console.print(f"   [dim]… ve {len(d['warnings']) - COLLAPSE_AFTER} uyarı daha[/]")
            case "doc_checks":
                label = {"letter": "Ön yazı", "interview": "Mülakat notu"}[d["doc"]]
                head = f"{len(d['errors'])} sorun" if d["errors"] else "sorun yok"
                console.print(f"{self.name('code')}: {label}: {head}.")
                for msg in d["errors"][:COLLAPSE_AFTER]:
                    console.print(f"   [red]✗[/] {msg}")
                for msg in d["warnings"][:COLLAPSE_AFTER]:
                    console.print(f"   [yellow]![/] {msg}")
                hidden = max(0, len(d["errors"]) - COLLAPSE_AFTER) + max(0, len(d["warnings"]) - COLLAPSE_AFTER)
                if hidden:
                    console.print(f"   [dim]… ve {hidden} bulgu daha (tamamı raporda)[/]")
            case "warning":
                console.print(f"[yellow]⚠️  {d['text']}[/]")
            case "task_failed":
                console.print(f"{self.name(e.agent)}: [red]hata: {d['error']}[/]")
            case "loop_done":
                if d["converged"]:
                    console.print(f"[green]✓ CV {d['iteration']}. turda hedefe ulaştı.[/]")
            case "run_finished":
                console.rule("[bold green]Bitti[/]")
                console.print(f"📦 Çıktılar: {d['output']}")
                out = Path(d["output"])
                for f in sorted(p.name for p in out.iterdir()) if out.is_dir() else []:
                    console.print(f"   • {f}")
                console.print("[dim]Yapay zekâ çıktıları hatalı olabilir. Başvurmadan önce her şeyi kendiniz kontrol edin.[/]")


def show_job(job: dict) -> None:
    t = Table(show_header=False, box=None, padding=(0, 1))
    t.add_row("[bold]Pozisyon[/]", job.get("title", ""))
    t.add_row("[bold]Şirket[/]", job.get("company", ""))
    t.add_row("[bold]Seviye[/]", job.get("level", ""))
    t.add_row("[bold]Zorunlu[/]", ", ".join(job.get("required_skills", [])))
    t.add_row("[bold]Tercih[/]", ", ".join(job.get("preferred_skills", [])))
    t.add_row("[bold]Anahtar kelimeler[/]", ", ".join(job.get("keywords", [])))
    t.add_row("[bold]Kişisel beceriler[/]", ", ".join(job.get("soft_skills", [])))
    t.add_row("[bold]Eğitim[/]", ", ".join(job.get("education", [])))
    console.print(t)


def make_ask(auto_yes: bool):
    def ask(gate: str, state: RunState) -> str | None:
        show_job(state.job)
        if state.master:
            console.print(escape(pool.select(state.cv_text, state.job).summary()))
        if auto_yes or not sys.stdin.isatty():
            console.print("[dim]🙋 İlan okuması otomatik onaylandı.[/]")
            return None
        if Confirm.ask("🙋 İlan doğru okundu mu?", default=True):
            return None
        return Prompt.ask("Neyi düzeltelim?")
    return ask


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="career-crew", description="Çok ajanlı iş başvurusu asistanı.")
    p.add_argument("--ilan", help="İş ilanı: dosya (.md, .txt, .pdf, .docx, .png, .jpg) ya da http(s) adresi")
    p.add_argument("--cv", type=Path, help="CV (.md, .txt, .pdf, .docx, .png, .jpg)")
    p.add_argument("--master", action="store_true",
                   help="CV bir havuz: tüm geçmişin; ilana uyan maddeler yazardan önce kodla seçilir")
    p.add_argument("--devam", type=Path, metavar="KLASÖR", help="Duraklayan ya da yarıda kalan çalıştırmayı sürdür (runs/...)")
    p.add_argument("--pdf", action="store_true", help="CV ve ön yazıyı PDF olarak da üret")
    p.add_argument("--docx", action="store_true", help="CV ve ön yazıyı Word (DOCX) olarak da üret")
    p.add_argument("--tema", default=DEFAULT_THEME, choices=THEMES, help="PDF ve DOCX görünümü (varsayılan: klasik)")
    p.add_argument("--hafiza", type=Path, default=DEFAULT_DIR, help="Derslerin tutulduğu klasör (varsayılan: memory/)")
    add_provider_options(p)
    p.add_argument("--dil", default=DEFAULT_LANG, choices=LANGUAGES, help="Ajan promptlarının dili (varsayılan: tr)")
    p.add_argument("--runs", default=Path("runs"), type=Path, help="Çalıştırma klasörlerinin yeri (varsayılan: runs/)")
    p.add_argument("--evet", action="store_true", help="İlan okuma onayını sorma")
    p.add_argument("--hizli", action="store_true", help="mock modunda bekleme yapma")
    args = p.parse_args(argv)
    if not args.devam and not (args.ilan and args.cv):
        p.error("--ilan ve --cv gerekli (ya da duraklayan bir çalıştırma için --devam KLASÖR)")
    return args


def parse_web_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="career-crew web", description="Yerel web arayüzü (yalnızca 127.0.0.1).")
    p.add_argument("--port", type=int, default=8765, help="Port (varsayılan: 8765)")
    add_provider_options(p)
    p.add_argument("--dil", default=DEFAULT_LANG, choices=LANGUAGES, help="Varsayılan prompt dili (arayüzden değiştirilebilir)")
    p.add_argument("--runs", default=Path("runs"), type=Path, help="Çalıştırma klasörlerinin yeri (varsayılan: runs/)")
    p.add_argument("--hizli", action="store_true", help="mock modunda bekleme yapma")
    p.add_argument("--hafiza", type=Path, default=DEFAULT_DIR, help="Derslerin tutulduğu klasör (varsayılan: memory/)")
    p.add_argument("--acma", action="store_true", help="Tarayıcıyı kendiliğinden açma")
    return p.parse_args(argv)


def web_main(argv: list[str]) -> int:
    args = parse_web_args(argv)
    try:
        provider = make_provider(args.mod, 0.0 if args.hizli else 0.6, **provider_options(args))
    except ProviderError as e:
        console.print(f"[red]{e}[/]")
        return 2
    from app.web.server import serve

    try:
        serve(provider, args.runs, args.mod, args.dil, args.port, open_browser=not args.acma, memory_dir=args.hafiza)
    except OSError as e:
        console.print(f"[red]{e}[/]")
        return 2
    except KeyboardInterrupt:
        pass
    return 0


AGENT_LABEL = {"cv_writer": "CV Yazarı", "letter_writer": "Mektup Yazarı", "interviewer": "Mülakatçı"}


def review_lessons(state: RunState, store: LessonStore) -> None:
    """Asks about each lesson candidate. Never saves without an answer: --evet does not apply,
    and without a terminal nothing is saved."""
    for r in state.lesson_rejected:
        console.print(f"[dim]Ders adayı elendi ({r['reason']}): {r['text']}[/]")
    if not state.lesson_candidates:
        return
    if not sys.stdin.isatty():
        console.print("[dim]Ders adayları var ama onay için etkileşimli terminal gerekiyor, hiçbiri kaydedilmedi. "
                      f"Adaylar: {state.work / 'lesson_candidates.json'}[/]")
        return
    console.rule("[bold]Hafıza[/]", style="dim")
    console.print("[dim]Kabul ettiğiniz dersler sonraki çalıştırmalarda ilgili ajana eklenir. Yalnızca bu bilgisayarda saklanır.[/]")
    for c in state.lesson_candidates:
        if Confirm.ask(f"{AGENT_LABEL.get(c['agent'], c['agent'])}: \"{c['text']}\" kaydedilsin mi?", default=False):
            try:
                lesson = store.add(c["agent"], c["text"])
                console.print(f"[green]Kaydedildi[/] (id: {lesson.id})")
            except ValueError as e:
                console.print(f"[yellow]Kaydedilemedi: {e}[/]")


def lessons_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="career-crew ders", description="Kayıtlı dersleri yönet.")
    p.add_argument("--hafiza", type=Path, default=DEFAULT_DIR, help="Derslerin tutulduğu klasör (varsayılan: memory/)")
    sub = p.add_subparsers(dest="komut", required=True)
    sub.add_parser("listele", help="Kayıtlı dersleri listele")
    rm = sub.add_parser("sil", help="Bir dersi sil")
    rm.add_argument("id")
    args = p.parse_args(argv)
    store = LessonStore(args.hafiza)
    try:
        if args.komut == "listele":
            lessons = store.all()
            if not lessons:
                console.print("Kayıtlı ders yok.")
            for l in lessons:
                console.print(f"[bold]{l.id}[/]  {AGENT_LABEL.get(l.agent, l.agent)}: {l.text}  [dim]({l.created})[/]")
            return 0
        if store.delete(args.id):
            console.print("Silindi.")
            return 0
        console.print(f"[red]Böyle bir ders yok: {args.id}[/]")
        return 1
    except MemoryError_ as e:
        console.print(f"[red]{e}[/]")
        return 2


def applications_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="career-crew basvuru", description="Başvuru takip listesi (yalnızca bu bilgisayarda).")
    p.add_argument("--hafiza", type=Path, default=DEFAULT_DIR, help="Listenin tutulduğu klasör (varsayılan: memory/)")
    sub = p.add_subparsers(dest="komut", required=True)
    sub.add_parser("listele", help="Başvuruları listele")
    add = sub.add_parser("ekle", help="Listeye başvuru ekle")
    add.add_argument("--klasor", type=Path, help="Şirket, pozisyon ve bağlantıyı bu çalıştırmadan al (runs/...)")
    add.add_argument("--sirket", default="")
    add.add_argument("--pozisyon", default="")
    add.add_argument("--baglanti", default="")
    add.add_argument("--not", dest="note", default="")
    add.add_argument("--durum", default="taslak", choices=tracker.STATUSES)
    status = sub.add_parser("durum", help="Durumu değiştir")
    status.add_argument("id", type=int)
    status.add_argument("durum", choices=tracker.STATUSES)
    note = sub.add_parser("not", help="Notu değiştir")
    note.add_argument("id", type=int)
    note.add_argument("metin")
    rm = sub.add_parser("sil", help="Listeden sil")
    rm.add_argument("id", type=int)
    args = p.parse_args(argv)
    board = tracker.Tracker(args.hafiza)
    try:
        if args.komut == "listele":
            rows = board.all()
            if not rows:
                console.print("Listede başvuru yok.")
                return 0
            table = Table("No", "Şirket", "Pozisyon", "Durum", "Tarih", "Not")
            for r in rows:
                table.add_row(str(r["id"]), *(escape(x) for x in (
                    r["company"], r["position"], tracker.LABELS.get(r["status"], r["status"]), r["date"], r["note"])))
            console.print(table)
            return 0
        if args.komut == "ekle":
            values = tracker.from_run(args.klasor) if args.klasor else {}
            typed = {"company": args.sirket, "position": args.pozisyon, "url": args.baglanti, "note": args.note}
            values.update({k: v for k, v in typed.items() if v})  # what was typed wins over the run
            console.print(f"Eklendi (no: {board.add(**values, status=args.durum)})")
            return 0
        if args.komut == "durum":
            found = board.set_status(args.id, args.durum)
        elif args.komut == "not":
            found = board.set_note(args.id, args.metin)
        else:
            found = board.delete(args.id)
        if not found:
            console.print(f"[red]Listede bu numara yok: {args.id}[/]")
            return 1
        console.print("Tamam.")
        return 0
    except tracker.TrackerError as e:
        console.print(f"[red]{escape(str(e))}[/]")
        return 2


def replay_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="career-crew replay", description="Bitmiş bir çalıştırmayı terminalde yeniden oynat.")
    p.add_argument("klasor", type=Path, metavar="KLASÖR", help="Çalıştırma klasörü (runs/...)")
    p.add_argument("--hiz", type=float, default=1.0, help="Hız çarpanı, örn. 2 iki kat hızlı (varsayılan: 1)")
    p.add_argument("--aninda", action="store_true", help="Beklemeden hepsini hemen göster")
    args = p.parse_args(argv)
    if args.hiz <= 0:
        console.print("[red]--hiz sıfırdan büyük olmalı[/]")
        return 2
    try:
        events = replay.load_events(args.klasor)
        renderer = Renderer(Registry(lang=replay.run_language(args.klasor)))
        for _ in replay.play(events, renderer, args.hiz, args.aninda):
            pass
    except (replay.ReplayError, FileNotFoundError) as e:
        console.print(f"[red]{e}[/]")
        return 2
    except KeyboardInterrupt:
        console.print("\n[yellow]Oynatma durduruldu.[/]")
        return 130
    return 0


def read_answer(ask_line) -> tuple[str, bool]:
    """One answer over several lines, closed by an empty line. Returns (answer, quit): an empty
    answer skips the question, quit means the user wrote /bitir. `ask_line(first)` reads a line."""
    lines: list[str] = []
    while True:
        try:
            line = ask_line(not lines)
        except EOFError:
            if lines:
                return "\n".join(lines), True
            raise
        if line.strip().lower() == "/bitir":
            return "\n".join(lines), True
        if not line.strip():
            return "\n".join(lines), False
        lines.append(line.rstrip())


class InterviewRenderer(Renderer):
    """Same renderer as a normal run, plus the mock-interview events."""

    def __call__(self, e: Event) -> None:
        d = e.data
        match e.type:
            case "interview_started":
                console.rule(f"[bold]Deneme mülakatı[/] · {d['total']} soru · {d['title']}")
                console.print("[dim]Cevabını bir ya da birkaç satır yaz, boş satırla gönder. Soruyu geçmek için doğrudan Enter'a bas, bitirmek için /bitir yaz.[/]")
            case "interview_question":
                console.print(f"[dim]Soru {d['n']}/{d['total']}[/]")
            case "interview_evaluation":
                color = {"strong": "green", "ok": "yellow", "weak": "red"}[d["verdict"]]
                console.print(f"   [{color}]● {interview.LABELS['tr']['v'][d['verdict']]}[/]")
                for f in d["flags"]:
                    console.print(f"   [red]✗ CV'de yok:[/] {f['claim']}" + (f" [dim]({f['why']})[/]" if f["why"] else ""))
                for c in d["code_flags"]:
                    console.print(f"   [yellow]! {c}[/]")
                if d["framing"]:
                    console.print(f"   [green]Dürüst çerçeve:[/] {d['framing']}")
            case "interview_finished":
                console.rule("[bold green]Mülakat bitti[/]")
            case "interview_report":
                console.print(f"📝 Geri bildirim: {d['path']}")
            case _:
                super().__call__(e)


def interview_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="career-crew mulakat", description="Bitmiş bir çalıştırmanın CV'sine göre deneme mülakatı yap.")
    p.add_argument("klasor", type=Path, metavar="KLASÖR", help="Çalıştırma klasörü (runs/...)")
    add_provider_options(p)
    p.add_argument("--soru", type=int, default=interview.DEFAULT_COUNT, help=f"Soru sayısı (varsayılan: {interview.DEFAULT_COUNT}, en fazla {interview.MAX_COUNT})")
    p.add_argument("--betik", action="store_true", help="mock modunda hazır cevapları kullan (demo ve test için)")
    args = p.parse_args(argv)
    if args.soru < 1:
        console.print("[red]--soru en az 1 olmalı[/]")
        return 2
    scripted = args.mod == "mock" and (args.betik or not sys.stdin.isatty())
    if not scripted and not sys.stdin.isatty():
        console.print("[red]Etkileşimli bir terminal gerekli: cevapları sen yazacaksın.[/]")
        return 2
    try:
        provider = make_provider(args.mod, 0.0, **provider_options(args))
    except ProviderError as e:
        console.print(f"[red]{e}[/]")
        return 2
    bus = EventBus()
    try:
        session = interview.open_session(args.klasor, provider, bus, args.soru)
    except (interview.InterviewError, FileNotFoundError) as e:
        console.print(f"[red]{e}[/]")
        return 2
    bus.subscribe(InterviewRenderer(session.orch.registry))

    finished = False

    def get_answer(n: int, question: str) -> str | None:
        if scripted:
            from app.providers.mock import MOCK_ANSWERS
            text = MOCK_ANSWERS[(n - 1) % len(MOCK_ANSWERS)]
            console.print(f"[bold]Sen:[/] {escape(text)}")
            return text
        nonlocal finished
        if finished:
            return None
        answer, finished = read_answer(
            lambda first: Prompt.ask("[bold]Sen[/]" if first else "[dim]  …[/]", default="", show_default=False))
        return None if finished and not answer else answer  # text written before /bitir still counts

    try:
        path = interview.run(session, get_answer)
    except RunPaused as e:
        console.print(f"[yellow]Limit doldu, mülakat durdu ({e}). Cevapladıkların kaydedildi.[/]")
        return EXIT_PAUSED
    except RunFailed as e:
        console.print(f"[red]Mülakat durdu: {e}[/]")
        return 1
    except (KeyboardInterrupt, EOFError):
        console.print("\n[yellow]İptal edildi.[/]")
        return 130
    if path is None:
        console.print("Hiç soru cevaplanmadı, geri bildirim yazılmadı.")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "mulakat":
        return interview_main(argv[1:])
    if argv and argv[0] == "replay":
        return replay_main(argv[1:])
    if argv and argv[0] == "web":
        return web_main(argv[1:])
    if argv and argv[0] == "ders":
        return lessons_main(argv[1:])
    if argv and argv[0] == "basvuru":
        return applications_main(argv[1:])
    args = parse_args(argv)
    try:
        provider = make_provider(args.mod, 0.0 if args.hizli else 0.6, **provider_options(args))
    except ProviderError as e:
        console.print(f"[red]{e}[/]")
        return 2

    store = LessonStore(args.hafiza)
    try:
        store.all()  # fail early on a damaged lessons file
    except MemoryError_ as e:
        console.print(f"[red]{e}[/]")
        return 2

    bus = EventBus()
    if args.devam:
        if not args.devam.is_dir():
            console.print(f"[red]Klasör bulunamadı: {args.devam}[/]")
            return 2
        try:
            orch = Orchestrator.resume(args.devam, provider, make_ask(args.evet), bus, memory=store, pdf=args.pdf,
                                      docx=args.docx, theme=args.tema)
        except StateError as e:
            console.print(f"[red]{e}[/]")
            return 2
        bus.subscribe(Renderer(orch.registry))
        run_dir = args.devam
    else:
        texts = {}
        job_url = args.ilan.strip() if is_url(args.ilan) else None
        if job_url:
            try:
                texts["ilan"] = fetch_job(job_url)
            except FetchError as e:
                console.print(f"[red]{e}[/]")
                return 2
            tmp = tempfile.TemporaryDirectory(prefix="career-crew-")
            args.ilan = Path(tmp.name) / "ilan.url"
            args.ilan.write_text(job_url + "\n", encoding="utf-8")
        else:
            args.ilan = Path(args.ilan)
        for name, f in (("ilan", args.ilan), ("cv", args.cv)):
            if name in texts:
                continue
            if not f.is_file():
                console.print(f"[red]Dosya bulunamadı: {f}[/]")
                return 2
            if f.suffix.lower() not in ACCEPTED:
                console.print(f"[red]Desteklenmeyen dosya türü: {f.name} (desteklenenler: {', '.join(ACCEPTED)})[/]")
                return 2
            try:
                texts[name] = read_input(f, provider, name)
            except InputError as e:
                console.print(f"[red]{e}[/]")
                return 2

        registry = Registry(lang=args.dil)
        bus.subscribe(Renderer(registry))
        run_dir = create_run_dir(args.runs, args.ilan, args.cv)
        # Keep the extracted text next to the originals: it is what the agents and checks saw.
        for name, f in (("ilan", args.ilan), ("cv", args.cv)):
            if f.suffix.lower() not in (".md", ".txt"):
                (run_dir / "inputs" / f"{name}_metin.md").write_text(texts[name], encoding="utf-8")
        orch = Orchestrator(
            provider=provider,
            run_dir=run_dir,
            job_text=texts["ilan"],
            cv_text=texts["cv"],
            ask=make_ask(args.evet),
            bus=bus,
            registry=registry,
            memory=store,
            pdf=args.pdf,
            docx=args.docx,
            theme=args.tema,
            master=args.master,
        )
        if job_url:
            bus.publish("job_fetched", None, url=job_url, text=texts["ilan"], path=str(run_dir / "inputs" / "ilan_metin.md"))
    try:
        state = orch.run()
    except RunPaused as e:
        console.print(f"[yellow]Limit doldu, süreç duraklatıldı ({e}).[/]")
        console.print("Durum kaydedildi. Limit yenilenince şu komutla kaldığı yerden devam edin:")
        console.print(f"  career-crew --devam {run_dir} {provider_flags(args)}")
        return EXIT_PAUSED
    except RunFailed as e:
        console.print(f"[red]Süreç durdu: {e}[/]")
        console.print(f"[dim]Kayıt: {run_dir / 'events.jsonl'}. Adımlar kayıtlı, şunu deneyebilirsiniz: career-crew --devam {run_dir} {provider_flags(args)}[/]")
        return 1
    except KeyboardInterrupt:
        console.print("\n[yellow]İptal edildi.[/]")
        console.print(f"[dim]Kaldığı yerden devam için: career-crew --devam {run_dir} {provider_flags(args)}[/]")
        return 130
    review_lessons(state, store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
