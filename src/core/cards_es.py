"""The road and junction cards in Spanish (the owner, 2026-12-31).

`segment_info` and `junction_facts` compare, cut and join their own English words, and read
others back from what the rebuild stored, so a card is made in English, as ever, and its
finished answer is worded here: every label, value and note is looked up in
`routemaker.lang_es_plan` whole, else clause by clause ("Unpaved, rough", "Source: ...").
A text is worded wholly or not at all. One that is not (a rater's own note above all) stays
English and is marked so (`lang`, `detail_lang`, `narrative_lang`), for a screen reader's
voice; a source is mostly an agency's name and is not marked. The way's
name and an unnamed way's title stay as the API's own keys: the app words those
(frontend/src/lib/roadInfo.ts `titleWords`).
"""

from __future__ import annotations

import re
from functools import lru_cache

from routemaker import lang, unnamed
from routemaker.lang_es_plan import ES_PLAN

# A figure, a speed or width with its metric, or a web address: taken out of a phrase before
# it is looked up ("{a} each way") and put back after.
_FIGURE = re.compile(
    r"https?://[^\s)]+[^\s).,]|\w+=\w+"
    r"|\d[\d.]* mph \(\d+ km/h\)|[\d,.]*\d ft \([\d.]+ m\)|\d+(?:,\d{3})*(?:\.\d+)?"
)
# What reads the same in both languages once its figures are out.
_NEUTRAL = re.compile(
    r"(?:\{\w\}|OpenStreetMap|DDOT|LTS|Avoid|IMBA|S(?=\{)|mph|km/h|ft|mi|km|m|[\s(),%./-])+"
)
# Who counted the traffic, and when: "22,000 a day (DDOT 2024)" (`segment_info.VOLUME_SHORT`).
_COUNTED_BY = re.compile(r"[A-Za-z]*(?:DOT|DOH|Trans)(?: SHA)? \d{4}")
_JOINED = (
    ("; ", "; "),
    (": ", ": "),
    (" · ", " · "),
    (", ", ", "),
    (" on ", " con "),
    (" and ", " y "),
)
_KEEPS_ITS_CAPITAL = ("Avoid", "LTS", "IMBA", "OSM", "OpenStreetMap", "MDOT", "DDOT", "SHA")
_LANES = {
    "one": "un carril",
    **{w: f"{n} carriles" for w, n in zip(("two", "three", "four", "five", "six", "eight"),
                                           (2, 3, 4, 5, 6, 8), strict=True)},
}  # fmt: skip
_AREAS = {
    "remote": "en zona remota",
    "rural": "en zona rural",
    "suburban": "en zona suburbana",
    "urban": "en zona urbana",
    "dense core": "en un centro denso",
}
_ROAD_CLAUSE = re.compile(
    rf"(?:({'|'.join(_AREAS)})\b ?)?(?:(\w+)-lane ?)?(?:(one-way) ?)?(.+)", re.IGNORECASE
)
_MONTHS = dict(
    zip(
        "January February March April May June July August September October November"
        " December".split(),
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre"
        " diciembre".split(),
        strict=True,
    )
)
_DAYS = {
    "Mon": "lunes",
    "Tue": "martes",
    "Wed": "miércoles",
    "Thu": "jueves",
    "Fri": "viernes",
    "Sat": "sábado",
    "Sun": "domingo",
}
_DIRECTIONS = {"north": "norte", "south": "sur", "east": "este", "west": "oeste"}


def _cased(text: str, like: str) -> str:
    """`text` starting with a capital or a small letter as `like` does."""
    if text.startswith(_KEEPS_ITS_CAPITAL) or not like[:1].isalpha():
        return text
    return (text[:1].upper() if like[:1].isupper() else text[:1].lower()) + text[1:]


def _listed(text: str) -> str | None:
    """The phrase in the list as written, or with its first letter's case changed."""
    if text in ES_PLAN:
        return lang.es(text)
    other = text[:1].swapcase() + text[1:]
    return _cased(lang.es(other), text) if other in ES_PLAN else None


def _phrase(text: str) -> str | None:
    """One whole phrase, its figures taken out where it is not listed with them."""
    found = _listed(text)
    if found is not None:
        return found
    figures = _FIGURE.findall(text)
    if len(figures) > 26:
        return None
    letters = iter("abcdefghijklmnopqrstuvwxyz")
    bare = _FIGURE.sub(lambda _: f"{{{next(letters)}}}", text)
    if _NEUTRAL.fullmatch(bare):
        return text
    found = _listed(bare) if figures else None
    if found is None:
        return None
    return re.sub(r"\{(\w)\}", lambda m: figures[ord(m[1]) - 97], found)


