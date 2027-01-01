"""GET /api/geocode and GET /api/reverse: signed-out place search and place names.

Photon is replaced by a fake at the one function that touches the network
(`core.geocode._get`), so these tests see exactly what the API would have asked
Photon for and control what comes back. `_get` itself is tested against a real
local HTTP server at the bottom. The limiter is the real one, on the real
database.
"""

from __future__ import annotations

import http.client
import http.server
import json
import socket
import threading
import time
import urllib.parse

import pytest
from django.conf import settings
from django.db import connection
from django.test import override_settings
from test_ratelimit import in_one_window
from test_route_api import hold_slots

from core import geocode, place_kinds, ratelimit

db = pytest.mark.django_db(transaction=True)

SEARCH = "/api/geocode"
REVERSE = "/api/reverse"
# `way_in` since the 2026-11-08 hunt (G1): the way in an area result was moved to, else null.
PLACE_KEYS = {"name", "label", "lon", "lat", "kind", "osm_type", "osm_id", "osm_key", "osm_value"}
PLACE_KEYS |= {"way_in"}
# `of_kind`: one of the nearest of the kind of place asked for ("coffee").
PLACE_KEYS |= {"of_kind"}

INSIDE = (-77.0502, 38.8893)  # the Lincoln Memorial
OUTSIDE = (-80.0, 40.44)  # Pittsburgh


def feature(lon, lat, **properties) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": properties,
    }


def answer(*features) -> dict:
    return {"type": "FeatureCollection", "features": list(features)}


LINCOLN = feature(
    *INSIDE,
    name="Lincoln Memorial",
    type="house",
    osm_key="tourism",
    osm_value="attraction",
    city="Washington",
    state="District of Columbia",
    street="Lincoln Memorial Circle Northwest",
    housenumber="2",
)


class FakePhoton:
    """Records every call; answers `reply` (a body or an exception to raise)."""

    def __init__(self, reply) -> None:
        self.reply = reply
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, path: str, params: dict) -> dict:
        self.calls.append((path, dict(params)))
        if isinstance(self.reply, Exception):
            raise self.reply
        # Photon answers at most `limit` features, as the real one does.
        return {**self.reply, "features": self.reply["features"][: params.get("limit", 50)]}


class FakeRouter:
    """The standard router's /locate: records each call, answers `reply`."""

    def __init__(self, reply) -> None:
        self.reply = reply
        self.calls: list[tuple[float, float]] = []

    def __call__(self, lat: float, lon: float) -> list:
        self.calls.append((lat, lon))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def located(*edges) -> list:
    """A /locate answer for one point: `edges` are (names, distance_m, use, way_id)."""
    return [
        {
            "edges": [
                {
                    "distance": distance,
                    "edge_info": {"names": list(names), "way_id": way_id},
                    "edge": {"classification": {"use": use}},
                }
                for names, distance, use, way_id in edges
            ]
        }
    ]


@pytest.fixture
def router(monkeypatch):
    def install(reply) -> FakeRouter:
        fake = FakeRouter(reply)
        monkeypatch.setattr(geocode, "_locate", fake)
        return fake

    # By default the router finds nothing named near the point.
    install(located())
    return install


@pytest.fixture
def photon(monkeypatch, router):
    def install(reply) -> FakePhoton:
        fake = FakePhoton(reply)
        monkeypatch.setattr(geocode, "_get", fake)
        return fake

    return install


_next = iter(range(1, 250))


def fresh_client() -> dict:
    """A client address of its own, so one test's count is not another's."""
    return {"HTTP_X_FORWARDED_FOR": f"198.51.100.{next(_next)}"}


def get(client, path, headers=None, **params):
    return client.get(path, params, **(headers or fresh_client()))


