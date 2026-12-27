"""The reference-data producers, and that what they produce is what the
rebuild loads.

`ReferenceData.load` read `<DATA_ROOT>/reference/{urban-areas,crossings,volume}.json`
and nothing in the repository, compose or docs put anything there: the
crossings fixture was checked in and installed by nothing, and the other two
had no producer. The test runs the script as an operator would and then loads
the result with the production loader.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from rebuild_fixtures import REPO, build_toy_extract

from pipeline.extract import close_writer

SCRIPT = REPO / "scripts" / "install_reference_data.py"

# Where a hand-built bridge way sits: on the Key Bridge, inside the region the
# crossings fixture is about. The resolvers match a row only against ways inside
# `variants.CROSSINGS_SCOPE`, and refuse a way with no location at all, so a way
# these tests expect to resolve has to be somewhere.
ON_THE_POTOMAC = [(-77.0707, 38.9006), (-77.0694, 38.9035)]


def geojson(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def test_the_script_installs_every_file_the_loader_requires(tmp_path) -> None:
    from pipeline.extract import read_ways
    from pipeline.run import ReferenceData

    extract = tmp_path / "source.osm.pbf"
    build_toy_extract(extract)

    # An urban area covering the trail and the track but not the road.
    urban = tmp_path / "urban.geojson"
    urban.write_text(
        json.dumps(
            geojson(
                [
                    {
                        "type": "Feature",
                        "properties": {"NAME20": "Washington, DC--VA--MD"},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-77.05, 38.905],
                                    [-77.025, 38.905],
                                    [-77.025, 38.93],
                                    [-77.05, 38.93],
                                    [-77.05, 38.905],
                                ]
                            ],
                        },
                    }
                ]
            )
        )
    )
    volume = tmp_path / "volume.geojson"
    volume.write_text(
        json.dumps(
            geojson(
                [
                    {
                        "type": "Feature",
                        "properties": {"OBJECTID": 7, "AADT": "12500"},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
                        },
                    },
                    {
                        "type": "Feature",
                        "properties": {"OBJECTID": 8, "AADT": None},
                        "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
                    },
                ]
            )
        )
    )

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--data-root",
            str(tmp_path / "data"),
            "--extract",
            str(extract),
            "--urban-areas",
            str(urban),
            "--volume",
            str(volume),
            "--volume-source",
            "vdot",
            "--volume-year",
            "2024",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    reference = tmp_path / "data" / "reference"
    assert (reference / "crossings.json").read_bytes() == (
        REPO / "fixtures" / "crossings" / "potomac-anacostia.json"
    ).read_bytes()

    ways = read_ways(extract)
    assert (reference / "urban-areas.geojson").exists(), "the polygons, placed at each rebuild"
    loaded = ReferenceData.load(reference, ways)
    assert loaded.urban_way_ids == {200, 300, 400, 500}, "the road outside the area is rural"
    assert len(loaded.volume_features) == 1, "a count with no AADT is not a count"
    feature = loaded.volume_features[0]
    # `state`, not `vdot`: the field is the precedence tier `conflate` ranks on,
    # and the agency name it used to carry is not in that vocabulary at all.
    assert (feature.aadt, feature.source, feature.year) == (12500, "state", 2024)
    assert feature.feature_id.startswith("vdot-"), "the agency survives in the feature id"
    # And in a field of its own, which is what reaches the segment table. While
    # only the tier was carried, the published derivative recorded "state" for
    # every count Virginia and Maryland published alike.
    assert feature.agency == "vdot"
    row = json.loads((reference / "volume.json").read_text())[0]
    assert (row["source"], row["agency"]) == ("state", "vdot")
    assert feature.coordinates == [(-77.02, 38.90), (-76.98, 38.90)]
    assert loaded.unmatched_crossings, "the toy extract has none of the real bridges"
    # Named, not just counted, and named from both halves of the union: a
    # `sidepath_only` row and a legality-only row, so neither resolver can go
    # quiet without this failing.
    assert "George Mason Memorial Bridge" in loaded.unmatched_crossings, (
        "the sidepath half reports its misses"
    )
    assert "Key Bridge" in loaded.unmatched_crossings, "and the mass-ride-only half"
    assert "Theodore Roosevelt Bridge" in loaded.unmatched_crossings, "and the legality half"
    fixture = json.loads((reference / "crossings.json").read_text())
    assert not any("ordinary_ride_penalty_way_ids" in row for row in fixture), (
        "the column is retired (2026-09-27)"
    )


def test_without_inputs_the_script_installs_the_fixture_and_names_what_is_missing(tmp_path) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path)], capture_output=True, text=True
    )
    assert result.returncode == 1
    assert (tmp_path / "reference" / "crossings.json").exists()
    assert "MISSING" in result.stderr and "urban-areas.json" in result.stderr
    assert "volume.json" in result.stderr
    assert Path(tmp_path / "reference" / "volume.json").exists() is False


class TestTheInstalledCrossingsMustBeTheImagesFixture:
    """`ReferenceData.load(..., checked_in_crossings=...)`: the rebuild reads the
    installed copy, so a copy older than the image's fixture is refused rather
    than built against, with the command that reinstalls it."""

    FIXTURE = REPO / "fixtures" / "crossings" / "potomac-anacostia.json"

    def reference(self, tmp_path: Path, crossings: bytes) -> Path:
        reference = tmp_path / "reference"
        reference.mkdir()
        (reference / "urban-areas.json").write_text("[]")
        (reference / "volume.json").write_text("[]")
        (reference / "crossings.json").write_bytes(crossings)
        return reference

    def test_the_installer_output_passes(self, tmp_path) -> None:
        from pipeline.run import ReferenceData

        subprocess.run(
            [sys.executable, str(SCRIPT), "--data-root", str(tmp_path)], capture_output=True
        )
        (tmp_path / "reference" / "urban-areas.json").write_text("[]")
        (tmp_path / "reference" / "volume.json").write_text("[]")
        ReferenceData.load(tmp_path / "reference", checked_in_crossings=self.FIXTURE)

    def test_the_same_rows_reindented_pass(self, tmp_path) -> None:
        from pipeline.run import ReferenceData

        rows = json.loads(self.FIXTURE.read_text())
        reference = self.reference(tmp_path, json.dumps(rows).encode())
        ReferenceData.load(reference, checked_in_crossings=self.FIXTURE)

    @pytest.mark.parametrize(
        "change",
        [
            # The live copy of 2026-09-25: Key Bridge sidepath-only, and no row
            # carrying roadway_mass_ride_only at all.
            lambda rows: [
                {
                    k: v
                    for k, v in dict(r, sidepath_only=True).items()
                    if k != "roadway_mass_ride_only"
                }
                if r["name"] == "Key Bridge"
                else r
                for r in rows
            ],
            lambda rows: rows[:-1],
            lambda rows: [dict(r, note="") if i == 0 else r for i, r in enumerate(rows)],
        ],
        ids=["the-2026-09-25-install", "a-row-missing", "a-note-changed"],
    )
    def test_a_copy_that_says_anything_else_is_refused(self, tmp_path, change) -> None:
        from pipeline.run import REINSTALL_CROSSINGS, InstalledCrossingsStale, ReferenceData

        rows = change(json.loads(self.FIXTURE.read_text()))
        reference = self.reference(tmp_path, json.dumps(rows, indent=2).encode())
        with pytest.raises(InstalledCrossingsStale) as refused:
            ReferenceData.load(reference, checked_in_crossings=self.FIXTURE)
        assert REINSTALL_CROSSINGS in str(refused.value)
        # And without the check the same copy loads, which is the case the
        # test contexts with synthetic rows rely on.
        ReferenceData.load(reference)

    def test_a_copy_with_the_retired_penalty_column_is_refused_even_unchecked(
        self, tmp_path
    ) -> None:
        """The 11th Street penalty's column was retired on 2026-09-27; an
        installed copy that still has it is an old one, refused by name even
        where the image's fixture is not handed in for comparison."""
        from pipeline.run import ReferenceData
        from pipeline.variants import MalformedCrossingRow

        rows = json.loads(self.FIXTURE.read_text())
        rows[0] = dict(rows[0], ordinary_ride_penalty_way_ids=[546096009])
        reference = self.reference(tmp_path, json.dumps(rows).encode())
        with pytest.raises(MalformedCrossingRow, match="retired"):
            ReferenceData.load(reference)

    def test_a_missing_checked_in_fixture_is_refused(self, tmp_path) -> None:
        from pipeline.run import ReferenceData, ReferenceDataMissing

        reference = self.reference(tmp_path, self.FIXTURE.read_bytes())
        with pytest.raises(ReferenceDataMissing, match="cannot be checked"):
            ReferenceData.load(reference, checked_in_crossings=tmp_path / "absent.json")

    def test_the_reinstall_command_is_the_one_the_runbook_gives(self) -> None:
        from pipeline.run import REINSTALL_CROSSINGS

        assert REINSTALL_CROSSINGS in (REPO / "docs" / "OPERATIONS.md").read_text()


