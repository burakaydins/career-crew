"""Stock phrases that make a CV or letter read as machine-written.

Each entry is (what the user is shown, pattern). Patterns run on normalize()d text, so they
are lowercase without diacritics; a trailing [a-z]* lets Turkish suffixes through.
"""

from __future__ import annotations

import re


def _p(pattern: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z])(?:{pattern})(?![a-z])")


TR = [
    ("büyük bir heyecanla", _p(r"buyuk bir heyecan[a-z]*")),
    ("heyecan duyuyorum", _p(r"heyecan duy[a-z]*")),
    ("tutkuyla", _p(r"tutkuyla|tutkuluyum")),
    ("dinamik bir ekip", _p(r"dinamik (?:bir )?(?:ekip|ekib|takim)[a-z]*")),
    ("katma değer", _p(r"katma deger[a-z]*")),
    ("sonuç odaklı", _p(r"sonuc odakli[a-z]*")),
    ("takım oyuncusu", _p(r"takim oyuncu[a-z]*")),
    ("fark yaratmak", _p(r"fark yarat[a-z]*")),
    ("mükemmel uyum", _p(r"mukemmel (?:bir )?uyum[a-z]*")),
    ("biçilmiş kaftan", _p(r"bicilmis kaftan[a-z]*")),
    ("sinerji", _p(r"sinerji[a-z]*")),
]

EN = [
    ("thrilled", _p(r"thrilled")),
    ("excited to apply", _p(r"excited to (?:apply|join)")),
    ("passionate about", _p(r"passionate about")),
    ("dynamic team", _p(r"dynamic team")),
    ("leverage", _p(r"leverag(?:e|es|ed|ing)")),
    ("delve", _p(r"delv(?:e|es|ed|ing)")),
    ("spearheaded", _p(r"spearhead(?:s|ed|ing)?")),
    ("synergy", _p(r"synerg(?:y|ies|istic)")),
    ("cutting-edge", _p(r"cutting[ -]edge")),
    ("fast-paced environment", _p(r"fast[ -]paced environment")),
    ("proven track record", _p(r"proven track record")),
    ("results-driven", _p(r"results?[ -](?:driven|oriented)")),
    ("team player", _p(r"team player")),
    ("perfect fit", _p(r"perfect fit")),
    ("I am writing to express", _p(r"i am writing to express")),
]

# Sentence shapes rather than phrases; applied sentence by sentence.
FRAMES = [
    ("sadece X değil, aynı zamanda Y",
     _p(r"(?:sadece|yalnizca) .{1,60}? degil.{0,40}? (?:ayni zamanda|de|da)")),
    ("not only X but also Y", _p(r"not (?:only|just) .{1,80}? but")),
]