@db
class TestSearch:
    def test_an_answer_is_a_short_list_with_attribution(self, client, photon) -> None:
        photon(answer(LINCOLN))
        response = get(client, SEARCH, q="Lincoln Memorial")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"results", "attribution"}
        assert len(body["results"]) == 1
        place = body["results"][0]
        assert set(place) == PLACE_KEYS
        assert (place["lon"], place["lat"]) == pytest.approx(INSIDE)
        assert "Lincoln Memorial" in place["name"]
        assert "Washington" in place["label"]
        assert any("OpenStreetMap" in line for line in body["attribution"])

    def test_every_search_is_fenced_to_the_coverage_box(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="Union Station")
        west, south, east, north = settings.COVERAGE_BBOX
        assert len(fake.calls) == 2  # the words, then the stations so named
        for path, params in fake.calls:
            assert path == "/api"
            assert [float(x) for x in params["bbox"].split(",")] == [west, south, east, north]

    def test_a_result_outside_the_box_is_dropped(self, client, photon) -> None:
        photon(answer(feature(*OUTSIDE, name="Union Station", type="other"), LINCOLN))
        results = get(client, SEARCH, q="station").json()["results"]
        assert [(r["lon"], r["lat"]) for r in results] == [pytest.approx(INSIDE)]

    def test_nothing_but_the_named_parameters_reaches_photon(self, client, photon) -> None:
        """Not an open proxy: whatever else the request carries, Photon is
        asked for the query, the bias, the count, the language and the box."""
        fake = photon(answer())
        get(
            client,
            SEARCH,
            q="Purcellville",
            lat="39.1",
            lon="-77.5",
            limit="3",
            osm_tag="amenity:bar",
            bbox="-180,-90,180,90",
            layer="house",
            debug="1",
            url="http://elsewhere.example/",
        )
        ((_path, params),) = fake.calls
        assert set(params) == {
            "q",
            "lat",
            "lon",
            "zoom",
            "location_bias_scale",
            "limit",
            "lang",
            "bbox",
        }
        assert params["q"] == "Purcellville"
        assert (params["lat"], params["lon"]) == (39.1, -77.5)
        # A few more than asked for, to fold near-identical rows, within
        # Photon's own ceiling.
        assert 3 <= params["limit"] <= geocode.PHOTON_MAX_RESULTS
        assert params["bbox"] != "-180,-90,180,90"

    def test_without_a_bias_none_is_sent(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="Purcellville")
        ((_path, params),) = fake.calls
        assert "lat" not in params and "lon" not in params
        assert "zoom" not in params and "location_bias_scale" not in params

    def test_a_bias_is_sent_with_its_strength(self, client, photon) -> None:
        """A bias point carries the zoom and scale that make nearby places
        rank first (Photon's own defaults barely prefer them)."""
        fake = photon(answer())
        get(client, SEARCH, q="Purcellville", lat=str(INSIDE[1]), lon=str(INSIDE[0]))
        ((_path, params),) = fake.calls
        assert (params["lat"], params["lon"]) == pytest.approx((INSIDE[1], INSIDE[0]))
        assert params["zoom"] == geocode.BIAS_ZOOM == 14
        assert params["location_bias_scale"] == geocode.BIAS_SCALE == 0.2

    def test_bike_shop_lists_the_nearest_bike_shops(self, client, photon) -> None:
        """ "bike shop" is a kind of place, not a name: the nearest places
        tagged shop=bicycle around the bias point, nearest first."""
        near = feature(
            -77.03, 38.9, name="Near Cycles", type="house", osm_key="shop", osm_value="bicycle"
        )
        far = feature(
            -77.05, 38.9, name="Far Bikes", type="house", osm_key="shop", osm_value="bicycle"
        )
        fake = photon(answer(near, far))
        body = get(client, SEARCH, q="Bike  Shop", lat="38.9", lon="-77.0").json()
        path, params = fake.calls[0]
        assert path == "/reverse"
        assert params["include"] == "osm.shop.bicycle"
        assert (params["lat"], params["lon"]) == (38.9, -77.0)
        assert params["radius"] == geocode.KIND_RADIUS_KM == 60
        assert [r["name"] for r in body["results"]] == ["Near Cycles", "Far Bikes"]

    @pytest.mark.parametrize(
        "q",
        [
            "grocery",
            "Grocery Stores",
            "groceries",
            "supermarket",
            # The 2026-10-29 review: "near me" and Spanish fell through to a name search.
            "grocery near me",
            "Supermarket nearby",
            "grocery store close to me",
            "supermercado",
            "supermercados cerca de mí",
        ],
    )
    def test_grocery_lists_the_nearest_supermarkets(self, client, photon, q) -> None:
        """Review SIMPLICITY-1: an errand search finds the nearest grocery."""
        shop = feature(
            -77.03, 38.9, name="Market", type="house", osm_key="shop", osm_value="supermarket"
        )
        fake = photon(answer(shop))
        body = get(client, SEARCH, q=q, lat="38.9", lon="-77.0").json()
        path, params = fake.calls[0]
        assert path == "/reverse"
        assert params["include"] == "osm.shop.supermarket,osm.shop.grocery,osm.shop.greengrocer"
        assert [r["name"] for r in body["results"]] == ["Market"]

    def test_bike_shop_without_a_bias_is_an_ordinary_search(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="bike shop")
        ((path, params),) = fake.calls
        assert path == "/api" and "include" not in params

    def test_a_shop_name_with_bike_in_it_is_searched_by_name(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="bike shop annapolis", lat="38.9", lon="-77.0")
        assert fake.calls[0][0] == "/api"

    @pytest.mark.parametrize("q", ["near me", "nearby", "cerca"])
    def test_near_me_alone_is_searched_by_name(self, client, photon, q) -> None:
        """Only a "near me" after a kind of place is dropped; alone it is the words typed."""
        fake = photon(answer())
        get(client, SEARCH, q=q, lat="38.9", lon="-77.0")
        assert fake.calls[0][0] == "/api"

    def test_whitespace_is_collapsed_before_it_is_sent(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="  union \t  station ")
        assert fake.calls[0][1]["q"] == "union station"

    def test_no_more_results_than_asked_for(self, client, photon) -> None:
        many = [feature(-77.0 - i / 1000, 38.9, name=f"Place {i}", type="other") for i in range(8)]
        photon(answer(*many))
        assert len(get(client, SEARCH, q="place", limit="3").json()["results"]) == 3

    def test_the_same_label_twice_is_shown_once(self, client, photon) -> None:
        """Photon returns a long street once per way; a list of five identical
        lines is no use to anyone."""
        street = dict(name="Wilson Boulevard", type="street", city="Arlington")
        photon(answer(feature(-77.1, 38.88, **street), feature(-77.098, 38.8805, **street)))
        assert len(get(client, SEARCH, q="wilson blvd").json()["results"]) == 1

    def test_two_places_with_one_label_far_apart_are_two_rows(self, client, photon) -> None:
        """Round-1 review: two Starbucks 417 m apart, both labelled "Starbucks,
        Ward 2, Golden Triangle", showed as one."""
        shop = dict(name="Starbucks", osm_key="amenity", osm_value="cafe", district="Ward 2")
        photon(answer(feature(-77.0400, 38.9020, **shop), feature(-77.0400, 38.9058, **shop)))
        assert len(get(client, SEARCH, q="starbucks").json()["results"]) == 2

    @pytest.mark.parametrize(
        "params",
        [
            {"q": "a"},
            {"q": "   "},
            {"q": "x" * 201},
            {},
            {"q": "station", "lat": "38.9"},
            {"q": "station", "lon": "-77.0"},
            {"q": "station", "lat": str(OUTSIDE[1]), "lon": str(OUTSIDE[0])},
            {"q": "station", "lat": "nan", "lon": "-77.0"},
            {"q": "station", "limit": "0"},
            {"q": "station", "limit": str(geocode.MAX_RESULTS + 1)},
            {"q": "station", "lang": "de"},
        ],
    )
    def test_input_it_will_not_search_is_400_and_photon_is_not_asked(
        self, client, photon, params
    ) -> None:
        fake = photon(answer())
        response = get(client, SEARCH, **params)
        assert response.status_code == 400
        assert set(response.json()) == {"error"}
        assert fake.calls == []

    def test_a_geocoder_that_does_not_answer_is_502(self, client, photon) -> None:
        photon(geocode.Unavailable("connection refused"))
        response = get(client, SEARCH, q="Union Station")
        assert response.status_code == 502
        assert set(response.json()) == {"error"}

    @pytest.mark.parametrize(
        ("typed", "sent"),
        [
            ("1100 Wilson Blvd", "1100 Wilson Boulevard"),
            ("1100 Wilson Blvd Arlington", "1100 Wilson Boulevard Arlington"),
            ("3300 Wilson Blvd.", "3300 Wilson Boulevard"),
            ("1600 Pennsylvania Ave NW", "1600 Pennsylvania Avenue Northwest"),
        ],
    )
    def test_street_abbreviations_are_spelled_out_before_photon(
        self, client, photon, typed, sent
    ) -> None:
        """Round-1 review: "1100 Wilson Blvd" found bus stops and the spelled
        out "1100 Wilson Boulevard" found the address."""
        fake = photon(answer())
        get(client, SEARCH, q=typed)
        assert fake.calls[0][1]["q"] == sent

    def test_a_listing_name_with_its_address_finds_the_place_at_the_address(
        self, client, monkeypatch, router
    ) -> None:
        """Stephen 2026-11-09: a restaurant pasted as its listing names it found nothing,
        since OSM's name is shorter than the listing's. The address alone is asked next,
        and the place named in the query comes first among what is at it."""
        satay = feature(
            -77.0810725,
            38.9508325,
            name="Satay Club",
            type="house",
            osm_key="amenity",
            osm_value="restaurant",
            housenumber="4654",
            street="Wisconsin Avenue Northwest",
            city="Washington",
        )
        address = feature(
            -77.0810,
            38.9508,
            type="house",
            osm_key="place",
            osm_value="house",
            housenumber="4654",
            street="Wisconsin Avenue Northwest",
            city="Washington",
        )
        calls: list[str] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(params["q"])
            # Photon found nothing for the whole listing.
            return answer() if len(calls) == 1 else answer(address, satay)

        monkeypatch.setattr(geocode, "_get", fake)
        q = "Satay Club Asian Restaurant & Sushi Bar, 4654 Wisconsin Ave NW, Washington, DC"
        found = get(client, SEARCH, q=q).json()["results"]
        assert calls == [
            "Satay Club Asian Restaurant & Sushi Bar, 4654 Wisconsin Avenue Northwest,"
            " Washington, DC",
            "4654 Wisconsin Avenue Northwest, Washington, DC",
        ]
        assert [row["name"] for row in found] == ["Satay Club", "4654 Wisconsin Avenue Northwest"]

    def test_a_town_crowded_out_by_its_own_name_nearby_is_found(
        self, client, monkeypatch, router
    ) -> None:
        """Routing hunt 4, G4-1: "Leesburg, VA" searched from Ashburn Metro found a clinic and
        Leesburg Pike, and not the town 9 mi away. Asked again without the bias, the town
        named just that comes first; the nearby rows stay after it."""
        clinic = feature(
            -77.50435,
            39.00852,
            name="Leesburg Sterling Family Medicine",
            type="house",
            osm_key="amenity",
            osm_value="doctors",
            city="Ashburn",
        )
        pike = feature(
            -77.43, 38.99, name="Leesburg Pike", type="street", osm_key="highway", city="Sterling"
        )
        town = feature(
            -77.56456,
            39.11545,
            name="Leesburg",
            type="city",
            osm_key="place",
            osm_value="town",
            county="Loudoun County",
            state="Virginia",
        )
        calls: list[dict] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(dict(params))
            return answer(clinic, pike) if "zoom" in params else answer(town, pike, clinic)

        monkeypatch.setattr(geocode, "_get", fake)
        found = get(client, SEARCH, q="Leesburg, VA", lat="39.004422", lon="-77.491763").json()[
            "results"
        ]
        assert [row["name"] for row in found] == [
            "Leesburg",
            "Leesburg Sterling Family Medicine",
            "Leesburg Pike",
        ]
        assert len(calls) == 2
        assert not {"lat", "lon", "zoom", "location_bias_scale"} & set(calls[1])
        assert calls[1]["q"] == calls[0]["q"] and calls[1]["bbox"] == calls[0]["bbox"]

    @pytest.mark.parametrize(
        ("q", "names"),
        [
            # The town is in the biased answer already.
            ("Laurel, MD", ["Laurel", "Laurel Mall"]),
            # Nothing is named with what was typed: no sign of a town crowded out.
            ("roastery", ["Compass", "Laurel Mall"]),
            # A street typed in part: its longer name is what was asked for.
            ("Wisconsin Ave", ["Wisconsin Avenue Northwest"]),
        ],
    )
    def test_a_biased_search_is_asked_again_only_when_a_town_may_be_crowded_out(
        self, client, photon, q, names
    ) -> None:
        rows = {
            "Laurel": feature(-76.8483, 39.0993, name="Laurel", type="city", osm_key="place"),
            "Laurel Mall": feature(-76.85, 39.09, name="Laurel Mall", type="house"),
            "Compass": feature(-76.86, 39.2, name="Compass", type="house"),
            "Wisconsin Avenue Northwest": feature(
                -77.07, 38.94, name="Wisconsin Avenue Northwest", type="street", osm_key="highway"
            ),
        }
        fake = photon(answer(*(rows[n] for n in names)))
        get(client, SEARCH, q=q, lat="39.2", lon="-76.86")
        assert len(fake.calls) == 1

    def test_a_city_named_just_what_was_typed_beats_a_nearer_partial_match(
        self, client, monkeypatch, router
    ) -> None:
        """2026-12-26, the four-state index: "Virginia Beach" with the map on DC listed Lake
        Barcroft Beach (in Fairfax County: "Beach" in its name, "Virginia" in its address)
        first. Its rows share some of the typed words, so the query is asked again unbiased,
        and the city named just that comes first."""
        lake = feature(
            -77.1557,
            38.8496,
            name="Lake Barcroft Beach",
            type="house",
            osm_key="leisure",
            osm_value="beach_resort",
            county="Fairfax County",
            state="Virginia",
        )
        city = feature(
            -75.978,
            36.8529,
            name="Virginia Beach",
            type="city",
            osm_key="place",
            osm_value="city",
            state="Virginia",
        )
        calls: list[dict] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(dict(params))
            return answer(lake) if "zoom" in params else answer(city, lake)

        monkeypatch.setattr(geocode, "_get", fake)
        # The test settings serve the DC-Baltimore box only; the owner's map joins Virginia.
        monkeypatch.setattr(geocode, "inside", lambda lon, lat: True)
        found = get(client, SEARCH, q="virginia beach", lat="38.9", lon="-77.03").json()["results"]
        assert [row["name"] for row in found] == ["Virginia Beach", "Lake Barcroft Beach"]
        assert len(calls) == 2

    def test_a_city_in_the_biased_answer_is_moved_ahead_of_nearer_rows(
        self, client, photon, monkeypatch
    ) -> None:
        """The same, with the city among Photon's biased rows but below the beach: it moves
        first with no second ask. Case and punctuation do not matter."""
        lake = feature(
            -77.1557, 38.8496, name="Lake Barcroft Beach", type="house", state="Virginia"
        )
        city = feature(-75.978, 36.8529, name="Virginia Beach", type="city", osm_key="place")
        fake = photon(answer(lake, city))
        monkeypatch.setattr(geocode, "inside", lambda lon, lat: True)
        found = get(client, SEARCH, q="Virginia-Beach.", lat="38.9", lon="-77.03").json()["results"]
        assert [row["name"] for row in found] == ["Virginia Beach", "Lake Barcroft Beach"]
        assert len(fake.calls) == 1

    def test_a_town_in_the_biased_answer_beats_a_nearer_building_named_with_it(
        self, client, photon
    ) -> None:
        """2026-12-26: "Easton" with the map on DC listed Easton Hall in College Park first.
        With the town of Easton, MD among the biased rows, it moves first, with no second
        ask."""
        hall = feature(
            -76.9455,
            38.9925,
            name="Easton Hall",
            type="house",
            osm_key="building",
            osm_value="dormitory",
            city="College Park",
        )
        town = feature(
            -76.0755, 38.7743, name="Easton", type="city", osm_key="place", osm_value="town"
        )
        fake = photon(answer(hall, town))
        found = get(client, SEARCH, q="Easton", lat="38.9", lon="-77.03").json()["results"]
        assert [row["name"] for row in found] == ["Easton", "Easton Hall"]
        assert len(fake.calls) == 1

    def test_a_street_address_with_its_compass_point_is_asked_once(self, client, photon) -> None:
        """A street typed as "1600 Pennsylvania Ave NW": the house number is not a word of
        the typed name, and the street word before "NW" makes it a street search, not a town
        crowded out."""
        avenue = feature(
            -77.0365,
            38.8977,
            name="Pennsylvania Avenue Northwest",
            type="street",
            osm_key="highway",
            city="Washington",
        )
        fake = photon(answer(avenue))
        found = get(client, SEARCH, q="1600 Pennsylvania Ave NW", lat="38.9", lon="-77.03").json()[
            "results"
        ]
        assert [row["name"] for row in found] == ["Pennsylvania Avenue Northwest"]
        assert len(fake.calls) == 1

    def test_a_town_named_like_a_nearby_street_comes_first_but_the_street_search_does_not_move(
        self, client, photon
    ) -> None:
        """A town that a nearby street is named for ("Fairfax", "Fairfax Drive" in Arlington):
        the town is first for its own name; typed as the street, the street keeps its place."""
        drive = feature(
            -77.1, 38.88, name="Fairfax Drive", type="street", osm_key="highway", city="Arlington"
        )
        town = feature(
            -77.3064, 38.8462, name="Fairfax", type="city", osm_key="place", osm_value="city"
        )
        fake = photon(answer(drive, town))
        found = get(client, SEARCH, q="Fairfax", lat="38.88", lon="-77.1").json()["results"]
        assert [row["name"] for row in found] == ["Fairfax", "Fairfax Drive"]
        found = get(client, SEARCH, q="Fairfax Drive", lat="38.88", lon="-77.1").json()["results"]
        assert [row["name"] for row in found] == ["Fairfax Drive", "Fairfax"]
        assert len(fake.calls) == 2

    @pytest.mark.parametrize(
        ("q", "names"),
        [
            ("roastery", ["Compass Coffee", "Roastery Nature", "Roastery"]),
            ("Main Street", ["Main Street", "Main Street Pizza"]),
            ("Compass Coffee", ["Compass Coffee", "Compass Rose"]),
        ],
    )
    def test_an_ordinary_search_keeps_nearby_rows_first(self, client, photon, q, names) -> None:
        """A search that names no town keeps Photon's nearest-first order: a business or a
        street named just what was typed is not a town, and a far one stays where it was."""
        rows = {
            "Compass Coffee": feature(
                -77.03,
                38.91,
                name="Compass Coffee",
                type="house",
                osm_key="amenity",
                osm_value="cafe",
            ),
            "Roastery Nature": feature(
                -77.02,
                38.92,
                name="Roastery Nature",
                type="house",
                osm_key="amenity",
                osm_value="cafe",
            ),
            "Roastery": feature(
                -76.6, 39.3, name="Roastery", type="house", osm_key="amenity", osm_value="cafe"
            ),
            "Main Street": feature(
                -77.3, 38.85, name="Main Street", type="street", osm_key="highway"
            ),
            "Main Street Pizza": feature(-77.31, 38.85, name="Main Street Pizza", type="house"),
            "Compass Rose": feature(-77.04, 38.92, name="Compass Rose", type="house"),
        }
        fake = photon(answer(*(rows[n] for n in names)))
        found = get(client, SEARCH, q=q, lat="38.9", lon="-77.03").json()["results"]
        assert [row["name"] for row in found] == names
        assert len(fake.calls) == 1

    def test_a_failed_second_ask_keeps_the_biased_answer(self, client, monkeypatch, router) -> None:
        """When the unbiased second ask (G4-1) fails, the biased answer is still returned,
        not a 502: the search had found rows before the second ask was made."""
        pike = feature(
            -77.43, 38.99, name="Leesburg Pike", type="street", osm_key="highway", city="Sterling"
        )
        calls: list[dict] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(dict(params))
            if "zoom" in params:
                return answer(pike)
            raise geocode.Unavailable("photon down")

        monkeypatch.setattr(geocode, "_get", fake)
        response = get(client, SEARCH, q="Leesburg, VA", lat="39.004422", lon="-77.491763")
        assert response.status_code == 200
        assert [row["name"] for row in response.json()["results"]] == ["Leesburg Pike"]
        assert len(calls) == 2

    def test_a_search_that_finds_something_is_asked_once(self, client, photon) -> None:
        fake = photon(answer(LINCOLN))
        get(client, SEARCH, q="Lincoln Memorial, 2 Lincoln Memorial Circle NW")
        assert len(fake.calls) == 1

    @pytest.mark.parametrize(
        "q",
        [
            "4654 Wisconsin Ave NW, Washington, DC",
            "Route 1 Diner Bethesda",
            "CVS 24 Hour Pharmacy",
            "Union Station, Washington, DC",
        ],
    )
    def test_with_no_name_before_an_address_nothing_found_is_asked_once(
        self, client, photon, q
    ) -> None:
        fake = photon(answer())
        assert get(client, SEARCH, q=q).json()["results"] == []
        # A station typed is asked for by its tag as well.
        assert len([params for _path, params in fake.calls if "osm_tag" not in params]) == 1

    @pytest.mark.parametrize(
        ("typed", "split"),
        [
            (
                "Satay Club, 4654 Wisconsin Ave NW, Washington, DC",
                ("Satay Club", "4654 Wisconsin Ave NW, Washington, DC"),
            ),
            ("Satay Club 4654 Wisconsin Ave NW", ("Satay Club", "4654 Wisconsin Ave NW")),
            ("Pier 1 Imports, 1100A Wilson Blvd", ("Pier 1 Imports", "1100A Wilson Blvd")),
            ("Bagels, 5 Old Georgetown Rd", ("Bagels", "5 Old Georgetown Rd")),
            ("Route 1 Diner", None),
            ("Route 1 Diner Bethesda", None),
            ("Pier 1 Imports Arlington VA", None),
            ("CVS 24 Hour Pharmacy", None),
            ("Chipotle, 7th Street NW", None),
            ("Bethesda, 20814", None),
            ("Tysons Corner, 2nd floor", None),
            ("4654 Wisconsin Ave NW", None),
            ("Union Station, Washington, DC", None),
        ],
    )
    def test_the_address_part_of_a_query(self, typed, split) -> None:
        assert geocode.address_part(typed) == split

    def test_each_result_says_what_it_is_in_osm(self, client, photon) -> None:
        photon(
            answer(
                feature(
                    -77.0064,
                    38.8971,
                    name="Union Station",
                    type="house",
                    osm_type="N",
                    osm_id=1234,
                    osm_key="railway",
                    osm_value="station",
                    city="Washington",
                )
            )
        )
        (place,) = get(client, SEARCH, q="Union Station").json()["results"]
        assert (place["osm_type"], place["osm_id"]) == ("N", 1234)
        assert (place["osm_key"], place["osm_value"]) == ("railway", "station")

    def test_one_place_split_into_several_ways_is_one_row(self, client, photon) -> None:
        """ "Union Station Drive Northeast" twice, once per way and each with a
        different neighbourhood, is one row; the same name far away, or the
        same name on another kind of place, is not."""
        drive = dict(name="Union Station Drive Northeast", osm_key="highway", osm_value="tertiary")
        photon(
            answer(
                feature(-77.00762, 38.89719, district="Near Northeast", **drive),
                feature(
                    -77.00722, 38.89701, district="Ward 6", **{**drive, "osm_value": "unclassified"}
                ),
                feature(-76.9, 38.95, district="Elsewhere", **drive),
                feature(-77.0074, 38.8971, district="NoMa", **{**drive, "osm_key": "amenity"}),
            )
        )
        results = get(client, SEARCH, q="Union Station Drive").json()["results"]
        assert len(results) == 3

    def test_the_same_place_a_kilometre_apart_is_two_rows(self, client, photon) -> None:
        shop = dict(name="Conte's Bike Shop", osm_key="shop", osm_value="bicycle")
        photon(answer(feature(-77.0400, 38.9000, **shop), feature(-77.0400, 38.9090, **shop)))
        assert len(get(client, SEARCH, q="contes").json()["results"]) == 2

    def test_a_result_north_of_the_box_is_dropped(self, client, photon) -> None:
        """Harrisburg's longitude is inside the box; its latitude is not."""
        photon(answer(feature(-76.88, 40.27, name="Harrisburg", type="city")))
        assert get(client, SEARCH, q="Harrisburg").json()["results"] == []

    def test_photon_is_never_asked_past_its_ceiling(self, client, photon) -> None:
        fake = photon(answer())
        get(client, SEARCH, q="station", limit=str(geocode.MAX_RESULTS))
        assert fake.calls[0][1]["limit"] <= geocode.PHOTON_MAX_RESULTS

    def test_folded_rows_do_not_leave_the_list_short(self, client, photon) -> None:
        """Photon is asked for a few more than are shown, so rows folded into
        one still leave `limit` to show."""
        drive = dict(name="Union Station Drive Northeast", osm_key="highway", osm_value="tertiary")
        photon(
            answer(
                feature(-77.00762, 38.89719, district="Near Northeast", **drive),
                feature(-77.00722, 38.89701, district="Ward 6", **drive),
                feature(
                    -77.00741,
                    38.89777,
                    name="Union Station",
                    osm_key="railway",
                    osm_value="station",
                ),
                feature(
                    -77.0065,
                    38.8965,
                    name="Union Station Plaza",
                    osm_key="leisure",
                    osm_value="park",
                ),
            )
        )
        assert len(get(client, SEARCH, q="Union Station", limit="3").json()["results"]) == 3

    def test_an_answer_may_be_kept_by_the_browser_only(self, client, photon) -> None:
        photon(answer(LINCOLN))
        cache = get(client, SEARCH, q="Lincoln").get("Cache-Control", "")
        assert "private" in cache and "max-age=" in cache