def test_the_loader_separates_unmatched_crossings_from_unverified_names(tmp_path, caplog) -> None:
    """Two warnings, not one. "Not found in the extract" means the fixture's
    rules are inert on that bridge - the clip moved, or the name changed. "Found, but
    nobody has confirmed the spelling" means the match is believed rather than
    checked, which is the state every row in the shipped fixture is in while
    Overpass is blocked. An operator can act on the first and can only queue the
    second, so folding them into one line hides the distinction the fixture's
    `osm_names_verified` column exists to record.

    `unverified_crossing_names` existed and nothing called it.
    """
    import logging

    from pipeline.extract import Way, read_ways
    from pipeline.run import ReferenceData

    extract = tmp_path / "source.osm.pbf"
    build_toy_extract(extract)

    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "urban-areas.json").write_text("[]")
    (reference / "volume.json").write_text("[]")
    (reference / "crossings.json").write_bytes(
        (REPO / "fixtures" / "crossings" / "potomac-anacostia.json").read_bytes()
    )

    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        ReferenceData.load(reference, read_ways(extract))

    messages = [record.getMessage() for record in caplog.records]
    unmatched = [m for m in messages if "not found in the extract" in m]
    unverified = [m for m in messages if "not yet verified" in m]
    assert len(unmatched) == 1, messages
    assert len(unverified) == 1, messages
    assert unmatched[0] != unverified[0]

    # And the row that shows the two lists answer different questions: one the
    # extract does carry, under a spelling nobody has checked. It is off the
    # unmatched list and still on the unverified one.
    #
    # It used to be Arlington Memorial Bridge, on the reasoning that a row with
    # no `sidepath_only` flag could never be reported unmatched - which was
    # SF-D1 stated as an expectation: the legality half, which every row of the
    # fixture feeds, reported nothing at all, so "not sidepath-only" and "never
    # unmatched" were the same sentence. They are not any more, and a row that
    # genuinely resolves is what the distinction needs.
    (reference / "crossings.json").write_text(
        json.dumps(
            [
                {
                    "name": "Toy Bridge",
                    "osm_names": ["Toy Bridge"],
                    "osm_names_verified": False,
                    "sidepath_only": True,
                    "roadway_bicycle_legal": True,
                }
            ]
        )
    )
    resolvable = [
        Way(
            osm_id=9000,
            tags={"highway": "secondary", "bridge": "yes", "name": "Toy Bridge"},
            node_ids=[],
            coordinates=ON_THE_POTOMAC,
        )
    ]
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        loaded = ReferenceData.load(reference, resolvable)

    messages = [record.getMessage() for record in caplog.records]
    assert not [m for m in messages if "not found in the extract" in m], messages
    assert loaded.unmatched_crossings == ()
    assert loaded.sidepath_bridge_ids == frozenset({9000})
    assert "Toy Bridge" in [m for m in messages if "not yet verified" in m][0]


def test_the_loader_names_crossings_only_the_legality_column_asks_about(tmp_path, caplog) -> None:
    """SF-D1: the warning covers both resolvers, not just the sidepath half.

    `resolve_sidepath_bridge_ids` reported its misses and
    `resolve_bridge_bicycle_legality` reported nothing at all, so the only
    crossings a rebuild ever named were the four `sidepath_only` rows. The other
    fourteen - every row whose whole effect on the graph is `rm:bridge_bicycle`,
    the Theodore Roosevelt Bridge included - could resolve against nothing and
    reach no log anywhere.

    The reviewer's scenario, run here: an extract carrying only the four
    sidepath bridges. The sidepath half has nothing to report, and the fourteen
    legality rows must still be named.
    """
    import logging

    from pipeline.extract import Way
    from pipeline.run import ReferenceData
    from pipeline.variants import crossing_names

    rows = json.loads((REPO / "fixtures" / "crossings" / "potomac-anacostia.json").read_text())
    sidepath_rows = [row for row in rows if row["sidepath_only"]]
    legality_only = sorted(
        row["name"]
        for row in rows
        if not row["sidepath_only"] and row["roadway_bicycle_legal"] is not None
    )
    # Two of the fifteen are pinned by way id; this extract carries neither
    # pinned way, so they are named in the same warning as the name misses.
    # Three sidepath rows and fifteen legality-only rows since 2026-09-26, when
    # the owner put a mass ride on the Key Bridge roadway and decided Chain
    # Bridge is not a mass-ride crossing.
    assert len(sidepath_rows) == 3 and len(legality_only) == 15, "the fixture's two halves"

    ways = [
        Way(
            osm_id=7000 + index,
            tags={"highway": "secondary", "bridge": "yes", "name": crossing_names(row)[0]},
            node_ids=[],
            coordinates=ON_THE_POTOMAC,
        )
        for index, row in enumerate(sidepath_rows)
    ]

    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "urban-areas.json").write_text("[]")
    (reference / "volume.json").write_text("[]")
    (reference / "crossings.json").write_bytes(
        (REPO / "fixtures" / "crossings" / "potomac-anacostia.json").read_bytes()
    )

    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        loaded = ReferenceData.load(reference, ways)

    unmatched = [m for m in (r.getMessage() for r in caplog.records) if "not found in" in m]
    assert len(unmatched) == 1, "one warning over the union of both resolvers"
    for name in legality_only:
        assert name in unmatched[0], f"{name} resolved against nothing and was reported nowhere"
    assert "Theodore Roosevelt Bridge" in unmatched[0]
    # And the sidepath half has nothing to add: every one of its rows is here.
    for row in sidepath_rows:
        assert row["name"] not in loaded.unmatched_crossings
    assert sorted(loaded.unmatched_crossings) == legality_only


