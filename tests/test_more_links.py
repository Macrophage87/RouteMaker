"""MORE links for a mountain-bike trail's page (routemaker.more_links; slice 6)."""

from __future__ import annotations

from routemaker import more_links


def test_a_named_trail_links_its_systems_page() -> None:
    link = more_links.link_for("Rosaryville Perimeter Trail")
    assert link == {
        "label": "Rosaryville State Park on MORE: trailheads, trail info and conditions",
        "url": "https://more-mtb.org/products/rosaryville-state-park",
        "system": "Rosaryville State Park",
    }


def test_any_of_the_names_may_place_it() -> None:
    assert more_links.system_for(None, "", "Lake Accotink Loop").slug == "lake-accotink"
    assert more_links.system_for("Loop 3", "Schaeffer Farm Trail").slug == "schaeffer-arms"


def test_whole_words_only() -> None:
    # "Wheatonville" is not Wheaton.
    assert more_links.system_for("Wheatonville Road") is None
    assert more_links.system_for("Wheaton Regional Park trail").name == "Wheaton Regional Park"


def test_the_longest_match_wins() -> None:
    assert more_links.system_for("Seneca Ridge Trail").slug == "seneca-ridge-trail-srt"
    assert more_links.system_for("Seneca Creek Greenway Trail").slug == "seneca-greenway"


def test_no_match_gives_the_general_link_never_a_guess() -> None:
    for names in ((), (None,), ("Loop 3",), ("",)):
        assert more_links.link_for(*names) == {
            "label": more_links.GENERAL_LABEL,
            "url": "https://more-mtb.org/collections/trails",
            "system": None,
        }


def test_every_system_is_one_link_on_mores_site() -> None:
    slugs = [s.slug for s in more_links.SYSTEMS]
    assert len(slugs) == len(set(slugs)), "one link per trail system"
    for system in more_links.SYSTEMS:
        assert system.url.startswith("https://more-mtb.org/products/")
        assert system.words and all(w == w.lower() for w in system.words)


# The owner, 2026-12-09: "MTB Trails in florida still refer to MORE. Find the actual land
# manager and refer to those trails. For instance CREW."
FL = "southwest-florida"
FLINT_PEN = (-81.69, 26.40)  # inside CREW Flint Pen Strand


def test_a_florida_trail_links_its_land_manager_never_more() -> None:
    link = more_links.link_for("White Trail", area=FL, point=FLINT_PEN)
    assert link is not None
    assert link["url"] == "https://crewtrust.org/flint-pen-strand-2/"
    assert link["label"] == "Flint Pen Strand on CREW Trust: trails and rules"
    assert "MORE" not in link["label"] and "more-mtb.org" not in link["url"]


def test_a_florida_trail_is_placed_by_name_before_land() -> None:
    # Named for Caloosahatchee Regional Park, though the point sits in CREW's box.
    link = more_links.link_for("Caloosahatchee Regional Park Loop", area=FL, point=FLINT_PEN)
    assert link["system"] == "Caloosahatchee Regional Park"
    assert "Lee County" in link["label"]


def test_the_smallest_preserve_holding_the_trail_wins() -> None:
    # Where Myakka River State Park's box overlaps Carlton Reserve's smaller one.
    link = more_links.link_for(None, area=FL, point=(-82.25, 27.18))
    assert link["system"] == "Carlton Reserve"
    # Pepper Ranch, beside CREW's tracts, is Conservation Collier's.
    assert more_links.link_for(None, area=FL, point=(-81.50, 26.44))["system"] == (
        "Pepper Ranch Preserve"
    )


def test_an_unplaced_florida_trail_gets_no_link_never_a_guess() -> None:
    assert more_links.link_for("Loop 3", area=FL, point=(-82.0, 26.6)) is None
    assert more_links.link_for("Loop 3", area=FL) is None
    # A MORE system's name does not place a Florida trail at MORE.
    assert more_links.link_for("Wakefield Park trail", area=FL) is None


