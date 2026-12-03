"""Numbers written as words ("beş yıl", "iki katına", "three years") become digits,
so the date and number rules see them. Only before a unit word: "bir" and "on" alone
are far too common to mean a figure. Input is normalize()d text."""

from __future__ import annotations

import re

_TR_ONES = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_TR_TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80,
            "doksan": 90}
_TR_BIG = {"yuz": 100, "bin": 1000}
_TR_UNIT = (r"(?:yil(?:lik|ligi|dir|dan|da|i|a)?|ay(?:lik|dir|dan|da)?|hafta(?:lik|da|dir)?|gun(?:luk|de|dur)?|"
            r"saat(?:lik|te|e)?|kat(?:i|a|ina|ini|indan|lik)?|misli(?:ne)?|kisi(?:lik|den|ye)?|proje(?:de|ye|nin)?|"
            r"musteri(?:ye|nin)?|kullanici(?:ya)?)(?![a-z])")

_EN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
       "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100}
_EN_UNIT = r"(?:years?|months?|weeks?|days?|hours?|times|people|persons?|engineers?|projects?|clients?|users?)(?![a-z])"


def _alt(words) -> str:
    return "|".join(words)


_TR = re.compile(rf"(?<![0-9a-z])(?:(?P<tens>{_alt(_TR_TENS)})(?: (?P<after>{_alt(_TR_ONES)}))?|"
                 rf"(?P<one>{_alt(_TR_ONES)}|{_alt(_TR_BIG)})) (?={_TR_UNIT})")
_ENGLISH = re.compile(rf"(?<![0-9a-z])(?P<word>{_alt(_EN)})[ -](?={_EN_UNIT})")


def _tr(m: re.Match) -> str:
    if m["tens"]:
        return f"{_TR_TENS[m['tens']] + _TR_ONES.get(m['after'], 0)} "
    if m["one"] == "bir" and not m.string.startswith("yil", m.end()):
        return m.group(0)  # "bir proje" is just "a project"
    return f"{(_TR_ONES | _TR_BIG)[m['one']]} "


def _en(m: re.Match) -> str:
    if m["word"] == "one" and not m.string.startswith("year", m.end()):
        return m.group(0)
    return f"{_EN[m['word']]} "


def to_digits(normalized: str) -> str:
    return _ENGLISH.sub(_en, _TR.sub(_tr, normalized))