def test_a_pinned_way_the_extract_lacks_joins_the_one_warning(tmp_path, caplog) -> None:
    """Owner decision, 2026-09-25: the rebuild warns when a pinned `osm_way_id`
    is not in the extract - in the one union warning, not a line of its own,
    and without refusing the rebuild."""
    import logging

    from pipeline.extract import Way
    from pipeline.run import ReferenceData

    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "urban-areas.json").write_text("[]")
    (reference / "volume.json").write_text("[]")
    (reference / "crossings.json").write_text(
        json.dumps(
            [
                {"name": "Pinned Present", "osm_way_id": 8201, "roadway_bicycle_legal": False},
                {"name": "Pinned Absent", "osm_way_id": 8202, "roadway_bicycle_legal": False},
                {
                    "name": "Named Absent",
                    "osm_names": ["Nowhere Bridge"],
                    "roadway_bicycle_legal": True,
                },
            ]
        )
    )
    ways = [Way(osm_id=8201, tags={"highway": "service"}, node_ids=[])]

    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        loaded = ReferenceData.load(reference, ways)

    warnings = [m for m in (r.getMessage() for r in caplog.records) if "not found in" in m]
    assert len(warnings) == 1, "one warning over every miss"
    assert "Pinned Absent" in warnings[0] and "Named Absent" in warnings[0]
    assert "Pinned Present" not in warnings[0]
    assert loaded.unmatched_crossings == ("Named Absent", "Pinned Absent")
    assert loaded.bridge_bicycle_legal == {8201: False, 8202: False}, "still honoured"


def test_the_loader_names_a_crossing_only_the_sidepath_column_asks_about(tmp_path) -> None:
    """The other half of the union, which nothing stated.

    The union was added for the legality half, and every row of the shipped
    fixture carries a legality opinion - so in every test that uses it the
    legality half already names all eighteen crossings and the sidepath half
    adds nothing a reviewer could see. Dropping `unmatched_sidepath` from the
    union left the whole suite green.

    It is not the same list. A row is read by the sidepath half when
    `sidepath_only` is set and by the legality half when
    `roadway_bicycle_legal` is not None, and a bridge can be reached only by
    its sidepath while nobody has yet recorded whether the roadway itself bars
    bicycles - which is exactly the row whose `null` keeps the pipeline from
    injecting a legality tag it has no backing for. Miss that row and the
    no-trail variant treats the bridge as a roadway, which is the defect the
    sidepath column exists to prevent, and nothing says so.
    """
    from pipeline.extract import Way
    from pipeline.run import ReferenceData

    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "urban-areas.json").write_text("[]")
    (reference / "volume.json").write_text("[]")
    (reference / "crossings.json").write_text(
        json.dumps(
            [
                {
                    "name": "Sidepath Bridge",
                    "osm_names": ["Sidepath Bridge"],
                    "osm_names_verified": True,
                    "sidepath_only": True,
                    "roadway_bicycle_legal": None,
                },
                {
                    "name": "Roadway Bridge",
                    "osm_names": ["Roadway Bridge"],
                    "osm_names_verified": True,
                    "sidepath_only": False,
                    "roadway_bicycle_legal": True,
                },
            ]
        )
    )
    # The extract carries the legality row's bridge and not the sidepath row's,
    # so the legality half has nothing to report and the sidepath half has one
    # thing to report.
    ways = [
        Way(
            osm_id=8100,
            tags={"highway": "secondary", "bridge": "yes", "name": "Roadway Bridge"},
            node_ids=[],
            coordinates=ON_THE_POTOMAC,
        )
    ]

    loaded = ReferenceData.load(reference, ways)

    assert loaded.unmatched_crossings == ("Sidepath Bridge",)
    assert loaded.bridge_bicycle_legal == {8100: True}, "the legality half resolved"
    assert loaded.sidepath_bridge_ids == frozenset(), "and the sidepath row matched nothing"


def test_the_mass_ride_only_half_reports_its_own_misses(tmp_path) -> None:
    """`roadway_mass_ride_only` is a third column read by a third resolver, and
    its misses join the one union warning like the other two. The row here has
    no legality opinion and no sidepath flag, so if this half went quiet
    nothing else would name it - and a mass-ride-only roadway the extract does
    not carry is one the standard and e-bike variants are not barring."""
    from pipeline.extract import Way
    from pipeline.run import ReferenceData

    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "urban-areas.json").write_text("[]")
    (reference / "volume.json").write_text("[]")
    rows = [
        {
            "name": "Parade Bridge",
            "osm_names": ["Parade Bridge"],
            "osm_names_verified": True,
            "sidepath_only": False,
            "roadway_mass_ride_only": True,
            "roadway_bicycle_legal": None,
        }
    ]
    (reference / "crossings.json").write_text(json.dumps(rows))

    loaded = ReferenceData.load(reference, [])
    assert loaded.unmatched_crossings == ("Parade Bridge",)
    assert loaded.mass_ride_only_bridge_ids == frozenset()

    way = Way(
        osm_id=8200,
        tags={"highway": "primary", "bridge": "yes", "name": "Parade Bridge"},
        node_ids=[],
        coordinates=ON_THE_POTOMAC,
    )
    loaded = ReferenceData.load(reference, [way])
    assert loaded.unmatched_crossings == ()
    assert loaded.mass_ride_only_bridge_ids == frozenset({8200})


def line_feature(coordinates: list[list[float]], aadt: str, object_id: int = 1) -> dict:
    return {
        "type": "Feature",
        "properties": {"OBJECTID": object_id, "AADT": aadt},
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


def install(tmp_path: Path, *args: str):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data"), *args],
        capture_output=True,
        text=True,
    )