def test_the_home_area_keeps_its_more_links() -> None:
    link = more_links.link_for(
        "Rosaryville Perimeter Trail", area="dc-baltimore", point=(-76.8, 38.78)
    )
    assert link["url"] == "https://more-mtb.org/products/rosaryville-state-park"


def test_every_land_manager_lies_in_its_area_and_links_off_more() -> None:
    from config.settings import KNOWN_COVERAGE_AREAS, KNOWN_JOINED_AREAS

    for area, managers in more_links.LAND_MANAGERS.items():
        assert area in KNOWN_COVERAGE_AREAS or area in KNOWN_JOINED_AREAS, area
        west, south, east, north = KNOWN_COVERAGE_AREAS.get(area, (-180, -90, 180, 90))
        for m in managers:
            assert m.url.startswith("https://") and "more-mtb.org" not in m.url
            assert m.words and all(w == w.lower() for w in m.words)
            for w, s, e, n in m.boxes:
                assert w < e and s < n
                assert west <= e and w <= east and south <= n and s <= north, m.name


def test_labels_fit_a_phone_line_or_two() -> None:
    for managers in more_links.LAND_MANAGERS.values():
        for m in managers:
            assert len(m.label) <= 72, m.label


def test_the_panel_opens_every_land_managers_site() -> None:
    """The panel shows only links on the sites it lists (frontend lib/roadInfo.ts)."""
    import pathlib
    import re

    ts = pathlib.Path(__file__).resolve().parents[1] / "frontend/src/lib/roadInfo.ts"
    block = ts.read_text().split("TRAIL_LINK_SITES = [", 1)[1].split("];", 1)[0]
    sites = re.findall(r'"(https://[^"]+)"', block)
    for managers in more_links.LAND_MANAGERS.values():
        for m in managers:
            assert any(m.url.startswith(site) for site in sites), m.url


def test_the_trail_panel_places_the_trail_by_its_area(settings) -> None:
    """core.segment_info.more_link: the way's own point picks the area."""
    from config.settings import KNOWN_COVERAGE_AREAS
    from core import segment_info

    settings.COVERAGE_AREAS = {
        "dc-baltimore": settings.COVERAGE_BBOX,
        FL: KNOWN_COVERAGE_AREAS[FL],
    }
    trail = {"bike_access_reason": "mtb", "mtb_only": True, "mtb_name": "Purple Trail"}
    at_flint_pen = {**trail, "on_lon": FLINT_PEN[0], "on_lat": FLINT_PEN[1]}
    assert segment_info.more_link(at_flint_pen, {})["system"] == "Flint Pen Strand"
    at_rosaryville = {**trail, "on_lon": -76.80, "on_lat": 38.78, "mtb_name": "Rosaryville Trail"}
    assert segment_info.more_link(at_rosaryville, {})["system"] == "Rosaryville State Park"
    # Unplaced in Florida: no link, never MORE's guide.
    assert segment_info.more_link({**trail, "on_lon": -82.0, "on_lat": 26.6}, {}) is None


def test_each_crew_trail_system_links_its_own_description() -> None:
    assert more_links.link_for("Bird Rookery Swamp Trail", area=FL)["url"] == (
        "https://crewtrust.org/bird-rookery-swamp-trail/"
    )
    assert more_links.link_for(None, area=FL, point=(-81.63, 26.33))["system"] == (
        "Bird Rookery Swamp"
    )
    assert more_links.link_for("CREW Cypress Dome Trail", area=FL)["system"] == "Cypress Dome"
    # A trail named only for CREW: CREW's Biking page.
    assert more_links.link_for("CREW connector", area=FL)["url"] == "https://crewtrust.org/biking/"
    # ... unless it lies in one of CREW's tracts: then that tract's page.
    assert more_links.link_for("CREW White Trail", area=FL, point=FLINT_PEN)["system"] == (
        "Flint Pen Strand"
    )


