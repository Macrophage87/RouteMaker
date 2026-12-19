"""Agency stress ratings in the owner's order: county over state over formula."""

from __future__ import annotations

import json

import pytest

from core import segment_info
from pipeline import writers
from routemaker import agency_lts
from routemaker.agency_lts import AgencyRating
from routemaker.stress import Stress, StressResult, rural_floor

# The switch as the rebuild reads it, before the fixture below sets it back for these tests.
REAL_COMPARISON_ONLY = agency_lts.COMPARISON_ONLY


@pytest.fixture(autouse=True)
def _county_and_state_levels_in_use(monkeypatch):
    """These tests read how an agency's level would set a tier, as the rebuild did before
    2026-11-13 (only DDOT's was comparison-only). Since then every agency's is
    (`agency_lts.COMPARISON_ONLY`; `test_no_agency_level_sets_a_tier` checks that), and the
    ranking is kept for a region whose agency the owner trusts."""
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset({"ddot"}))


FORMULA = StressResult(Stress.LTS4, "mixed traffic, 35 mph or above", ("maxspeed",))


def test_the_county_wins_over_the_state():
    ratings = [AgencyRating("mdot-sha", 3), AgencyRating("moco", 1)]
    result = agency_lts.apply(FORMULA, ratings)
    assert result.tier is Stress.LTS1
    assert "Montgomery County Planning" in result.rule
    # Both kept for the road panel, most local first, with the formula's tier.
    assert [r.agency for r in result.agency_ratings] == ["moco", "mdot-sha"]
    assert result.formula_tier is Stress.LTS4
    assert result.formula_rule == FORMULA.rule


def test_a_half_level_is_kept():
    result = agency_lts.apply(FORMULA, [AgencyRating("moco", 2.5)])
    assert (result.tier, result.half) == (Stress.LTS2, True)


def test_montgomerys_lts5_is_our_45():
    """The owner, 2026-10-19: "MoCo's mean very high stress, what our 4.5 means"."""
    result = agency_lts.apply(FORMULA, [AgencyRating("moco", 5)])
    assert (result.tier, result.half) == (Stress.LTS4, True)
    assert result.rule == "agency rating: Montgomery County Planning LTS 5, our LTS 4.5"


def test_a_ddot_lts5_is_avoid(monkeypatch):
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset())  # the switch off
    result = agency_lts.apply(FORMULA, [AgencyRating("ddot", 5)])
    assert (result.tier, result.half) == (Stress.AVOID, False)


def test_ddots_2020_rating_is_recorded_and_never_used() -> None:
    """The owner, 2026-11-13: "I want as few overrides as possible. If I say that a road is
    incorrectly rated that means that I feel the formula is wrong", and of DDOT's 2020 layer,
    2026-10-30: "6 year old data is too stale to rely on". The formula decides in the District;
    DDOT's level stays on the road panel beside it."""
    assert "ddot" in agency_lts.COMPARISON_ONLY
    for level in (1, 2, 3, 4, 5):
        result = agency_lts.apply(FORMULA, [AgencyRating("ddot", level)])
        assert (result.tier, result.half) == (FORMULA.tier, FORMULA.half)
        assert [r.agency for r in result.agency_ratings] == ["ddot"]
    # Montgomery's still sets the tier where it rates the road.
    assert agency_lts.apply(FORMULA, [AgencyRating("moco", 2)]).tier is Stress.LTS2


def test_no_rating_leaves_the_formula():
    assert agency_lts.apply(FORMULA, []) is FORMULA


def test_two_agencies_at_one_rank_take_the_higher():
    pick = agency_lts.chosen([AgencyRating("moco", 2), AgencyRating("moco", 3)])
    assert pick.level == 3


@pytest.mark.parametrize("level", [0.5, 5.5, 2.25, 0])
def test_unusable_levels_are_refused(level):
    with pytest.raises(ValueError):
        agency_lts.tier_of(level)


def test_the_rural_floor_ranks_above_an_agency():
    tags = {"highway": "unclassified", "name": "Davis Mill Road"}
    rated = agency_lts.apply(FORMULA, [AgencyRating("moco", 1)])
    floored = rural_floor(rated, tags, urban=False)
    assert floored.tier is Stress.LTS2
    assert floored.agency_ratings == rated.agency_ratings