class TestTwoAgenciesCoveringTheSameRoad:
    """`--volume` is repeatable, and what it writes is a precedence tier.

    Two defects, one symptom. The option was single-valued and the file was
    rewritten per flag, so installing DDOT after VDOT left one agency in it -
    and the region has three count-publishing agencies whose disagreements are
    the whole reason `conflate` has a precedence rule. And the rows carried the
    agency's own name in the `source` field, while
    `conflation.SOURCE_PRECEDENCE` is ("locality", "state", "osm"): every real
    source fell off the end of that tuple to equal lowest precedence, so the
    locality-over-state rule could not fire even once both agencies were in the
    file.
    """

    def test_a_ddot_and_a_vdot_count_on_one_way_resolve_to_the_localitys(self, tmp_path) -> None:
        """End to end: two agency files in, one installed volume.json, loaded by
        the production loader and conflated by the production matcher against a
        way both counts cover. The DDOT count is deliberately the *worse* match
        on geometry - drawn further from the way than VDOT's - so only
        precedence can produce the expected answer."""
        from pipeline.conflation import conflate
        from pipeline.extract import read_ways
        from pipeline.run import ReferenceData

        extract = tmp_path / "source.osm.pbf"
        build_toy_extract(extract)
        # Way 100 in the toy extract: (-77.02, 38.90) to (-76.98, 38.90).
        vdot = tmp_path / "vdot.geojson"
        vdot.write_text(
            json.dumps(geojson([line_feature([[-77.02, 38.90], [-76.98, 38.90]], "24000")]))
        )
        ddot = tmp_path / "ddot.geojson"
        ddot.write_text(
            json.dumps(geojson([line_feature([[-77.02, 38.90004], [-76.98, 38.90004]], "9000", 2)]))
        )

        result = install(
            tmp_path,
            "--volume", str(vdot), "--volume-source", "vdot", "--volume-year", "2024",
            "--volume", str(ddot), "--volume-source", "ddot", "--volume-year", "2024",
        )  # fmt: skip
        assert "MISSING" in result.stderr, "urban-areas is still absent"
        rows = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        assert len(rows) == 2, "the second --volume did not overwrite the first"
        assert {row["source"] for row in rows} == {"state", "locality"}

        (tmp_path / "data" / "reference" / "urban-areas.json").write_text("[]")
        (tmp_path / "data" / "reference" / "crossings.json").write_text("[]")
        reference = ReferenceData.load(tmp_path / "data" / "reference")

        ways = [(w.osm_id, w.coordinates, False) for w in read_ways(extract) if w.osm_id == 100]
        matched = conflate(ways, reference.volume_features).matched
        assert matched[100].aadt == 9000, "the locality's own survey outranks the state's"
        assert matched[100].source == "locality"
        # The tier decided the contest; the agency is what says who won it, and
        # the two are separate fields because they answer separate questions.
        assert matched[100].agency == "ddot"
        assert {row["agency"] for row in rows} == {"vdot", "ddot"}

    def test_an_unplaced_agency_is_refused_rather_than_ranked_last(self, tmp_path) -> None:
        """Defaulting an unknown agency to "no precedence" is a silent guess at
        which of two agencies wins on a road they both cover, which is the one
        decision this vocabulary exists to make."""
        volume = tmp_path / "counts.geojson"
        volume.write_text(json.dumps(geojson([line_feature([[0, 0], [1, 1]], "100")])))
        result = install(tmp_path, "--volume", str(volume), "--volume-source", "sha-of-narnia")
        assert result.returncode != 0
        assert "unknown --volume-source" in result.stderr
        assert "ddot" in result.stderr and "vdot" in result.stderr

    @pytest.mark.parametrize(
        ("typed", "recorded"),
        [("VDOT", "vdot"), (" vdot ", "vdot"), ("mdsha", "mdot-sha"), ("MDSHA", "mdot-sha")],
    )
    def test_one_agency_is_recorded_under_one_name_however_it_was_typed(
        self, tmp_path, typed, recorded
    ) -> None:
        """The tier lookup was casefolded and the recorded agency was the raw
        argument, and `mdsha` was a second key for the agency `mdot-sha` names.
        So one agency's counts reached `volume_source` as several strings - the
        text column has no vocabulary to catch it - and a query for the segments
        a conditionally licensed source influenced found some of them."""
        volume = tmp_path / "counts.geojson"
        volume.write_text(json.dumps(geojson([line_feature([[0, 0], [1, 1]], "100")])))
        result = install(tmp_path, "--volume", str(volume), "--volume-source", typed)
        assert "unknown --volume-source" not in result.stderr, result.stderr
        (row,) = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        assert row["agency"] == recorded, row
        assert row["id"].startswith(f"{recorded}-"), row["id"]
        assert row["source"] == "state"

    def test_every_accepted_spelling_names_an_agency_the_tiers_place(self) -> None:
        """The alias table and the tier table agree: an alias resolves to an
        agency with a tier, and no agency is also an alias of another."""
        import importlib.util

        spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for alias, agency in module.AGENCY_ALIASES.items():
            assert agency in module.SOURCE_TIERS, (alias, agency)
            assert alias not in module.SOURCE_TIERS, f"{alias} is both an alias and an agency"
        for spelling in [*module.SOURCE_TIERS, *module.AGENCY_ALIASES]:
            for typed in (spelling, spelling.upper(), f" {spelling}\t"):
                assert module.canonical_agency(typed) in module.SOURCE_TIERS, typed

    def test_the_agency_has_no_default_and_is_refused_when_omitted(self, tmp_path) -> None:
        """`--volume-source` used to default to "vdot".

        The agency decides the precedence tier and the precedence tier decides
        which of two agencies wins on a road they both cover, so a default made
        that decision silently - and made it wrong in the common case. A DDOT
        file installed without the flag was filed as state-tier counts and then
        lost the arbitration to VDOT on every District road it shared, which is
        the exact inversion the locality tier exists to prevent. Refused, and
        the refusal names the agencies, the same way an unknown one is.
        """
        volume = tmp_path / "counts.geojson"
        volume.write_text(json.dumps(geojson([line_feature([[0, 0], [1, 1]], "100")])))
        result = install(tmp_path, "--volume", str(volume))
        assert result.returncode == 2
        assert "--volume needs --volume-source" in result.stderr
        assert "ddot" in result.stderr and "vdot" in result.stderr
        assert not (tmp_path / "data" / "reference" / "volume.json").exists()

    def test_the_feature_id_separates_two_files_that_share_an_object_id(self, tmp_path) -> None:
        """F_IRD5: the file stem is in the id, and it is load-bearing.

        One agency publishing one file per county restarts its object ids in
        each of them, and `conflate` keys exclusivity on this id - so two
        counties' counts sharing an id would have one claiming the other's span
        and the other reporting no count at all. Both files here come from the
        same agency and both carry OBJECTID 1, which is exactly the shape that
        collides: the agency prefix cannot separate them and only the stem can.
        Dropping it does not fail quietly - the install refuses on the duplicate
        id backstop - but the backstop is the last line and this is the rule.
        """
        first = tmp_path / "north.geojson"
        first.write_text(json.dumps(geojson([line_feature([[0, 0], [1, 1]], "100", 1)])))
        second = tmp_path / "south.geojson"
        second.write_text(json.dumps(geojson([line_feature([[2, 2], [3, 3]], "200", 1)])))

        result = install(
            tmp_path,
            "--volume", str(first), "--volume", str(second),
            "--volume-source", "montgomery",
        )  # fmt: skip
        assert "two count lines share a feature id" not in result.stderr
        rows = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        ids = [row["id"] for row in rows]
        assert len(set(ids)) == len(ids) == 2, ids
        assert "north" in ids[0] and "south" in ids[1]
        assert [row["aadt"] for row in rows] == [100, 200]

    def test_one_companion_value_covers_every_file(self, tmp_path) -> None:
        """Two files from one agency is the ordinary case and does not have to
        repeat the agency twice; a count that matches neither shape is refused
        rather than silently paired."""
        first = tmp_path / "a.geojson"
        first.write_text(json.dumps(geojson([line_feature([[0, 0], [1, 1]], "100", 1)])))
        second = tmp_path / "b.geojson"
        second.write_text(json.dumps(geojson([line_feature([[2, 2], [3, 3]], "200", 2)])))

        shared = install(
            tmp_path, "--volume", str(first), "--volume", str(second), "--volume-source", "vdot"
        )
        rows = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
        assert "MISSING" in shared.stderr
        assert [row["source"] for row in rows] == ["state", "state"]

        mismatched = install(
            tmp_path,
            "--volume", str(first), "--volume", str(second),
            "--volume-source", "vdot", "--volume-source", "ddot", "--volume-source", "osm",
        )  # fmt: skip
        assert mismatched.returncode == 2
        assert "once per file in the same order" in mismatched.stderr