def test_picayune_strand_links_the_forest_service() -> None:
    link = more_links.link_for(None, area=FL, point=(-81.55, 26.10))
    assert link["system"] == "Picayune Strand State Forest"
    # Collier-Seminole's smaller box, inside the forest's, keeps its own page.
    assert more_links.link_for(None, area=FL, point=(-81.60, 25.97))["system"] == (
        "Collier-Seminole State Park"
    )


def test_a_virginia_trail_links_its_land_manager_never_more() -> None:
    link = more_links.link_for("Buttermilk Trail", area="virginia")
    assert link["url"] == "https://jamesriverpark.org/mountain-biking-in-the-james-river-park/"
    assert link["system"] == "James River Park"
    assert more_links.link_for("Lake Loop", "Pocahontas State Park", area="virginia")[
        "url"
    ].endswith("/state-parks/pocahontas")
    # MORE's guide stops short of Virginia: a MORE system's name places nothing there.
    assert more_links.link_for("Wakefield Park trail", area="virginia") is None
    assert more_links.link_for("Loop 3", area="virginia") is None
    # Belle Isle State Park (Northern Neck) is not Richmond's; "Pocahontas Trail" is no park.
    assert more_links.link_for("Belle Isle State Park Trail", area="virginia") is None
    assert more_links.link_for("Pocahontas Trail", area="virginia") is None


def test_the_trail_panel_reads_virginia_as_its_own_area(settings) -> None:
    """A joined area counts as home for routing, but its trails link to their managers."""
    from config import settings as config_settings
    from core import segment_info

    settings.COVERAGE_AREAS = {"dc-baltimore": settings.COVERAGE_BBOX}
    settings.COVERAGE_JOINED = {"virginia": config_settings._joined_area("virginia")}
    trail = {"bike_access_reason": "mtb", "mtb_only": True, "mtb_name": "Buttermilk Trail"}
    richmond = {**trail, "on_lon": -77.47, "on_lat": 37.52}
    assert segment_info.more_link(richmond, {})["system"] == "James River Park"
    at_rosaryville = {**trail, "on_lon": -76.80, "on_lat": 38.78, "mtb_name": "Rosaryville Trail"}
    assert segment_info.more_link(at_rosaryville, {})["system"] == "Rosaryville State Park"


VA = "virginia"
GWJ = "https://www.fs.usda.gov/r08/gwj/recreation/opportunities/biking"


def test_the_later_virginia_systems_are_placed_by_name_and_box() -> None:
    """The owner, 2026-12-12: Ragged Mountain, Massanutten Resort, Chippokes, Big Schloss and
    Tuscarora, and Belle Isle State Park with a box (boxes from the PC map's trails)."""
    assert more_links.link_for("Chipoax Trace", area=VA)["system"] == "Chippokes State Park"
    assert more_links.link_for("Equestrian Trail", area=VA, point=(-76.721, 37.135))["url"] == (
        "https://www.dcr.virginia.gov/state-parks/chippokes-plantation"
    )
    assert more_links.link_for("10 Ravine", area=VA, point=(-78.749, 38.428))["system"] == (
        "Massanutten Western Slope"
    )
    assert more_links.link_for("Dance Hall", area=VA, point=(-78.553, 38.024))["system"] == (
        "Ragged Mountain"
    )
    assert more_links.link_for("Big Schloss Trail", area=VA)["url"] == GWJ
    # Mill Mountain is a common name: the Big Schloss box places it, its name does not.
    near_schloss = more_links.link_for("Mill Mountain Trail", area=VA, point=(-78.656, 38.953))
    assert near_schloss["system"] == "Big Schloss"
    assert more_links.link_for("Mill Mountain Trail", area=VA) is None