def test_the_rural_floor_leaves_a_county_half_step_alone():
    tags = {"highway": "unclassified"}
    rated = agency_lts.apply(FORMULA, [AgencyRating("moco", 2.5)])
    assert rural_floor(rated, tags, urban=False) is rated


def test_internal_only_and_unrated_agencies_are_not_listed():
    """Arlington's layer is internal only; Alexandria's are cleared (CC0, 2026-10-16) but
    rate nothing, so the city's speeds reach the classifier as street facts instead."""
    assert not {"arlington", "alexandria"} & set(agency_lts.AGENCIES)


def test_the_rural_floor_raises_a_county_one_and_a_half_to_two():
    rated = agency_lts.apply(FORMULA, [AgencyRating("moco", 1.5)])
    floored = rural_floor(rated, {"highway": "unclassified"}, urban=False)
    assert (floored.tier, floored.half) == (Stress.LTS2, False)


def test_the_writer_records_every_rating_and_the_one_used():
    import json

    from pipeline import writers

    rated = agency_lts.apply(FORMULA, [AgencyRating("mdot-sha", 3), AgencyRating("moco", 2.5)])
    held = json.loads(writers._ratings_json(rated))
    assert held["used"] == "moco" and held["formula"] == 4
    assert [a["level"] for a in held["agencies"]] == [2.5, 3]
    assert writers._half(rated) is True
    floored = rural_floor(
        agency_lts.apply(FORMULA, [AgencyRating("moco", 1)]), {"highway": "track"}, urban=False
    )
    assert json.loads(writers._ratings_json(floored))["used"] == "rural floor"
    assert writers._ratings_json(FORMULA) is None


def _way(osm_id, coords, **tags):
    from pipeline.extract import Way

    return Way(osm_id, {"highway": "unclassified", **tags}, list(range(len(coords))), coords)


def test_the_rebuild_matches_each_agency_on_its_own(tmp_path):
    import json

    from pipeline import agency_ratings

    line = [(-77.30 + i * 0.001, 39.20) for i in range(11)]
    rows = [
        {
            "id": "moco-1-0",
            "agency": "moco",
            "level": 1,
            "name": "Davis Mill Road",
            "coordinates": line,
        },
        {
            "id": "sha-9-0",
            "agency": "mdot-sha",
            "level": 3,
            "name": "Davis Mill Road",
            "coordinates": line,
        },
    ]
    path = tmp_path / agency_ratings.FILE_NAME
    path.write_text(json.dumps(rows))
    features, ratings = agency_ratings.load(path)
    way = _way(42, line, name="Davis Mill Road")
    found = agency_ratings.ratings_by_way([way], [(42, line, False)], features, ratings)
    assert sorted(r.agency for r in found[42]) == ["mdot-sha", "moco"]
    assert agency_lts.chosen(found[42]).agency == "moco"


def test_a_way_takes_the_worst_level_of_one_agencys_records_along_it():
    # Hunt D5 (2026-11-08): a 1 km way 600 m on a county record at LTS 2 and 400 m on one at
    # LTS 4 took the record it lay along most (before: LTS 2, below the formula's 3). It now
    # takes the worst stretch, as the rest of the merge reads blocks and counts.
    from pipeline import agency_ratings, conflation
    from routemaker import agency_roads

    def stretch(start, end):
        return [(-77.10 + i * 0.0001, 39.10) for i in range(start, end + 1)]

    whole = stretch(0, 116)  # about 1 km at 8.6 m a step
    features = [
        conflation.RoadFeature(
            fid, stretch(a, b), agency_roads.RoadFacts(agency="moco", name="Big Road")
        )
        for fid, a, b in (("moco-a", 0, 70), ("moco-b", 70, 116))
    ]
    ratings = {"moco-a": AgencyRating("moco", 2), "moco-b": AgencyRating("moco", 4)}
    way = _way(1, whole, name="Big Road")
    found = agency_ratings.ratings_by_way([way], [(1, whole, False)], features, ratings)
    assert found[1] == (AgencyRating("moco", 4),)
    result = agency_lts.apply(StressResult(Stress.LTS3, "formula", ()), found[1])
    assert result.tier is Stress.LTS4


