"""What a WMATA incident is about, for the app's one-line headline (the owner, 2026-12-24: "make the
options less wordy"). The app writes "Red Line: single tracking, delays" from `lines` and `kinds`,
keeps every sentence in `keep` on the screen in WMATA's own words, and has the whole text behind one
tap. Nothing is reworded here, and nothing is guessed: with no kind sure, the whole text is kept."""

from __future__ import annotations

import re

from . import wmata_live

# The kinds a headline may name, in its order, and the words that say each.
KINDS = (
    ("no_service", re.compile(r"\bno (?:\w+ ){0,3}(?:service|trains?)\b|\bsuspend(?:ed|s)?\b")),
    ("closed", wmata_live.CLOSED_WORDS),
    ("shuttle_buses", re.compile(r"\bshuttle(?: bus(?:es)?|s)\b")),
    ("single_tracking", re.compile(r"\bsingle[- ]track(?:ing|s|ed)?\b")),
    ("delays", re.compile(r"\bdelay(?:s|ed)?\b")),
)
# Over, not yet, or not so: such a sentence names no kind, and is shown as written.
UNSURE = re.compile(
    r"\b(?:beginning|starting|resum\w*|no longer|no delays?|without delays?|not|normal"
    r"|cleared|ended)\b"
    r"|\bservice (?:has been |is )?restored\b"
)
# The trouble is over, in the sentence's own words, not to come ("until service is restored"): what
# the sentences before it say was so then.
OVER = re.compile(
    r"\b(?:resumed|restored|(?:is|are|now) resuming)\b"
    r"|\b(?:service|trains?|operations?)\b[^,;:]*\bnormal(?:ly)?\b"
    r"|\b(?:back|return(?:ed|ing)?) to (?:normal|regular)\b"
)
_NOT_YET = re.compile(r"\b(?:until|will|expected|once|when|before|not|should|may)\b")
# A sentence that may say a station or line is closed or its service cut: always shown.
CUT = re.compile(
    r"\b(?:clos(?:e|ed|es|ures?)|(?<!thru )(?<!through )closing|suspend\w*"
    r"|cancel\w*|only|shuttles?|bypass\w*|skip\w*|offload\w*"
    r"|terminat\w*|short[- ]turn\w*|turn(?:ing)? (?:back|around)"
    r"|replac\w*|unavailable|discontinu\w*"
    r"|no (?:\w+ ){0,3}(?:service|trains?)|not (?:\w+ ){0,2}(?:stop|serv|run|operat)\w*"
    r"|(?:ends?|ending|begins?) at)\b"
)
_LINE = re.compile(
    r"\b(red|orange|silver|blue|yellow|green)\b(?=(?:(?:,|\s+(?:and|&|or)|/|\s+line)*\s*"
    r"(?:red|orange|silver|blue|yellow|green))*\s+(?:lines?|trains?)\b)"
)
# The end of a sentence: a capital after it, so "a.m. to" does not split one, nor "St. Elizabeths".
_SENTENCES = re.compile(r"(?<!\bSt\.)(?<!\bMt\.)(?<=[a-z\d)][.!?;])\s+(?=[A-Z])")


def lines_in(sentence: str) -> set[str]:
    """The Metro lines a sentence names ("Orange and Silver Line trains"), as "Orange Line"."""
    return {f"{m.group(1).capitalize()} Line" for m in _LINE.finditer(sentence.lower())}


def _kinds_of(sentence: str) -> list[str]:
    words = sentence.lower()
    if UNSURE.search(words):
        return []
    # As a closed station is told (`Snapshot.closed`): not open, not to come, not an entrance.
    not_closed = any(
        found.search(words)
        for found in (wmata_live.OPEN_WORDS, wmata_live.FUTURE_WORDS, wmata_live.PART_CLOSED)
    )
    return [k for k, said in KINDS if said.search(words) and not (k == "closed" and not_closed)]


def item(incident: wmata_live.Incident, used: list[str]) -> dict:
    """An incident for a trip on the lines `used`: {"text", "lines", "kinds", "keep"}."""
    sentences = _SENTENCES.split(incident.text)
    kinds: set[str] = set()
    named: set[str] = set()
    keep: list[str] = []
    for sentence in sentences:
        lines = lines_in(sentence)
        ours = {u for u in used if any(wmata_live.same_line(u, line) for line in lines)}
        if lines and not ours:
            continue  # about other lines only: in the whole text, one tap away
        words = sentence.lower()
        over = OVER.search(words)
        if over and not _NOT_YET.search(words, 0, over.end()):
            # Over: no headline of what was, and the whole text, which says so, in view.
            kinds.clear()
            break
        found = _kinds_of(sentence)
        kinds.update(found)
        if found:
            named |= ours
        # One with a kind's word that names no kind is unsure ("Delays have ended"): shown.
        doubt = not found and any(said.search(sentence.lower()) for _, said in KINDS)
        if doubt or CUT.search(sentence.lower()):
            keep.append(sentence)
    on = [u for u in used if any(wmata_live.same_line(u, line) for line in incident.lines)]
    return {
        "text": incident.text,
        "lines": [u for u in used if u in named] or on,
        "kinds": [k for k, _ in KINDS if k in kinds],
        "keep": keep if kinds else [incident.text],
    }