def urban_polygon_to(tmp_path: Path, east: float) -> Path:
    """An urban area covering the toy extract's road from its west end to `east`.

    Way 100 runs from -77.02 to -76.98 at 38.90, so the fraction of it inside is
    (east + 77.02) / 0.04 - which is how these tests put a stated share of one
    way inside a polygon without depending on anything else in the extract.
    """
    path = tmp_path / f"urban-{east}.geojson"
    path.write_text(
        json.dumps(
            geojson(
                [
                    {
                        "type": "Feature",
                        "properties": {},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-77.03, 38.895],
                                    [east, 38.895],
                                    [east, 38.905],
                                    [-77.03, 38.905],
                                    [-77.03, 38.895],
                                ]
                            ],
                        },
                    }
                ]
            )
        )
    )
    return path


class TestTheUrbanLengthFraction:
    """A way is urban when enough of it is inside an urban area, not when it
    touches one.

    Bare intersection graded a Loudoun through road whose end clips Leesburg's
    urban area at the 30 mph urban default along its whole length - the
    lower-stress reading of an ambiguous input, which is the opposite of the
    classifier's rule, on exactly the roads the rural references ride.
    """

    def test_the_threshold_is_a_majority_of_the_ways_length(self) -> None:
        """SF-D3: half, pinned flat, and deliberately not
        `MIN_JURISDICTION_FRACTION`'s 0.10 - which it was pinned equal to, on
        the reasoning that both ask how much of a way has to be inside a polygon
        before the polygon describes it.

        They ask that, and the answers differ, because what a wrong answer costs
        runs in opposite directions. Jurisdiction is inclusive and its output is
        a list of agencies, so over-reporting is the safe direction and a low
        figure is right. Urban is a binary switch onto the *lower*-stress speed
        default - 30 mph assumed instead of 50 - so at a tenth, a Loudoun
        through road with a hundred metres inside Leesburg's urban polygon was
        graded urban end to end and taken out of `is_top_tier`, which is the
        opposite of `stress.py`'s rule of erring toward the higher-stress
        reading of an ambiguous input.

        Pinned against a literal rather than against the other constant, so that
        re-coupling them has to fail here.
        """
        import importlib.util

        from pipeline.run import MIN_JURISDICTION_FRACTION

        spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.MIN_URBAN_FRACTION == 0.5
        assert module.MIN_URBAN_FRACTION != MIN_JURISDICTION_FRACTION

    def test_a_minority_inside_is_rural_and_a_majority_is_urban(self, tmp_path) -> None:
        """The switch, either side of the line, through the real producer over a
        real PBF. Way 100 runs from -77.02 to -76.98, so a polygon reaching
        -77.004 covers two fifths of it and one reaching -76.996 covers three
        fifths.

        Two fifths of a Loudoun through road inside Leesburg's urban area is a
        rural road that ends in a town, and grading it urban assumes 30 mph on
        every mile of it. Three fifths is a town road that runs out into the
        country, and grading it rural assumes 50.
        """
        import importlib.util

        extract = tmp_path / "source.osm.pbf"
        build_toy_extract(extract)

        spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        two_fifths = urban_polygon_to(tmp_path, -77.004)
        three_fifths = urban_polygon_to(tmp_path, -76.996)
        assert 100 not in module.urban_way_ids(extract, two_fifths), "40 percent inside is rural"
        assert 100 in module.urban_way_ids(extract, three_fifths), "60 percent inside is urban"

    def test_a_way_that_clips_an_urban_area_by_its_end_is_not_urban(self, tmp_path) -> None:
        """Through the real producer over a real PBF. Way 100 runs from
        -77.02 to -76.98; the polygon reaches -77.018, so a fiftieth of it is
        inside - the Loudoun-road shape in miniature."""
        import importlib.util

        extract = tmp_path / "source.osm.pbf"
        build_toy_extract(extract)

        spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        clipped = module.urban_way_ids(extract, urban_polygon_to(tmp_path, -77.018))
        assert 100 not in clipped, "a fiftieth of its length inside is not an urban road"
        # Half the way inside, and it is urban - the District street whose last
        # block leaves the boundary is why this is a fraction and not containment.
        assert 100 in module.urban_way_ids(extract, urban_polygon_to(tmp_path, -77.00))


# --- The length ratio's units ----------------------------------------------

L_SHAPED_LAT = 39.0  # the northern half of the coverage box, where the bias is 13 percent
L_SHAPED_DLON = 0.02  # the east-west leg
L_SHAPED_DLAT = L_SHAPED_DLON * math.cos(math.radians(L_SHAPED_LAT))  # the same ground length
L_SHAPED_LON = -77.60


def build_l_shaped_extract(path: Path) -> None:
    """One way that runs east and then turns north, its two legs the same length
    on the ground and therefore *not* the same length in degrees.

    A degree of longitude is 0.777 of a degree of latitude at 39 N, so measuring
    the ratio in degrees weighs the east-west leg 1.29 times the north-south one
    and the answer depends on which way the covered part of the way happens to
    point. A street that turns a corner is the ordinary shape here, not a
    contrived one.
    """
    import osmium

    Path(path).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(str(path))
    try:
        nodes = {
            1: (L_SHAPED_LON, L_SHAPED_LAT),
            2: (L_SHAPED_LON + L_SHAPED_DLON, L_SHAPED_LAT),
            3: (L_SHAPED_LON + L_SHAPED_DLON, L_SHAPED_LAT + L_SHAPED_DLAT),
        }
        for node_id, (lon, lat) in nodes.items():
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags={}, version=1)
            )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=100,
                nodes=[1, 2, 3],
                version=1,
                tags={"highway": "secondary", "name": "Corner Road"},
            )
        )
    finally:
        close_writer(writer)