def _road_clause(text: str) -> str | None:
    """ "Rural four-lane one-way main road" (`segment_info.own_evidence_words`)."""
    found = _ROAD_CLAUSE.fullmatch(text)
    if not found or not any(found.groups()[:3]):
        return None
    area, lanes, oneway, kind = found.groups()
    said, lanes = _phrase(kind), (lanes or "").lower()
    if said is None or (lanes and lanes not in _LANES and not lanes.isdigit()):
        return None
    if lanes:
        said += f" de {_LANES.get(lanes) or f'{lanes} carriles'}"
    if oneway:
        said += " de un solo sentido"
    if area:
        said += f" {_AREAS[area.lower()]}"
    return _cased(said, text)


def _bus_lane(text: str) -> str | None:
    """DDOT's bus lane line (`pipeline.bus_lanes.ddot_words`): streets, days and hours."""

    def heading(m: re.Match) -> str:
        return f"hacia el {_DIRECTIONS[m[1]]}"

    found = re.fullmatch(r"None this way; DDOT's lane on this street runs (.+) only", text)
    if found:
        ways = re.sub(r"(north|south|east|west)bound", heading, found[1]).replace(" and ", " y ")
        return lang.es("None this way; DDOT's lane on this street runs {ways} only", ways=ways)
    if not text.startswith("Bikes allowed"):
        return None
    text = text.replace("Bikes allowed", lang.es("Bikes allowed"), 1)
    text = re.sub(r"(north|south|east|west)bound only", lambda m: f"solo {heading(m)}", text)
    text = re.sub(r"(north|south|east|west)bound", heading, text)
    text = text.replace("hours not given", lang.es("hours not given"))
    for day, said in _DAYS.items():
        text = re.sub(rf"\b{day}(?:[a-z]*day)?\b", said, text)
    return text.replace("–", " a ").replace(" to ", " a ").replace(" and ", " y ")


def _credit(text: str) -> str | None:
    """Phrases around a name that stays as it is: an agency's, a trail's, a side path's."""
    for pattern, phrase in (
        (r"Legal, but riders are asked to use the side path: (.+)",
         "Legal, but riders are asked to use the side path: {name}"),
        (r"(.+) rates it", "{name} rates it"),
        (r"Rated (LTS [\d.]+ by [^,;]+)", "Rated {name}"),
        (r"(.+) (?:road|street) record", "{name} road record"),
        (r"([A-Z][\w .]*) count", "{name} count"),
        (r"(.+) on MORE: trailheads, trail info and conditions",
         "{name} on MORE: trailheads, trail info and conditions"),
        (r"(.+): trails and rules", "{name}: trails and rules"),
    ):  # fmt: skip
        found = re.fullmatch(pattern, text)
        if found:
            name = found[1]
            if phrase == "Rated {name}":
                name = name.replace(" by ", " por ", 1)
            elif phrase.endswith("trails and rules"):
                name = name.replace(" on ", " en ", 1)
            elif phrase.startswith("Legal"):
                name = _name(name)
            return lang.es(phrase, name=name)
    found = re.fullmatch(r"(Rated|Estimated by our trained model) ([A-Z][a-z]+) (\d{4})", text)
    if found and found[2] in _MONTHS:
        when = f"{_MONTHS[found[2]]} de {found[3]}"
        return lang.es(f"{found[1]} {{when}}", when=when)
    return None


def _sourced(text: str) -> str | None:
    """ "Source: VDOT, 2023 count. Vehicles a day...": the credit as it is, the rest worded."""
    if not text.startswith("Source: "):
        return None
    for stop in re.finditer(r"\. ", text):
        rest = words(text[stop.end() :])
        if rest is None:
            continue
        who = text[len("Source: ") : stop.start()]
        for pattern, phrase in (
            (r"(.+), (\d{4}) count", "Source: {who}, {when} count"),
            (r"(.+), surveyed (\S+)", "Source: {who}, surveyed {when}"),
            (r"(.+), (year not known)", "Source: {who}, year not known"),
            (r"(.+), as (tagged) when the junction was rated",
             "Source: {who}, as tagged when the junction was rated"),
        ):  # fmt: skip
            found = re.fullmatch(pattern, who)
            if found:
                return f"{lang.es(phrase, who=found[1], when=found[2])}. {rest}"
        return f"{lang.es('Source: {who}', who=who)}. {rest}"
    return None


def _hours(text: str) -> str | None:
    """A trail's opening hours (`routemaker.trail_hours.hours_words`)."""
    clock = r"(\d{1,2}(?::\d\d)? [ap]m|noon|midnight)( CT| ET)?"
    found = re.fullmatch(rf"Open {clock} to {clock}", text)
    if not found:
        return None
    opens, closes = (lang.es(found[at]) + (found[at + 1] or "") for at in (1, 3))
    return lang.es("Open {opens} to {closes}", opens=opens, closes=closes)