def test_the_worst_level_needs_a_stretch_and_a_ban_needs_the_most_of_the_way():
    from pipeline import agency_ratings
    from pipeline.conflation import BlockShare

    ratings = {
        "a": AgencyRating("mdot-sha", 2),
        "b": AgencyRating("mdot-sha", 4),
        "ban": AgencyRating("mdot-sha", 5),
    }
    # 60 m of a 1 km way (a record clipped past a junction) does not set the level...
    clipped = (BlockShare("a", 0.94, True), BlockShare("b", 0.06, True))
    assert agency_ratings.worst_rating(clipped, ratings, 1000.0).level == 2
    # ...150 m does, and so does half of a short way.
    assert (
        agency_ratings.worst_rating(
            (BlockShare("a", 0.85, True), BlockShare("b", 0.15, True)), ratings, 1000.0
        ).level
        == 4
    )
    assert (
        agency_ratings.worst_rating(
            (BlockShare("a", 0.5, True), BlockShare("b", 0.5, True)), ratings, 80.0
        ).level
        == 4
    )
    # A ban on part of the way is not taken; on most of it, it is (as before).
    part = (BlockShare("a", 0.6, True), BlockShare("ban", 0.4, True))
    assert agency_ratings.worst_rating(part, ratings, 1000.0).level == 2
    most = (BlockShare("ban", 0.6, True), BlockShare("a", 0.4, True))
    assert agency_ratings.worst_rating(most, ratings, 1000.0).level == 5


def test_an_internal_only_agency_is_refused(tmp_path):
    import json

    from pipeline import agency_ratings

    path = tmp_path / agency_ratings.FILE_NAME
    path.write_text(
        json.dumps(
            [{"id": "a", "agency": "arlington", "level": 2, "coordinates": [[0, 0], [0, 1]]}]
        )
    )
    with pytest.raises(agency_ratings.AgencyRatingsInvalid):
        agency_ratings.load(path)


def test_no_file_means_no_ratings(tmp_path):
    from pipeline import agency_ratings

    assert agency_ratings.load(tmp_path / "absent.json") == ((), {})


# --- The owner's order end to end: owner and community rows over every agency -----


def _stress_row(way, tier, adjustment_id, **extra):
    from pipeline.overrides import Override

    value = {
        "tier": tier,
        "adjustment_id": adjustment_id,
        "category": "other",
        "visibility": "hidden",
        "annotation_status": "approved",
        "display": "route_only",
        **extra,
    }
    return Override(kind="stress", osm_way_id=way, value=value, reason="r")


def test_an_owner_row_outranks_a_county_5_and_keeps_every_rating():
    """Darnestown Rd (the owner, 2026-10-14: "LTS 4" over Montgomery's LTS 5)."""
    import json

    from pipeline import overrides, writers

    rated = agency_lts.apply(FORMULA, [AgencyRating("moco", 5), AgencyRating("mdot-sha", 4)])
    assert (rated.tier, rated.half) == (Stress.LTS4, True)
    by_way = {5970658: rated}
    applied, _ = overrides.apply_stress(by_way, [_stress_row(5970658, 4, "darnestown-road-lts4")])
    assert applied == 1
    result = by_way[5970658]
    assert result.tier is Stress.LTS4
    held = json.loads(writers._ratings_json(result))
    assert held["used"] == "owner"
    assert held["override"] == {"source": "owner", "name": "Owner", "level": 4}
    assert [a["level"] for a in held["agencies"]] == [5, 4]
    assert held["formula"] == 4


def test_a_community_row_outranks_an_agency_and_says_so():
    import json

    from pipeline import overrides, writers

    by_way = {7: agency_lts.apply(FORMULA, [AgencyRating("moco", 3)])}
    overrides.apply_stress(by_way, [_stress_row(7, 2, "community-quiet-lane", half=True)])
    held = json.loads(writers._ratings_json(by_way[7]))
    assert held["used"] == "community"
    assert held["override"]["level"] == 2.5


def test_a_county_row_loaded_as_an_override_is_the_countys():
    """Montgomery's LTS 5 rows of 2026-10-01 are the county's rating, not the owner's."""
    import json

    from pipeline import overrides, writers

    by_way = {9: agency_lts.apply(FORMULA, [AgencyRating("moco", 5)])}
    overrides.apply_stress(by_way, [_stress_row(9, 5, "moco-lts5-airpark-road")])
    assert json.loads(writers._ratings_json(by_way[9]))["used"] == "moco"


