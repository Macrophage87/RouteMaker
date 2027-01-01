"""A route's junction reasons in Spanish (`routemaker.intersections`; the owner, 2026-12-31)."""

from __future__ import annotations

import itertools
import re

import pytest

from routemaker import intersections as model
from routemaker import lang
from routemaker.intersections import Control, Road

ROADS = [
    None,
    Road(1),
    Road(3, 35.0, 2),
    Road(4, 45.0, 1, oneway=True),
    Road(3, None, 2),
    Road(3, None, 1, oneway=True),
    Road(3, 30.0),
    *(Road(tier) for tier in model.TIER_NOUNS),
    *(Road(tier, half=True) for tier in model.HALF_TIER_NOUNS),
]
ENGLISH = re.compile(
    r"\b(?:the|a|an|road|street|lane|turn|crossing|junction|signal|stop|busy|traffic|your|side)\b",
    re.IGNORECASE,
)


def test_no_english_is_left_in_any_reason():
    left = set()
    with lang.speaking("es"):
        for kind, road, control, beacon in itertools.product(
            (*model.KIND_WORDS, "merge"), ROADS, Control, (False, True)
        ):
            said = model.reason_of(kind, road, control, beacon)
            if ENGLISH.search(said.replace(" a la ", " ").replace(" a una ", " ").replace(
                " a lo largo ", " ")) or "{" in said:  # fmt: skip
                left.add(said)
            # The app breaks the line at the first comma, before the control.
            assert ", " not in said.partition(", ")[0]
    assert sorted(left) == []


@pytest.mark.parametrize(
    "kind, road, control, beacon, said",
    [
        ("crossing", Road(3, 35.0, 2), Control.NONE, False,
         "Cruce de una calle de 4 carriles y 35 mph (56 km/h), sin semáforo en el mapa"),
        ("left_onto", Road(4), Control.STOP, False,
         "Giro a la izquierda hacia una calle de tráfico pesado (LTS 4), señal de alto de su lado"),
        ("along", Road(3, None, 1, oneway=True), Control.STOP, True,
         "Calles laterales a lo largo de una calle de 1 carril, señal de alto de su lado,"
         " luz intermitente, no es un semáforo"),
    ],
)  # fmt: skip
def test_whole_reasons(kind, road, control, beacon, said):
    with lang.speaking("es"):
        assert model.reason_of(kind, road, control, beacon) == said


def test_english_and_every_other_language_are_as_before():
    for code in ("en", "fr"):
        with lang.speaking(code):
            assert model.reason_of("crossing", Road(3, 35.0, 2), Control.NONE) == (
                "Crossing a 4-lane 35 mph (56 km/h) road, no signal mapped"
            )
