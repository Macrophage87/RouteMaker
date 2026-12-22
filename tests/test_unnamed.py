"""What a way with no name is called (`routemaker.unnamed`; Stephen, 2026-12-22: "If the trail is
unnamed, then call it Unnamed Trail/Path/Road"): its kind, and the SQL the tiles use the same."""

from __future__ import annotations

import copy
import itertools
import pickle

import pytest
from django.db import connection

from routemaker.stress import trail_rule
from routemaker.unnamed import UNNAMED_NAME_SQL, UnnamedName, name_key, unnamed_name

PATH = {"is_trail_class": True, "facility": "path"}


@pytest.mark.parametrize(
    ("row", "use", "path", "name"),
    [
        ({}, None, False, "Unnamed Road"),
        ({"is_unpaved": True}, "service_road", False, "Unnamed Road"),
        ({"is_unpaved": True}, "track", True, "Unnamed Trail"),
        # The blazed track at Flint Pen: no trail class, unpaved for want of a surface.
        (
            {"is_unpaved": True, "facility": "none", "trail_blaze": "blue"},
            None,
            False,
            "Unnamed Trail",
        ),
        ({"facility": "none", "trail_blaze": "blue"}, None, False, "Unnamed Road"),
        ({**PATH, "mtb_only": True}, None, False, "Unnamed Trail"),
        ({**PATH, "is_unpaved": True}, None, False, "Unnamed Trail"),
        ({**PATH, "is_unpaved": False}, None, False, "Unnamed Path"),
        (PATH, None, False, "Unnamed Path"),
        ({}, "footway", True, "Unnamed Path"),
    ],
)
def test_the_name_says_the_kind_of_way(row, use, path, name) -> None:
    assert unnamed_name(row, use, path) == name


def test_two_colors_are_two_names() -> None:
    blue, red = (UnnamedName("Unnamed Trail", c) for c in ("blue", "red"))
    assert blue == red == "Unnamed Trail"
    assert name_key(blue) != name_key(red) and name_key("Red Trail") == "red trail"


def test_a_copy_and_a_pickle_keep_the_blaze() -> None:
    blue = UnnamedName("Unnamed Trail", "blue")
    for made in (copy.copy(blue), copy.deepcopy([blue])[0], pickle.loads(pickle.dumps(blue))):
        assert (type(made), made, made.blaze) == (UnnamedName, "Unnamed Trail", "blue")


@pytest.mark.django_db
def test_the_tiles_sql_and_the_python_agree_on_every_blazed_row() -> None:
    columns = ("is_trail_class", "mtb_only", "is_unpaved", "facility", "stress_rule")
    rules = (trail_rule("bridleway", "open to bicycles"), "mixed traffic", None)
    flags = (True, False, None)
    with connection.cursor() as cursor:
        for values in itertools.product(flags, flags, flags, ("path", "none", None), rules):
            cursor.execute(
                f"SELECT {UNNAMED_NAME_SQL} FROM (SELECT %s::boolean AS is_trail_class, "
                "%s::boolean AS mtb_only, %s::boolean AS is_unpaved, %s::text AS facility, "
                "%s::text AS stress_rule) s",
                values,
            )
            row = {**dict(zip(columns, values, strict=True)), "trail_blaze": "blue"}
            assert cursor.fetchone()[0] == unnamed_name(row), row