def polygon_file(tmp_path: Path, name: str, west: float, east: float, south: float, north: float):
    path = tmp_path / f"{name}.geojson"
    path.write_text(
        json.dumps(
            geojson(
                [
                    {
                        "type": "Feature",
                        "properties": {},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [west, south],
                                    [east, south],
                                    [east, north],
                                    [west, north],
                                    [west, south],
                                ]
                            ],
                        },
                    }
                ]
            )
        )
    )
    return path


def install_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheLengthRatioIsAGroundRatio:
    """The urban switch may not turn on which way the way points.

    The ratio was measured in degrees, on the reasoning that the local scale
    factor cancels between two lengths of the same way. It cancels only while
    both lengths run in the same direction: a degree of longitude is 0.777 of a
    degree of latitude at 39 N, so on an L-shaped way the two legs are weighed
    differently and a way exactly half inside an urban area reads 0.44 or 0.56
    depending on which of its legs the polygon covers. At the threshold that is
    the difference between assuming 30 mph along the whole way and assuming 50.
    """

    def test_a_corners_two_legs_are_the_same_length_on_the_ground(self, tmp_path) -> None:
        """The premise, so a failure below says which half moved: the two legs
        are equal in metres and 1.29 apart in degrees."""
        from routemaker.geo import Point, haversine

        corner = Point(L_SHAPED_LON + L_SHAPED_DLON, L_SHAPED_LAT)
        west = Point(L_SHAPED_LON, L_SHAPED_LAT)
        north = Point(L_SHAPED_LON + L_SHAPED_DLON, L_SHAPED_LAT + L_SHAPED_DLAT)
        assert haversine(west, corner) == pytest.approx(haversine(corner, north), rel=0.001)
        assert L_SHAPED_DLON / L_SHAPED_DLAT == pytest.approx(1.287, abs=0.005)

    def test_a_majority_of_the_north_south_leg_is_urban(self, tmp_path) -> None:
        """52 percent of the way's length, all of it on the leg that degrees
        under-weigh: 0.46 measured in degrees, so the way was graded rural.
        """
        extract = tmp_path / "corner.osm.pbf"
        build_l_shaped_extract(extract)
        # The whole north-south leg plus 4 percent of the east-west one.
        urban = polygon_file(
            tmp_path,
            "north-leg",
            L_SHAPED_LON + 0.96 * L_SHAPED_DLON,
            L_SHAPED_LON + L_SHAPED_DLON + 0.001,
            L_SHAPED_LAT - 0.001,
            L_SHAPED_LAT + L_SHAPED_DLAT + 0.001,
        )
        assert 100 in install_module().urban_way_ids(extract, urban)

    def test_a_minority_of_the_east_west_leg_is_rural(self, tmp_path) -> None:
        """The mirror image: 48 percent of the way, all of it on the leg degrees
        over-weigh, which read 0.54 and graded the way urban. Both halves are
        needed - a measure that simply ran high or low would pass one of them.
        """
        extract = tmp_path / "corner.osm.pbf"
        build_l_shaped_extract(extract)
        urban = polygon_file(
            tmp_path,
            "east-west-leg",
            L_SHAPED_LON - 0.001,
            L_SHAPED_LON + 0.96 * L_SHAPED_DLON,
            L_SHAPED_LAT - 0.001,
            L_SHAPED_LAT + 0.001,
        )
        assert 100 not in install_module().urban_way_ids(extract, urban)

    def test_overlapping_urban_areas_are_unioned_rather_than_summed(self, tmp_path) -> None:
        """The guard the comment at the union describes, which nothing asserted.

        Two Census urban areas can overlap, and a way lying in the overlap is
        not inside twice. Summing each polygon's intersection separately double
        counts the shared stretch: these two cover 45 percent of the way between
        them and 65 percent if the overlap is counted twice, which is the
        difference between rural and urban at the threshold.
        """
        extract = tmp_path / "source.osm.pbf"
        build_toy_extract(extract)  # way 100 runs from -77.02 to -76.98 at 38.90

        path = tmp_path / "overlapping.geojson"
        path.write_text(
            json.dumps(
                geojson(
                    [
                        {
                            "type": "Feature",
                            "properties": {},
                            "geometry": {
                                "type": "Polygon",
                                "coordinates": [
                                    [
                                        [west, 38.895],
                                        [east, 38.895],
                                        [east, 38.905],
                                        [west, 38.905],
                                        [west, 38.895],
                                    ]
                                ],
                            },
                        }
                        for west, east in ((-77.03, -77.006), (-77.014, -77.002))
                    ]
                )
            )
        )
        assert 100 not in install_module().urban_way_ids(extract, path)


def jagged_polygon(vertices: int = 4000):
    """A star around the toy extract's ways with far more boundary than one
    piece may hold, so the split has to recurse several levels."""
    from shapely.geometry import Polygon

    centre_x, centre_y = -77.0, 38.90
    ring = []
    for k in range(vertices):
        angle = 2 * math.pi * k / vertices
        radius = 0.03 if k % 2 else 0.018
        ring.append((centre_x + radius * math.cos(angle), centre_y + radius * math.sin(angle)))
    return Polygon(ring)