@pytest.mark.parametrize(
    ("adjustment_id", "source"),
    [
        ("moco-lts5-darnestown-road", "moco"),
        ("mdot-sha-us-29", "mdot-sha"),
        ("ddot-k-st", "ddot"),
        ("community-quiet-lane", "community"),
        ("darnestown-road-lts4", "owner"),
        ("edit-12", "owner"),
        (None, "owner"),
    ],
)
def test_whose_rating_an_override_row_is(adjustment_id, source):
    assert agency_lts.adjustment_source(adjustment_id) == source


def test_every_source_has_a_name_the_panel_shows():
    names = {agency_lts.source_name(s) for s in ("moco", "mdot-sha", "ddot", "owner", "community")}
    assert names == {"Montgomery County Planning", "MDOT SHA", "DDOT", "Owner", "Community"}


def test_with_no_agency_rating_the_formula_stands_and_nothing_is_recorded():
    from pipeline import writers

    assert agency_lts.apply(FORMULA, ()) is FORMULA
    assert writers._ratings_json(FORMULA) is None


@pytest.mark.parametrize("level", [1.5, 2.5, 3.5, 4.5])
def test_every_half_step_maps_one_to_one(level):
    result = agency_lts.apply(FORMULA, [AgencyRating("moco", level)])
    assert int(result.tier) + (0.5 if result.half else 0) == level


def test_the_state_rates_where_the_county_does_not():
    result = agency_lts.apply(FORMULA, [AgencyRating("mdot-sha", 2)])
    assert result.tier is Stress.LTS2 and "MDOT SHA" in result.rule


def test_a_state_avoid_under_a_county_rating_takes_the_county():
    """County over state holds at LTS 5 as well: the county's own level is used."""
    result = agency_lts.apply(FORMULA, [AgencyRating("mdot-sha", 5), AgencyRating("moco", 3)])
    assert result.tier is Stress.LTS3


def test_the_rural_floor_never_lowers_an_agency_avoid(monkeypatch):
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset())  # the switch off
    rated = agency_lts.apply(FORMULA, [AgencyRating("ddot", 5)])
    assert rural_floor(rated, {"highway": "unclassified"}, urban=False).tier is Stress.AVOID


# --- The installer: Montgomery's 0.5 is no rating -----------------------------------


def _moco_feature(objectid, level, **props):
    return {
        "type": "Feature",
        "properties": {
            "OBJECTID": objectid,
            "STATUS": "Existing",
            "LTS_EXIST": level,
            "STREET_NAME": "Davis Mill",
            "STREET_TYPE": "Rd",
            **props,
        },
        "geometry": {"type": "LineString", "coordinates": [[-77.2, 39.2], [-77.19, 39.2]]},
    }


