"""Code checks for the cover letter and the interview notes.

A letter may name a missing skill honestly ("Docker deneyimim yok", "öğrenmek istiyorum"),
which a CV never does. Sentences that clearly admit a gap, state a wish to learn or point at
the posting, and claim nothing, only produce warnings. Everything else is held to the CV rules.
"""

from __future__ import annotations

import datetime as dt
import re

from app.checks import Issue, dates, leakage, numbers, style, titles
from app.checks.text import normalize

_CLAUSES = re.compile(r"(?<=[.!?;])\s+|\n+|\s+(?=(?:ancak|ama|fakat|but|however)\b)", re.I)

# All patterns below see normalize()d text.
_NEGATION = re.compile(
    r"(?<![a-z])(?:(?:deneyimim|tecrubem|bilgim)(?: henuz)? (?:yok|bulunmuyor|bulunmamaktadir|olmadi)|"
    r"yok|bulunmuyor|bulunmamaktadir|degil|degilim|olmadi|olmadim|[a-z]+m[ae]d[iu]m|"
    r"(?:i )?(?:have|had) no(?: [a-z]+){0,3} experience|(?:i )?(?:have not|haven t|do not have|don t have)(?: [a-z]+)?|"
    r"no(?: [a-z]+){0,2} experience|never|not yet)(?![a-z])")
_REFERENCES = ("ilandaki", "ilaninizdaki", "ilanda", "ilaninizda", "aradiginiz", "your posting", "the posting")
_WISH_OR_REFERENCE = re.compile(
    r"(?<![a-z])(?:ogrenmek|ogrenmeyi|ogreniyorum|istiyorum|isterim|hedefliyorum|planliyorum|"
    r"want to|would like|eager|keen|learn|learning|" + "|".join(_REFERENCES) + r")(?![a-z])")
# Reading the posting is not experience ("... arandığını okudum"), and "üretim" or "eğitim"
# only look like a past-tense verb.
_CLAIM = re.compile(
    r"(?<![a-z])(?!(?:okudum|inceledim|gordum|anladim|uretim|yonetim|egitim|ogretim|denetim|isletim|iletim|tuketim)(?![a-z]))(?:[a-z]+(?:d[iu]m|t[iu]m)|deneyimim[a-z]*|tecrubem[a-z]*|bilgim[a-z]*|uzman[a-z]*|hakimim|deneyimliyim|"
    r"calisiyorum|kullaniyorum|gelistiriyorum|i have|i ve|i built|i used|i worked|i developed|i led|"
    r"my experience|experienced|proficient|expert)(?![a-z])")

# A sentence that only quotes the posting is not excused once it talks about the writer's own work:
# "İlandaki ... becerileri günlük işimin içinde" is a claim.
_OWN_WORK = re.compile(
    r"(?<![a-z])(?:isim(?:in|de|den|le|dir|i)?|(?:islerim|calismalarim|gorevlerim|gorevim|projelerim)[a-z]*|"
    r"gunluk (?:is|calisma|rutin)[a-z]*|(?:kullandig|gelistirdig|calistig|yaptig)im[a-z]*|"
    r"bu (?:isin|islerin) icinde|yapiyorum|yaziyorum|yonetiyorum|uyguluyorum|sahibim|hakim[a-z]*|"
    r"my (?:daily|day to day|work|job|projects)|day to day|every day|i work|i use|i build|i write)(?![a-z])")

_SALUTATION = re.compile(r"^(?:sayin|merhaba|dear)(?![a-z])")
_DATE_LINE = re.compile(r"^(?:[a-z]+ )?(?:\d{1,2}[ ./]+)?(?:[a-z]+|\d{1,2})[ ./,]+(?:19|20)\d\d$")


