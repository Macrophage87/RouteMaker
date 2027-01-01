"""The closure cards', the closure check's and the bikeshare notes' words in Spanish (the owner,
2026-12-31), beside the same rows in English."""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from core import bikeshare
from core import workzones as core_zones
from routemaker import dc_closures, lang
from routemaker import workzones as wz
from routemaker.lang_es import ES
from routemaker.lang_es_plan import ES_PLAN
from routemaker.ridetime import ZONE

NOW = datetime(2026, 10, 14, 10, 0, tzinfo=ZONE)
LINE = ((-77.03, 38.9), (-77.03, 38.91))
# Words no Spanish sentence of ours holds.
ENGLISH = re.compile(
    r"\b(the|closed|road|your|route|until|through|today|tomorrow|from|to|and|is|dock|bike|away|"
    r"lane|min(?:ute)?s? sooner|no end|walk|ride|about)\b",
    re.IGNORECASE,
)


def at(day: int, hour: int = 0, minute: int = 0, month: int = 10, year: int = 2026) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=ZONE)


def zone(source="mpd", kind=wz.CLOSED, start=None, end=None, **more) -> wz.Zone:
    return wz.Zone(f"{source}-1", source, kind, 0.0, LINE, "G St NW", None, start, end, **more)


WHENS = [
    (zone(start=at(14, 4, 30), end=at(14, 13, 30)), "Cerrada hoy de 4:30 am a 1:30 pm"),
    (zone(start=at(14, 21), end=at(15, 5)), "Cerrada hoy 9 pm hasta mañana 5 am"),
    (zone(start=at(17, 9), end=at(17, 12)), "Cerrada el sáb 17 de oct de 9 am a mediodía"),
    (zone(start=at(1), end=at(20, 6)), "Cerrada hasta el 20 de oct"),
    (zone(start=at(20), end=at(28, 6)), "Cerrada desde el 20 de oct hasta el 28 de oct"),
    (
        zone("reviewer", start=at(1)),
        "Cerrada desde el jue 1 de oct medianoche hasta que un revisor indique que terminó",
    ),
    (
        zone("reviewer", start=at(1), end=at(1, month=9, year=2027)),
        "Cerrada hasta el 31 de ago de 2027 inclusive",
    ),
    (zone("reviewer", start=at(15), end=at(16)), "Cerrada mañana"),
    (zone("reviewer", start=at(16), end=at(20)), "Cerrada del 16 de oct al 19 de oct inclusive"),
    (
        zone("ddot_advisory", start=at(1), end=at(20), open_ended=True),
        "Cerrada por lo menos hasta el 19 de oct inclusive",
    ),
    (zone(kind=wz.LANE, end=at(20)), "Carril bici bloqueado hasta el 20 de oct"),
    (zone("dc", end=at(20)), "Permiso: calle cerrada hasta el 20 de oct"),
    (zone("md", kind=wz.PENALTY), "Obras; sin fecha de fin"),
    (
        zone(start=at(1), end=at(22, 6), daily=(21, 0, 5, 0)),
        "Cerrada de 9 pm a 5 am cada día, del 1 de oct al 21 de oct",
    ),
]


@pytest.mark.parametrize(("closure", "said"), WHENS)
def test_when_a_closure_applies(closure, said):
    with lang.speaking("es"):
        assert wz.when_text(closure, NOW, False) == said
    # Any other language keeps the English card.
    with lang.speaking("fr"):
        french = wz.when_text(closure, NOW, False)
    assert french == wz.when_text(closure, NOW, False) != said


def test_a_closure_later_today_or_tomorrow():
    with lang.speaking("es"):
        assert wz.soon(zone(start=at(14, 21), end=at(15, 5)), NOW) == "hoy 9 pm"
        assert wz.soon(zone("reviewer", start=at(15), end=at(16)), NOW) == "mañana"
    assert wz.soon(zone(start=at(14, 21), end=at(15, 5)), NOW) == "today 9 pm"


@pytest.mark.parametrize(
    "effect", [wz.ON_ROUTE, wz.ROUTED_ROUND, wz.BYPASSED, wz.MAY_APPLY, wz.NO_EFFECT, wz.POSSIBLE]
)
@pytest.mark.parametrize("kind", [wz.CLOSED, wz.UNKNOWN, wz.LANE])
def test_a_whole_card_has_no_english(effect, kind):
    closure = zone("reviewer", kind, at(1), at(20))
    with lang.speaking("es"):
        row = core_zones.closure_row(closure, effect, 250.0, NOW, False)
    said = " ".join(
        [row["title"].removeprefix("G St NW"), row["when_text"], row["effect_text"]]
        + [row["source_name"]]
    )
    assert not ENGLISH.search(said), said
    if effect == wz.ROUTED_ROUND:
        assert row["effect_text"] == "El desvío suma unos 4 min"