def rows(scope: str, address: str | None = None) -> int:
    """The scope's window rows; with an address, only that client's."""
    with connection.cursor() as cursor:
        if address is None:
            cursor.execute("SELECT count(*) FROM rate_limit_window WHERE scope = %s", [scope])
        else:
            cursor.execute(
                "SELECT count(*) FROM rate_limit_window WHERE scope = %s AND client = %s",
                [scope, ratelimit.client_key(address)],
            )
        return cursor.fetchone()[0]


def spend(limit: ratelimit.Limit, address: str, hits: int) -> None:
    key = ratelimit.client_key(address)
    for _ in range(hits):
        ratelimit.hit(limit, key)


@db
class TestLimits:
    def test_the_limits_are_the_plans_typeahead_figures(self) -> None:
        """PLAN.md:65: "roughly 5 requests per second burst and 60 per minute"."""
        assert (ratelimit.GEOCODE_BURST.requests, ratelimit.GEOCODE_BURST.window_s) == (5, 1)
        assert (ratelimit.GEOCODE.requests, ratelimit.GEOCODE.window_s) == (60, 60)
        assert (ratelimit.REVERSE_BURST.requests, ratelimit.REVERSE_BURST.window_s) == (30, 10)
        assert (ratelimit.REVERSE.requests, ratelimit.REVERSE.window_s) == (60, 60)

    def test_the_31st_name_in_ten_seconds_is_429(self, client, photon) -> None:
        photon(answer())

        def attempt(n):
            address = f"203.0.113.{70 + n}"
            spend(ratelimit.REVERSE_BURST, address, ratelimit.REVERSE_BURST.requests)
            headers = {"HTTP_X_FORWARDED_FOR": address}
            return get(client, REVERSE, headers, lat=INSIDE[1], lon=INSIDE[0])

        refused = in_one_window(ratelimit.REVERSE_BURST.window_s, attempt)
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= ratelimit.REVERSE_BURST.window_s

    def test_a_name_burst_refusal_does_not_spend_the_minute(self, client, photon) -> None:
        photon(answer())

        def attempt(n):
            address = f"203.0.113.{80 + n}"
            spend(ratelimit.REVERSE_BURST, address, ratelimit.REVERSE_BURST.requests)
            headers = {"HTTP_X_FORWARDED_FOR": address}
            refused = get(client, REVERSE, headers, lat=INSIDE[1], lon=INSIDE[0])
            # Counted for this attempt's client alone: an attempt that straddled a burst window
            # and was retried may have spent the minute legitimately.
            return refused, rows(ratelimit.REVERSE.scope, address)

        refused, spent = in_one_window(ratelimit.REVERSE_BURST.window_s, attempt)
        assert refused.status_code == 429
        assert spent == 0

    def test_a_plan_of_twenty_five_points_can_be_named_at_once(self) -> None:
        """A shared link of up to 25 points (a plan's old ceiling, and one plan's worth on the
        routing limit) is named at once. A longer one, up to MAX_POINTS (200) since 2026-11-18,
        is named over the next minutes: the page names one point at a time and asks again
        after a 429 (frontend lib/geocode.ts PlaceNamer)."""
        from core.api import POINTS_PER_PLAN

        assert ratelimit.REVERSE_BURST.requests >= POINTS_PER_PLAN
        assert ratelimit.REVERSE.requests >= POINTS_PER_PLAN

    def test_the_sixth_search_in_a_second_is_429(self, client, photon) -> None:
        fake = photon(answer())

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"203.0.113.{10 + n}"}
            statuses = [
                get(client, SEARCH, headers, q="station").status_code
                for _ in range(ratelimit.GEOCODE_BURST.requests)
            ]
            asked = len(fake.calls)
            return statuses, asked, get(client, SEARCH, headers, q="station")

        statuses, asked, refused = in_one_window(ratelimit.GEOCODE_BURST.window_s, attempt)
        assert statuses == [200] * ratelimit.GEOCODE_BURST.requests
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= ratelimit.GEOCODE_BURST.window_s
        assert len(fake.calls) == asked

    def test_a_spent_minute_is_429_and_another_address_is_not(self, client, photon) -> None:
        fake = photon(answer())

        def attempt(n):
            address = f"203.0.113.{20 + n}"
            spend(ratelimit.GEOCODE, address, ratelimit.GEOCODE.requests)
            refused = get(client, SEARCH, {"HTTP_X_FORWARDED_FOR": address}, q="station")
            return refused, len(fake.calls)

        refused, asked = in_one_window(ratelimit.GEOCODE.window_s, attempt)
        assert refused.status_code == 429
        assert asked == 0
        assert get(client, SEARCH, q="station").status_code == 200

    def test_a_burst_refusal_does_not_spend_the_minute(self, client, photon) -> None:
        photon(answer())

        def attempt(n):
            address = f"203.0.113.{30 + n}"
            spend(ratelimit.GEOCODE_BURST, address, ratelimit.GEOCODE_BURST.requests)
            refused = get(client, SEARCH, {"HTTP_X_FORWARDED_FOR": address}, q="station")
            # This attempt's client alone, as above.
            return refused, rows(ratelimit.GEOCODE.scope, address)

        refused, spent = in_one_window(ratelimit.GEOCODE_BURST.window_s, attempt)
        assert refused.status_code == 429
        assert spent == 0

    def test_search_and_names_are_counted_apart(self, client, photon) -> None:
        """Naming a plan's points must not spend the search box's budget."""
        photon(answer())

        def attempt(n):
            address = f"203.0.113.{40 + n}"
            headers = {"HTTP_X_FORWARDED_FOR": address}
            spend(ratelimit.GEOCODE, address, ratelimit.GEOCODE.requests)
            return get(client, REVERSE, headers, lat=INSIDE[1], lon=INSIDE[0]).status_code

        assert in_one_window(ratelimit.GEOCODE.window_s, attempt) == 200

    def test_a_spent_reverse_minute_is_429(self, client, photon) -> None:
        photon(answer())

        def attempt(n):
            address = f"203.0.113.{50 + n}"
            spend(ratelimit.REVERSE, address, ratelimit.REVERSE.requests)
            headers = {"HTTP_X_FORWARDED_FOR": address}
            return get(client, REVERSE, headers, lat=INSIDE[1], lon=INSIDE[0]).status_code

        assert in_one_window(ratelimit.REVERSE.window_s, attempt) == 429

    @pytest.mark.parametrize("site", ["cross-site", "same-site"])
    def test_a_foreign_page_cannot_spend_the_budget(self, client, photon, site) -> None:
        """Any page can make a visitor's browser send a GET here; the browser
        says so in Sec-Fetch-Site, and such a request is refused uncounted."""
        fake = photon(answer())
        headers = {**fresh_client(), "HTTP_SEC_FETCH_SITE": site}
        for path, params in ((SEARCH, {"q": "station"}), (REVERSE, dict(lat=38.9, lon=-77.0))):
            response = get(client, path, headers, **params)
            assert response.status_code == 403
            assert set(response.json()) == {"error"}
        assert fake.calls == []
        assert rows(ratelimit.GEOCODE_BURST.scope) == 0
        assert rows(ratelimit.REVERSE_BURST.scope) == 0

    @pytest.mark.parametrize("site", ["same-origin", "none"])
    def test_this_sites_own_pages_are_answered(self, client, photon, site) -> None:
        photon(answer())
        headers = {**fresh_client(), "HTTP_SEC_FETCH_SITE": site}
        assert get(client, SEARCH, headers, q="station").status_code == 200

    def test_a_client_already_searching_is_429(self, client, photon) -> None:
        photon(answer())
        address = "203.0.113.60"
        limit = ratelimit.GEOCODE_IN_FLIGHT
        key = ratelimit._client_lock_id(ratelimit.client_key(address))
        other = hold_slots([(ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64, key)])
        try:
            refused = get(client, SEARCH, {"HTTP_X_FORWARDED_FOR": address}, q="station")
        finally:
            other.close()
        assert refused.status_code == 429
        assert int(refused["Retry-After"]) >= 1

    def geocode_slot(self, slot: int):
        return (ratelimit._LOCK_CLASS_TOTAL + ratelimit.GEOCODE_IN_FLIGHT.scope_id, slot)

    @pytest.mark.parametrize("total", [1, 2, 3])
    def test_search_tries_first_the_slots_names_cannot_take(self, total) -> None:
        with override_settings(GEOCODE_CONCURRENCY=total):
            search, names = ratelimit.search_slots(), ratelimit.name_slots()
        assert sorted(search) == list(range(total)), "search may take any slot"
        assert set(names) <= set(search) and len(names) == 1
        if total > 1:
            assert search[0] not in names, "a search leaves the names' slot for last"

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_names_leave_a_slot_for_search(self, client, photon) -> None:
        """A plan being named holds at most the names' slot; a search from
        another visitor takes the other (round-1 review: 5 of 10 searches
        "busy" while another visitor's link was named)."""
        photon(answer())
        other = hold_slots([self.geocode_slot(0)])  # a name being looked up
        try:
            search = get(client, SEARCH, q="station")
            name = get(client, REVERSE, lat=INSIDE[1], lon=INSIDE[0])
        finally:
            other.close()
        assert search.status_code == 200
        assert name.status_code == 503, "names are one at a time: the second waits, then is refused"

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_a_name_is_answered_while_a_search_runs(self, client, photon) -> None:
        photon(answer())
        other = hold_slots([self.geocode_slot(1)])  # a search
        try:
            assert get(client, REVERSE, lat=INSIDE[1], lon=INSIDE[0]).status_code == 200
        finally:
            other.close()

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_a_busy_moment_is_waited_out_not_refused(self, client, photon) -> None:
        """Both slots busy for a moment: the request waits for one rather than
        answering "busy" at once."""
        photon(answer())
        other = hold_slots([self.geocode_slot(0), self.geocode_slot(1)])
        freed = threading.Timer(0.3, other.close)
        freed.start()
        try:
            started = time.monotonic()
            response = get(client, SEARCH, q="station")
            waited = time.monotonic() - started
        finally:
            freed.join()
        assert response.status_code == 200
        assert 0.25 <= waited < ratelimit.GEOCODE_IN_FLIGHT.wait_s + 1.0

    def test_the_wait_figures_are_the_ones_written_down(self) -> None:
        """A second's wait, polled every 50 ms, and one waiting at most."""
        assert ratelimit.GEOCODE_IN_FLIGHT.wait_s == 1.0
        assert ratelimit.WAIT_STEP_S == 0.05
        assert ratelimit.GEOCODE_IN_FLIGHT.max_waiters == 1
        assert ratelimit.ROUTING_IN_FLIGHT.wait_s == 0.0, "routing refuses at once"

    def waiting_place(self, n: int):
        return (ratelimit._LOCK_CLASS_WAIT + ratelimit.GEOCODE_IN_FLIGHT.scope_id, n)

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_a_full_waiting_room_refuses_at_once(self, client, photon) -> None:
        """With the slots busy and the waiting places taken, a request does not
        wait holding a worker: it is refused straight away (round-2 review:
        12 waiters pushed /healthz to 5.4 s)."""
        fake = photon(answer())
        limit = ratelimit.GEOCODE_IN_FLIGHT
        other = hold_slots(
            [self.geocode_slot(0), self.geocode_slot(1)]
            + [self.waiting_place(n) for n in range(limit.max_waiters)]
        )
        try:
            started = time.monotonic()
            response = get(client, SEARCH, q="station")
            waited = time.monotonic() - started
        finally:
            other.close()
        assert response.status_code == 503
        assert waited < limit.wait_s / 2
        assert fake.calls == []

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_a_waiter_gives_its_place_back(self, client, photon) -> None:
        from test_route_api import our_advisory_locks

        photon(answer())
        other = hold_slots([self.geocode_slot(0), self.geocode_slot(1)])
        try:
            assert get(client, SEARCH, q="station").status_code == 503
        finally:
            other.close()
        assert our_advisory_locks() == 0
        assert get(client, SEARCH, q="station").status_code == 200

    @override_settings(GEOCODE_CONCURRENCY=2)
    def test_the_wait_is_bounded(self, client, photon) -> None:
        photon(answer())
        other = hold_slots([self.geocode_slot(0), self.geocode_slot(1)])
        try:
            started = time.monotonic()
            response = get(client, SEARCH, q="station")
            waited = time.monotonic() - started
        finally:
            other.close()
        assert response.status_code == 503
        assert (
            ratelimit.GEOCODE_IN_FLIGHT.wait_s - 0.1
            <= waited
            < ratelimit.GEOCODE_IN_FLIGHT.wait_s + 1.5
        )

    def test_two_lookups_at_once_and_workers_left_for_healthz(self) -> None:
        """The owner's answer of 2026-09-28: two geocoding lookups at once, on
        seven workers, routing and geocoding together leaving two to the tile
        draw and the one waiter."""
        from config.settings import DEFAULT_WEB_CONCURRENCY, routing_concurrency

        assert settings.GEOCODE_CONCURRENCY == 2
        assert DEFAULT_WEB_CONCURRENCY == 7
        for workers in range(5, 17):
            held = routing_concurrency(str(workers)) + settings.GEOCODE_CONCURRENCY
            assert held <= workers - 2, f"{workers} workers: {held} can be held"

    @override_settings(GEOCODE_CONCURRENCY=1)
    def test_a_busy_geocoder_is_503_and_holds_no_worker(self, client, photon) -> None:
        fake = photon(answer())
        limit = ratelimit.GEOCODE_IN_FLIGHT
        other = hold_slots([(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, 0)])
        try:
            refused = get(client, REVERSE, lat=INSIDE[1], lon=INSIDE[0])
        finally:
            other.close()
        assert refused.status_code == 503
        assert int(refused["Retry-After"]) >= 1
        assert fake.calls == []