def _joined(parts: list[str], english: str) -> list[str] | None:
    """Each part worded, the longest listed run first ("a main road, so rated at least this")."""
    said, at = [], 0
    while at < len(parts):
        for end in range(len(parts), at, -1):
            run = parts[at:end]
            found = _phrase(english.join(run)) if len(run) > 1 else words(run[0])
            if found is not None:
                break
        else:
            return None
        said.append(found)
        at = end
    return said


@lru_cache(maxsize=4096)
def words(text: str) -> str | None:
    """The card's English in Spanish; None where any part of it is not in the list."""
    found = _phrase(text)
    if found is not None:
        return found
    for special in (_sourced, _bus_lane, _credit, _hours, _road_clause):
        found = special(text)
        if found is not None:
            return found
    # Sentences, then clauses, then a note in brackets.
    if ". " in text:
        head, _, tail = text.partition(". ")
        first, rest = words(head), words(tail)
        if first is not None and rest is not None:
            return f"{first}. {rest}"
    if text.endswith("."):
        found = words(text[:-1])
        return None if found is None else f"{found}."
    for english, spanish in _JOINED:
        # A heading's colon splits once: what follows may have its own.
        parts = text.split(english, 1 if english == ": " else -1)
        said = _joined(parts, english) if len(parts) > 1 else None
        if said:
            return spanish.join(said)
    noted = re.fullmatch(r"(.+?) \((.+)\)", text)
    if noted:
        note = noted[2] if _COUNTED_BY.fullmatch(noted[2]) else words(noted[2])
        said = [words(noted[1]), note]
        if None not in said:
            return f"{said[0]} ({said[1]})"
    return None


# Only a name that says what a way is: "Path Valley Road" is a street's own.
_COMMON_NAME = re.compile(
    r"(?:path|sidewalk|service road|alley|parking aisle)(?: beside .+)?|.+ bike lane"
    rf"|{'|'.join(unnamed.NAMES)}",
    re.IGNORECASE,
)


def _name(name: str) -> str:
    """A way named by what it is, worded; a street's or trail's own name as it is."""
    if not _COMMON_NAME.fullmatch(name):
        return name
    found = lang.way_es(name) or lang.way_es(name[:1].lower() + name[1:])
    if not found:
        return name
    found = re.sub(r"^(?:el|la|las|una) ", "", found)
    return found if name[:1].islower() else found[:1].upper() + found[1:]


def _line(line: dict, plain: bool = False) -> dict:
    """A row, a summary line or a fact. `plain`: its value is a rater's own note."""
    out = {**line, "label": words(line["label"]) or line["label"]}
    if line["label"] in ("Name", "Trail"):
        name = line["value"]
        out["value"] = words(name) if name == "No name mapped" else _name(name)
    else:
        said = None if plain else words(line["value"])
        if said is None:
            out["lang"] = "en"
        else:
            out["value"] = said
    for key in ("source", "detail"):
        if line.get(key):
            said = words(line[key])
            out[key] = said or line[key]
            if said is None and key == "detail":
                out["detail_lang"] = "en"
    return out


def _evidence(evidence: dict | None) -> dict | None:
    return evidence and {**evidence, "words": words(evidence["words"]) or evidence["words"]}


def road_card(info: dict, noted: bool = False) -> dict:
    """`segment_info.segment_info`'s answer in Spanish, inside `lang.speaking("es")`; `noted`:
    the level's why is a rater's own note, which stays as they wrote it."""
    if not lang.spanish():
        return info
    out = {**info, "lang": "es"}
    if not info["found"]:
        return out

    def line(row: dict) -> dict:
        return _line(row, noted and row["label"] == "Why")

    out["kind"] = words(info["kind"]) or info["kind"]
    out["summary"] = [line(row) for row in info["summary"]]
    out["facts"] = [line(row) for row in info["facts"]]
    out["sections"] = [
        {
            **section,
            "heading": words(section["heading"]) or section["heading"],
            "rows": [line(row) for row in section["rows"]],
        }
        for section in info["sections"]
    ]
    out["evidence"] = _evidence(info["evidence"])
    if info["narrative"]:
        said = None if noted else words(info["narrative"])
        out["narrative"] = said or info["narrative"]
        out["narrative_lang"] = "es" if said else "en"
    if info["more"]:
        label = info["more"]["label"]
        out["more"] = {**info["more"], "label": words(label) or label}
    return out


def junction_card(facts: dict) -> dict:
    """`junction_facts.junction_facts`' answer in Spanish, inside `lang.speaking("es")`."""
    if not lang.spanish():
        return facts
    return {
        **facts,
        "lang": "es",
        "control": facts["control"] and _line(facts["control"]),
        "roads": [{**road, "facts": [_line(f) for f in road["facts"]]} for road in facts["roads"]],
        "evidence": _evidence(facts["evidence"]),
        "assumed": words(facts["assumed"]) or facts["assumed"],
    }
