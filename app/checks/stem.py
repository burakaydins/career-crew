"""Turkish-aware term matching without a stemming library.

Turkish glues suffixes to the word ("mikroservis" -> "mikroservislerle"), so a whole-word
match misses real mentions. Two strengths, used in opposite directions on purpose:

- inflections only (plural, possessive, case): enough to say "the original CV has this term";
- also derivations ("Docker" -> "Dockerize", "lider" -> "liderlik"): used to look for
  terms that sneaked into the new CV, where catching more is the safe side.

All patterns work on normalize()d text, so diacritics are already folded.
"""

from __future__ import annotations

import re

from app.checks.text import normalize

MIN_STEM = 4  # shorter words ("Go", "API", "Git") would match unrelated words once suffixed

_VOWEL_START = r"(?<![aeiou])"  # Turkish never puts a bare vowel suffix after a vowel
_INFLECTION = re.compile(
    r"(?:e?s)?"  # English plural
    r"|(?:l[ea]r)?"
    rf"(?:[iu]m[iu]z|[iu]n[iu]z|m[iu]z|n[iu]z|s[iu]|{_VOWEL_START}(?:[iu]m|[iu]n|[iu])|m)?"
    rf"(?:n?d[ea]n|t[ea]n|n?d[ea]|t[ea]|n[iu]n|y?l[ea]|y[ae]|n[ae]|y[iu]|n[iu]|{_VOWEL_START}(?:[iu]n|[aeiu]))?"
    r"(?:ki)?(?:d[iu]r|t[iu]r|y[iu]m|y[iu]z|s[iu]n)?"
)
_DERIVATION = re.compile(r"(?:(?:ize|izas|izat|lestir|lastir|les|las|l[iu]k|lig|lug|l[iu]|c[iu])[a-z]*|ed|ing|ings)")


def find(text: str, term: str, *, derived: bool = False) -> list[str]:
    """Every occurrence of `term` in `text`, suffixed forms included, as the normalized word(s) found."""
    t = normalize(term)
    if not t:
        return []
    source = normalize(text)
    last = t.split()[-1]
    suffixable = last.isalpha() and len(last) >= MIN_STEM
    out = []
    for m in re.finditer(rf"(?<![0-9a-z+#]){re.escape(t)}([a-z]*)(?![0-9a-z+#])", source):
        if m.group(1):
            if not suffixable:
                continue
            word = source[: m.end()]  # keep what precedes: the vowel rule looks back at the stem
            start = m.start(1)
            if not _INFLECTION.fullmatch(word, start):
                if not (derived and _DERIVATION.fullmatch(word, start)):
                    continue
        out.append(m.group(0))
    return out


def has_term(text: str, term: str) -> bool:
    return bool(find(text, term))