TRAIL_POINT = (-77.260598, 38.90133)  # on the W&OD in Vienna

WOOD = "Washington & Old Dominion Trail"
NEARBY_HOUSE = feature(
    -77.2608,
    38.9011,
    type="house",
    housenumber="1500",
    street="Mill Street Southeast",
    city="Vienna",
    county="Fairfax County",
)


@db
class TestReverse:
    def test_a_point_on_a_trail_is_named_for_the_trail(self, client, photon, router) -> None:
        """Round-1 review: named from Photon's nearest object, the W&OD in
        Vienna was "Mill Street Southeast"."""
        fake_router = router(
            located(([], 0.0, "service_road", 1), ([WOOD], 1.5, "cycleway", 117513092))
        )
        photon(answer(NEARBY_HOUSE))
        response = get(client, REVERSE, lat=TRAIL_POINT[1], lon=TRAIL_POINT[0])
        assert response.status_code == 200
        (place,) = response.json()["results"]
        assert set(place) == PLACE_KEYS
        assert place["name"] == WOOD
        assert place["kind"] == "trail"
        assert (place["osm_type"], place["osm_id"]) == ("W", 117513092)
        assert "Vienna" in place["label"]
        assert "Mill Street" not in place["label"]
        assert fake_router.calls == [pytest.approx((TRAIL_POINT[1], TRAIL_POINT[0]))]

    def test_the_nearest_named_edge_wins_and_a_trail_wins_a_tie(
        self, client, photon, router
    ) -> None:
        photon(answer())
        router(located((["Maple Avenue East"], 9.9, "road", 2), ([WOOD], 3.0, "cycleway", 3)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert place["name"] == WOOD
        router(located((["Maple Avenue East"], 3.0, "road", 2), ([WOOD], 3.0, "cycleway", 3)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert place["name"] == WOOD
        router(located((["Maple Avenue East"], 2.0, "road", 2), ([WOOD], 9.0, "cycleway", 3)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert (place["name"], place["kind"]) == ("Maple Avenue East", "street")

    def test_near_a_street_from_an_unnamed_trail_is_worded_near(
        self, client, photon, router
    ) -> None:
        photon(answer(NEARBY_HOUSE))
        router(located(([], 0.0, "cycleway", 1), (["Kingman Place"], 13.0, "road", 2)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert place["name"] == "near Kingman Place"
        assert place["label"].startswith("near Kingman Place")
        assert place["kind"] == "near"

    def test_a_named_edge_too_far_away_does_not_name_the_point(
        self, client, photon, router
    ) -> None:
        photon(answer(NEARBY_HOUSE))
        router(located(([WOOD], geocode.EDGE_NAME_RADIUS_M + 1, "cycleway", 3)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert WOOD not in place["name"]
        assert place["kind"] == "near"

    def test_with_no_named_edge_it_is_near_a_place_with_no_house_number(
        self, client, photon, router
    ) -> None:
        photon(answer(NEARBY_HOUSE))
        router(located(([], 0.0, "footway", 4)))
        (place,) = get(client, REVERSE, lat=38.9, lon=-77.26).json()["results"]
        assert place["name"].startswith("near ")
        assert "Mill Street Southeast" in place["name"]
        assert "1500" not in place["label"]

    def test_a_router_that_does_not_answer_falls_back_to_near(self, client, photon, router) -> None:
        photon(answer(LINCOLN))
        router(geocode.Unavailable("router down"))
        (place,) = get(client, REVERSE, lat=INSIDE[1], lon=INSIDE[0]).json()["results"]
        assert place["name"] == "near Lincoln Memorial"

    def test_a_geocoder_that_does_not_answer_still_leaves_the_edge_name(
        self, client, photon, router
    ) -> None:
        photon(geocode.Unavailable("photon down"))
        router(located(([WOOD], 1.0, "cycleway", 3)))
        response = get(client, REVERSE, lat=38.9, lon=-77.26)
        assert response.status_code == 200
        assert response.json()["results"][0]["name"] == WOOD

    def test_neither_answering_is_502(self, client, photon, router) -> None:
        photon(geocode.Unavailable("photon down"))
        router(geocode.Unavailable("router down"))
        assert get(client, REVERSE, lat=38.9, lon=-77.26).status_code == 502

    def test_nothing_nearby_is_an_empty_list(self, client, photon) -> None:
        photon(answer())
        response = get(client, REVERSE, lat=INSIDE[1], lon=INSIDE[0])
        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_what_photon_is_asked(self, client, photon) -> None:
        fake = photon(answer())
        get(client, REVERSE, lat="38.887", lon="-77.0869")
        ((path, params),) = fake.calls
        assert path == "/reverse"
        assert set(params) == {"lat", "lon", "lang", "limit", "radius"}
        assert params["limit"] == 1
        assert 0 < params["radius"] <= 1, "a nearby place, in km: a kilometre is not nearby"

    def test_asked_for_an_address_a_near_house_number_names_the_spot(
        self, client, photon, router
    ) -> None:
        """Stephen 2026-10-29, Go's tapped-spot card: "provide the address if possible"."""
        fake = photon(answer(NEARBY_HOUSE))
        fake_router = router(located((["Mill Street Southeast"], 2.0, "road", 2)))
        response = get(client, REVERSE, lat=38.9012, lon=-77.2609, address="true")
        (place,) = response.json()["results"]
        assert set(place) == PLACE_KEYS
        assert place["name"] == "1500 Mill Street Southeast"
        assert place["label"] == "1500 Mill Street Southeast, Vienna, Fairfax County"
        assert place["kind"] == "address"
        ((path, params),) = fake.calls
        assert path == "/reverse"
        assert params["layer"] == "house"
        assert params["radius"] == geocode.ADDRESS_RADIUS_KM
        assert fake_router.calls == [], "an address found needs no street from the router"

    def test_without_asking_a_house_number_never_names_the_spot(
        self, client, photon, router
    ) -> None:
        fake = photon(answer(NEARBY_HOUSE))
        router(located((["Mill Street Southeast"], 2.0, "road", 2)))
        (place,) = get(client, REVERSE, lat=38.9012, lon=-77.2609).json()["results"]
        assert place["name"] == "Mill Street Southeast"
        assert [params.get("layer") for _, params in fake.calls] == [None]

    @pytest.mark.parametrize(
        "house",
        [
            # Too far: a building across the block (Photon's radius, checked again here).
            feature(
                -77.2609, 38.9030, type="house", housenumber="1500", street="Mill Street Southeast"
            ),
            # A number with no street, or a street with no number, is no address.
            feature(-77.2609, 38.9012, type="house", housenumber="1500"),
            feature(-77.2609, 38.9012, type="house", street="Mill Street Southeast"),
            # Outside the box the map covers.
            feature(-77.0, 39.7215, type="house", housenumber="1", street="Over the Line Road"),
        ],
    )
    def test_with_no_near_address_the_street_names_it_still(
        self, client, photon, router, house
    ) -> None:
        photon(answer(house))
        router(located((["Mill Street Southeast"], 2.0, "road", 2)))
        (place,) = get(client, REVERSE, lat=38.9012, lon=-77.2609, address="true").json()["results"]
        assert (place["name"], place["kind"]) == ("Mill Street Southeast", "street")

    def test_an_address_look_up_that_fails_still_names_the_street(
        self, client, photon, router
    ) -> None:
        fake = photon(geocode.Unavailable("photon down"))
        router(located((["Mill Street Southeast"], 2.0, "road", 2)))
        response = get(client, REVERSE, lat=38.9012, lon=-77.2609, address="true")
        assert response.status_code == 200
        assert response.json()["results"][0]["name"] == "Mill Street Southeast"
        assert len(fake.calls) == 1, "a geocoder that did not answer is not asked again"

    def test_with_neither_answering_an_address_ask_is_502(self, client, photon, router) -> None:
        photon(geocode.Unavailable("photon down"))
        router(geocode.Unavailable("router down"))
        assert get(client, REVERSE, lat=38.9, lon=-77.26, address="true").status_code == 502

    def test_a_nearby_place_outside_the_box_is_not_named(self, client, photon, router) -> None:
        router(located())
        photon(answer(feature(-77.0, 39.7215, name="Over the line", type="house")))
        response = get(client, REVERSE, lat=39.7195, lon=-77.0)
        assert response.json()["results"] == []

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"lat": "38.9"},
            {"lat": str(OUTSIDE[1]), "lon": str(OUTSIDE[0])},
            {"lat": "inf", "lon": "-77"},
            {"lat": "38.9", "lon": "-77", "lang": "fr"},
        ],
    )
    def test_a_point_it_will_not_name_is_400(self, client, photon, router, params) -> None:
        fake = photon(answer())
        fake_router = router(located())
        assert get(client, REVERSE, **params).status_code == 400
        assert fake.calls == [] and fake_router.calls == []


def cafe(name: str, lon: float, lat: float = 38.9, **properties) -> dict:
    return feature(
        lon, lat, name=name, type="house", osm_key="amenity", osm_value="cafe", **properties
    )


BETHESDA = feature(-77.094, 38.984, name="Bethesda", type="city", osm_key="place", osm_value="town")


class TestAKindOfPlace:
    """The owner, 2026-12-29: "Basically people often want categories not specific names." """

    @pytest.fixture
    def kinds(self, monkeypatch):
        """Photon answering /reverse with `near` and /api by the words asked: {words: features}."""

        def install(near, **named) -> list[tuple[str, dict]]:
            calls = []

            def ask(path: str, params: dict) -> dict:
                calls.append((path, dict(params)))
                if path == "/reverse":
                    reply = near
                else:
                    reply = named.get(params["q"].replace(" ", "_"), [])
                if isinstance(reply, Exception):
                    raise reply
                return answer(*reply[: params["limit"]])

            monkeypatch.setattr(geocode, "_get", ask)
            return calls

        return install

    def ask(self, q, limit=6, at=(38.9, -77.0)) -> list[tuple[str, bool]]:
        lat, lon = at or (None, None)
        rows = geocode.search(q, lat=lat, lon=lon, limit=limit, lang="en")
        return [(row["name"], row.get("of_kind", False)) for row in rows]

    def test_the_five_nearest_lead_then_the_names_each_place_once(self, kinds) -> None:
        near = [cafe(f"Cafe {i}", -77.0 - i / 100) for i in range(1, 8)]
        kinds(near, coffee=[cafe("Cafe 2", -77.02), cafe("Coffee Republic", -77.3)])
        assert self.ask("Coffee near me") == [
            *((f"Cafe {i}", True) for i in range(1, 6)),
            ("Coffee Republic", False),
        ]
        # Detour and the Grocery chip ask for ten and measure them by bike: all of the kind.
        assert self.ask("coffee", limit=10)[:7] == [(f"Cafe {i}", True) for i in range(1, 8)]

    def test_fewer_of_the_kind_leave_room_for_names(self, kinds) -> None:
        kinds(
            [cafe("Only", -77.01)], coffee=[cafe(f"Coffee {i}", -77.2 - i / 10) for i in range(9)]
        )
        assert self.ask("coffee")[:2] == [("Only", True), ("Coffee 0", False)]
        assert len(self.ask("coffee")) == 6

    @pytest.mark.parametrize("q", ["Park Road", "College Park", "Coffee, VA"])
    def test_a_name_with_a_kind_in_it_is_searched_as_ever(self, kinds, q) -> None:
        calls = kinds([])
        self.ask(q)
        assert {path for path, _ in calls} == {"/api"}
        assert calls[0][1]["q"] == geocode.expand_abbreviations(q)

    def test_a_kind_photon_will_not_answer_falls_back_to_names(self, kinds) -> None:
        kinds(geocode.Unavailable("no"), pharmacy=[LINCOLN])
        assert self.ask("pharmacy") == [("Lincoln Memorial", False)]

    def test_the_kind_stands_when_the_name_search_fails(self, kinds) -> None:
        kinds([cafe("Near", -77.01)], coffee=geocode.Unavailable("no"))
        assert self.ask("coffee") == [("Near", True)]

    def test_neither_answering_is_unavailable(self, kinds) -> None:
        kinds(geocode.Unavailable("no"), pharmacy=geocode.Unavailable("no"))
        with pytest.raises(geocode.Unavailable):
            self.ask("pharmacy")

    @pytest.mark.parametrize(
        "q", ["restrooms near me", "restroom in Bethesda", "bathroom in nowhere"]
    )
    @pytest.mark.parametrize("at", [(38.9, -77.0), None])
    def test_restrooms_are_our_own_or_none(self, kinds, q, at) -> None:
        """One that our file leaves out may be on private land, however Photon has it."""
        private = [
            feature(-77.09, 38.98, name="Restroom", osm_key=key, osm_value=value)
            for key, value in (("amenity", "toilets"), ("building", "yes"))
        ]
        names = {q.replace(" ", "_"): private, "restrooms": private, "bathroom": private}
        calls = kinds(private, bethesda=[BETHESDA], **names)
        rows = geocode.search(q, lat=at and at[0], lon=at and at[1], limit=6, lang="en")
        found = "Bethesda" in q or (at is not None and "me" in q)
        assert [row["of_kind"] for row in rows] == [True] * (5 if found else 0)
        assert not {(-77.09, 38.98)} & {(row["lon"], row["lat"]) for row in rows}
        assert {params["q"] for _, params in calls} <= {"bethesda", "nowhere"}

    def test_two_unnamed_restrooms_are_two_unless_at_the_same_spot(
        self, kinds, monkeypatch, tmp_path
    ) -> None:
        kinds([])
        points = [
            {"id": f"n{i}", "x": -77.0, "y": 38.9 + north / 111_200, "t": 1}
            for i, north in enumerate((0, 10, 100), 1)
        ]
        (tmp_path / "own.json").write_text(json.dumps({"points": points}))
        monkeypatch.setattr(place_kinds, "OWN_PATH", tmp_path / "own.json")
        place_kinds.own_places.cache_clear()
        try:
            rows = geocode.search("restroom", lat=38.9, lon=-77.0, limit=6, lang="en")
        finally:
            place_kinds.own_places.cache_clear()
        assert [row["osm_id"] for row in rows] == [1, 3]

    def test_photons_twin_of_a_place_of_the_kind_is_one_row(self, kinds) -> None:
        kinds([cafe("Twin", -77.01), cafe("Twin", -77.011), cafe("Twin", -77.05)])
        assert self.ask("coffee") == [("Twin", True), ("Twin", True)]

    def test_a_park_moved_to_its_way_in_takes_its_place_by_that_distance(self, kinds) -> None:
        def park(name: str, lon: float, **more) -> dict:
            more = {"osm_key": "leisure", "osm_value": "park", **more}
            return feature(lon, 38.9, name=name, osm_type="W", osm_id=1, **more)

        gate = park("Big Park Gate", -77.06, osm_key="barrier", osm_value="gate")
        big = park("Big Park", -77.01, extent=[-77.07, 38.95, -76.95, 38.85])
        kinds([big, park("Small Park", -77.03), gate])
        assert [name for name, _ in self.ask("park")][:2] == ["Small Park", "Big Park"]

    def test_a_plain_kind_asks_photon_twice(self, kinds) -> None:
        """The names under a kind need no second ask for a town or a station."""
        shares = [cafe("Ice House", -77.02)]
        calls = kinds([cafe("Scoops", -77.01)], ice_cream=shares, metro_station=shares)
        for q in ("ice cream", "metro station"):
            calls.clear()
            self.ask(q)
            assert [path for path, _ in calls] == ["/reverse", "/api"]

    @pytest.mark.parametrize("at", [(38.9, -77.0), None])
    def test_a_kind_in_a_place_is_nearest_that_place(self, kinds, at) -> None:
        calls = kinds([cafe("Quartermaine", -77.095, 38.985)], bethesda=[BETHESDA])
        assert self.ask("coffee in Bethesda", at=at)[0] == ("Quartermaine", True)
        (asked,) = [params for path, params in calls if path == "/reverse"]
        assert (asked["lat"], asked["lon"]) == (38.984, -77.094)

    def spot(self, kinds, place: str, *rows, at=(38.9, -77.0)) -> tuple[float, float] | None:
        """Where "coffee near <place>" looks, with Photon answering `rows` for the place."""
        calls = kinds([cafe("Near", -77.01)], **{place.replace(" ", "_"): list(rows)})
        self.ask(f"coffee near {place}", at=at)
        asked = [params for path, params in calls if path == "/reverse"]
        return (asked[0]["lon"], asked[0]["lat"]) if asked else None

    @pytest.mark.parametrize(
        ("place", "name", "tag", "lon"),
        [
            ("zoo", "The Maryland Zoo in Baltimore", ("tourism", "zoo"), -77.0),
            ("the falls", "The Falls", ("place", "neighbourhood"), -76.5),
            ("town", "Town of Chevy Chase", ("place", "village"), -77.0),
            ("home", "Home", ("place", "hamlet"), -77.0),
            ("work", "Work", ("amenity", "bar"), -77.0),
            ("the library", "Library", ("building", "yes"), -77.0),
            ("nowhere", "Bethesda", ("place", "town"), -77.0),
            # A state is no place to be near, though Photon knows it.
            ("virginia", "Virginia", ("place", "state"), -77.0),
            ("md", "MD", ("place", "state"), -77.0),
        ],
    )
    def test_words_that_only_describe_a_place_are_a_name_search(
        self, kinds, place, name, tag, lon
    ) -> None:
        row = feature(lon, 38.9, name=name, osm_key=tag[0], osm_value=tag[1])
        assert self.spot(kinds, place, row) is None

    @pytest.mark.parametrize(
        ("place", "name", "tag"),
        [
            ("bethesda", "Bethesda", ("place", "town")),
            ("bethesda md", "Bethesda", ("place", "town")),
            ("the pentagon", "The Pentagon", ("office", "government")),
            ("city hall", "Old City Hall", ("building", "yes")),
            ("takoma metro", "Takoma", ("railway", "station")),
            ("union station washington", "Union Station", ("railway", "station")),
            # A state's name too, and a city.
            ("new york", "New York", ("place", "city")),
        ],
    )
    def test_a_place_so_named_is_where_to_look(self, kinds, place, name, tag) -> None:
        row = feature(-77.05, 38.95, name=name, city="Washington", osm_key=tag[0], osm_value=tag[1])
        assert self.spot(kinds, place, row) == (-77.05, 38.95)

    def test_the_town_leads_then_the_nearest_so_named(self, kinds) -> None:
        def named(lon: float, name="Laurel", key="shop", value="books") -> dict:
            return feature(lon, 38.9, name=name, osm_key=key, osm_value=value)

        shops = [named(-77.3), named(-77.1)]
        assert self.spot(kinds, "laurel", *shops) == (-77.1, 38.9)
        assert self.spot(kinds, "laurel", *shops, named(-76.8, key="place")) == (-76.8, 38.9)

    def test_dc_is_washington(self, kinds) -> None:
        washington = feature(-77.0365, 38.895, name="Washington", osm_key="place", osm_value="city")
        calls = kinds([cafe("Near", -77.04)], **{"washington,_dc": [washington]})
        assert self.ask("coffee in DC", at=(39.2, -76.6))[0] == ("Near", True)
        (asked,) = [params for path, params in calls if path == "/reverse"]
        assert (asked["lon"], asked["lat"]) == (-77.0365, 38.895)

    def test_names_stand_when_the_place_cannot_be_looked_up(self, kinds) -> None:
        down = geocode.Unavailable("no")
        kinds([], coffee_in_Bethesda=[cafe("Coffee Bethesda", -77.09)], bethesda=down)
        assert self.ask("coffee in Bethesda") == [("Coffee Bethesda", False)]
        for q in ("coffee in Bethesda", "restroom in Bethesda"):
            kinds([], bethesda=down)
            with pytest.raises(geocode.Unavailable):
                self.ask(q)

    def test_a_real_name_with_in_or_by_is_that_place(self, kinds) -> None:
        museum = feature(
            -77.6, 38.75, name="Museum in the Community", osm_key="tourism", osm_value="gallery"
        )
        calls = kinds([], Museum_in_the_Community=[museum])
        assert self.ask("Museum in the Community") == [("Museum in the Community", False)]
        assert len(calls) == 1

    @db
    def test_the_answer_says_which_rows_are_of_the_kind(self, client, kinds) -> None:
        kinds([cafe("Near", -77.01)], coffee=[LINCOLN])
        body = get(client, SEARCH, q="coffee", lat="38.9", lon="-77.0").json()
        assert [row["of_kind"] for row in body["results"]] == [True, False]


class TestEdgeName:
    def test_an_answer_with_no_edges_names_nothing(self) -> None:
        assert geocode.edge_name([]) is None
        assert geocode.edge_name([{"edges": None}]) is None
        assert geocode.edge_name([{}]) is None

    def test_only_the_first_location_counts(self) -> None:
        answer_ = located(([], 1.0, "road", 1)) + located((["Elsewhere Road"], 1.0, "road", 2))
        assert geocode.edge_name(answer_) is None

    @pytest.mark.parametrize(
        "ref",
        [
            "US 29",
            "VA 237",
            "I-66",
            "MD 355",
            "Route 7",
            "US 1 Bus",
            "PA 51",
            "WV 9",
            "DE 1",
            "FL 867",
        ],
    )
    def test_a_street_is_named_by_its_name_not_its_route_number(self, ref) -> None:
        """Georgia Avenue's edges list "US 29" first (measured 2026-09-28)."""
        edge = geocode.edge_name(located(([ref, "Georgia Avenue Northwest"], 1.0, "road", 1)))
        assert edge["name"] == "Georgia Avenue Northwest"

    def test_a_route_number_alone_is_still_a_name(self) -> None:
        assert geocode.edge_name(located((["US 29"], 1.0, "road", 1)))["name"] == "US 29"

    def test_a_trail_beside_its_road_is_the_trail(self) -> None:
        """The Custis Trail and Washington Boulevard, 2.6 m apart at one
        sample: a point on the pair is named for the trail."""
        pair = located(
            (["Washington Boulevard"], 2.0, "road", 1), (["Custis Trail"], 4.6, "cycleway", 2)
        )
        assert geocode.edge_name(pair)["name"] == "Custis Trail"
        margin = geocode.TRAIL_PREFERENCE_M
        apart = located(
            (["Washington Boulevard"], 2.0, "road", 1),
            (["Custis Trail"], 2.0 + margin + 0.5, "cycleway", 2),
        )
        assert geocode.edge_name(apart)["name"] == "Washington Boulevard"

    def test_a_rail_ferry_does_not_name_one_either(self) -> None:
        assert geocode.edge_name(located((["Car float"], 0.3, "rail_ferry", 1))) is None

    def test_a_ferry_does_not_name_a_point_on_the_water(self) -> None:
        """Round-1 review: a point in the Potomac was named for the ferry."""
        river = located((["Alexandria, VA - Georgetown, DC"], 0.3, "ferry", 1))
        assert geocode.edge_name(river) is None
        both = located((["Georgetown ferry"], 0.3, "ferry", 1), (["Water Street"], 12.0, "road", 2))
        assert geocode.edge_name(both)["name"] == "Water Street"

    def test_a_point_on_an_unnamed_trail_is_near_the_street(self) -> None:
        """Round-1 review: an unnamed cycleway at 0 m took the name of a street
        13 m away, as if the point were on it."""
        edge = geocode.edge_name(
            located(([], 0.0, "cycleway", 1), (["Kingman Place"], 13.0, "road", 2))
        )
        assert (edge["name"], edge["kind"]) == ("Kingman Place", "near")

    def test_an_unnamed_sidewalk_is_its_street(self) -> None:
        """A sidewalk is the street's own; its name is the street's."""
        edge = geocode.edge_name(
            located(([], 0.0, "sidewalk", 1), (["Kingman Place"], 13.0, "road", 2))
        )
        assert (edge["name"], edge["kind"]) == ("Kingman Place", "street")

    def test_a_street_right_beside_an_unnamed_trail_still_names_it(self) -> None:
        margin = geocode.TRAIL_PREFERENCE_M
        edge = geocode.edge_name(
            located(([], 1.0, "cycleway", 1), (["Kingman Place"], 1.0 + margin, "road", 2))
        )
        assert edge["kind"] == "street"

    @pytest.mark.parametrize("use", ["cycleway", "path", "footway", "bridleway", "mountain_bike"])
    def test_a_path_is_a_trail(self, use) -> None:
        assert geocode.edge_name(located((["Rock Creek Trail"], 1.0, use, 5)))["kind"] == "trail"

    def test_a_blank_name_is_no_name(self) -> None:
        assert geocode.edge_name(located(([" "], 1.0, "road", 1))) is None

    def test_the_locate_request_is_bicycle_within_the_radius(self, monkeypatch) -> None:
        from core import routing

        seen = []
        monkeypatch.setattr(
            routing,
            "_transport",
            lambda url, payload, timeout: seen.append((url, payload, timeout)) or [],
        )
        geocode._locate(38.9, -77.26)
        ((url, payload, timeout),) = seen
        # Without verbose, /locate returns no edge_info and so no names: every
        # point would be "near X" (the mutation review, round 1).
        assert payload["verbose"] is True
        assert timeout <= 5, "a name waits a few seconds for the router, not a minute"
        assert url.endswith("/locate")
        assert url.startswith(settings.VALHALLA_UPSTREAMS["standard"])
        assert payload["costing"] == "bicycle"
        assert payload["locations"] == [
            {"lat": 38.9, "lon": -77.26, "radius": geocode.EDGE_NAME_RADIUS_M}
        ]

    def test_a_router_error_is_unavailable(self, monkeypatch) -> None:
        from core import routing

        def down(url, payload, timeout):
            raise routing.RouterUnavailable("no")

        monkeypatch.setattr(routing, "_transport", down)
        with pytest.raises(geocode.Unavailable):
            geocode._locate(38.9, -77.26)
        monkeypatch.setattr(routing, "_transport", lambda url, payload, timeout: {"not": "a list"})
        with pytest.raises(geocode.Unavailable):
            geocode._locate(38.9, -77.26)


def test_an_osm_identity_that_is_not_one_is_none() -> None:
    osm = geocode._osm({"osm_type": "X", "osm_id": True, "osm_key": 7, "osm_value": ""})
    assert osm == {"osm_type": None, "osm_id": None, "osm_key": None, "osm_value": None}
    assert geocode._osm({"osm_type": "W", "osm_id": 5})["osm_type"] == "W"


class TestAbbreviations:
    @pytest.mark.parametrize(
        ("typed", "sent"),
        [
            ("1100 Wilson Blvd", "1100 Wilson Boulevard"),
            ("3300 Wilson Blvd Arlington", "3300 Wilson Boulevard Arlington"),
            ("1600 Pennsylvania Ave", "1600 Pennsylvania Avenue"),
            ("1000 N Glebe Rd", "1000 North Glebe Road"),
            ("N Glebe Rd", "North Glebe Road"),
            ("E St NW", "E Street Northwest"),
            ("E St Arlington", "E Street Arlington"),
            ("Main St NW", "Main Street Northwest"),
            ("Church St E", "Church Street East"),
            ("14th St Arlington", "14th Street Arlington"),
            ("14th St NW", "14th Street Northwest"),
            ("E Capitol St", "East Capitol Street"),
            ("Maple Ave E", "Maple Avenue East"),
            ("Main St, Vienna", "Main Street, Vienna"),
            ("Rock Creek Pkwy", "Rock Creek Parkway"),
            ("Leesburg Pike Hwy", "Leesburg Pike Highway"),
            ("Oak Ct", "Oak Court"),
            ("Elm Ln", "Elm Lane"),
            ("Logan Pl", "Logan Place"),
            ("Dupont Sq", "Dupont Square"),
            ("Fort Ter", "Fort Terrace"),
            ("Massachusetts Ave SE", "Massachusetts Avenue Southeast"),
            ("K St SW", "K Street Southwest"),
            ("H St NE", "H Street Northeast"),
            ("Old Dominion Dr", "Old Dominion Drive"),
            ("S Four Mile Run Dr", "South Four Mile Run Drive"),
            ("Lee Hwy W", "Lee Highway West"),
            # The second 2026-11-08 hunt (P9): "Mt" and "Ft" were sent as typed.
            ("Mt Vernon Trail", "Mount Vernon Trail"),
            ("Ft Washington Park", "Fort Washington Park"),
            ("Ft. Hunt Rd", "Fort Hunt Road"),
            ("4500 Ft Hunt Rd", "4500 Fort Hunt Road"),
            ("Mt Rainier", "Mount Rainier"),
            ("Mt St Mary's", "Mount St Mary's"),
        ],
    )
    def test_abbreviations_are_spelled_out(self, typed, sent) -> None:
        assert geocode.expand_abbreviations(typed) == sent

    @pytest.mark.parametrize(
        "kept",
        [
            "St Elmo Ave",  # a saint first; only the Ave changes
            "Mount St Mary's",
            "Dr Martin Luther King",
            "Union Station",
            "W&OD Trail",
            "S",
            "NW",
            "10 ft",  # a length, not a fort
        ],
    )
    def test_what_is_not_an_abbreviation_is_left(self, kept) -> None:
        assert geocode.expand_abbreviations(kept).split()[0] == kept.split()[0]
        if kept != "St Elmo Ave":
            assert geocode.expand_abbreviations(kept) == kept


class TestDescribe:
    def test_a_searched_address_keeps_its_house_number(self) -> None:
        name, label = geocode.describe(
            {"type": "house", "housenumber": "1000", "street": "N Glebe Rd", "city": "Arlington"},
            reverse=False,
        )
        assert name == "1000 N Glebe Rd"
        assert label == "1000 N Glebe Rd, Arlington"

    def test_a_named_place_is_its_name_then_where(self) -> None:
        name, label = geocode.describe(
            {
                "type": "house",
                "name": "Union Station",
                "street": "Massachusetts Avenue NE",
                "housenumber": "50",
                "city": "Washington",
                "state": "District of Columbia",
            },
            reverse=False,
        )
        assert name == "Union Station"
        assert label.startswith("Union Station, Washington")

    def test_a_town_is_not_named_twice(self) -> None:
        name, label = geocode.describe(
            {
                "type": "city",
                "name": "Purcellville",
                "city": "Purcellville",
                "county": "Loudoun County",
                "state": "Virginia",
            },
            reverse=False,
        )
        assert name == "Purcellville"
        assert label.count("Purcellville") == 1
        assert "Loudoun County" in label

    def test_a_place_with_no_name_is_named_by_its_area(self) -> None:
        name, _label = geocode.describe({"type": "district", "city": "Baltimore"}, reverse=True)
        assert name == "Baltimore"

    def test_the_label_is_short(self) -> None:
        _name, label = geocode.describe(
            {
                "type": "street",
                "name": "Main Street",
                "district": "Old Town",
                "locality": "Ward 1",
                "city": "Fairfax",
                "county": "Fairfax County",
                "state": "Virginia",
            },
            reverse=True,
        )
        assert label.count(",") <= 2

    def test_a_feature_that_is_not_a_point_is_skipped(self) -> None:
        bad = {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": []},
            "properties": {"name": "x"},
        }
        broken = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": ["a", 1]},
            "properties": {"name": "y"},
        }
        assert geocode.results(answer(bad, broken, "junk"), reverse=False) == []


# The 2026-11-08 hunt's live rows (G1, G6), with the extents Photon gives a way or relation.
OCCOQUAN = feature(
    -77.24159,
    38.684466,
    name="Occoquan Regional Park",
    type="other",
    osm_type="R",
    osm_key="leisure",
    osm_value="park",
    extent=[-77.262, 38.692, -77.228, 38.676],
)
OCCOQUAN_LAUNCH = feature(
    -77.252775,
    38.680617,
    name="Occoquan Regional Park Boat Launch",
    type="house",
    osm_type="N",
    osm_key="leisure",
    osm_value="slipway",
)
GREAT_FALLS = dict(name="Great Falls Park", type="other", osm_type="R")


class TestAreas:
    def test_an_area_is_moved_to_the_way_in_its_search_found(self) -> None:
        """G1: the park's middle went to the router, which snaps it to the nearest road; the
        boat launch the same search found is where a ride goes in."""
        park, launch = geocode.results(answer(OCCOQUAN, OCCOQUAN_LAUNCH), reverse=False)
        assert park["name"] == "Occoquan Regional Park"
        assert (park["lon"], park["lat"]) == (-77.252775, 38.680617)
        assert park["way_in"] == "Occoquan Regional Park Boat Launch"
        assert launch["way_in"] is None

    def test_an_area_with_no_way_in_found_stays_at_its_middle(self) -> None:
        (park,) = geocode.results(answer(OCCOQUAN), reverse=False)
        assert (park["lon"], park["lat"]) == (-77.24159, 38.684466) and park["way_in"] is None

    def test_a_way_in_outside_the_area_is_not_taken(self) -> None:
        far = feature(-77.30, 38.70, **{**OCCOQUAN_LAUNCH["properties"]})
        (park, _) = geocode.results(answer(OCCOQUAN, far), reverse=False)
        assert park["way_in"] is None and park["lon"] == -77.24159

    def test_a_place_named_for_the_area_that_is_not_a_way_in_is_not_taken(self) -> None:
        overlook = feature(-77.25, 38.68, name="Occoquan Regional Park Overlook", osm_key="tourism")
        (park, _) = geocode.results(answer(OCCOQUAN, overlook), reverse=False)
        assert park["way_in"] is None

    def test_a_town_or_a_road_is_never_moved(self) -> None:
        town = feature(
            -77.2653,
            38.9012,
            name="Vienna",
            osm_type="R",
            osm_key="boundary",
            osm_value="administrative",
            extent=[-77.29, 38.92, -77.24, 38.88],
        )
        lot = feature(-77.266, 38.90, name="Vienna Parking", osm_key="amenity", osm_value="parking")
        (row, _) = geocode.results(answer(town, lot), reverse=False)
        assert row["way_in"] is None and (row["lon"], row["lat"]) == (-77.2653, 38.9012)

    def test_names_for_a_point_never_move(self) -> None:
        park, _ = geocode.results(answer(OCCOQUAN, OCCOQUAN_LAUNCH), reverse=True)
        assert park["way_in"] is None and park["lon"] == -77.24159

    def test_one_area_mapped_twice_at_one_point_is_one_row(self) -> None:
        """G6: "Great Falls Park" as leisure=park and as boundary=national_park came back twice
        at identical coordinates, which pushed its Visitor Center down the list."""
        rows = geocode.results(
            answer(
                feature(-77.251843, 38.990455, osm_key="leisure", osm_value="park", **GREAT_FALLS),
                feature(
                    -77.251843,
                    38.990455,
                    osm_key="boundary",
                    osm_value="national_park",
                    **GREAT_FALLS,
                ),
                feature(
                    -77.2461,
                    38.9985,
                    name="Great Falls Park Visitor Center",
                    type="house",
                    osm_type="N",
                    osm_key="tourism",
                    osm_value="information",
                ),
            ),
            reverse=False,
        )
        assert [r["name"] for r in rows] == ["Great Falls Park", "Great Falls Park Visitor Center"]

    def test_a_trail_map_board_is_not_a_way_in_the_visitor_center_is(self) -> None:
        """The second 2026-11-08 hunt (P2): tourism=information is a board or guidepost as
        often as a visitor centre, and "Great Falls Park Trail Map", listed first, was taken
        as the park's way in (before: way_in 'Great Falls Park Trail Map')."""
        park = feature(
            -77.251843,
            38.990455,
            osm_key="boundary",
            osm_value="protected_area",
            extent=[-77.27, 39.01, -77.23, 38.97],
            **GREAT_FALLS,
        )
        board = feature(
            -77.255,
            38.985,
            name="Great Falls Park Trail Map",
            osm_type="N",
            osm_key="tourism",
            osm_value="information",
        )
        centre = feature(
            -77.2461,
            38.9985,
            name="Great Falls Park Visitor Center",
            osm_type="N",
            osm_key="tourism",
            osm_value="information",
        )
        row = geocode.results(answer(park, board, centre), reverse=False)[0]
        assert row["way_in"] == "Great Falls Park Visitor Center"
        assert (row["lon"], row["lat"]) == (-77.2461, 38.9985)

    def test_a_way_in_is_named_for_the_area_by_whole_words(self) -> None:
        """P3: "Rock Creek Parkway Parking" is the parkway's lot, and was taken as Rock Creek
        Park's way in (before: way_in 'Rock Creek Parkway Parking')."""
        park = feature(
            -77.05,
            38.96,
            name="Rock Creek Park",
            osm_type="R",
            osm_key="boundary",
            osm_value="national_park",
            extent=[-77.07, 38.99, -77.03, 38.91],
        )
        lot = dict(osm_type="W", osm_key="amenity", osm_value="parking")
        parkway = feature(-77.055, 38.93, name="Rock Creek Parkway Parking", **lot)
        (row, _) = geocode.results(answer(park, parkway), reverse=False)
        assert row["way_in"] is None and row["lon"] == -77.05
        own = feature(-77.04, 38.95, name="Rock Creek Park - Picnic Grove Parking", **lot)
        (row, _) = geocode.results(answer(park, own), reverse=False)
        assert row["way_in"] == "Rock Creek Park - Picnic Grove Parking"
        assert geocode.named_for("Rock Creek Park Gate", "Rock Creek Park")
        assert not geocode.named_for("Rock Creek Parks", "Rock Creek Park")

    def test_a_long_area_goes_to_the_way_in_nearest_the_search_s_bias(self) -> None:
        """P4: with a bias point the way in nearest it is taken, not Photon's first, which can
        be the lot at the far end of a long park (before: the north lot, from the south)."""
        park = feature(
            -77.05,
            38.96,
            name="Rock Creek Park",
            osm_type="R",
            osm_key="boundary",
            osm_value="national_park",
            extent=[-77.07, 38.99, -77.03, 38.91],
        )
        lot = dict(osm_type="W", osm_key="amenity", osm_value="parking")
        north = feature(-77.05, 38.985, name="Rock Creek Park North Parking", **lot)
        south = feature(-77.05, 38.915, name="Rock Creek Park South Parking", **lot)
        rows = answer(park, north, south)
        assert geocode.results(rows, reverse=False)[0]["way_in"] == "Rock Creek Park North Parking"
        biased = geocode.results(rows, reverse=False, near=(-77.05, 38.90))[0]
        assert biased["way_in"] == "Rock Creek Park South Parking"

    def test_the_same_name_on_another_kind_of_place_metres_away_stays_two_rows(self) -> None:
        park = feature(-77.0400, 38.9000, name="Meridian Hill", osm_key="leisure")
        stop = feature(-77.0400, 38.90005, name="Meridian Hill", osm_key="highway")
        assert len(geocode.results(answer(park, stop), reverse=False)) == 2


@db
def test_an_unexpected_failure_says_it_was_the_place_lookup(client, photon, monkeypatch) -> None:
    """The 500 a geocoding endpoint answers is about finding a place, not
    about planning a route."""
    photon(answer())

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(geocode, "search", broken)
    response = get(client, SEARCH, q="Union Station")
    assert response.status_code == 500
    assert "route" not in response.json()["error"].lower()


def test_both_are_in_the_openapi_schema(client) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]
    assert {"200", "400", "429", "502"} <= set(paths[SEARCH]["get"]["responses"])
    assert {"200", "400", "429", "502"} <= set(paths[REVERSE]["get"]["responses"])


# --- the transport ------------------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    status = 200
    body = b"{}"
    seen: list = []

    def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
        self.seen.append(self.path)
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def photon_server():
    started = []

    def start(status: int, body: bytes):
        handler = type("H", (_Handler,), {"status": status, "body": body, "seen": []})
        httpd = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started.append(httpd)
        return f"http://127.0.0.1:{httpd.server_port}", handler.seen

    yield start
    for httpd in started:
        httpd.shutdown()


class TestTransport:
    def test_it_asks_photons_path_with_the_parameters_encoded(self, photon_server) -> None:
        url, seen = photon_server(200, json.dumps(answer()).encode())
        with override_settings(PHOTON_URL=url):
            assert geocode._get("/api", {"q": "a&b=c", "limit": 2}) == answer()
        (path,) = seen
        parsed = urllib.parse.urlsplit(path)
        assert parsed.path == "/api"
        assert urllib.parse.parse_qs(parsed.query) == {"q": ["a&b=c"], "limit": ["2"]}

    def test_a_search_sends_the_bias_strength_only_with_a_point(self, photon_server) -> None:
        """What reaches Photon's HTTP API: lat, lon, zoom and
        location_bias_scale with a point, none of them without."""
        url, seen = photon_server(200, json.dumps(answer()).encode())
        with override_settings(PHOTON_URL=url):
            geocode.search("Purcellville", lat=38.9, lon=-77.03, limit=5, lang="en")
            geocode.search("Purcellville", limit=5, lang="en")
        biased, plain = (dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(p).query)) for p in seen)
        assert {k: biased[k] for k in ("lat", "lon", "zoom", "location_bias_scale")} == {
            "lat": "38.9",
            "lon": "-77.03",
            "zoom": "14",
            "location_bias_scale": "0.2",
        }
        assert not {"lat", "lon", "zoom", "location_bias_scale"} & set(plain)

    def test_a_kind_is_asked_for_by_its_tags_and_nothing_typed(self, photon_server) -> None:
        """The 2026-10-29 review: small grocers and greengrocers, not only supermarkets. Photon's
        `include` lists a place in any of its comma-separated categories."""
        url, seen = photon_server(200, json.dumps(answer()).encode())
        with override_settings(PHOTON_URL=url):
            geocode.search("grocery near me", lat=38.9, lon=-77.03, limit=5, lang="en")
        parsed = urllib.parse.urlsplit(seen[0])
        assert parsed.path == "/reverse"
        assert dict(urllib.parse.parse_qsl(parsed.query)) == {
            "lat": "38.9",
            "lon": "-77.03",
            "include": "osm.shop.supermarket,osm.shop.grocery,osm.shop.greengrocer",
            "radius": "60",
            "limit": "9",
            "lang": "en",
        }

    @pytest.mark.parametrize(
        ("status", "body"),
        [
            (500, b"oops"),
            (400, b'{"message": "bad"}'),
            (200, b"<html>"),
            (200, b'{"no": "features"}'),
            (200, b"[1, 2]"),
            (200, b'{"features": []' + b" " * (geocode.MAX_ANSWER_BYTES + 10) + b"}"),
            # A whole answer inside the limit and padding past it: only the
            # size check refuses it, since what was read parses.
            (200, b'{"features": []}' + b" " * (geocode.MAX_ANSWER_BYTES + 10)),
        ],
    )
    def test_anything_but_a_feature_list_is_unavailable(self, photon_server, status, body) -> None:
        url, _seen = photon_server(status, body)
        with override_settings(PHOTON_URL=url), pytest.raises(geocode.Unavailable):
            geocode._get("/api", {"q": "x"})

    def test_an_answer_cut_off_part_way_is_unavailable(self, monkeypatch) -> None:
        # Review api-2: IncompleteRead is not an OSError.
        def broken(request, timeout):
            raise http.client.IncompleteRead(b"{")

        monkeypatch.setattr(geocode.urllib.request, "urlopen", broken)
        with pytest.raises(geocode.Unavailable):
            geocode._get("/api", {"q": "x"})

    def test_nobody_listening_is_unavailable(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with override_settings(PHOTON_URL=f"http://127.0.0.1:{port}"):
            with pytest.raises(geocode.Unavailable):
                geocode._get("/api", {"q": "x"})

    def test_a_geocoder_that_hangs_is_unavailable_within_the_timeout(self) -> None:
        with socket.socket() as silent:
            silent.bind(("127.0.0.1", 0))
            silent.listen()
            port = silent.getsockname()[1]
            with override_settings(PHOTON_URL=f"http://127.0.0.1:{port}", PHOTON_TIMEOUT_S=0.3):
                with pytest.raises(geocode.Unavailable):
                    geocode._get("/api", {"q": "x"})


class TestStations:
    """Search rows that name the place (the 2026-11-12 backlog, Go item 8): a railway's track
    is never a row, a station asked for by a station word is found by its own name, and one
    station's twins fold into one row."""

    TRACK = dict(type="house", osm_type="W", osm_key="railway", osm_value="subway")

    def test_a_station_word_finds_the_station_and_drops_the_track(self, monkeypatch) -> None:
        dock = feature(
            -77.0178,
            38.9757,
            name="Takoma Metro",
            type="house",
            osm_type="N",
            osm_key="amenity",
            osm_value="bicycle_rental",
            district="Takoma",
        )
        tracks = [
            feature(-77.0175 - i / 1000, 38.975 + i / 1000, name="Metro - Red Line", **self.TRACK)
            for i in range(3)
        ]
        station = feature(
            -77.0181,
            38.9761,
            name="Takoma",
            type="house",
            osm_type="N",
            osm_key="railway",
            osm_value="station",
            district="Takoma",
            city="Washington",
        )
        calls: list[dict] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(dict(params))
            return answer(station) if "osm_tag" in params else answer(dock, *tracks)

        monkeypatch.setattr(geocode, "_get", fake)
        found = geocode.search("Takoma Metro", lat=38.97, lon=-77.0, limit=6, lang="en")
        assert [row["name"] for row in found] == ["Takoma", "Takoma Metro"]
        assert calls[1]["q"] == "Takoma"
        assert "railway:station" in calls[1]["osm_tag"]
        assert calls[1]["lat"] == 38.97

    def test_a_train_station_is_found_though_photon_has_nothing_by_those_words(
        self, monkeypatch
    ) -> None:
        """The owner, 2026-12-27: "fix the search data then". The stations were there; "train",
        "light rail" and a state typed with "station" were not in their names."""

        def station(name):
            tags = dict(osm_type="N", osm_key="railway", osm_value="station")
            return feature(-77.0, 38.9 + len(name) / 100, name=name, type="house", **tags)

        asked: list[str] = []

        def fake(path: str, params: dict) -> dict:
            if "osm_tag" not in params:
                return answer()
            asked.append(params["q"])
            return answer(station("Trenton Transit Center"), station("Trenton"), station("Ewing"))

        monkeypatch.setattr(geocode, "_get", fake)
        found = geocode.search("Trenton, NJ train station", limit=6, lang="en")
        assert asked == ["Trenton, New Jersey"]
        assert [row["name"] for row in found] == ["Trenton", "Trenton Transit Center"]

    def test_a_station_found_with_its_town_goes_first_and_a_town_so_named_stays(
        self, monkeypatch
    ) -> None:
        def row(name, key, value):
            tags = dict(osm_type="N", osm_key=key, osm_value=value)
            return feature(-77.0, 38.9 + len(value) / 100, name=name, type="house", **tags)

        both = answer(row("Exton", "place", "town"), row("Exton", "railway", "station"))
        monkeypatch.setattr(geocode, "_get", lambda _path, _params: both)
        found = geocode.search("Exton, PA station", limit=6, lang="en")
        assert [r["osm_value"] for r in found] == ["station", "town"]

        def fairfax(_path, params):
            if "osm_tag" in params:
                return answer(row("Fairfax-GMU", "railway", "station"))
            return answer(row("Fairfax Station", "place", "hamlet"))

        monkeypatch.setattr(geocode, "_get", fairfax)
        found = geocode.search("Fairfax Station, VA", limit=6, lang="en")
        assert [r["name"] for r in found] == ["Fairfax Station"]

    def test_no_second_ask_when_the_station_is_there(self, monkeypatch) -> None:
        station = feature(
            -77.0074,
            38.8978,
            name="Union Station",
            type="house",
            osm_type="N",
            osm_key="railway",
            osm_value="station",
        )
        calls: list[dict] = []

        def fake(path: str, params: dict) -> dict:
            calls.append(dict(params))
            return answer(station)

        monkeypatch.setattr(geocode, "_get", fake)
        found = geocode.search("Union Station", lat=38.9, lon=-77.0, limit=6, lang="en")
        assert [row["name"] for row in found] == ["Union Station"]
        assert len(calls) == 1

    def test_one_stations_twins_fold_and_its_street_and_plaza_stay(self, monkeypatch) -> None:
        def row(lon, lat, name, key, value, osm_type="N"):
            return feature(
                lon, lat, name=name, type="house", osm_type=osm_type, osm_key=key, osm_value=value
            )

        monkeypatch.setattr(
            geocode,
            "_get",
            lambda path, params: answer(
                row(-77.00741, 38.89777, "Union Station", "railway", "station"),
                row(-77.00648, 38.89652, "Union Station Plaza", "leisure", "park", "W"),
                row(
                    -77.00649,
                    38.89685,
                    "Union Station Drive Northeast",
                    "highway",
                    "residential",
                    "W",
                ),
                row(-77.00586, 38.89837, "Washington Union Station", "railway", "station"),
                row(-77.00615, 38.89764, "Washington Union Station", "tourism", "attraction", "W"),
                row(
                    -77.00632, 38.89907, "Union Station Bus Deck Access", "highway", "footway", "W"
                ),
            ),
        )
        found = geocode.search("Union Station", lat=38.9, lon=-77.0, limit=6, lang="en")
        assert [r["name"] for r in found] == [
            "Union Station",
            "Union Station Plaza",
            "Union Station Drive Northeast",
            "Union Station Bus Deck Access",
        ]

    def test_two_stations_far_apart_or_differently_named_stay_two(self, monkeypatch) -> None:
        def station(lon, lat, name):
            return feature(
                lon,
                lat,
                name=name,
                type="house",
                osm_type="N",
                osm_key="railway",
                osm_value="station",
            )

        monkeypatch.setattr(
            geocode,
            "_get",
            lambda path, params: answer(
                station(-77.0074, 38.8978, "Union Station"),
                station(-76.6, 39.3, "Union Station"),
                station(-77.0080, 38.8985, "Judiciary Square"),
            ),
        )
        found = geocode.search("Union", lat=38.9, lon=-77.0, limit=6, lang="en")
        assert len(found) == 3

    @pytest.mark.parametrize(
        ("typed", "part"),
        [
            ("Takoma Metro", ("Takoma", None)),
            ("Union station", ("Union", None)),
            ("Exton, PA station", ("Exton", "Pennsylvania")),
            ("Exton train station", ("Exton", None)),
            ("Exton train station, Pennsylvania", ("Exton", "Pennsylvania")),
            ("Aberdeen Amtrak", ("Aberdeen", None)),
            ("Burlington Towne Centre Light Rail Station", ("Burlington Towne Centre", None)),
            ("Timonium light rail", ("Timonium", None)),
            ("Union, WV station", ("Union", "West Virginia")),
            ("Burke Rail", None),
            ("Train station", None),
            ("Exton Police Station", None),
            ("Amtrak", None),
            ("light rail", None),
            ("light rail station, MD", None),
            ("Metro station", None),
            ("West Virginia station", None),
            ("Union Station, Washington, DC 20002", ("Union", None)),
            ("Union Station, D.C.", ("Union", None)),
            ("Takoma Metro, Takoma Park, MD", ("Takoma", None)),
            ("Shake Shack, Union Station", None),
            ("Union Station Drive NE", None),
            ("Laurel Station Road", None),
            ("Main St stop", None),
            ("Metro", None),
            ("Takoma", None),
            ("Silver Spring Metro, MD", ("Silver Spring", "Maryland")),
            ("Albany, NY station", ("Albany", "New York")),
            ("Providence, RI train station", ("Providence", "Rhode Island")),
            ("Penn Station, New York", ("Penn", "New York")),
            ("New York Metro", ("New York", None)),
        ],
    )
    def test_station_part(self, typed, part) -> None:
        assert geocode.station_part(typed) == part

    @staticmethod
    def _rows(monkeypatch, *features) -> list[dict]:
        monkeypatch.setattr(geocode, "_get", lambda path, params: answer(*features))
        return geocode.search("x", lat=38.9, lon=-77.0, limit=10, lang="en")

    def test_same_name_places_do_not_chain_into_one(self, monkeypatch) -> None:
        cafes = [
            feature(
                -77.03 + i * 0.0027,
                38.9,
                name="Starbucks",
                type="house",
                osm_type="N",
                osm_key="amenity",
                osm_value="cafe",
            )
            for i in range(3)
        ]
        assert len(self._rows(monkeypatch, *cafes)) == 2

    def test_twins_fold_in_either_order(self, monkeypatch) -> None:
        def row(lon, lat, name, key, value):
            return feature(
                lon, lat, name=name, type="house", osm_type="N", osm_key=key, osm_value=value
            )

        found = self._rows(
            monkeypatch,
            row(-77.00615, 38.89764, "Washington Union Station", "tourism", "attraction"),
            row(-77.00741, 38.89777, "Union Station", "railway", "station"),
            row(-77.00586, 38.89837, "Washington Union Station", "railway", "station"),
        )
        assert [r["name"] for r in found] == ["Washington Union Station"]

    def test_a_station_and_its_neighbourhood_stay_two(self, monkeypatch) -> None:
        found = self._rows(
            monkeypatch,
            feature(
                -77.0181,
                38.9761,
                name="Takoma",
                type="house",
                osm_type="N",
                osm_key="railway",
                osm_value="station",
            ),
            feature(
                -77.0195,
                38.9770,
                name="Takoma",
                type="district",
                osm_type="N",
                osm_key="place",
                osm_value="neighbourhood",
            ),
        )
        assert len(found) == 2