class TestTheSplitMeasuresWhatTheWholePolygonMeasures:
    """The installer splits the unioned urban area into small pieces so that a
    way is intersected with a few hundred vertices rather than a boundary
    hundreds of thousands long, which is what took hours on the real extract.
    The split may change the cost and nothing else."""

    def test_the_pieces_tile_the_area_and_each_is_small(self) -> None:
        from shapely.ops import unary_union

        module = install_module()
        area = jagged_polygon()
        pieces = module._small_pieces(area, max_vertices=64)
        assert len(pieces) > 16, "the star is large enough to force several levels"
        assert all(
            len(piece.exterior.coords) + sum(len(r.coords) for r in piece.interiors) <= 64
            for piece in pieces
        )
        assert math.isclose(sum(piece.area for piece in pieces), area.area, rel_tol=1e-9), (
            "no area lost or doubled"
        )
        assert unary_union(pieces).symmetric_difference(area).area < 1e-12

    def test_a_line_measures_the_same_against_the_pieces_as_against_the_whole(self) -> None:
        """Including lines that run exactly along a cut, which a sum over the
        pieces would count twice and the re-union counts once."""
        from shapely.geometry import LineString
        from shapely.ops import unary_union
        from shapely.strtree import STRtree

        module = install_module()
        area = jagged_polygon()
        pieces = module._small_pieces(area, max_vertices=64)
        index = STRtree(pieces)
        west, south, east, north = area.bounds
        middle_x, middle_y = (west + east) / 2, (south + north) / 2
        lines = [
            LineString([(west - 0.01, middle_y), (east + 0.01, middle_y)]),  # along the first cut
            LineString([(middle_x, south - 0.01), (middle_x, north + 0.01)]),  # along the other
            LineString([(west, south), (east, north)]),
            LineString([(-77.02, 38.90), (-76.98, 38.90), (-76.98, 38.93)]),
            LineString([(-77.001, 38.899), (-77.0005, 38.8995)]),  # wholly inside one piece
        ]
        for line in lines:
            nearby = [pieces[i] for i in index.query(line, predicate="intersects")]
            split = line.intersection(unary_union(nearby)).length if nearby else 0.0
            assert math.isclose(
                split, line.intersection(area).length, rel_tol=1e-9, abs_tol=1e-12
            ), line.wkt

    def test_the_installer_grades_the_ways_the_whole_polygon_grades(self, tmp_path) -> None:
        from shapely.geometry import LineString, mapping

        from pipeline.extract import read_ways

        extract = tmp_path / "source.osm.pbf"
        build_toy_extract(extract)
        area = jagged_polygon()
        path = tmp_path / "jagged.geojson"
        path.write_text(
            json.dumps(geojson([{"type": "Feature", "properties": {}, "geometry": mapping(area)}]))
        )
        expected = []
        for way in read_ways(extract):
            if len(way.coordinates) < 2:
                continue
            line = LineString(way.coordinates)
            cosine = math.cos(math.radians(line.centroid.y))
            from shapely.affinity import scale

            inside = scale(line.intersection(area), yfact=1 / cosine, origin=(0, 0)).length
            total = scale(line, yfact=1 / cosine, origin=(0, 0)).length
            if total and inside / total >= install_module().MIN_URBAN_FRACTION:
                expected.append(way.osm_id)
        assert install_module().urban_way_ids(extract, path) == sorted(expected)

    def test_a_way_along_a_cut_is_counted_once(self, tmp_path, monkeypatch) -> None:
        """A way lying exactly on the first cut touches the pieces on both sides
        of it. Measured against their re-union it is inside once; summed piece
        by piece it would be inside twice, and a way about a third urban would
        read two thirds and flip to the urban speed table."""
        from types import SimpleNamespace

        from shapely.geometry import LineString, mapping

        area = jagged_polygon()
        west, south, east, north = area.bounds
        cut = (west + east) / 2  # the x of the split's first cut, as _small_pieces computes it
        centre_y = (south + north) / 2
        line = LineString([(cut, centre_y), (cut, centre_y + 0.05)])
        fraction = line.intersection(area).length / line.length
        assert 0.25 < fraction < 0.5, (
            f"the premise: about a third inside, so doubling crosses half ({fraction:.2f})"
        )

        monkeypatch.setattr(
            "pipeline.extract.read_ways",
            lambda extract: iter([SimpleNamespace(osm_id=7, coordinates=list(line.coords))]),
        )
        path = tmp_path / "jagged.geojson"
        path.write_text(
            json.dumps(geojson([{"type": "Feature", "properties": {}, "geometry": mapping(area)}]))
        )
        assert install_module().urban_way_ids(tmp_path / "unused.osm.pbf", path) == []


def test_a_count_line_with_elevations_installs_as_a_flat_line(tmp_path) -> None:
    """DDOT's 2024 layer from Open Data DC carries a third ordinate on every
    vertex ([x, y, 0.0]) and the installer unpacked each vertex as (x, y), so
    the real file failed the install outright with "too many values to
    unpack". GeoJSON allows the third position; the count's line is flat."""
    counts = tmp_path / "ddot.geojson"
    counts.write_text(
        json.dumps(
            geojson(
                [
                    line_feature([[-77.02, 38.90, 0.0], [-76.98, 38.90, 12.5]], "9000"),
                    line_feature([[-77.02, 38.91], [-76.98, 38.91]], "4000", 2),
                ]
            )
        )
    )
    result = install(
        tmp_path, "--volume", str(counts), "--volume-source", "ddot", "--volume-year", "2024"
    )
    assert "Traceback" not in result.stderr, result.stderr
    rows = json.loads((tmp_path / "data" / "reference" / "volume.json").read_text())
    assert sorted(row["coordinates"] for row in rows) == [
        [[-77.02, 38.90], [-76.98, 38.90]],
        [[-77.02, 38.91], [-76.98, 38.91]],
    ]


def _with_z_and_m(feature: dict) -> dict:
    """A feature as WVDOH's ArcGIS layers send it: every position (x, y, z, m)."""
    line = [[x, y, 0, 6.9 + n] for n, (x, y) in enumerate(feature["geometry"]["coordinates"])]
    return {**feature, "geometry": {"type": "LineString", "coordinates": line}}


def test_a_wvdoh_count_with_z_and_m_installs_the_rows_of_its_flat_version(tmp_path) -> None:
    """WVDOH's AADT layer carries four numbers a position (x, y, z, m), and shapely 2
    refused the file outright ("should be 2 or 3, got 4"). The count's rows are the ones
    its (x, y) version installs."""
    module = install_module()
    features = [
        {
            "type": "Feature",
            "properties": {"OBJECTID": number, "ROUTE_ID": route, "AADT": aadt, "AADT_YEAR": 2024},
            "geometry": {"type": "LineString", "coordinates": line},
        }
        for number, route, aadt, line in (
            (1, "1001", 3200, [[-80.7569, 38.6178], [-80.7573, 38.6184], [-80.7580, 38.6190]]),
            (2, "1002", 900, [[-80.7600, 38.6200], [-80.7610, 38.6210]]),
        )
    ]
    flat = tmp_path / "flat.geojson"
    flat.write_text(json.dumps(geojson(features)))
    measured = tmp_path / "measured.geojson"
    measured.write_text(json.dumps(geojson([_with_z_and_m(f) for f in features])))

    def rows(path: Path) -> list[dict]:
        found = module.volume_rows(path, "wvdoh", None, "AADT")
        return [{key: value for key, value in row.items() if key != "id"} for row in found]

    expected = rows(flat)
    assert len(expected) == 2
    assert rows(measured) == expected


def test_a_wvdoh_road_layer_with_z_and_m_installs_the_blocks_of_its_flat_version(tmp_path) -> None:
    module = install_module()
    feature = {
        "type": "Feature",
        "properties": {"OBJECTID": 7, "ROUTE_ID": "1001", "SPEED_LIMIT_MPH": 35},
        "geometry": {
            "type": "LineString",
            "coordinates": [[-80.7569, 38.6178], [-80.7580, 38.619]],
        },
    }
    flat = tmp_path / "wvdoh-speed-flat.geojson"
    flat.write_text(json.dumps(geojson([feature])))
    measured = tmp_path / "wvdoh-speed-measured.geojson"
    measured.write_text(json.dumps(geojson([_with_z_and_m(feature)])))
    expected = module.roadway_rows(None, None, wvdoh=[flat])
    assert len(expected) == 1
    assert module.roadway_rows(None, None, wvdoh=[measured]) == expected


