"""A trail's blaze color in the directions (`core.trail_blazes`; Stephen, 2026-12-21: "Add colored
blazes for directions"): a stretch whose street is a blazed trail carries `blaze`; none where the
live table has no `trail_blaze` column yet, nor where the trail's pieces record two colors."""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from core import routing, trail_blazes
from core.api import DescriptionEntryOut
from routemaker.unnamed import UnnamedName


def piece(way: int, metres: float, *names: str) -> routing.Piece:
    return routing.Piece(way, -77.0, 38.9, metres, tuple(names), "cycleway")


def stretch(start: int, end: int, street: str) -> dict:
    return {"kind": "stretch", "from_m": start, "to_m": end, "street": street, "text": street}


PIECES = [
    piece(1, 400.0, "Old Road"),
    piece(2, 300.0, "Red Trail"),
    piece(3, 300.0, "Red Trail"),
    piece(4, 500.0, "Quiet Path"),
]
ENTRIES = [
    stretch(0, 400, "Old Road"),
    stretch(400, 1000, "Red Trail"),
    stretch(1000, 1500, "Quiet Path"),
]


def blazed(blazes: dict[int, str], entries: list[dict] = ENTRIES, pieces=PIECES, total=None):
    spans = trail_blazes.piece_spans([(0, len(pieces))], pieces, lambda p: p.names, blazes)
    measured = sum(p.metres for p in pieces)
    return trail_blazes.say_blazes(entries, spans, measured, total)


def test_a_stretch_on_a_blazed_trail_carries_its_blaze_and_the_others_none() -> None:
    out = blazed({2: "red", 3: "red"})
    assert [e.get("blaze") for e in out] == [None, "red", None]
    assert "blaze" not in out[0] and "blaze" not in out[2]
    # The words are unchanged.
    assert [e["text"] for e in out] == [e["text"] for e in ENTRIES]


def test_the_first_piece_of_the_name_after_the_turn_settles_it_and_mixed_colors_give_none() -> None:
    assert blazed({2: "red"})[1]["blaze"] == "red"
    assert "blaze" not in blazed({3: "red"})[1]
    assert "blaze" not in blazed({2: "red", 3: "blue"})[1]


def test_a_name_the_stretch_does_not_say_gives_no_blaze() -> None:
    # The road's piece is blazed, but the stretch names the trail: no color borrowed from it.
    out = blazed({1: "red"}, [stretch(0, 1000, "Red Trail")])
    assert "blaze" not in out[0]


def test_the_pieces_are_placed_at_the_routers_length() -> None:
    # The router measures the route 10% longer than the traced pieces.
    entries = [
        stretch(0, 440, "Old Road"),
        stretch(440, 1100, "Red Trail"),
        stretch(1100, 1650, "Quiet Path"),
    ]
    out = blazed({2: "green", 3: "green", 4: "white"}, entries, total=1650.0)
    assert [e.get("blaze") for e in out] == [None, "green", "white"]


def test_an_unknown_word_or_no_blazes_leaves_the_description_as_it_was() -> None:
    assert "blaze" not in blazed({2: "teal", 3: "teal"})[1]
    assert blazed({}) == ENTRIES
    assert trail_blazes.say_blazes(None, [], 0.0, None) is None


def test_the_blaze_is_the_name_shown_the_turns_onto_where_it_differs_from_the_street() -> None:
    """The directions show a turn's `onto` (Go's steps, Ride's card) and draw the chip after it,
    so the color is that name's, not the stretch's other street's."""
    pieces = [
        piece(1, 400.0, "Old Road"),
        piece(2, 300.0, "Red Trail"),
        piece(3, 300.0, "Long Way"),
    ]
    turned = {**stretch(400, 1000, "Long Way"), "turn": {"movement": "left", "onto": "Red Trail"}}
    out = blazed({2: "red", 3: "blue"}, [stretch(0, 400, "Old Road"), turned], pieces)
    assert out[1]["blaze"] == "red"
    # Onto an unblazed name, none, even where the stretch's street is blazed.
    plain = {**stretch(400, 1000, "Red Trail"), "turn": {"movement": "left", "onto": "Long Way"}}
    pieces = [
        piece(1, 400.0, "Old Road"),
        piece(3, 300.0, "Long Way"),
        piece(2, 300.0, "Red Trail"),
    ]
    assert "blaze" not in blazed({2: "red"}, [stretch(0, 400, "Old Road"), plain], pieces)[1]