def test_the_installer_drops_moco_none_and_keeps_half_steps_and_avoid(tmp_path):
    import importlib.util
    import json
    from collections import Counter

    from rebuild_fixtures import REPO

    spec = importlib.util.spec_from_file_location(
        "install_agency_lts", REPO / "scripts" / "install_agency_lts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    layer = tmp_path / "moco-bicycle-lts"
    layer.mkdir()
    features = [
        _moco_feature(1, 0.5),
        _moco_feature(2, 2.5),
        _moco_feature(3, 5),
        _moco_feature(4, 1, BIKEWAY="Sidepath"),
        _moco_feature(5, 3, STATUS="Proposed"),
    ]
    (layer / "moco-bicycle-lts.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features})
    )
    dropped = Counter()
    rows = list(module.moco(tmp_path, dropped))
    assert {row["id"]: row["level"] for row in rows} == {"moco-2-0": 2.5, "moco-3-0": 5.0}
    assert rows[0]["name"] == "Davis Mill Rd"
    assert dropped["moco: no rating (0.5 'None')"] == 1


# --- agency-lts.json: the DDOT and MDOT SHA readers, and the rebuild's refusal ---------


def _installer():
    import importlib.util

    from rebuild_fixtures import REPO

    spec = importlib.util.spec_from_file_location(
        "install_agency_lts", REPO / "scripts" / "install_agency_lts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _layer(datasets, slug, rows):
    import json

    (datasets / slug).mkdir(parents=True, exist_ok=True)
    features = [
        {
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "LineString", "coordinates": [[-77.03, 38.9], [-77.031, 38.901]]},
        }
        for props in rows
    ]
    (datasets / slug / f"{slug}.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features})
    )


def test_the_ddot_reader_takes_the_four_levels_and_drops_no_rating(tmp_path):
    from collections import Counter

    module = _installer()
    _layer(
        tmp_path,
        "ddot-lts-2020",
        [
            {"OBJECTID": 1, "LTS": 1, "ST_NAME": "16TH ST NW"},
            {"OBJECTID": 2, "LTS": "4"},
            {"OBJECTID": 3, "LTS": 0},
            {"OBJECTID": 4, "LTS": None},
            {"OBJECTID": 5, "LTS": "LTS 3"},
        ],
    )
    dropped = Counter()
    rows = list(module.ddot(tmp_path, dropped))
    assert {r["id"]: r["level"] for r in rows} == {
        "ddot-1-0": 1.0,
        "ddot-2-0": 4.0,
        "ddot-5-0": 3.0,
    }
    assert rows[0]["agency"] == "ddot" and rows[0]["name"] == "16TH ST NW"
    assert dropped["ddot: no rating (0 or empty)"] == 2
    assert all(agency_lts.level_problem(r["level"]) is None for r in rows)


def test_the_ddot_reader_refuses_a_layer_without_a_known_level_field(tmp_path):
    from collections import Counter

    module = _installer()
    _layer(tmp_path, "ddot-lts-2020", [{"OBJECTID": 1, "STRESS": 2}])
    with pytest.raises(SystemExit, match="its fields are OBJECTID, STRESS"):
        list(module.ddot(tmp_path, Counter()))
    # Named by hand, the field is read.
    assert [r["level"] for r in module.ddot(tmp_path, Counter(), field="STRESS")] == [2.0]


def test_the_ddot_reader_refuses_a_level_off_the_scale(tmp_path):
    from collections import Counter

    module = _installer()
    _layer(tmp_path, "ddot-lts-2020", [{"OBJECTID": 7, "LTS": 6}])
    with pytest.raises(SystemExit, match="record 7: LTS 6 is not 1 to 5"):
        list(module.ddot(tmp_path, Counter()))


def test_the_ddot_reader_leaves_100_out_as_not_rated(tmp_path):
    """The owner's ruling, 2026-10-17: "DDOT 100 as not rated"."""
    from collections import Counter

    module = _installer()
    _layer(tmp_path, "ddot-lts-2020", [{"OBJECTID": 1, "LTS": 100}, {"OBJECTID": 2, "LTS": 2}])
    dropped = Counter()
    assert [r["id"] for r in module.ddot(tmp_path, dropped)] == ["ddot-2-0"]
    assert dropped["ddot: not rated (100)"] == 1


def test_the_mdot_sha_reader_maps_its_scale(tmp_path):
    """LTS_ADJUSTED: 0 a shared-use path and 9 missing data are no rating; 1 to 4 as they
    are; 5, bicycle access prohibited, is our 5 (Avoid)."""
    from collections import Counter

    module = _installer()
    _layer(
        tmp_path,
        "mdot-lts",
        [
            {"OBJECTID": 1, "LTS_SCORE": 4, "LTS_ADJUSTED": 2},
            {"OBJECTID": 2, "LTS_SCORE": 9, "LTS_ADJUSTED": 0},
            {"OBJECTID": 3, "LTS_SCORE": 9, "LTS_ADJUSTED": 9},
            {"OBJECTID": 4, "LTS_SCORE": 5, "LTS_ADJUSTED": 5},
            {"OBJECTID": 5, "LTS_SCORE": 3, "LTS_ADJUSTED": None},
            {"OBJECTID": 6, "LTS_SCORE": 4, "LTS_ADJUSTED": 4.0},
        ],
    )
    dropped = Counter()
    rows = list(module.mdot_sha(tmp_path, dropped, rules=frozenset()))
    assert {r["id"]: r["level"] for r in rows} == {
        "mdot-sha-1-0": 2.0,
        "mdot-sha-4-0": 5.0,
        "mdot-sha-6-0": 4.0,
    }
    assert {r["agency"] for r in rows} == {"mdot-sha"} and rows[0]["name"] is None
    assert dropped == Counter(
        {
            "mdot-sha: shared-use path (0)": 1,
            "mdot-sha: missing data (9)": 1,
            "mdot-sha: no adjusted score": 1,
        }
    )


def test_the_installer_writes_all_three_agencies_the_rebuild_requires(tmp_path, monkeypatch):
    import json
    import sys

    from pipeline import agency_ratings

    module = _installer()
    _layer(tmp_path, "moco-bicycle-lts", [_moco_feature(2, 2.5)["properties"]])
    _layer(tmp_path, "ddot-lts-2020", [{"OBJECTID": 1, "LTS": 2}])
    _layer(tmp_path, "mdot-lts", [{"OBJECTID": 1, "LTS_ADJUSTED": 3}])
    out = tmp_path / "agency-lts.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "x",
            "--datasets",
            str(tmp_path),
            "--out",
            str(out),
            "--mdot-as-published",
            "moco",
            "ddot",
            "mdot-sha",
        ],
    )
    assert module.main() == 0
    assert {r["agency"] for r in json.loads(out.read_text())} == {"moco", "ddot", "mdot-sha"}
    _features, ratings = agency_ratings.load(out, required=True)
    assert sorted(r.agency for r in ratings.values()) == ["ddot", "mdot-sha", "moco"]