def test_a_name_another_place_shares_counts_only_in_its_box() -> None:
    # Belle Isle State Park on the Northern Neck, not Richmond's Belle Isle.
    park = (-76.600, 37.774)
    assert more_links.link_for("Belle Isle Loop", area=VA, point=park)["system"] == (
        "Belle Isle State Park"
    )
    assert more_links.link_for(None, area=VA, point=park)["system"] == "Belle Isle State Park"
    # Richmond's Belle Isle is James River Park's, by its own outline.
    richmond = more_links.link_for("Belle Isle Loop", area=VA, point=(-77.452, 37.529))
    assert richmond["system"] == "James River Park"
    # The Tuscarora Trail in the national forest, not where it runs on into West Virginia; and
    # its box, which holds towns, places no unnamed trail.
    in_forest = more_links.link_for("Tuscarora Trail", area=VA, point=(-78.55, 38.95))
    assert in_forest["system"] == "Tuscarora Trail"
    in_wv = more_links.link_for("Tuscarora Trail (Slickee Blur)", area=VA, point=(-78.22, 39.39))
    assert in_wv is None
    assert more_links.link_for(None, area=VA, point=(-78.45, 38.95)) is None


def test_every_virginia_box_lies_in_virginias_boxes() -> None:
    import json
    import pathlib

    areas = pathlib.Path(__file__).resolve().parents[1] / "src/config/areas/virginia.json"
    virginia = json.loads(areas.read_text())["boxes"]
    for m in more_links.LAND_MANAGERS["virginia"]:
        for w, s, e, n in m.boxes:
            assert w < e and s < n, m.name
            assert any(
                vw <= w and e <= ve and vs <= s and n <= vn for vw, vs, ve, vn in virginia
            ), m.name


# The owner, 2026-12-20: "The new areas still point to MORE, which isn't correct. Try to find a
# land manager or some relevant map every time you add a mountain trail."
WMP = "western-md-pittsburgh"


def test_every_area_beyond_home_lists_its_land_managers() -> None:
    """A new area's trails never fall back to MORE: it ships with its own list
    (docs/OPERATIONS.md, "When the map grows to a new area")."""
    from config.settings import KNOWN_COVERAGE_AREAS, KNOWN_JOINED_AREAS

    for area in [*KNOWN_COVERAGE_AREAS, *KNOWN_JOINED_AREAS]:
        if area != more_links.HOME:
            assert more_links.LAND_MANAGERS.get(area), f"{area}: no trail land managers"


def test_a_pittsburgh_or_western_maryland_trail_links_its_land_manager() -> None:
    frick = more_links.link_for(None, area=WMP, point=(-79.91, 40.435))
    assert frick["system"] == "Frick Park"
    assert frick["url"].startswith("https://pittsburghparks.org/")
    savage = more_links.link_for("Margraff White Trail", area=WMP, point=(-79.110, 39.579))
    assert savage["system"] == "Savage River State Forest"
    assert "dnr.maryland.gov" in savage["url"]
    # Unplaced: no link, never MORE's guide; a park's name counts only on its own land.
    assert more_links.link_for("Loop 3", area=WMP, point=(-80.3, 40.9)) is None
    assert more_links.link_for("North Park Trail", area=WMP, point=(-79.0, 39.5)) is None
    # A cluster's trails are placed by their names near it, not by its box.
    alameda = (-79.935, 40.877)
    assert more_links.link_for("Dirt Dealer", area=WMP, point=alameda)["system"] == "Alameda Park"