def claims_nothing(clause: str) -> bool:
    """True for a sentence that admits a gap, wishes to learn or quotes the posting, and claims no experience."""
    text = normalize(clause)
    rest, negations = _NEGATION.subn(" ", text)
    wish_or_reference = _WISH_OR_REFERENCE.findall(text)
    if not negations and not wish_or_reference:
        return False
    if not negations and all(w in _REFERENCES for w in wish_or_reference) and _OWN_WORK.search(text):
        return False
    return not _CLAIM.search(rest)


def _letter_body(letter: str, job: dict) -> str:
    """The letter without what legitimately comes from the posting: greeting, date, company name
    and the job title where it names the position applied for."""
    lines = [line for line in letter.splitlines()
             if not (_SALUTATION.match(normalize(line)) or _DATE_LINE.match(normalize(line)))]
    text = "\n".join(lines)
    if company := str(job.get("company") or "").strip():
        text = re.sub(re.escape(company), " ", text, flags=re.I)
    title = str(job.get("title") or "").strip()
    for name in {title, re.sub(r"\s*\(.*?\)", "", title).strip()} - {""}:
        escaped = re.escape(name)
        # Only next to "pozisyon", "role"...: "Senior Developer olarak çalıştım" stays checked.
        text = re.sub(rf"{escaped}(?=[^.\n]{{0,30}}?(?:pozisyon|ilan|rol|position|role|posting))", " ", text, flags=re.I)
        text = re.sub(rf"(?<=position of ){escaped}|(?<=role of ){escaped}", " ", text, flags=re.I)
    return text


def _rules(original_cv: str, text: str, job: dict) -> list[Issue]:
    return (leakage.check(original_cv, text, job) + dates.check(original_cv, text)
            + numbers.check(original_cv, text) + titles.check(original_cv, text))


def _soften(issue: Issue) -> str:
    """The wording for a finding in a sentence that admits a gap: not an accusation, a thing to reread."""
    if issue.check == "leakage" and issue.severity == "error":
        term = issue.message.split("'")[1]
        return f"'{term}' CV'de yok. Ön yazıda eksik ya da öğrenme hedefi olarak geçiyor, cümleyi bir kontrol edin."
    return f"Eksik ya da öğrenme cümlesinde geçiyor, kontrol edin: {issue.message}"


def check_letter(original_cv: str, letter: str, job: dict) -> list[Issue]:
    body = _letter_body(letter, job)
    claiming, excused = [], []
    for clause in _CLAUSES.split(body):
        (excused if claims_nothing(clause) else claiming).append(clause)
    issues = _rules(original_cv, "\n".join(claiming), job)
    seen = {i.message for i in issues}
    issues += [Issue(i.check, "warning", _soften(i)) for i in _rules(original_cv, "\n".join(excused), job)
               if i.message not in seen]
    known = {t.lower() for t in leakage.job_terms(job)}
    unnamed = body  # "CI/CD" is already reported as the posting's term, not again as "CI" and "CD"
    for term in leakage.job_terms(job):
        if "/" in term:
            unnamed = re.sub(re.escape(term), " ", unnamed, flags=re.I)
    for term in dict.fromkeys(leakage.TECH_TOKEN.findall(unnamed)):
        if term.lower() not in known and not leakage.in_original(term, original_cv):
            issues.append(Issue("leakage", "warning", f"'{term}' orijinal CV'de geçmiyor."))
    return issues + style.check(original_cv, letter, prose=True)


# "4-5 yıl" is one claim of a length of time; the dates check judges its upper end.
_RANGE_START = re.compile(r"(?<![\d.,])\d{1,2}\s*(?:-|–|ila|to)\s*(?=\d{1,2}\+?\s*(?:yıl|yil|years?|yrs))", re.I)