def test_the_installer_refuses_an_agency_with_no_usable_record(tmp_path, monkeypatch):
    import sys

    module = _installer()
    _layer(tmp_path, "mdot-lts", [{"OBJECTID": 1, "LTS_ADJUSTED": 0}])
    out = tmp_path / "agency-lts.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["x", "--datasets", str(tmp_path), "--out", str(out), "--mdot-as-published", "mdot-sha"],
    )
    with pytest.raises(SystemExit, match="mdot-sha: no usable record"):
        module.main()
    assert not out.exists()


def _row(agency, n=1):
    return {
        "id": f"{agency}-{n}-0",
        "agency": agency,
        "level": 2,
        "name": None,
        "coordinates": [[-77.0, 38.9], [-77.001, 38.901]],
    }


@pytest.mark.parametrize(
    "rows, message",
    [
        (None, "is absent"),
        ([], "is empty"),
        ([_row("moco")], "has no record from ddot, mdot-sha"),
    ],
)
def test_a_required_file_absent_empty_or_short_an_agency_is_refused(tmp_path, rows, message):
    import json

    from pipeline import agency_ratings

    path = tmp_path / "agency-lts.json"
    if rows is not None:
        path.write_text(json.dumps(rows))
    with pytest.raises(agency_ratings.AgencyRatingsMissing, match=message):
        agency_ratings.load(path, required=True)
    # Not required (REBUILD_ALLOW_NO_AGENCY_LTS, or a test's own rows): a warning only.
    features, _ratings = agency_ratings.load(path)
    assert len(features) == (len(rows) if rows else 0)


def test_the_rebuilds_reference_load_refuses_without_the_ratings(tmp_path):
    import json

    from pipeline import agency_ratings
    from pipeline.run import ReferenceData

    for name, body in (("urban-areas.json", []), ("crossings.json", []), ("volume.json", [])):
        (tmp_path / name).write_text(json.dumps(body))
    with pytest.raises(agency_ratings.AgencyRatingsMissing, match="REBUILD_ALLOW_NO_AGENCY_LTS"):
        ReferenceData.load(tmp_path, require_agency_lts=True)
    assert ReferenceData.load(tmp_path).agency_lts_features == ()
    (tmp_path / agency_ratings.FILE_NAME).write_text(
        json.dumps([_row("moco"), _row("ddot"), _row("mdot-sha")])
    )
    loaded = ReferenceData.load(tmp_path, require_agency_lts=True)
    assert len(loaded.agency_lts_features) == 3


def test_the_weekly_rebuild_requires_the_ratings_unless_opted_out():
    """The weekly task's context: `require_agency_lts` is the switch's opposite."""
    import inspect

    from config import procrastinate

    source = inspect.getsource(procrastinate)
    assert "require_agency_lts=not settings.REBUILD_ALLOW_NO_AGENCY_LTS" in source


def test_the_ddot_level_field_is_found_on_any_record_not_only_the_first(tmp_path):
    from collections import Counter

    module = _installer()
    _layer(tmp_path, "ddot-lts-2020", [{"OBJECTID": 1}, {"OBJECTID": 2, "LTS": 3}])
    dropped = Counter()
    assert [r["id"] for r in module.ddot(tmp_path, dropped)] == ["ddot-2-0"]
    assert dropped["ddot: no rating (0 or empty)"] == 1
    assert "LTS_SCORE" not in module.DDOT_LEVEL_FIELDS, "MDOT's preliminary score's name"