def test_fdots_layers_and_bike_lane_sides_are_installed_as_layers_of_their_own(tmp_path) -> None:
    """They share one centerline, so in one contest a road took its lanes and lost its speed."""
    paths = []
    for name, records in (
        ("speed", [{"ROAD_SIDE": "C", "SPEED": 45}]),
        ("lanes", [{"ROAD_SIDE": "L", "LANE_CNT": 2}, {"ROAD_SIDE": "R", "LANE_CNT": 2}]),
        ("bike", [{"ROAD_SIDE": s, "DESCR": "DESIGNATED"} for s in "LR"]),
    ):
        path = tmp_path / f"fdot-{name}.geojson"
        path.write_text(
            json.dumps(
                geojson(
                    [
                        {
                            "type": "Feature",
                            "properties": {"FID": n, "ROADWAY": "12000597", **record},
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[-81.7884, 26.4313], [-81.7887, 26.4513]],
                            },
                        }
                        for n, record in enumerate(records)
                    ]
                )
            )
        )
        paths.append(path)
    rows = install_module().roadway_rows(None, None, fdot=paths)
    assert [row["layer"] for row in rows] == [
        "fdot-speed",
        "fdot-lanes",
        "fdot-lanes",
        "fdot-bike-l",
        "fdot-bike-r",
    ]
    assert len({row["id"] for row in rows}) == len(rows)


def county(name: str, statefp: str, west: float, south: float, side: float = 0.5) -> dict:
    ring = [
        [west, south],
        [west + side, south],
        [west + side, south + side],
        [west, south + side],
        [west, south],
    ]
    return {
        "type": "Feature",
        "properties": {"NAME": name, "NAMELSAD": f"{name} County", "STATEFP": statefp, "ALAND": 1},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def test_counties_install_only_those_the_coverage_reaches(tmp_path) -> None:
    """The stress change report's counties (`core.stress_changes`; owner 2026-10-16:
    totals by county): only the ones inside the coverage box, named as the report
    names them."""
    source = tmp_path / "counties.geojson"
    source.write_text(
        json.dumps(
            geojson([county("Montgomery", "24", -77.5, 39.0), county("Kern", "06", -119.0, 35.0)])
        )
    )
    done = install(tmp_path, "--counties", str(source))
    # Non-zero only for the two required files this test does not install.
    assert "counties.geojson: 1 counties" in done.stdout, done.stderr
    written = json.loads((tmp_path / "data" / "reference" / "counties.geojson").read_text())
    assert [f["properties"]["NAMELSAD"] for f in written["features"]] == ["Montgomery County"]
    assert "ALAND" not in written["features"][0]["properties"]


def test_the_scripts_coverage_box_is_the_settings_one(settings) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.COVERAGE_BBOX == tuple(settings.COVERAGE_BBOX)


class TestSettingCounts:
    """`--census-blocks` and `--lodes-wac` write `setting.json`: people, homes and jobs
    within half a mile of each way, for the road panel's Setting line (`routemaker.setting`)."""

    def census_inputs(self, tmp_path: Path) -> tuple[Path, Path]:
        import gzip
        import zipfile

        from test_setting import FIELDS, dbf

        near = L_SHAPED_LAT + 500 / 111_133  # 500 m north of the east-west leg
        blocks = tmp_path / "tl_2020_51_tabblock20.zip"
        with zipfile.ZipFile(blocks, "w") as archive:
            archive.writestr(
                "tl_2020_51_tabblock20.dbf",
                dbf(
                    FIELDS,
                    [
                        ("510000000000001", f"+{near:.7f}", f"{L_SHAPED_LON + 0.001:.7f}", 80, 30),
                        ("510000000000002", "+38.5000000", "-077.0000000", 9000, 4000),
                    ],
                ),
            )
        wac = tmp_path / "va_wac_S000_JT00_2023.csv.gz"
        with gzip.open(wac, "wt") as out:
            out.write("w_geocode,C000\n510000000000001,12\n510000000000002,700\n")
        return blocks, wac

    def test_the_counts_around_each_way_are_installed_and_loaded(self, tmp_path) -> None:
        from pipeline.run import ReferenceData

        extract = tmp_path / "l.osm.pbf"
        build_l_shaped_extract(extract)
        blocks, wac = self.census_inputs(tmp_path)
        done = install(
            tmp_path,
            "--extract",
            str(extract),
            "--census-blocks",
            str(blocks),
            "--lodes-wac",
            str(wac),
        )
        # Exits non-zero for the required files this test does not install; the
        # setting file is written regardless.
        assert "wrote" in done.stdout and "around 1 ways" in done.stdout, done.stderr
        target = tmp_path / "data" / "reference" / "setting.json"
        people, homes, jobs, sq_mi = json.loads(target.read_text())["100"]
        # Only the near block: the far one is tens of kilometres away.
        assert (people, homes, jobs) == (80, 30, 12)
        assert sq_mi > 0.785
        assert ReferenceData.load_setting(target)[100] == [80, 30, 12, sq_mi]

    def test_one_without_the_other_is_refused(self, tmp_path) -> None:
        blocks, _ = self.census_inputs(tmp_path)
        done = install(tmp_path, "--census-blocks", str(blocks))
        assert done.returncode != 0
        assert "go together" in done.stderr

    def test_an_absent_file_loads_as_no_counts(self, tmp_path, caplog) -> None:
        from pipeline.run import ReferenceData

        assert ReferenceData.load_setting(tmp_path / "setting.json") == {}
        assert "Setting line says urban or rural alone" in caplog.text


class TestTownOrCountryAtEachRebuild:
    """Review 2026-12-02, R5: the rebuild places its own ways in the installed Census
    polygons, so a way mapped after the install is in town where it lies; the old way-id
    list is read only where the polygons are not installed."""

    SQUARE = [[-77.05, 38.88], [-77.00, 38.88], [-77.00, 38.92], [-77.05, 38.92], [-77.05, 38.88]]

    def reference(self, tmp_path: Path, polygons: bool) -> Path:
        from shapely.geometry import Polygon

        from pipeline import urban_areas

        reference = tmp_path / "reference"
        reference.mkdir()
        (reference / "urban-areas.json").write_text("[1]")
        (reference / "volume.json").write_text("[]")
        (reference / "crossings.json").write_text("[]")
        if polygons:
            urban_areas.write([Polygon(self.SQUARE)], reference / urban_areas.FILE_NAME, [])
        return reference

    def ways(self):
        from types import SimpleNamespace

        inside = [(-77.04, 38.90), (-77.01, 38.90)]
        outside = [(-76.90, 38.90), (-76.85, 38.90)]
        return [
            SimpleNamespace(
                osm_id=1, name=None, tags={"highway": "residential"}, coordinates=inside
            ),
            # Mapped after the list was made: not in it.
            SimpleNamespace(
                osm_id=9, name=None, tags={"highway": "residential"}, coordinates=inside
            ),
            SimpleNamespace(
                osm_id=5, name=None, tags={"highway": "residential"}, coordinates=outside
            ),
        ]

    def test_a_way_mapped_since_the_install_is_in_town(self, tmp_path) -> None:
        from pipeline.run import ReferenceData

        loaded = ReferenceData.load(self.reference(tmp_path, polygons=True), self.ways())
        assert loaded.urban_way_ids == {1, 9}

    def test_without_the_polygons_the_old_list_is_read(self, tmp_path, caplog) -> None:
        from pipeline.run import ReferenceData

        loaded = ReferenceData.load(self.reference(tmp_path, polygons=False), self.ways())
        assert loaded.urban_way_ids == {1}
        assert "urban-areas.geojson is absent" in caplog.text