# Suggested answers the candidate may repeat in the interview. Anything said there in the first
# person has to be an admitted gap or a plan; the rest is a claim to verify.
_QUOTED = re.compile(r"[\"“]([^\"“”\n]+)[\"”]")
_ANSWER_LABEL = re.compile(r"(?:d[üu]r[üu]st cevap|honest answer)[^:\n]*:\**\s*(.+)", re.I)
_PLAN = re.compile(
    r"(?<![a-z])(?:planliyorum|istiyorum|isterim|hedefliyorum|ogrenmek|ogrenmeyi|hazirim|planim|"
    r"[a-z]*(?:acag|eceg)(?:im|imi)[a-z]*|[a-z]+(?:abilirim|ebilirim)|plan to|i will|i ll|i d|want to|"
    r"would like|intend to|hope to|going to|eager|keen|ready to)(?![a-z])")
_FIRST_PERSON = re.compile(
    r"(?<![a-z])(?!(?:onemsiyorum|dusunuyorum|inaniyorum|uretim|yonetim|egitim)(?![a-z]))(?:[a-z]+(?:yorum|d[iu]m|t[iu]m|[ae]rim|[iu]rim|[iu]m var)|deneyimim[a-z]*|tecrubem[a-z]*|"
    r"bilgim[a-z]*|hakimim|uzmanim|sahibim|deneyimliyim|i|my)(?![a-z])")


def _answers(notes: str) -> list[str]:
    found = _QUOTED.findall(notes)
    for line in notes.splitlines():
        if (m := _ANSWER_LABEL.search(line)) and not _QUOTED.search(m[1]):
            found.append(m[1])
    return found


def _unbacked_claims(original_cv: str, job_text: str, notes: str) -> list[Issue]:
    sources = (normalize(original_cv), normalize(job_text))
    out = []
    for answer in _answers(notes):
        answer = re.sub(r"\[[^\]]*\]", " ", answer)  # [placeholders] are for the candidate to fill
        for clause in _CLAUSES.split(answer):
            text = normalize(clause)
            if (clause.strip().endswith("?") or len(text.split()) < 3 or not _FIRST_PERSON.search(text)
                    or any(text in source for source in sources)):
                continue
            rest, negations = _NEGATION.subn(" ", text)
            if _PLAN.search(text) or (negations and not _CLAIM.search(rest)):
                continue
            out.append(Issue("claims", "warning", "Önerilen mülakat cevabında CV'de doğrulanmayan bir iddia "
                             f"olabilir, söylemeden önce kontrol edin: '{clause.strip().rstrip('.,;')}'"))
    return list({i.message: i for i in out}.values())


# A calendar date and a pointer to another question are not figures a candidate would claim.
_NOT_CLAIMS = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b(?:question|soru)\s*#?\d+\b|\b\d+\.\s*soru", re.I)


def check_interview(original_cv: str, job_text: str, notes: str, today: dt.date | None = None) -> list[Issue]:
    """Warnings only: interview notes talk about the posting's terms by design. Figures that
    neither the CV nor the posting contains are what a candidate must not repeat."""
    text = re.sub(r"(?m)^\s*(?:#+\s*|[-*]\s*)?\d+[.)]\s+", "", notes)  # question numbering
    text = re.sub(r"\b[A-Za-z]\s?\+\s?\d+", " ", text)  # "N+1" is a name
    text = _RANGE_START.sub("", text)
    text = _NOT_CLAIMS.sub(" ", text)
    source = f"{original_cv}\n{job_text}"
    # Notes may count the years from the CV's date ranges, even when the CV's summary says less.
    found = dates.check(source, text, today, supported=dates.experience_span(original_cv, today))
    return [Issue(i.check, "warning", f"Mülakat notunda: {_for_both(i.message)}")
            for i in found + numbers.check(source, text)] + _unbacked_claims(original_cv, job_text, notes)


def _for_both(message: str) -> str:
    """A CV rule's wording, for a finding measured against the CV and the posting together."""
    return (message.replace("orijinal CV'de", "CV'de ve ilanda").replace("Orijinal CV'de", "CV'de ve ilanda")
            .replace("orijinal CV", "CV ve ilan"))