def test_a_mapped_facility_sets_ddots_2020_rating_aside(monkeypatch) -> None:
    """The owner, 2026-10-21, of 14th Street NW, choosing "Formula wins where newer": DDOT's 2020
    layer predates lanes built since, so where a bike facility is mapped the formula's tier stands;
    the rating is still recorded for the road panel."""
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset())  # the switch off
    lane = StressResult(Stress.LTS2, "bike lane, 25 mph", ())
    result = agency_lts.apply(lane, [AgencyRating("ddot", 4)], facility_mapped=True)
    assert result.tier is Stress.LTS2
    assert result.agency_ratings == (AgencyRating("ddot", 4),)
    assert agency_lts.SUPERSEDED_WHERE_FACILITY["ddot"] in result.rule
    assert (result.formula_tier, result.formula_rule) == (Stress.LTS2, "bike lane, 25 mph")
    # The road panel says the classifier's estimate is used, not DDOT's, and why.
    held = json.loads(writers._ratings_json(result))
    assert held["used"] == agency_lts.FORMULA_USED and held["formula"] == 2
    rows = segment_info.rating_rows({"stress_ratings": json.dumps(held)})
    assert not any("(used" in row["value"] for row in rows if "DDOT" in row["label"])
    used = [row["value"] for row in rows if row["label"] == "Used"]
    assert used and used[0].startswith("Not yet rated; estimated from the LTS tables.")
    # With no facility mapped DDOT's level is used, as before.
    assert agency_lts.apply(lane, [AgencyRating("ddot", 4)]).tier is Stress.LTS4


def test_a_painted_lane_on_a_road_ddot_rated_higher_takes_the_level_its_traffic_gives(
    monkeypatch,
) -> None:
    """The owner, 2026-10-30, of R Street's painted blocks: "I think formula wins on most of
    them, but make the higher cars/day ones, 2.5"; and 2026-10-31 of the DC review's rules
    (`ddot_rules.painted_lane_level`): "I agree with these"."""
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset())  # the switch off
    # Thomas Circle NW, 14th St to M St: three lanes one way beside the lane.
    busy = StressResult(
        Stress.LTS1, "bike lane, 25 mph", (), volume_aadt=24_499, lanes=3, oneway=True
    )
    result = agency_lts.apply(
        busy, [AgencyRating("ddot", 4)], facility_mapped=True, painted_lane=True
    )
    assert (result.tier, result.half) == (Stress.LTS3, True)
    assert (result.formula_tier, result.formula_rule) == (Stress.LTS1, "bike lane, 25 mph")
    held = json.loads(writers._ratings_json(result))
    assert held["used"] == "ddot"
    rows = segment_info.rating_rows({"stress_ratings": json.dumps(held)})
    assert any("read as LTS 3.5" in row["value"] for row in rows)
    # Quieter beside the lane, the formula's level: R Street at 3,942 a day.
    quiet = agency_lts.apply(
        StressResult(Stress.LTS2, "x", (), volume_aadt=3_942),
        [AgencyRating("ddot", 3)],
        facility_mapped=True,
        painted_lane=True,
    )
    assert (quiet.tier, quiet.half) == (Stress.LTS2, False)
    assert agency_lts.set_aside(quiet.rule) == {"ddot"}
    # A protected lane: the formula's.
    kept = agency_lts.apply(
        StressResult(Stress.LTS1, "x", (), volume_aadt=24_499), [AgencyRating("ddot", 4)],
        facility_mapped=True, painted_lane=False,
    )  # fmt: skip
    assert (kept.tier, kept.half) == (Stress.LTS1, False)


def test_a_ddot_rating_calmer_than_the_formula_stands_on_a_lane(monkeypatch) -> None:
    """Only a rating above the formula's is set aside: a lane built since makes a road calmer,
    and on a painted multilane street DDOT's calmer level stands (RL-3, 2026-10-16)."""
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", frozenset())  # the switch off
    multilane = StressResult(Stress.LTS3, "bike lane, two-way floor", ())
    result = agency_lts.apply(
        multilane, [AgencyRating("ddot", 2)], facility_mapped=True, painted_lane=True
    )
    assert result.tier is Stress.LTS2
    assert json.loads(writers._ratings_json(result))["used"] == "ddot"


def test_a_set_aside_rating_gives_way_to_the_next_agency() -> None:
    lane = StressResult(Stress.LTS2, "bike lane, 25 mph", ())
    both = [AgencyRating("ddot", 4), AgencyRating("mdot-sha", 3)]
    result = agency_lts.apply(lane, both, facility_mapped=True)
    assert result.tier is Stress.LTS3
    assert json.loads(writers._ratings_json(result))["used"] == "mdot-sha"