def test_the_agencys_own_title_stays_english_and_says_so():
    named = zone(title="Police activity: streets closed near 15th St NW", end=at(20))
    ours = zone("reviewer", title="G St NW: closed", end=at(20))
    with lang.speaking("es"):
        row = core_zones.closure_row(named, wz.NO_EFFECT, None, NOW, False)
        assert (row["title"], row["title_lang"]) == (named.title, "en")
        row = core_zones.closure_row(ours, wz.NO_EFFECT, None, NOW, False)
        assert row["title"] == "G St NW: cerrada" and "title_lang" not in row
    row = core_zones.closure_row(named, wz.NO_EFFECT, None, NOW, False)
    assert row["title"] == named.title and "title_lang" not in row


def test_the_map_and_the_check(monkeypatch):
    found = core_zones.Snapshot(
        zones=(zone(start=at(1), end=at(20, 6)), zone("reviewer", start=at(15), end=at(16)))
    )
    monkeypatch.setattr(core_zones, "snapshot", lambda: found)
    box = (-77.1, 38.85, -77.0, 38.95)
    with lang.speaking("es"):
        now, soon = core_zones.area_rows(box, now=NOW, soon=True)
        checked = core_zones.closures_on([list(p) for p in LINE], at=NOW, now=NOW)["closures"][0]
    assert (now["effect_text"], now["title"]) == ("Las rutas la rodean.", "G St NW: cerrada")
    assert (soon["soon"], soon["effect_text"]) == ("mañana", "Abierta hasta entonces.")
    assert checked["text"] == (
        "G St NW, entre 0.0 mi (0.0 km) y 0.7 mi (1.1 km) desde el inicio de la ruta,"
        " hasta el 20 de oct de 2026."
    )


def test_a_notices_dates():
    def notice(**more):
        return dc_closures.Notice(
            **{"notice_id": "n", "source": "nps", "title": "T", "text": "", "url": None}
            | {"area": "rocr", "start": None, "end": None, "published": None, "category": None}
            | more
        )

    with lang.speaking("es"):
        said = lambda **more: dc_closures.notice_when_text(notice(**more), NOW, False)  # noqa: E731
        assert said(start=at(17), end=at(18)) == "Todo el día, el sáb 17 de oct"
        assert said(start=at(14, 18, 45), end=at(15, 4)) == "hoy 6:45 pm hasta mañana 4 am"
        assert said(start=at(17), end=at(27)) == "Del 17 de oct al 27 de oct"
        assert said(published=at(5, year=2023)) == "Publicado el 5 de oct de 2023"
        assert said() == "Sin fechas"


def test_every_fixed_text_said_by_name_has_its_spanish():
    # Passed to lang.es by a name, which tests/test_lang_es_plan.py cannot see.
    named = [*core_zones.AREA_EFFECT_TEXT.values(), *core_zones.NAMES.values()]
    named += bikeshare.WHY_NOT_WORDS
    assert [n for n in named if n not in ES_PLAN and n not in ES and n != "AlertDC"] == []


def test_bikeshare_notes():
    dock = bikeshare.Pick("dock", "Lamont & Mt Pleasant NW", -77.0, 38.9)
    with lang.speaking("es"):
        lead = lang.es(
            "The nearest dock with {bikes}, {place}, is closer, {distance} away",
            bikes=bikeshare._bikes_words(True, 1),
            place="11th & O St NW",
            distance=bikeshare.miles(100),
        )
        why = lang.es("the walk plus the ride is quicker")
        said = bikeshare._passed_words(lead, 480.0, True, dock, 0.0, why)
        option = bikeshare._option_text(
            {
                "pickup": {"kind": "dock", "name": "A", "walk_m": 100, "way_text": "de camino"},
                "dropoff": {"kind": "dock", "name": "B", "walk_m": 320, "way_text": "de camino"},
                "total_s": 600,
            }
        )
        walk = bikeshare._walk_note(bikeshare.WalkLeg([], 800.0, 480.0), 600.0)
    assert said == (
        "La estación más cercana con una bicicleta eléctrica, 11th & O St NW, está más cerca, a"
        " 330 ft (100 m), pero agrega 0.3 mi (0.5 km) en bicicleta; este plan empieza en Lamont &"
        " Mt Pleasant NW, de camino, porque a pie y en bicicleta se tarda menos."
    )
    assert option == (
        "Tome la bicicleta en A, a 330 ft (100 m) a pie, de camino. Devuélvala en B, a 0.2 mi"
        " (0.3 km) a pie, de camino. Unos 10 min en total."
    )
    assert walk == (
        "Caminar todo el trayecto, 0.5 mi (0.8 km), toma unos 8 min, 2 min menos que este plan."
    )