def test_a_trail_from_pennsylvania_to_maine_links_its_land_manager() -> None:
    for area, point, system, site in (
        ("pennsylvania-south-jersey", (-75.216, 40.05), "Wissahickon Valley Park", "phila.gov"),
        ("northern-pennsylvania", (-75.624, 40.652), "Trexler Nature Preserve", "wildlandspa.org"),
        ("new-york-city", (-73.475, 40.835), "Stillwell Woods Preserve", "nassaucountyny.gov"),
        ("new-england", (-70.992, 42.491), "Lynn Woods", "lynnma.gov"),
        ("upstate-new-york", (-76.298, 42.76), "Bear Swamp State Forest", "dec.ny.gov"),
    ):
        link = more_links.link_for(None, area=area, point=point)
        assert link is not None and link["system"] == system
        assert site in link["url"]
        assert more_links.link_for("Loop 3", area=area) is None
    # New York has two Bear Swamp State Forests: the page is Cayuga County's.
    otsego = (-74.68, 42.69)
    assert more_links.link_for("Bear Swamp Trail", area="upstate-new-york", point=otsego) is None


def test_a_trail_from_north_carolina_to_florida_links_its_land_manager() -> None:
    for area, point, system, site in (
        ("carolinas", (-82.62, 35.19), "DuPont State Recreational Forest", "ncagr.gov"),
        ("carolinas", (-81.845, 34.87), "Croft State Park", "southcarolinaparks.com"),
        ("georgia", (-84.71, 34.03), "Allatoona Creek Park", "cobbcounty.gov"),
        ("florida", (-82.115, 27.77), "Alafia River State Park", "floridastateparks.org"),
    ):
        link = more_links.link_for(None, area=area, point=point)
        assert link is not None and link["system"] == system
        assert site in link["url"]
    # Balm Boyette has no outline on OpenStreetMap: only its own trails' names place it.
    balm = (-82.207, 27.78)
    assert more_links.link_for(None, area="florida", point=balm) is None
    nessie = more_links.link_for("Baby Nessie", area="florida", point=balm)
    assert nessie is not None and nessie["system"] == "Balm Boyette"


def test_the_trail_panel_never_gives_more_in_a_joined_area(settings) -> None:
    from config import settings as config_settings
    from core import segment_info

    settings.COVERAGE_AREAS = {"dc-baltimore": settings.COVERAGE_BBOX}
    settings.COVERAGE_JOINED = {WMP: config_settings._joined_area(WMP)}
    trail = {"bike_access_reason": "mtb", "mtb_only": True, "mtb_name": "Red Trail"}
    in_frick = {**trail, "on_lon": -79.91, "on_lat": 40.435}
    assert segment_info.more_link(in_frick, {})["system"] == "Frick Park"
    unplaced = {**trail, "on_lon": -80.3, "on_lat": 40.9}
    assert segment_info.more_link(unplaced, {}) is None


def test_a_town_beside_a_forest_is_not_its_land() -> None:
    """Places are their OSM outlines, not boxes: a town between a forest's tracts, or a
    private bike park inside one, gets no link."""
    for town in (
        (-78.228, 39.626),  # Berkeley Springs, beside the Western Maryland Rail Trail's box
        (-79.296, 40.022),  # Seven Springs, among Forbes State Forest's tracts
        (-79.157, 39.695),  # Grantsville, inside Savage River State Forest's box
        (-78.596, 39.075),  # Wardensville
    ):
        assert more_links.link_for(None, area=WMP, point=town) is None, town


def test_a_virginia_trail_is_placed_by_its_parks_outline() -> None:
    """Unnamed trails in a park or the national forest get its page; towns get none."""
    pocahontas = more_links.link_for(None, area=VA, point=(-77.58, 37.39))
    assert pocahontas["system"] == "Pocahontas State Park"
    forest = more_links.link_for(None, area=VA, point=(-79.2, 38.45))
    assert forest["system"] == "George Washington National Forest"
    for town in (
        (-77.436, 37.540),  # Richmond
        (-78.48, 38.03),  # Charlottesville
        (-78.87, 38.45),  # Harrisonburg
        (-79.07, 38.15),  # Staunton
        (-78.19, 38.92),  # Front Royal
        (-76.70, 37.27),  # Williamsburg
    ):
        assert more_links.link_for(None, area=VA, point=town) is None, town