def test_a_mapped_facility_does_not_set_aside_a_current_agency() -> None:
    result = agency_lts.apply(FORMULA, [AgencyRating("moco", 2)], facility_mapped=True)
    assert result.tier is Stress.LTS2


def test_the_ddot_set_aside_reads_the_tags_the_formula_read(tmp_path, monkeypatch):
    """Review 2026-10-29: a lane only the District's street layer records (the overlay) set
    the formula's tier but not DDOT's set-aside, which read the way's raw OSM tags."""
    from test_review_rl_ratings import LANE, PLAIN, SIX_LANE, stage_context

    from pipeline import run as run_module
    from pipeline.rebuild import Stage
    from pipeline.run import build_handlers
    from routemaker import agency_roads

    context = stage_context(tmp_path, monkeypatch)
    monkeypatch.setattr(
        run_module.agency_ratings,
        "ratings_by_way",
        lambda ways, entries, features, ratings: {PLAIN: [AgencyRating("ddot", 4)]},
    )
    context.road_facts_by_way = {
        PLAIN: agency_roads.WayFacts(agency=agency_roads.DC_AGENCY, blocks=("block-1",))
    }
    overlaid = agency_roads.Overlay(tags={**SIX_LANE, **LANE}, sources={})
    monkeypatch.setattr(
        run_module.conflation,
        "overlay_road_facts",
        lambda ways, facts, divided, separate, **_: {PLAIN: overlaid},
    )
    build_handlers(context, load_overrides=lambda: [])[Stage.CLASSIFY_STRESS]()
    result = context.stress_by_way[PLAIN]
    # The formula's LTS 3 (the lane on a wide two-way street) stands; DDOT's 2020 level, from
    # before the lane, is set aside and kept for the panel.
    assert result.formula_tier is Stress.LTS3
    assert result.tier is Stress.LTS3
    assert agency_lts.set_aside(result.rule) == {"ddot"}
    assert result.agency_ratings == (AgencyRating("ddot", 4),)


@pytest.mark.parametrize("agency", ["ddot", "moco", "mdot-sha"])
@pytest.mark.parametrize("level", [1, 1.5, 2, 2.5, 3, 4, 4.5])
def test_no_agency_level_sets_a_tier(monkeypatch, agency, level) -> None:
    """The owner, 2026-11-13: "If the only row in why is agency, it's not a valid rating.
    Return it for rerating." and "MDOT had a 50 mph road with 20,000 cars as LTS1, safe for
    kids." Every agency's level is recorded beside the formula's and never used."""
    assert REAL_COMPARISON_ONLY == frozenset(agency_lts.AGENCIES)
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", REAL_COMPARISON_ONLY)
    result = agency_lts.apply(FORMULA, [AgencyRating(agency, level)])
    assert (result.tier, result.half) == (FORMULA.tier, FORMULA.half)
    assert [r.agency for r in result.agency_ratings] == [agency]


def test_mdot_shas_ban_is_still_read_with_every_level_comparison_only(monkeypatch) -> None:
    """A ban is access, not a level: MDOT SHA's 5 still marks the way closed to bicycles."""
    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", REAL_COMPARISON_ONLY)
    ban = AgencyRating("mdot-sha", 5)
    assert agency_lts.prohibiting([ban]) == ban
    assert agency_lts.chosen([ban, AgencyRating("moco", 2)]) is None


def test_with_every_level_comparison_only_the_report_and_panel_still_show_it(monkeypatch) -> None:
    """The RL-3 painted-lane report sets the agency's level beside the formula's, and the road
    panel records the formula as the one used (review of #1278)."""
    import json

    from pipeline import writers

    monkeypatch.setattr(agency_lts, "COMPARISON_ONLY", REAL_COMPARISON_ONLY)
    result = agency_lts.apply(FORMULA, [AgencyRating("moco", 2)])
    row = agency_lts.painted_lane_row(1, "Darnestown Rd", "MD", result)
    assert (row["scope"], row["agency"], row["agency_level"]) == ("MoCo", "moco", "2")
    assert row["differs"] == "yes"
    held = json.loads(writers._ratings_json(result))
    assert held["used"] == agency_lts.FORMULA_USED
    assert [a["agency"] for a in held["agencies"]] == ["moco"]
