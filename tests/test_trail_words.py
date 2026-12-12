"""A stretch on a mountain-bike trail says "natural-surface trail" (`core.trail_words`).

The r7 panel, 2026-12-11 (Gravel 2.3): 4.1 mi of the Muddy Branch Greenway Trail read "low
stress (LTS 1), unpaved" on Gravel. Stephen: "Level 1 and unrated singletrack tend to be
essentially natural surface trails in most places. Unlikely to be outside the range of a
gravel bike."
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core import fit_round, trail_words
from core.api import DescriptionEntryOut
from routemaker import lang, singletrack


def stretch(start: int, end: int, text: str, surface: str | None = None) -> dict:
    return {
        "kind": "stretch",
        "from_m": start,
        "to_m": end,
        "surface": surface,
        "text": text,
        "text_lanes_hidden": None,
    }


def entries() -> list[dict]:
    return [
        stretch(0, 1000, "At the start: Darnestown Road, busy road (LTS 3)."),
        stretch(
            1000,
            7600,
            "At 0.62 mi: Left onto Muddy Branch Greenway Trail, low stress (LTS 1), unpaved.",
            "unpaved",
        ),
        {"kind": "junction", "from_m": 7600, "to_m": 7600, "text": "Cross River Road."},
        stretch(
            7600,
            9000,
            "At 4.72 mi: Right onto C&O Canal Towpath, low stress (LTS 1), unpaved.",
            "unpaved",
        ),  # fmt: skip
    ]


# The ribbon's spans (`routing.trail_level_spans`): 353 m unrated, then level 1.
SPANS = [
    {"from_m": 1000, "to_m": 1353, "level": 0},
    {"from_m": 1353, "to_m": 7600, "level": 1},
]


def test_the_trail_stretch_says_natural_surface_in_place_of_unpaved() -> None:
    out = trail_words.say_natural(entries(), SPANS, 9000.0, 9000.0)
    assert out[1]["text"] == (
        "At 0.62 mi: Left onto Muddy Branch Greenway Trail, low stress (LTS 1),"
        " natural-surface trail."
    )
    assert out[1]["natural_trail_m"] == 6600
    # The road before it, the junction, and the gravel towpath after it are as they were.
    assert [out[0], out[2], out[3]] == [entries()[0], entries()[2], entries()[3]]
    assert (
        DescriptionEntryOut.model_validate(
            {
                **out[1],
                "from_mi": 0.62,
                "to_mi": 4.72,
                "street": "Muddy Branch Greenway Trail",
                "tier": 1,
                "facility": "none",
                "turn": None,
            }  # fmt: skip
        ).natural_trail_m
        == 6600
    )


def test_a_stretch_with_no_surface_word_has_it_added() -> None:
    plain = [stretch(0, 800, "At the start: Seneca Ridge Trail, low stress (LTS 1).")]
    out = trail_words.say_natural(plain, [{"from_m": 0, "to_m": 800, "level": 1}], 800.0, None)
    assert out[0]["text"].endswith("low stress (LTS 1), natural-surface trail.")


def test_a_brush_with_a_trail_says_nothing_and_a_tenth_of_a_mile_is_flagged() -> None:
    long = [stretch(0, 5000, "At the start: River Road, busy road (LTS 3).")]
    brush = [{"from_m": 100, "to_m": 200, "level": 1}]
    assert trail_words.say_natural(long, brush, 5000.0, 5000.0) == long
    tenth = [{"from_m": 100, "to_m": 100 + round(trail_words.MIN_M) + 1, "level": 0}]
    flagged = trail_words.say_natural(long, tenth, 5000.0, 5000.0)[0]
    # Flagged, but 3 miles of road with a tenth of a mile of trail in it keeps its words.
    assert flagged["natural_trail_m"] == round(trail_words.MIN_M) + 1
    assert flagged["text"] == long[0]["text"]
    assert trail_words.say_natural(long, [], 5000.0, 5000.0) == long
    assert trail_words.say_natural(None, SPANS, 5000.0, 5000.0) is None


def test_a_mostly_paved_stretch_is_not_called_a_natural_surface_trail() -> None:
    """One name over asphalt and dirt (Muddy Branch, Upper Rock Creek): 4 mi with 0.3 mi of
    it on the rated trail keeps "partly unpaved"; the words are for a stretch mostly on one,
    as "unpaved" is (`describe.surface_of`)."""
    mixed = [
        stretch(
            0,
            6400,
            "At the start: Muddy Branch Greenway Trail, low stress (LTS 1), partly unpaved.",
            "partly unpaved",
        )
    ]
    part = [{"from_m": 1000, "to_m": 1480, "level": 1}]
    out = trail_words.say_natural(mixed, part, 6400.0, 6400.0)
    assert out[0]["text"] == mixed[0]["text"] and out[0]["natural_trail_m"] == 480
    most = [{"from_m": 1000, "to_m": 4300, "level": 1}]
    out = trail_words.say_natural(mixed, most, 6400.0, 6400.0)
    assert out[0]["text"].endswith("low stress (LTS 1), natural-surface trail.")


def test_the_spans_are_scaled_to_the_routers_length_as_the_description_is() -> None:
    """The spans are in the traced pieces' measure; the description ends at the router's."""
    one = [stretch(0, 1000, "A.", None), stretch(1000, 2000, "B.", None)]
    spans = [{"from_m": 0, "to_m": 900, "level": 1}]  # of 1,800 traced: the first half
    out = trail_words.say_natural(one, spans, 1800.0, 2000.0)
    assert out[0]["natural_trail_m"] == 1000 and "natural_trail_m" not in out[1]


def test_traced_m_adds_the_pieces_and_an_untraced_leg() -> None:
    pieces = [SimpleNamespace(metres=100.0), SimpleNamespace(metres=250.0)]
    assert trail_words.traced_m([(0, 2), 400.0], pieces) == pytest.approx(750.0)


def test_every_catalog_has_the_words() -> None:
    codes = [code for code in lang.LANGUAGES if code != "en"]
    assert len(codes) == 20
    for code in codes:
        with lang.speaking(code):
            said = lang.t(trail_words.NATURAL_WORDS)
        assert said and said != trail_words.NATURAL_WORDS, code
    with lang.speaking("es"):
        out = trail_words.say_natural(
            [
                stretch(
                    0, 800, "Al inicio: Sendero, estrés bajo (LTS 1), sin pavimentar.", "unpaved"
                )
            ],
            [{"from_m": 0, "to_m": 800, "level": 1}],
            800.0,
            None,
        )
    assert out[0]["text"].endswith("estrés bajo (LTS 1), sendero de superficie natural.")


def test_gravel_rides_level_1_and_unrated_trail_at_no_charge_of_its_own() -> None:
    """Stephen, 2026-12-11: within "the range of a gravel bike". Gravel's graph opens rated
    singletrack to level 1 (harder stays Mountain Bike's), and the fit round's rough-path
    price is for the ride types that do not ride dirt on purpose: on Gravel such a trail is
    priced as the gravel path beside it."""
    assert singletrack.OFFROAD_MAX_LEVEL == 1
    rules = fit_round.rules_for("gravel")
    assert not rules.rough and not rules.unpaved and not rules.unpaved_path
    assert fit_round.rules_for("default").rough