def test_no_trail_blaze_column_reads_nothing(monkeypatch) -> None:
    """Before the rebuild that adds the column the route is described as before, with no query."""
    monkeypatch.setattr(routing.segment_info, "has_columns", lambda *a: False)

    @contextmanager
    def no_query(*a, **k):
        raise AssertionError("no query without the column")
        yield

    monkeypatch.setattr(routing, "plan_cursor", no_query)
    assert routing.way_blazes_of(PIECES) == {}


def test_the_reader_keeps_a_way_of_one_color_only(monkeypatch) -> None:
    monkeypatch.setattr(routing.segment_info, "has_columns", lambda *a: True)
    asked = []

    class Cursor:
        def execute(self, sql, params):
            asked.append((sql, params))

        def fetchall(self):
            return [(2, "red", 1), (3, "blue", 2)]

    @contextmanager
    def cursor(*a, **k):
        yield Cursor()

    monkeypatch.setattr(routing, "plan_cursor", cursor)
    assert routing.way_blazes_of(PIECES) == {2: "red"}
    assert "trail_blaze" in asked[0][0] and asked[0][1] == [[1, 2, 3, 4]]


def test_a_failed_read_shows_no_blaze(monkeypatch) -> None:
    monkeypatch.setattr(routing.segment_info, "has_columns", lambda *a: True)

    @contextmanager
    def broken(*a, **k):
        raise RuntimeError("down")
        yield

    monkeypatch.setattr(routing, "plan_cursor", broken)
    assert routing.way_blazes_of(PIECES) == {}


def test_an_unnamed_trails_own_color_is_its_blaze() -> None:
    """Two unnamed blazed trails share the name shown (Stephen, 2026-12-22), not the color."""
    names = [UnnamedName("Unnamed Trail", color) for color in ("blue", "red")]
    pieces = [piece(1, 400.0, names[0]), piece(2, 600.0, names[1])]
    entries = [stretch(0, 400, names[0]), stretch(400, 1000, names[1])]
    out = blazed({1: "blue", 2: "red"}, entries, pieces)
    assert [e["blaze"] for e in out] == ["blue", "red"]


def test_only_a_way_with_a_blaze_and_no_name_is_read_for_the_name_shown(monkeypatch) -> None:
    asked = []

    class Cursor:
        def execute(self, sql, params):
            asked.append(params)

        def fetchall(self):
            # A track with no surface, and a paved path.
            return [(5, False, None, True, "none", "x"), (6, True, None, False, "path", "x")]

    @contextmanager
    def cursor(*a, **k):
        yield Cursor()

    monkeypatch.setattr(routing, "plan_cursor", cursor)
    pieces = [piece(1, 9.0, "Red Trail"), *(piece(way, 9.0) for way in (4, 5, 6, 7))]
    blazes = {1: "red", 5: "blue", 6: "white", 7: "green"}
    out = routing.unnamed_blazed_names(pieces, blazes, {7: "path beside Main Street"})
    assert asked == [[[5, 6]]]
    assert {way: (str(n), n.blaze) for way, n in out.items()} == {
        5: ("Unnamed Trail", "blue"),
        6: ("Unnamed Path", "white"),
    }
    # With no blaze on the route (an older table), no query.
    assert routing.unnamed_blazed_names(pieces, {}, {}) == {} and len(asked) == 1


def test_the_answer_has_blaze_as_an_optional_field() -> None:
    entry = DescriptionEntryOut.model_validate(
        {
            **stretch(0, 10, "Red Trail"),
            "from_mi": 0,
            "to_mi": 0,
            "tier": 1,
            "facility": "path",
            "turn": None,
            "blaze": "red",
        }
    )
    assert entry.blaze == "red"
    assert DescriptionEntryOut.model_fields["blaze"].default is None


@pytest.mark.django_db(transaction=True)
def test_the_live_table_gives_each_way_its_one_blaze(segment_schemas) -> None:
    """Against the rebuilt table: a way of one color has it; a way whose segments record two, or
    none, has none."""
    from django.db import connection

    from core import segment_info

    live, _staging = segment_schemas
    segment_info.forget_columns()
    with connection.cursor() as cursor:
        for way, ordinal, blaze in ((2, 0, "red"), (2, 1, "red"), (3, 0, "red"), (3, 1, "blue")):
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, trail_name, trail_blaze, is_trail_class) VALUES (%s, %s, "
                "ST_GeomFromText('LINESTRING(-77 38.9, -77 38.901)', 4326), 1, 'test', "
                "'Red Trail', %s, true)",
                [way, ordinal, blaze],
            )
    try:
        assert routing.way_blazes_of(PIECES) == {2: "red"}
    finally:
        segment_info.forget_columns()
