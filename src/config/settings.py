"""Django settings.

The security-relevant values here are not defaults to be revisited later: the
threat model in the plan includes routes for unpermitted rides, so the cookie,
host, and proxy settings are asserted in CI rather than trusted to review.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sys
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# The one project import these settings make. `pipeline.source` is the module
# that downloads the extract and it owns the list of what is downloaded; a
# second copy of three URLs here would be the copy that goes stale. It imports
# nothing from Django, so there is no cycle.
from pipeline.source import geofabrik_extracts

BASE_DIR = Path(__file__).resolve().parents[2]

DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"
# Signs the session cookies and the OAuth state. The development default is a string in
# this repository, so outside DEBUG an unset or empty value is a process that does not
# start, as KEY_ENCRYPTION_KEY is below.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY is required when DJANGO_DEBUG is not 1: it signs the "
            "session cookies, and a default here would be a published key."
        )
    SECRET_KEY = "insecure-development-key"
# Stripped, because `a, b` is how a person writes a list: unstripped, the
# second entry was " b", which no Host header matches, so every request for b
# was a 400. The api healthcheck in compose.yaml parses the same way.
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",") if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.admin",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    # The worker's schema and connector. Its tables arrive through the same
    # `migrate` one-shot as everything else, which is the only step that can
    # both create the schema on a fresh box and upgrade it on an existing one:
    # `procrastinate schema --apply` does the first and fails on the second.
    # Before this was listed, the worker died on a missing schema function and,
    # once the schema was applied by hand, every task raised AppRegistryNotReady
    # because nothing had set Django up.
    "procrastinate.contrib.django",
    "core",
]

# The task module, named rather than autodiscovered: a module called `tasks`
# anywhere in an installed app would otherwise be imported for its side effects.
PROCRASTINATE_IMPORT_PATHS = ["config.procrastinate"]
PROCRASTINATE_AUTODISCOVER_MODULE_NAME = ""

MIDDLEWARE = [
    # First, so the routing budget counts the time spent in all the others.
    "core.middleware.RequestClockMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # After authentication, because it needs request.user: an epoch that nothing
    # reads revokes nothing, so without this ban, suspension, deletion and
    # sign-out-everywhere all leave the person signed in.
    "core.middleware.SessionEpochMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Anonymous daily totals per tool (core.usage): counts a successful answer, nothing else.
    "core.usage.UsageMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.request",
            ]
        },
    }
]

# The custom user carries no usable password, no stored is_staff and no stored
# is_superuser. Django's default carries all three, and each is a credential or
# grant class this threat model does not have.
AUTH_USER_MODEL = "core.User"

# No ModelBackend: there is no password to authenticate, and with no superuser
# and no auth_permission rows its has_perm would answer false for everyone, so
# the admin would render empty.
AUTHENTICATION_BACKENDS = ["core.auth_backend.DiscordStandingBackend"]

# The admin is reached only through a Discord session, under a path that is not
# guessed at. That is obscurity rather than a control, and it is not what
# protects it - the disabled login, derived staff and per-object checks are.
ADMIN_PATH = os.environ.get("DJANGO_ADMIN_PATH", "internal-8f3a/")

# The XYZ tile template the admin's map widget draws under a jurisdiction
# polygon. Optional, and deliberately empty by default.
#
# PLAN.md:15 ends "Do not use the public OpenStreetMap tile servers", and
# PLAN.md:52 names the GeoDjango map widget as one "configured against the
# self-hosted basemap rather than its default, which would otherwise call the
# public OpenStreetMap tile servers this plan rules out". The self-hosted
# basemap does not exist yet - the PMTiles extract and the renderer are unbuilt
# - so there is nothing honest to default this to. A default that named any
# public server would be the finding this setting exists to close, and one that
# named a path this deployment does not serve would be a broken map plus a 404
# per tile. Empty means the widget draws the geometry over a plain background
# and issues no tile request at all, which is enough to edit a polygon; see
# core/widgets.py.
#
# Nothing in the compose stack delivers it, on purpose: a deployment that does
# have tiles, whether its own renderer or an operator-chosen server, sets it in
# its own environment file. Recorded in tests/test_compose.py's allow-list and
# commented out in .env.example.
ADMIN_BASEMAP_TILE_URL = os.environ.get("ADMIN_BASEMAP_TILE_URL", "").strip()

# DC 311's Open311 (GeoReport v2) key (v0.7.0 "Go riding fixes" item 3; core.dc311): with it,
# Ride mode's 311 picks are sent to DC from the server; without it (the default) the sender is
# off and a pick opens the phone's text app to 311, filled in. The owner requests the key from
# DC and sets it in the deployment's environment file; it is never written anywhere else.
DC311_API_KEY = os.environ.get("DC311_API_KEY", "").strip()

# Riders' feedback from inside the app (core.feedback, POST /api/feedback): the Discord forum
# webhook the words are posted to. Unset (the default), the app shows no Send feedback entry. A
# secret, set by the owner in the deployment's environment file.
FEEDBACK_WEBHOOK_URL = os.environ.get("FEEDBACK_WEBHOOK_URL", "").strip()
# The test site's address (core.test_site; docs/OPERATIONS.md, "The test box"): with it, an
# instance admin's Settings offers the test site while it is running. Private: only an instance
# admin is ever given it. Unset (the default), nothing shows.
TEST_SITE_URL = os.environ.get("TEST_SITE_URL", "").strip()
# The closure agent's posts to the owner's Discord #closure-feed (core.closure_feed), made by the
# owner's bot: its token (a secret; empty, nothing is posted) and the channel's name or id.
CLOSURE_FEED_BOT_TOKEN = os.environ.get("CLOSURE_FEED_BOT_TOKEN", "").strip()
CLOSURE_FEED_CHANNEL = os.environ.get("CLOSURE_FEED_CHANNEL", "closure-feed").strip()
# The re-rate agent's rating changes, posted by the same bot (core.rating_feed): name or id.
RATING_CHANGES_CHANNEL = os.environ.get("RATING_CHANGES_CHANNEL", "").strip() or "rating-changes"

# Who to ask about privacy (core.privacy_policy, GET /privacy's Contact section): an e-mail
# address or a web address, set by the owner in the deployment's environment file, so the public
# repository names nobody. Empty (the default): the page says to ask the site's owner on Discord.
PRIVACY_CONTACT = os.environ.get("PRIVACY_CONTACT", "").strip()
# Who hosts the server and its database (core.privacy_policy, "Where your data is kept"): the
# provider's name as riders should read it, for example a cloud company, set by the owner in the
# deployment's environment file. Garmin's developer program asks that the policy name every party
# that stores its riders' data, hosting included. Empty: the page says the owner runs it at
# home or with a hosting company.
PRIVACY_HOSTING = os.environ.get("PRIVACY_HOSTING", "").strip()
# Who runs the site (core.privacy_policy, the Contact section): the person or organisation
# responsible for riders' data (GDPR Article 13(1)(a) asks for the controller's identity), set by
# the owner in the deployment's environment file, so the public repository names nobody. Empty:
# the page names nobody.
PRIVACY_OPERATOR = os.environ.get("PRIVACY_OPERATOR", "").strip()

# Android App Links (core.app_links, GET /.well-known/assetlinks.json): the store app's id and the
# SHA-256 fingerprint of Play's app signing key (several separated by commas), set by the owner in
# the deployment's environment file, so a tapped link to the site opens the phone app. Either
# empty (the default): no file, and links open in the browser.
ANDROID_APP_ID = os.environ.get("ANDROID_APP_ID", "").strip()
ANDROID_CERT_SHA256 = os.environ.get("ANDROID_CERT_SHA256", "").strip()

# Everything with state in it lives on the separate data volume, so nothing
# durable sits on the root volume and the code directory holds no data. The
# scheduled tasks resolve their paths from here rather than from their own
# environment lookups, so one variable moves all of them together.
DATA_ROOT = Path(os.environ.get("DATA_ROOT", BASE_DIR / "data"))
REBUILD_WORK_DIR = DATA_ROOT / "rebuild"
# Ratings whose public use is pending (routemaker.agency_lts.PENDING_AGENCIES), for Review only
# (core.stress_review.pending_ratings): kept on the data volume, never in the repository.
REVIEW_PENDING_DIR = DATA_ROOT / "internal-only" / "review"
REBUILD_SOURCE_PBF = DATA_ROOT / "extracts" / "source.osm.pbf"
REBUILD_REFERENCE_DIR = DATA_ROOT / "reference"
# The crossings fixture as the image carries it (the pipeline image copies
# fixtures/). The rebuild refuses when REBUILD_REFERENCE_DIR/crossings.json,
# which install_reference_data.py copies from it, says something different:
# a deploy that changed the fixture changes nothing until it is reinstalled.
REBUILD_CROSSINGS_FIXTURE = BASE_DIR / "fixtures" / "crossings" / "potomac-anacostia.json"
# A folder of the Census blocks and LODES jobs files of the build's states (box-rebuild.sh
# --census mounts its downloads at /census and sets this): the rebuild then counts people, homes
# and jobs around its own roads before LOAD_REFERENCE_DATA (`pipeline.census_setting`) and
# writes REBUILD_WORK_DIR/setting.json. Unset, the installed reference setting.json is read.
REBUILD_CENSUS_DIR = (
    Path(os.environ["REBUILD_CENSUS_DIR"]) if os.environ.get("REBUILD_CENSUS_DIR") else None
)
BACKUP_DIR = DATA_ROOT / "backups"
# The public half of the owner's age key pair: every nightly dump is encrypted to the
# recipients in this file, and the private half never comes to the server, so the server can
# write a dump but never read one (docs/OPERATIONS.md, "Backups"). In the backups folder by
# default because that is the one folder the worker mounts. Missing, the dump is refused.
BACKUP_AGE_RECIPIENTS = Path(
    os.environ.get("BACKUP_AGE_RECIPIENTS") or BACKUP_DIR / "age-recipients.txt"
)
# Tiles: one directory per variant, a dated build directory under each, and a
# `current` symlink that the serving container mounts. Inside the rebuild
# container DATA_ROOT is /data, so these are the paths the generated Valhalla
# configs name, and the same path resolves to the same file in both containers.
TILES_DIR = DATA_ROOT / "tiles"
# The transit ride types' schedule (core.transit): the region's GTFS (WMATA, MARC, MTA), compacted
# by scripts/build_transit_schedule.py. From v0.48.0 the worker keeps a newer copy in the database
# (core.transit_refresh; docs/OPERATIONS.md, "Transit schedule"), and this file is the fallback.
# Never committed: the agencies' terms. With neither, transit plans use Metro alone. Under the tiles
# folder, which the API already mounts read-only, so no new mount (and no missing bind source).
TRANSIT_SCHEDULE_PATH = TILES_DIR / "transit" / "transit-schedule.json"
# The timetables the owner saves in a browser (systems.json `feed.by_hand`), read by the worker's
# refresh. Not in transit/, which receive-data.sh empties of all but what a bundle lists.
TRANSIT_SAVED_DIR = TILES_DIR / "transit-saved"
ELEVATION_DIR = DATA_ROOT / "elevation"
# The base map (scripts/fetch_basemap.sh), which the link preview's picture draws behind the route
# (core.preview_basemap). Mounted read-only into the API; absent, the picture has a plain
# background.
BASEMAP_PMTILES = DATA_ROOT / "basemap" / "region.pmtiles"
# The checked-in serving configs the rebuild derives its build configs from.
# Read from inside the image (BASE_DIR), while the transform those configs name
# is the working tree's, bind-mounted at /conf/lua, so a `TAG` rollback moves
# one and not the other; `tests/test_valhalla_config.py` regenerates these files
# from scripts/build_valhalla_configs.py and compares, which keeps the checked-in
# copies honest but says nothing about the pair staying together on a box.
VALHALLA_CONFIG_DIR = BASE_DIR / "valhalla"

# The coverage polygon's bounding box, west, south, east, north: roughly
# Frederick and all of Loudoun County to the north-west, north to the
# Mason-Dixon line, Baltimore City with eastern Baltimore and Harford counties
# to the north-east, Annapolis to the east and Fredericksburg to the south. The
# north and east edges are the owner's amendment of 2026-09-24 (PLAN:13):
# Baltimore is a common riding destination from the District, so the region
# reaches it rather than stopping short. A second amendment of the same date
# takes in western Loudoun to the Blue Ridge rather than stopping at Leesburg;
# the west edge already contained it, and tests/test_source.py holds that it
# still does. The elevation stage fetches every one-degree HGT tile this box
# touches, and the extract stage clips to it.
#
# East is -76.02 and not the owner's round -76.0 on purpose. -76.0 lies exactly
# on a tile edge, and `elevation.tiles_covering` is inclusive of its edges, so
# -76.0 would fetch the W076 column - two more 3DEP tiles, 26 MB of HGT each,
# of Cecil County and the Eastern Shore, which the region does not include.
# Havre de Grace, the easternmost town the amendment names, is at -76.09.
# tests/test_source.py holds the tile set and the places both.
#
# West is -78.05, not -78.0, since v0.7.0: West Virginia's Eastern Panhandle
# (the owner, 2026-10-12, Martinsburg "Next release"; plans/v0.7.0-ideas.md:
# "Widen coverage west edge 78.0 -> 78.05 W so all of Martinsburg is in").
# Martinsburg's west side reaches about -78.02; Harpers Ferry, Shepherdstown and
# Charles Town were already inside. What the wider box costs, all on the next
# rebuild and the owner's PC (docs/DEVELOPMENT.md, "The coverage box"): the
# elevation stage fetches the W079 column too (N38W079 and N39W079, about 26 MB
# of HGT each), contours take the n39w079 and n40w079 cells, and the basemap,
# Photon index, water/restroom/food layers and the stress tile pre-draw are
# re-run over the new box. The box only says where the map may reach: West
# Virginia's roads are in the map only once its Geofabrik extract is downloaded
# with the others (`pipeline.source.GEOFABRIK_REGIONS`, which lists it since v0.7.0).
COVERAGE_BBOX = (-78.05, 38.2, -76.02, 39.72)

# The map's areas, by name, each (west, south, east, north). The first is the home
# area, the one COVERAGE_BBOX names and the one the District's own data is for; a
# later one is a separate island of map with no roads joining it to the first, until the area
# beside it is served too (JOINED_WITH, below)
# (routemaker.coverage). The owner, 2026-11-23: "a map for the Southwest Florida area
# to include the area around Bonita springs and maybe an hour drive from there".
# Southwest Florida is Sarasota and Siesta Key in the north to Marco Island and
# Everglades City in the south, out east through Big Cypress to Shark Valley on the
# Tamiami Trail (the owner, 2026-11-23: "from Sarasota to just past Shark" Valley,
# "a lot of cycling options in big cypress"). It joins COVERAGE_AREAS once its first
# map is built (RM_COVERAGE_AREAS lists the areas a deployment serves, by name).
SOUTHWEST_FLORIDA_BBOX = (-82.75, 25.65, -80.70, 27.45)
KNOWN_COVERAGE_AREAS = {
    "dc-baltimore": COVERAGE_BBOX,
    "southwest-florida": SOUTHWEST_FLORIDA_BBOX,
}
# What each area is called in words (the open data's README, `routemaker.coverage.area_names`);
# the pack names offline_packs shows riders are its own.
COVERAGE_AREA_LABELS = {
    "dc-baltimore": "Washington, DC to Baltimore",
    "southwest-florida": "Southwest Florida",
}
# Joined areas: more of the home map, beyond the home box, that a deployment turns on by name
# in RM_COVERAGE_AREAS like any area, once its first map is built. Unlike Southwest Florida
# its roads join the home area's, so a route runs from one into the other (DC to Richmond):
# to `routemaker.coverage` its boxes are part of the home area. Each is a file in
# config/areas/ (`<name>.json`): its boxes, where the base map, places
# and elevation are fetched, and an outline (`<name>-outline.geojson`) the road clip and
# `coverage.inside` take instead of the boxes, so a box's corner of a neighboring state
# brings in no roads and no points.
# Virginia, pass 1 (Stephen, 2026-11-14; 2026-12-08: "stick to the previous bounds", "not the whole
# state just yet"): with the home box, west to -78.76 and south to 37.1. Western Maryland and
# greater Pittsburgh (Stephen, 2026-12-10: "After Virginia, I'd like to do another section for
# Western Maryland and up to the greater Pittsburgh area", his card pick "Metro plus GAP
# corridor"): Garrett and Allegany MD, Pittsburgh's metro counties with Somerset and Greene PA,
# and Morgantown WV, joined to the home box along the Mason-Dixon line west of Hancock. Stephen,
# 2026-12-17: "go to the western tip of Maryland and all the way down to the current box": north
# of 38.2 Virginia's west edge is -79.49, and West Virginia inside that rectangle joins the
# western Maryland area. 2026-12-22: the rest of Virginia (its own area, as Virginia is served
# already), West Virginia and the rest of Maryland with Delaware; see docs/OPERATIONS.md. Then
# Pennsylvania to Maine (the owner, 2026-12-24): the last four go on together, in one build
# (2026-12-31). North Carolina to Florida (the owner, 2027-01-02). The order listed is the order
# their outlines were cut in.
JOINED_AREAS_DIR = BASE_DIR / "src" / "config" / "areas"
KNOWN_JOINED_AREAS = (
    "virginia",
    "western-md-pittsburgh",
    "virginia-rest",
    "west-virginia",
    "maryland-delaware",
    "pennsylvania-south-jersey",
    "northern-pennsylvania",
    "new-york-city",
    "new-england",
    "upstate-new-york",
    "carolinas",
    "georgia",
    "florida",
)
# An area whose outline is cut along others' goes on only with them, by name: without them there
# are gaps where they meet (`pipeline.preflight.check_areas`). Pennsylvania to Maine need every one
# listed before them; North Carolina to Florida only these, so not West Virginia or Maryland.
JOINED_AREA_NEEDS = {
    "carolinas": ("virginia", "virginia-rest"),
    "georgia": ("virginia", "virginia-rest", "carolinas"),
    "florida": ("virginia", "virginia-rest", "carolinas", "georgia", "southwest-florida"),
}
# A separate area that becomes part of the home map once the named area beside it is served: then
# roads join them, and it is a joined area of its one box (`<name>-outline.geojson`).
JOINED_WITH = {"southwest-florida": "florida"}
JOINED_AREA_LABELS = {
    "virginia": "Virginia",
    "western-md-pittsburgh": "Western Maryland and Pittsburgh",
    "virginia-rest": "Rest of Virginia",
    "west-virginia": "West Virginia",
    "maryland-delaware": "Maryland and Delaware",
    "pennsylvania-south-jersey": "Southern and western Pennsylvania, and South Jersey",
    "northern-pennsylvania": "Northern Pennsylvania",
    "new-york-city": "New York City, Long Island and North Jersey",
    "new-england": "New England and the lower Hudson Valley",
    "upstate-new-york": "Upstate New York",
    "carolinas": "North and South Carolina",
    "georgia": "Georgia",
    "florida": "Florida outside the southwest",
    "southwest-florida": "Southwest Florida",
}
_area_names = [
    n.strip()
    for n in (os.environ.get("RM_COVERAGE_AREAS") or "dc-baltimore").split(",")
    if n.strip()
]
_unknown_areas = [
    n for n in _area_names if n not in KNOWN_COVERAGE_AREAS and n not in KNOWN_JOINED_AREAS
]
if _unknown_areas or not _area_names or _area_names[0] != "dc-baltimore":
    raise ImproperlyConfigured(
        "RM_COVERAGE_AREAS lists the map's areas, dc-baltimore first, from "
        f"{', '.join([*KNOWN_COVERAGE_AREAS, *KNOWN_JOINED_AREAS])}; it says "
        f"{os.environ.get('RM_COVERAGE_AREAS')!r}"
    )


def _joined_area(name: str) -> dict:
    import json

    if name in KNOWN_COVERAGE_AREAS:  # one of JOINED_WITH
        return {
            "boxes": (KNOWN_COVERAGE_AREAS[name],),
            "outline": JOINED_AREAS_DIR / f"{name}-outline.geojson",
        }
    found = json.loads((JOINED_AREAS_DIR / f"{name}.json").read_text())
    return {
        "boxes": tuple(tuple(float(v) for v in box) for box in found["boxes"]),
        "outline": JOINED_AREAS_DIR / found["outline"],
    }


def _areas_named(names) -> tuple[dict, dict]:
    """(COVERAGE_AREAS, COVERAGE_JOINED) for the areas named."""
    joined = [n for n in names if n in KNOWN_JOINED_AREAS or JOINED_WITH.get(n) in names]
    separate = {n: KNOWN_COVERAGE_AREAS[n] for n in names if n not in joined}
    return separate, {n: _joined_area(n) for n in joined}


# The separate areas this deployment serves, and the joined ones,
# {name: {"boxes": (...), "outline": Path}}.
COVERAGE_AREAS, COVERAGE_JOINED = _areas_named(tuple(dict.fromkeys(_area_names)))

# The coverage polygon itself, which `osmium extract --polygon` would take in
# preference to the box. PLAN:13's region is a polygon and the box around it
# reaches past Fredericksburg and Frederick, so clipping to the box carries more
# map than the plan asks for - a size question, not a correctness one. There is
# no polygon file in the repository yet, so this is None and the box is what the
# clip is given; drawing that file and pointing this at it is the whole change.
# Whoever draws it must keep what the owner's amendments of 2026-09-24 added
# (PLAN:13): western Loudoun to the Blue Ridge, Purcellville and the W&OD's
# western terminus with it, the north to the Mason-Dixon line, and Baltimore
# with eastern Baltimore and Harford counties. The places tests/test_source.py
# holds inside the box are the ones to hold inside the polygon.
_coverage_polygon = os.environ.get("COVERAGE_POLYGON", "").strip()
COVERAGE_POLYGON = Path(_coverage_polygon) if _coverage_polygon else None

# The source extract, which the rebuild's first stage now produces rather than
# expecting to find. PLAN:13: the three Geofabrik state extracts, merged, then
# clipped with `osmium extract -s smart`, with the admin database built from the
# merged file before the clip. PLAN:13 writes `-S types=any`; the clip names
# `types=boundary,multipolygon` instead, so a long-distance route relation does not
# drag its whole length in (`pipeline.source` says why). `pipeline.source` is the stage and
# carries the reasoning; these are the three knobs a deployment has.
#
# The URLs come from that module rather than being restated here, so there is
# one list of what this project downloads. A deployment behind a mirror sets
# SOURCE_EXTRACT_URLS to a comma-separated list of its own.
SOURCE_EXTRACT_URLS = tuple(
    url.strip() for url in os.environ.get("SOURCE_EXTRACT_URLS", "").split(",") if url.strip()
) or geofabrik_extracts((*COVERAGE_AREAS, *COVERAGE_JOINED))

# Six days, just under the weekly rebuild cadence: at or above seven the
# ordinary weekly run would accept last week's snapshot and the map would age a
# week every week, while below it a retry or a hand-fired rebuild in the same
# week reuses the extract instead of pulling 1-2 GB again. `pipeline.source`
# holds the same figure as its default and this is what the rebuild passes.
SOURCE_EXTRACT_MAX_AGE = timedelta(days=int(os.environ.get("SOURCE_EXTRACT_MAX_AGE_DAYS", "6")))

# The operator's override, for a rebuild that must start from today's Geofabrik
# build whatever is on disk. Deleting either extract file does the same thing;
# this exists so it can be done without a shell on the data volume.
SOURCE_EXTRACT_FORCE_REFRESH = os.environ.get("SOURCE_EXTRACT_FORCE_REFRESH", "") == "1"

# Where the API's routing client finds each variant's Valhalla. The swap
# repoints these rows (core.models.ValhallaUpstream) before it renames the
# schema; the URL per variant is the compose service name unless overridden.
VALHALLA_UPSTREAMS = {
    "standard": os.environ.get("VALHALLA_STANDARD_URL", "http://valhalla-standard:8002"),
    "no-trail": os.environ.get("VALHALLA_NO_TRAIL_URL", "http://valhalla-no-trail:8002"),
    "ebike": os.environ.get("VALHALLA_EBIKE_URL", "http://valhalla-ebike:8002"),
    "weekend": os.environ.get("VALHALLA_WEEKEND_URL", "http://valhalla-weekend:8002"),
    "offroad": os.environ.get("VALHALLA_OFFROAD_URL", "http://valhalla-offroad:8002"),
    "mtb": os.environ.get("VALHALLA_MTB_URL", "http://valhalla-mtb:8002"),
    "paved": os.environ.get("VALHALLA_PAVED_URL", "http://valhalla-paved:8002"),
    "paved-weekend": os.environ.get(
        "VALHALLA_PAVED_WEEKEND_URL", "http://valhalla-paved-weekend:8002"
    ),
}


# How many geocoding requests may run at once across the whole api, counted
# like the routing slots (core.ratelimit.GEOCODE_IN_FLIGHT): two, the owner's
# answer of 2026-09-28 to "let search use 2 lookups at a time (with a short wait
# instead of an instant 'busy')?". Point names may take only one of them
# (core.ratelimit.name_slots), so a plan being named leaves one for search; a
# request waits up to a second for a slot before it is refused.
GEOCODE_CONCURRENCY = 2

# How many routing requests may run at once across the whole api, counted with
# PostgreSQL advisory locks (core.ratelimit.in_flight_limited). A routing
# request holds a gunicorn worker for as long as the router takes, so without a
# bound a burst of long ones - each allowed by the per-minute limit - takes every
# worker, and `/healthz` stops answering inside compose's 5 s healthcheck. The
# worker count less two, less the geocoding slots, leaves two workers to the
# rest whatever the router and the geocoder are doing: on compose's 7 workers
# (the owner's answer of 2026-09-28), 3 routes and 2 lookups hold 5. Of the
# other two, one is the tile pool's (tile_concurrency, below) and one may be
# taken for up to a second by a geocoding request waiting for a slot. A small
# count still gets one slot, since an empty pool would refuse every route, and
# so keeps fewer free. WEB_CONCURRENCY is the count
# docker/api-entrypoint.sh hands gunicorn, declared on the api service with
# compose's default of 7; the other services that import these settings do not
# route, and read the same default.
DEFAULT_WEB_CONCURRENCY = 7


def routing_concurrency(web_concurrency: str | None) -> int:
    workers = int(web_concurrency or DEFAULT_WEB_CONCURRENCY)
    return max(1, workers - 2 - GEOCODE_CONCURRENCY)


ROUTING_CONCURRENCY = routing_concurrency(os.environ.get("WEB_CONCURRENCY"))

# v0.7.0 "Faster routing": the router calls one routing slot may have in flight on its pool
# (core.parallel; at 1 every call runs in turn), and how long a finished answer is kept in a
# worker's memory (core.route_cache; 0 turns the cache off). The router sees at most
# ROUTER_PARALLEL_CALLS + 1 calls per slot: the pool's threads and the request's own.
ROUTER_PARALLEL_CALLS = max(1, int(os.environ.get("ROUTER_PARALLEL_CALLS", "3")))
ROUTE_CACHE_TTL_S = max(0, int(os.environ.get("ROUTE_CACHE_TTL_S", "120")))
# The answer cache shared by the api's workers (audit S14; the owner signed off a ~16 MB
# memcached on beta on 2026-10-27): memcached's host:port, which compose.beta.yaml sets to
# its `memcached` service. Unset or empty, each worker keeps its own answers in its memory,
# as before (the tests; a stack with no memcached). A memcached that is down, full or slow
# never fails a plan: the client ignores its errors and gives up within a quarter second,
# and `core.route_cache` passes over any it raises all the same.
ROUTE_CACHE_LOCATION = os.environ.get("ROUTE_CACHE_LOCATION", "").strip()


class BytesOnlySerde:
    """pymemcache's serde for the shared route cache: bytes in, bytes out, nothing else.
    Django's own default unpickles whatever the server hands back, and any container on
    the compose network can write to memcached; a stored item with a flag we did not set
    is read as a miss, never unpickled."""

    def serialize(self, key, value):
        if not isinstance(value, bytes):
            raise TypeError("the shared route cache keeps bytes only")
        return value, 0

    def deserialize(self, key, value, flags):
        return value if flags == 0 else None


def caches_for(route_cache_location: str) -> dict:
    """Django's caches: its own default (in each process's memory, as when unset), and
    `routes` (`core.route_cache.SHARED`) where a memcached is given."""
    caches = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    if route_cache_location:
        caches["routes"] = {
            "BACKEND": "django.core.cache.backends.memcached.PyMemcacheCache",
            "LOCATION": route_cache_location,
            "KEY_PREFIX": "route",
            "OPTIONS": {
                # A cache that is down or refuses an item is a miss, never an error.
                "ignore_exc": True,
                "no_delay": True,
                "connect_timeout": 0.1,
                "timeout": 0.25,
                "serde": BytesOnlySerde(),
                # `core.router_memo` shares one client between a worker's threads: the
                # request's, the router pool's and a later look's. Six connections at most,
                # so six workers stay within memcached's 64.
                "use_pooling": True,
                "max_pool_size": 6,
            },
        }
    return caches


CACHES = caches_for(ROUTE_CACHE_LOCATION)


# How many stress tiles the api may draw from the segment table at once; a
# tile served from the cache (core.tile_cache) takes no slot. What routing's and
# geocoding's slots leave of the worker count less one, at least one: one draw
# at compose's seven workers, and one at every count from five up (routing takes
# each worker added above that). With every route, lookup and draw running,
# one worker is left - for /healthz, sign-in, the admin and cache hits - and
# the one geocoding request allowed to wait for a slot (ratelimit
# GEOCODE_IN_FLIGHT.max_waiters) may take it for at most a second. That is the
# owner's answer of 2026-09-28, "Free within ~1 s (Recommended)": 3 routes + 2
# lookups + 1 waiter + 1 draw may hold all seven workers, and a worker is free
# again within about a second. Below five workers the pools can hold every
# worker between them, as routing alone can at one worker.
def tile_concurrency(web_concurrency: str | None) -> int:
    workers = int(web_concurrency or DEFAULT_WEB_CONCURRENCY)
    return max(1, workers - 1 - routing_concurrency(web_concurrency) - GEOCODE_CONCURRENCY)


TILE_CONCURRENCY = tile_concurrency(os.environ.get("WEB_CONCURRENCY"))

# How many stress tiles the pre-draw (core.tile_cache.predraw) draws at once.
# It runs in the worker after a promotion, and in `manage.py
# predraw_stress_tiles` - never in a gunicorn worker - so it holds none of the
# slots above and leaves the owner's arithmetic for the api's workers as it is.
# What it takes is PostgreSQL CPU, a core per draw, on the host routing and
# /healthz run on. Two: the whole box took 155 s with one, 89 s with two and no
# less with three or four (2026-09-28, on a copy of the promoted build), so a
# third would take a core for nothing.
STRESS_PREDRAW_WORKERS = int(os.environ.get("STRESS_PREDRAW_WORKERS", "2"))

# Of those, how many may be long rides (over 150 km of straight line) at once,
# across the whole api. The owner decided on 2026-09-26 that long rides are
# planned, a signed-out visitor confirming first; one at a time is the
# implementation's choice, since each holds a worker for up to 50 s.
LONG_ROUTING_CONCURRENCY = 1

# Trips over the planner's limit (`api.MAX_SPAN_M`), planned in the background by the `longtrips`
# container (core.long_trips): off unless LONG_TRIPS=1. LONG_TRIP_MAX_MI is the longest taken, in
# straight miles: lower it to what the standard router manages (docs/BETA-RUNBOOK.md, "Very long
# trips").
LONG_TRIPS = os.environ.get("LONG_TRIPS", "").strip() == "1"
LONG_TRIP_MAX_MI = float(os.environ.get("LONG_TRIP_MAX_MI") or 1240)

# The geocoder the API proxies place search and place names to (core.geocode):
# Photon, on the compose network only (PLAN.md:65). Measured through the proof
# stack on a busy host (2026-09-27, docs/DEPLOYMENT.md "Photon"), a warm search
# takes a median 0.48 s and at most 2.7 s, which two seconds refused; the first
# searches after Photon starts, reading its index from disk, took 4-5 s, past
# even this, and the front end tries such a search once more. Four seconds is
# past every warm search, and the geocoding slots (GEOCODE_CONCURRENCY) bound
# how many workers a stalled Photon can hold: two.
PHOTON_URL = os.environ.get("PHOTON_URL", "http://photon:2322")
PHOTON_TIMEOUT_S = 4.0

# Live data keys (v0.7.0), set on the server by the owner; empty turns the feature off.
# WMATA's developer key (core.wmata_live: next trains, incidents, elevator outages; the same
# name the static GTFS fetch reads) and Mapillary's client token (core.street_photo: the road
# panel's street photo). Both are used server-side only: never logged, never in a URL a
# browser sees, never in a page.
WMATA_API_KEY = os.environ.get("WMATA_API_KEY", "").strip()
# Swiftly's realtime API key (v0.46.0, core.live_arrivals): MDOT MTA's Light RailLink, Metro
# SubwayLink, LocalLink and Commuter Bus and RTA Central Maryland's live arrivals. Empty: off.
SWIFTLY_API_KEY = os.environ.get("SWIFTLY_API_KEY", "").strip()
# New York's buses (MTA BusTime) and NJ TRANSIT (core.live_arrivals; NJ TRANSIT's name and
# password log in for a daily token, core.njt_token). Empty: off.
MTA_BUS_API_KEY = os.environ.get("MTA_BUS_API_KEY", "").strip()
NJTRANSIT_USERNAME = os.environ.get("NJTRANSIT_USERNAME", "").strip()
NJTRANSIT_PASSWORD = os.environ.get("NJTRANSIT_PASSWORD", "").strip()
MAPILLARY_ACCESS_TOKEN = os.environ.get("MAPILLARY_ACCESS_TOKEN", "").strip()
# Bikeshares' live feeds that need a key (core.micromobility.feed_url), by operator id, each whole
# with its key, spaces between: "cdphp=https://... ithaca=https://...". Empty: docks, no counts.
BIKESHARE_FEEDS = dict(
    entry.split("=", 1) for entry in os.environ.get("BIKESHARE_FEEDS", "").split() if "=" in entry
)
# The Census Bureau's ACS API key (free), for the connector's who_lives_along (the advocacy
# toolkit, 2026-12-04; mcp/routemaker_mcp.py reads it from the environment, as on a rider's own
# computer). Server-side only. Empty: that tool says the server has no key.
CENSUS_API_KEY = os.environ.get("CENSUS_API_KEY", "").strip()

# Signed-out LTS suggestions (v0.7.0, core.signed_out_suggestions): a road's signed-out sends
# show in the review list once this many agree. 1 shows every send (the owner, 2026-10-13: "I'll
# review each until it gets larger"); set 2 when volume grows.
SUGGEST_SIGNED_OUT_MIN_AGREE = max(1, int(os.environ.get("SUGGEST_SIGNED_OUT_MIN_AGREE", "1")))

# The languages scripts/import_photon.sh imports names in, and so the only ones
# a search may ask for; Photon falls back to the local name for the rest.
PHOTON_LANGUAGES = ("en",)

# The disk gate. A rebuild refuses to start unless a second full tile set fits
# beside the current one without taking the data volume past the alert
# threshold. Until a first build has been measured there is no current set to
# size the second from, so a floor applies: the three DC-area variants at
# 3.5.1 are expected well under it, and it is the number to revise once the
# measured size table exists. DISK_GATE_FRACTION is settable for a host that serves nothing
# (a cloud build box), where the alert it stands for does not apply.
# Anything but a number over 0 and up to 1 is the default: 80 would switch the gate off.
try:
    DISK_GATE_FRACTION = float(os.environ.get("DISK_GATE_FRACTION") or 0.8)
except ValueError:
    DISK_GATE_FRACTION = 0.8
if not 0 < DISK_GATE_FRACTION <= 1:
    DISK_GATE_FRACTION = 0.8
REBUILD_MIN_FREE_BYTES = int(os.environ.get("REBUILD_MIN_FREE_BYTES", 20 * 1024**3))

# Threads valhalla_build_tiles builds with (`mjolnir.concurrency` in each
# variant's build config). 4, the serving configs' own value and the measured
# 4.5 h row in docs/OPERATIONS.md, "Tile build threads". It was 2 while the
# image was Valhalla 3.5.1, which could abort a multi-threaded build with
# "double free or corruption" (valhalla/valhalla#5005, fixed in 3.6.0); the
# pinned image is 3.9.1, and the low default and the abort retry are retired
# (FOLLOWUP-VALHALLA-36-LEFTOVERS, item 4). Fewer threads is less memory: 1 or
# 2 on a host that runs short.
# Empty or unset is the default, 4: compose hands the rebuild service an empty value
# when .env does not set one. Anything else must be a whole number of at least 1,
# refused here so that the worker fails at start, not hours into a rebuild that
# then retries the same refusal (0 is not "auto", as a missing key is to Valhalla).
_tile_concurrency = os.environ.get("REBUILD_TILE_CONCURRENCY", "").strip() or "4"
if (
    not (_tile_concurrency.isascii() and _tile_concurrency.isdecimal())
    or int(_tile_concurrency) < 1
):
    raise ImproperlyConfigured(
        "REBUILD_TILE_CONCURRENCY must be a whole number of at least 1 (the threads "
        f"valhalla_build_tiles builds with), not {_tile_concurrency!r}"
    )
REBUILD_TILE_CONCURRENCY = int(_tile_concurrency)
del _tile_concurrency

# Forked workers the rebuild matches the agency layers onto the ways in
# (`pipeline.conflation`, `pipeline.forked`; docs/OPERATIONS.md, "Conflation workers"),
# never more than the cores this host gives the rebuild (`forked.worker_cap`). The answers
# are the serial ones bit for bit at any count, so it is in no checkpoint fingerprint.
# 1, our default, measures every way in the rebuild's own process, as before, so a host
# with a tight memory limit never forks unless someone sets it; the cloud box sets 4,
# our default (unmeasured), in its own .env (scripts/cloud/box-rebuild.sh).
# Empty or unset is the default; anything else must be a whole number of at least 1.
_conflation_workers = os.environ.get("REBUILD_CONFLATION_WORKERS", "").strip() or "1"
if (
    not (_conflation_workers.isascii() and _conflation_workers.isdecimal())
    or int(_conflation_workers) < 1
):
    raise ImproperlyConfigured(
        "REBUILD_CONFLATION_WORKERS must be a whole number of at least 1 (the forked "
        f"workers the agency layers are matched in), not {_conflation_workers!r}"
    )
REBUILD_CONFLATION_WORKERS = int(_conflation_workers)
del _conflation_workers

# How many variant extracts INJECT_TAGS writes at once, each in its own process
# (`pipeline.extract.ExtractWriters`; docs/OPERATIONS.md, "Variant extract writers").
# 1 is our default (unmeasured) and the old path: the variants are written one after
# another in the rebuild's own process. The cloud box sets 2 in its .env
# (scripts/cloud/box-rebuild.sh). With N writers, N+1 variants' arguments are in
# flight at once (N being written, one being worked out), each about 1.2 KB per way
# as a dict in the rebuild plus its pickled copy handed to the writer (unmeasured),
# on top of the rebuild's own memory. The files written are the same whatever the
# number. Empty or unset is the default; anything else must be a whole number of at
# least 1.
_extract_writers = os.environ.get("REBUILD_EXTRACT_WRITERS", "").strip() or "1"
if not (_extract_writers.isascii() and _extract_writers.isdecimal()) or int(_extract_writers) < 1:
    raise ImproperlyConfigured(
        "REBUILD_EXTRACT_WRITERS must be a whole number of at least 1 (the variant "
        f"extracts written at once), not {_extract_writers!r}"
    )
REBUILD_EXTRACT_WRITERS = int(_extract_writers)
del _extract_writers
# How many graphs BUILD_TILES builds at once (docs/OPERATIONS.md, "Tile build
# threads"), each a valhalla_build_tiles run of REBUILD_TILE_CONCURRENCY threads.
# Empty or unset is 1: one graph after another, exactly as before this setting, so a
# host that never sets it (the PC, in the rebuild container's 8G limit) never builds
# two graphs at once. The cloud box sets 2 in its .env (scripts/cloud/box-rebuild.sh):
# our default (unmeasured) there - the graphs lens benchmark (reports, 2026-12-10)
# measured two small builds at once at 1.3 times the speed of the same two one after
# another, and estimated the production builds' memory at 4 to 7 GB each, so two fit
# under the box's memory cap where four may not. More is more memory, not only cores.
# Refused here unless a whole number of at least 1, like the thread count.
_graph_parallelism = os.environ.get("REBUILD_GRAPH_PARALLELISM", "").strip() or "1"
if (
    not (_graph_parallelism.isascii() and _graph_parallelism.isdecimal())
    or int(_graph_parallelism) < 1
):
    raise ImproperlyConfigured(
        "REBUILD_GRAPH_PARALLELISM must be a whole number of at least 1 (the graphs "
        f"BUILD_TILES builds at once), not {_graph_parallelism!r}"
    )
REBUILD_GRAPH_PARALLELISM = int(_graph_parallelism)
del _graph_parallelism
# Whether FETCH_EXTRACT reads the clipped extract once for the ways and the six other
# readers that take its pass, and the state boundaries in two passes rather than three
# (`pipeline.source_read`, `states.boundary_lines`; docs/OPERATIONS.md, "The order of the
# stages", FETCH_EXTRACT). On by default: our default (unmeasured). REBUILD_SHARED_READ=0
# is the rollback: every reader reads the extract on its own pass again, as up to v0.36.
# The answers are the same either way (tests/test_shared_read.py). Empty or unset is on;
# anything but a plain on/off word is refused.
_shared_read = os.environ.get("REBUILD_SHARED_READ", "").strip().lower() or "1"
if _shared_read not in {"1", "0", "true", "false", "yes", "no", "on", "off"}:
    raise ImproperlyConfigured(
        f"REBUILD_SHARED_READ must be 1 or 0 (on or off), not {_shared_read!r}"
    )
REBUILD_SHARED_READ = _shared_read in {"1", "true", "yes", "on"}
del _shared_read

# How long one rebuild attempt may run, in seconds (docs/OPERATIONS.md, "The rebuild's
# own budget"). Each attempt of a job gets this much, whether it is the first or a
# retry that resumed from a checkpoint (OWNER-DECISIONS 459a, 459b). Empty or unset is
# the default, 8 hours.
#
# The ceiling is the backup-window rule: a scheduled rebuild starts at 08:00 UTC
# (config.procrastinate.WEEKLY_REBUILD_CRON) and the nightly backup is at 07:00 UTC, so
# a budget that ends before the next 07:00 is at most 23 hours. The floor is a minute:
# anything lower cannot run a stage.
#
# A value outside that is refused by the rebuild alone, not here. Every Django service
# loads this file (the api and the maintenance worker read the budget to call a rebuild
# wedged), and this is the knob an operator edits in the middle of a rebuild incident:
# a typo must not take the site and the backups down with it. So a bad value is logged,
# the default stands in, `REBUILD_TIMEOUT_INVALID` keeps what was given, the rebuild
# task refuses to start with it (a failed run row naming the value, not retried), and
# `check_operations` reports it.
#
# The cloud box (scripts/cloud/box-rebuild.sh) has no nightly backup and no schedule: it
# builds one hand-fired job and powers off. There the backup-window rule does not apply,
# and a build of many chunks can run past a day, so `REBUILD_ON_CLOUD_BOX=1` (which only
# box-rebuild.sh sets) raises the ceiling to REBUILD_TIMEOUT_CLOUD_MAX_S. Unset, as on the
# beta and at home, the 23-hour rule stands unchanged.
REBUILD_TIMEOUT_DEFAULT_S = 8 * 60 * 60
REBUILD_TIMEOUT_MIN_S = 60
REBUILD_TIMEOUT_BACKUP_WINDOW_MAX_S = 23 * 60 * 60
# Our default (unmeasured): 30 days, a guard against a typo rather than a forecast of any
# build's length. box-rebuild.sh's --deadline-hours goes as high (720).
REBUILD_TIMEOUT_CLOUD_MAX_S = 30 * 24 * 60 * 60
# Only an exact 1 turns it on; anything else is the backup-window rule, so a stray value can
# only ever make the ceiling the stricter one (and never takes a service down).
REBUILD_ON_CLOUD_BOX = os.environ.get("REBUILD_ON_CLOUD_BOX", "").strip() == "1"
if REBUILD_ON_CLOUD_BOX:
    REBUILD_TIMEOUT_MAX_S = REBUILD_TIMEOUT_CLOUD_MAX_S
    REBUILD_TIMEOUT_RULE = (
        f"a whole number of seconds between {REBUILD_TIMEOUT_MIN_S} and {REBUILD_TIMEOUT_MAX_S} "
        "(30 days: on the cloud box, which has no nightly backup to end before)"
    )
else:
    REBUILD_TIMEOUT_MAX_S = REBUILD_TIMEOUT_BACKUP_WINDOW_MAX_S
    REBUILD_TIMEOUT_RULE = (
        f"a whole number of seconds between {REBUILD_TIMEOUT_MIN_S} and {REBUILD_TIMEOUT_MAX_S} "
        "(23 hours: a scheduled 08:00 UTC rebuild has to end before the 07:00 UTC backup)"
    )
_rebuild_timeout = os.environ.get("REBUILD_TIMEOUT_S", "").strip() or str(REBUILD_TIMEOUT_DEFAULT_S)
if (
    _rebuild_timeout.isascii()
    and _rebuild_timeout.isdecimal()
    and REBUILD_TIMEOUT_MIN_S <= int(_rebuild_timeout) <= REBUILD_TIMEOUT_MAX_S
):
    REBUILD_TIMEOUT_S = int(_rebuild_timeout)
    REBUILD_TIMEOUT_INVALID: str | None = None
else:
    import logging as _logging

    _logging.getLogger("config.settings").warning(
        "REBUILD_TIMEOUT_S=%r is not %s; using the default, %d. The rebuild refuses to "
        "start until it is fixed.",
        _rebuild_timeout,
        REBUILD_TIMEOUT_RULE,
        REBUILD_TIMEOUT_DEFAULT_S,
    )
    REBUILD_TIMEOUT_S = REBUILD_TIMEOUT_DEFAULT_S
    REBUILD_TIMEOUT_INVALID = _rebuild_timeout
    del _logging
del _rebuild_timeout

# Whether a failed attempt's work is kept for the job's next attempt
# (pipeline.checkpoint; OWNER-DECISIONS 459). On by default; REBUILD_CHECKPOINTS=0
# turns it off, and every attempt then starts from the first stage. Empty or unset is
# on. Anything but a plain on/off word is refused, so a typo does not silently decide.
_checkpoints = os.environ.get("REBUILD_CHECKPOINTS", "").strip().lower() or "1"
if _checkpoints not in {"1", "0", "true", "false", "yes", "no", "on", "off"}:
    raise ImproperlyConfigured(
        f"REBUILD_CHECKPOINTS must be 1 or 0 (on or off), not {_checkpoints!r}"
    )
REBUILD_CHECKPOINTS = _checkpoints in {"1", "true", "yes", "on"}
del _checkpoints

# OWNER-DECISIONS 355: "Pause until our rebuild". With this set to 1 or true the
# scheduled Tuesday rebuild logs that it is paused and does nothing; a rebuild fired
# by hand (`run_rebuild_now`) still runs, and the cron schedule is unchanged.
from config.flags import env_true  # noqa: E402

WEEKLY_REBUILD_PAUSED = env_true(os.environ.get("WEEKLY_REBUILD_PAUSED"))

# The rebuild refuses to run without every approved agency's stress ratings in
# REBUILD_REFERENCE_DIR/agency-lts.json (pipeline.agency_ratings): v0.8.0 was built
# where the file was never installed and no road carried an agency's rating. 1 or
# true builds without them anyway, with a warning, every way on the formula's tier.
REBUILD_ALLOW_NO_AGENCY_LTS = env_true(os.environ.get("REBUILD_ALLOW_NO_AGENCY_LTS"))

# The rebuild refuses to run without the NPS National Capital Region's road data in
# REBUILD_REFERENCE_DIR/nps-roads.json (pipeline.nps_roads): without it the NPS rule (36 CFR
# 4.30) reads only OSM's tags for which park roads are open to cars. 1 or true builds
# without it anyway, with a warning.
REBUILD_ALLOW_NO_NCR = env_true(os.environ.get("RM_ALLOW_NO_NCR"))

# The rebuild refuses a REBUILD_REFERENCE_DIR/volume.json with fewer traffic counts
# in longitude and latitude than this: an empty or misprojected file used to load and
# leave every road uncounted. The 2026-10-11 install had 53,756 (MDOT SHA, VDOT and
# DDOT together); 0 turns the check off.
REBUILD_VOLUME_MIN_ROWS = int(os.environ.get("REBUILD_VOLUME_MIN_ROWS") or "10000")

# Build validation reads two known edges back out of the tiles. The steep edge
# proves elevation was baked; the derived edge proves the derived tags reached
# the graph, because a street tagged with a plain painted lane in OSM only
# reports a *shared* cycle lane if this project's remap ran: upstream stores
# `cycleway=lane` as dedicated, and the facility remap moves it to upstream's
# shared class (lua/routemaker_remap.lua, `M.apply_facility`). Both are read
# through valhalla_service in one-shot mode against the freshly built tiles.
# Steep: the climb of Chain Bridge Road NW out of the Potomac gorge; its grade
# read back non-zero from all three variants in the first real rebuild
# (Geofabrik DC+MD+VA of 2026-09-24, Valhalla 3.5.1).
# Derived: the middle of North Pierce Street, Arlington, OSM way 8795651 -
# highway=tertiary, `cycleway=lane` and no other cycleway, access or bicycle
# key - which read "dedicated" on a box graph built by the code before the
# facility remap and "shared" on one built with it (PUBLIC-DIALS, 2026-09-27).
# It replaces the tier-1 sentinel on Decatur Street NW (way 87471599), which
# read "separated" only because tier 1 was written as `cycleway=track`, a write
# the facility remap superseded.
REBUILD_SENTINEL_STEEP_EDGE = ((-77.1050, 38.9318), (-77.1032, 38.9339))
REBUILD_SENTINEL_DERIVED_EDGE = ((-77.076431, 38.892187), (-77.076530, 38.893129))
# Weekend: Sligo Creek Parkway, Takoma Park, OSM way 696971684 - tertiary,
# `motor_vehicle:conditional=no @ (Fr 09:00-24:00; Sa; Su 00:00-18:00)` - which
# reads "separated" on the weekend graph (a road closed to cars is a path
# there, and the transform writes it as a track) and "none" on the standard
# graph (OPS review, 2026-09-28, on box builds). A weekend graph that came out
# a copy of the standard one reads "none".
REBUILD_SENTINEL_WEEKEND_EDGE = ((-77.005773, 38.989038), (-77.006179, 38.989341))
# The long trails (OWNER-DECISIONS 375; `pipeline.run.assert_long_trails`): ways
# VALIDATE_SEGMENTS reads back from the staging table, each of which must be on a long
# bicycle route in a named run of 8 mi or more. Washington & Old Dominion Trail,
# OSM way 8810729 (rcn), and the Chesapeake and Ohio Canal Trail, OSM way
# 74843009 by Fletcher's Cove (ncn, USBR 50; in a 14,009 m run in the live
# table, 2026-10-18). The C&O sentinel was way 10595312 by Paw Paw (78.3 W),
# west of COVERAGE_BBOX: since v0.8.1 the clip completes boundary and
# multipolygon relations only, not route relations, so that way is no longer
# in the extract. And the floors: at least this many rows on a long route
# (trail_route 2 or more) and in a named run of 2.5 mi or more, about half of
# what the 2026-10-03 extract gave (12,503 and 4,402 rows, measured on a
# full-size copy). The live table's rows inside the box alone are 9,090 and
# 3,624 (2026-10-18).
REBUILD_SENTINEL_LONG_TRAIL_WAYS = (8810729, 74843009)
REBUILD_LONG_TRAIL_FLOORS = (6000, 2200)
# The ride layer's runs (OWNER-DECISIONS 391, 402a; `pipeline.run.assert_calm_runs`): the two
# long trails above are paths in a connected network of 8 mi or more, so they are the path
# sentinels; and a calm road (the road sentinel: Wildlife Loop in the Patuxent Research
# Refuge's North Tract, Anne Arundel County, OSM way 11507801, the 3.3 mi southern stretch of
# the open road from the Visitor Contact Station to Bailey Bridge, LTS 2 in our own-picks file
# 2026-11-09-owner-md-own-picks.json, group G00209) must come out at the ride layer's road
# bar. It was way 86073896 on the same loop until that stretch, east of the contact station,
# fell inside the area the refuge closed on 2026-06-07 and our 2026-11-12 override closed it
# (2026-11-12-owner-patuxent-closed-area.json); the run that keeps 11507801 is Wildlife Loop
# from the contact station over Bailey Bridge (707456987, 707456990, 11507801, 92457576,
# 11513643), about 6.4 mi by the OSM lengths, estimated, not yet measured on a build. Before that
# it was Gambrill Park Road (way 11560982) until our own picks rated that piece 2.5
# (2026-11-09), which broke its run and stopped the 2026-11-10 cloud run; and before that,
# Elmer School Road (way 5968951) until Montgomery Planning's LTS 4 for it won over the
# formula's LTS 2 (the owner accepted the county's rating, 2026-10-18). The sentinel leans on
# the own-picks rows: without them the formula's 50 mph rural default could rate the road
# higher.
# The floors are the path rows in a run of RIDE_PATH_RUN_MI and the road rows in a calm run of
# RIDE_ROAD_RUN_MI, about half of what the 2026-10-03 extract gives (30,972 and 2,398 rows,
# measured on a copy of the live table's rows; docs/OPERATIONS.md, "The ride layer
# (z12-13)"). The setting keeps its STREET name.
REBUILD_SENTINEL_CALM_PATH_WAYS = (8810729, 74843009)
REBUILD_SENTINEL_CALM_STREET_WAYS = (11507801,)
REBUILD_CALM_RUN_FLOORS = (15000, 1200)
# The Mass Ride capacity column (OWNER-DECISIONS 325-327, 387;
# `pipeline.run.assert_mass_capacity`): VALIDATE_SEGMENTS reads it back, and the median road
# (riders a minute) must lie in this range - a ride has its own direction's lanes
# (OWNER-DECISIONS 404), so a two-lane street or a one-way street is about 100, a DC
# residential street of 8 ft lanes about 72 (docs/DEVELOPMENT.md, "The Mass Ride
# capacity map").
REBUILD_MASS_CAPACITY_MEDIAN_RANGE = (60, 200)
# The District Roadway Block assumptions behind the Mass Ride width
# (`routemaker.massflow.DcRules`; OWNER-DECISIONS 405 and 407, provisional until
# FOLLOWUP-FLOW-CALIBRATION): a block recording a lane width of at least the first
# figure, feet, and no parking lane is read at the second (a likely shared parking
# and driving lane). Reversible lanes count as zero (the layer's count is stale:
# Connecticut Ave NW's ended in 2020, DCist 2021-12-15) except on the BLOCKKEYs
# of the reviewed allowlist, which is empty until the owner has checked blocks
# against current conditions; the streets named in the last setting never count.
# The owner's reference LTS 4 road (OWNER-DECISIONS 408, 409; `pipeline.lts_sentinels`):
# VALIDATE_SEGMENTS refuses a build where less than the first share of the street's segment rows
# (found by the DC Roadway Block blocks of this ROUTENAME) is LTS 4 or Avoid, or less than
# the second share north of the latitude (R St NW): "Most of Conn Ave is LTS4" and "I'd say
# it's LTS4 north of R." The 2026-10-03 build gave 49% and 72% (R St to Calvert St was
# LTS 3 at a posted 25 mph); with the R St to Calvert St corridor (fixtures/corridors/)
# about 67% and 99%. An empty street turns the check off (the test suite's toy extracts).
REBUILD_SENTINEL_LTS4_STREET = "CONNECTICUT AVE NW"
REBUILD_SENTINEL_LTS4_MIN_SHARE = 0.6
REBUILD_SENTINEL_LTS4_NORTH_OF_LAT = 38.9126
REBUILD_SENTINEL_LTS4_NORTH_MIN_SHARE = 0.95
# Stretches the owner gave a tier (`pipeline.run.assert_owner_stretches`): VALIDATE_SEGMENTS refuses
# a build where less than the share of a stretch's segment rows (found by the DC Roadway
# Block blocks of the ROUTENAME, a row by the latitude of its middle) is at exactly the
# tier. (ROUTENAME, south latitude, north latitude, tier, minimum share, decision.)
# South Capitol St, Martin Luther King Jr Ave SE to Mississippi Ave SE, LTS 4 (432:
# "There's no other routes through there"), by the named corridor in fixtures/corridors/.
REBUILD_SENTINEL_STRETCHES = (
    ("SOUTH CAPITOL ST BN", 38.8309, 38.8357, 4, 0.95, "OWNER-DECISIONS 432"),
)
# Roads the owner has called (`pipeline.known_roads`; backlog 2026-11-12, stress item 5):
# VALIDATE_SEGMENTS reads each stretch in this file back by its line rather than by way id
# and lists any that no longer carries the owner's level (`REBUILD_OWNER_CALLS_REFUSE` below);
# up to three stretches with no rows left are listed in spot-fixes.csv and more refuse the
# build. An empty path turns it off.
REBUILD_KNOWN_ROADS = str(BASE_DIR / "fixtures" / "known-roads" / "known-roads.json")
# Whether a road the owner called (the known roads above, the reference LTS 4 street and the
# owner's stretches) coming out at another level refuses the build. 1 or true refuses it.
# Unset, the default: the gap is logged for the raters (the owner, 2026-11-14: "These are
# reasonable estimates. I'll go with them. My calls were because the old metrics were way off").
# The reference street or an owner's stretch that cannot be read at all refuses the build either
# way, and so do more than three known roads with no rows left (fewer are listed).
REBUILD_OWNER_CALLS_REFUSE = env_true(os.environ.get("REBUILD_OWNER_CALLS_REFUSE"))
# Ways inside Joint Base Anacostia-Bolling that VALIDATE_SEGMENTS requires closed to bicycles
# (`pipeline.run.assert_military_closures`; the owner's report of a route through the
# base, 2026-10-05): two sidewalks and a service road with no access tag of their own,
# in the 2026-10-03 extract. One the extract no longer has is listed in spot-fixes.csv.
REBUILD_SENTINEL_MILITARY_CLOSED_WAYS = (193043941, 97677540, 99419868)
# The fewest ways VALIDATE_SEGMENTS accepts closed in each large installation (by its OSM name),
# about three quarters of the 2026-10-03 extract's count under OWNER-DECISIONS 437: an
# outline lost or renamed upstream would otherwise reopen a whole base silently. A
# tuple of names is one floor for their sum: nearly every way of the old Bolling Air
# Force Base outline lies equally inside JBAB, so which name it gets is a tie-break an
# OSM edit (or deleting the old outline) can move; only the two together are held.
REBUILD_SENTINEL_MILITARY_MIN_CLOSED = {
    "Marine Corps Base Quantico": 1600,  # 2,175 closed
    "Aberdeen Proving Ground": 1550,  # 2,082
    "Fort Belvoir": 1800,  # 2,391
    "Fort George G Meade": 1500,  # 2,053
    "Joint Base Andrews": 2200,  # 2,951
    "Fort Detrick": 470,  # 625
    ("Bolling Air Force Base", "Joint Base Anacostia Bolling"): 800,  # 674 + 397 = 1,071
    "The Pentagon": 500,  # 675
    # CIA headquarters, Langley: `landuse=military` in OSM (way 186034091). The owner,
    # 2026-10-06: "As is the CIA headquarters".
    "Central Intelligence Agency": 225,  # 303
}
# Ways inside the Secret Service's James J. Rowley Training Center that VALIDATE_SEGMENTS
# requires closed to bicycles (`pipeline.run.assert_secured_closures`; the owner's
# report, 2026-10-06: "a secure secret service compound is also showing trails"): a
# footway, a track and a service road with no access tag of their own, in the
# 2026-10-03 extract. One the extract no longer has is listed in spot-fixes.csv.
REBUILD_SENTINEL_SECURED_CLOSED_WAYS = (902479602, 1276271654, 6084740)
# The Travilah quarry's haul roads (Rockville Crushed Stone, Montgomery County MD), which
# VALIDATE_SEGMENTS requires closed to bicycles (`pipeline.run.assert_works_closures`; the
# owner's report, 2026-10-12: "A marked climb appears to be a quarry, which isn't likely
# open to the public."): nine ways tagged only `highway=track`, inside `landuse=quarry`,
# with OSM ids from 1379220522 to 1379220572. Every highway way in that range the extract
# has must carry `rm:no_bicycle=works`; fewer than nine present is listed
# in spot-fixes.csv.
REBUILD_SENTINEL_WORKS_CLOSED_RANGE = (1379220522, 1379220572)
REBUILD_SENTINEL_WORKS_MIN_IN_RANGE = 9
# The fewest ways VALIDATE_SEGMENTS accepts closed in each secured federal compound (by the
# name `restricted_areas.SECURED_AREAS` files it under, or OSM's for one the tag rule
# finds), about three quarters of the 2026-10-03 extract's count: an outline deleted
# or renumbered upstream would otherwise reopen a compound silently.
REBUILD_SENTINEL_SECURED_MIN_CLOSED = {
    "Goddard Space Flight Center": 525,  # 686 (702 less the Visitor Center's way in, 446)
    "National Institute of Standards and Technology": 350,  # 464
    "National Institutes of Health, Bethesda": 330,  # 441
    "United States Naval Academy": 205,  # 276
    "FDA White Oak Campus": 160,  # 215
    "James J. Rowley Training Center": 80,  # 105
    "The White House grounds": 83,  # 111
    "Nebraska Avenue Complex": 43,  # 58
    "National Institutes of Health Animal Center": 20,  # 26
    # The state prison complex at Jessup (OWNER-DECISIONS 446b).
    "Jessup correctional complex": 89,  # 119
    # The correctional department's land at Sykesville (447: closed, err closed).
    "Sykesville correctional land": 45,  # 60
}
MASS_RIDE_DC_WIDE_LANE_FT = 16.0
MASS_RIDE_DC_WIDE_LANE_CAP_FT = 11.0
MASS_RIDE_DC_VERIFIED_REVERSIBLE_BLOCKS: frozenset = frozenset()
MASS_RIDE_DC_ENDED_REVERSIBLE_STREETS = frozenset({"CONNECTICUT AVE NW"})

# Discord login, identify scope only. The client secret is used once per login to
# exchange an authorization code and is never written anywhere; no per-user
# Discord token is retained at all.
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "")
DISCORD_REDIRECT_URI = os.environ.get("DISCORD_REDIRECT_URI", "http://localhost:8000/auth/callback")

# Google and Apple sign-in (core.oidc_login, Stephen 2026-11-13), `openid` alone: each is
# offered only once its keys are set. The redirect URIs must match the ones registered with
# Google and Apple exactly. Apple's client secret is made per exchange from the private key
# (.p8 contents), its key id and the team id.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "")
APPLE_CLIENT_ID = os.environ.get("APPLE_CLIENT_ID", "")
APPLE_TEAM_ID = os.environ.get("APPLE_TEAM_ID", "")
APPLE_KEY_ID = os.environ.get("APPLE_KEY_ID", "")
APPLE_PRIVATE_KEY = os.environ.get("APPLE_PRIVATE_KEY", "").replace("\\n", "\n")
APPLE_REDIRECT_URI = os.environ.get("APPLE_REDIRECT_URI", "")

# Garmin Connect (core.garmin): the Connect Developer Program app's client id and secret, from
# Garmin's developer portal. Unset, Settings offers no Garmin connection and Send to Garmin hands
# the file to the Garmin Connect app as before. The redirect URI must match the portal's exactly.
GARMIN_CLIENT_ID = os.environ.get("GARMIN_CLIENT_ID", "").strip()
GARMIN_CLIENT_SECRET = os.environ.get("GARMIN_CLIENT_SECRET", "").strip()
GARMIN_REDIRECT_URI = (
    os.environ.get("GARMIN_REDIRECT_URI", "").strip()
    or "http://localhost:8000/auth/garmin/callback"
)

# Wahoo (core.wahoo): the Wahoo Cloud API app's client id and secret, from Wahoo's developer
# portal. Unset, Settings offers no Wahoo connection. The redirect URI must match the portal's.
WAHOO_CLIENT_ID = os.environ.get("WAHOO_CLIENT_ID", "").strip()
WAHOO_CLIENT_SECRET = os.environ.get("WAHOO_CLIENT_SECRET", "").strip()
WAHOO_REDIRECT_URI = (
    os.environ.get("WAHOO_REDIRECT_URI", "").strip() or "http://localhost:8000/auth/wahoo/callback"
)

# Mass Ride and Group Ride dots and alerts (core.ride_presence): shared between the api's
# workers through this directory, which must be on a tmpfs (RAM; Docker gives every container
# one at /dev/shm). Positions are never written to disk: a directory that is not a tmpfs is
# refused and each worker keeps its own memory instead. Empty keeps them in process memory.
RIDE_PRESENCE_DIR = "/dev/shm/routemaker-rides"

# Keys a ban tombstone. A Discord id is a structured 64-bit value whose candidate
# set any guild's member list resolves directly, so an unkeyed hash of one gives
# no privacy against whoever holds a dump. This lives in SSM and never appears in
# one.
#
# Derived from KEY_ENCRYPTION_KEY rather than read from a variable of its own,
# for two reasons.
#
# The plan names the key-encryption key as the key this HMAC uses ("computed as
# an HMAC keyed with the key-encryption key"), and it is the secret compose
# already delivers to the api and the worker and to nothing else. A second
# variable for the same purpose was declared by no service, so the value that
# actually keyed every tombstone was the literal in this file - which is public,
# and with it anyone holding a dump recovers the tombstone of every candidate
# Discord id from a guild member list. That is the whole of the privacy this
# construction exists to provide.
#
# And it is *derived* rather than used directly, so that the key that encrypts
# and the key that tombstones are two distinct values from one delivered secret:
# a tombstone is a public-by-design artefact of the dump, and an oracle over it
# should not be an oracle over the encryption key. One HMAC over a constant
# label is HKDF-Expand with a single output block, which is the standard way to
# split one secret into domain-separated subkeys.
#
# Required, with no default. An unset variable fails at import rather than
# silently keying every tombstone in the deployment with a value that is in the
# repository; the test settings supply one explicitly.
TOMBSTONE_KEY_LABEL = b"routemaker/ban-tombstone/v1"
_key_encryption_key = os.environ.get("KEY_ENCRYPTION_KEY", "")
if not _key_encryption_key:
    raise ImproperlyConfigured(
        "KEY_ENCRYPTION_KEY is required: it keys the ban tombstones, and a "
        "default here would be a published key. Set it from SSM in production "
        "and from the environment file locally."
    )
TOMBSTONE_KEY = hmac.new(_key_encryption_key.encode(), TOMBSTONE_KEY_LABEL, hashlib.sha256).digest()
# The key riders' Garmin tokens are encrypted under (core.garmin.seal, AES-256-GCM): a second
# subkey of the same delivered secret, by the same construction, so it is never in the database or
# a dump and is distinct from the tombstone key.
GARMIN_TOKEN_KEY_LABEL = b"routemaker/garmin-token/v1"
GARMIN_TOKEN_KEY = hmac.new(
    _key_encryption_key.encode(), GARMIN_TOKEN_KEY_LABEL, hashlib.sha256
).digest()
# Riders' Wahoo tokens (core.wahoo), likewise: a third subkey, so neither service's key opens the
# other's tokens.
WAHOO_TOKEN_KEY_LABEL = b"routemaker/wahoo-token/v1"
WAHOO_TOKEN_KEY = hmac.new(
    _key_encryption_key.encode(), WAHOO_TOKEN_KEY_LABEL, hashlib.sha256
).digest()
# NJ TRANSIT's daily tokens (core.njt_token), likewise: a fourth subkey.
NJTRANSIT_TOKEN_KEY_LABEL = b"routemaker/njtransit-token/v1"
NJTRANSIT_TOKEN_KEY = hmac.new(
    _key_encryption_key.encode(), NJTRANSIT_TOKEN_KEY_LABEL, hashlib.sha256
).digest()
del _key_encryption_key

# The one bootstrap Discord id, and the only way a deployment gets its first
# instance admin. There is no password login and no `createsuperuser` here, so
# on an empty database every signed-in account was refused at the admin with a
# 404 and the only repair was a hand-written UPDATE against production.
#
# It grants standing *only while the instance-admin list is empty*, and the
# first admin request under that standing writes the id into the list and
# audits it. After that the variable is inert even if it still names someone,
# which is what makes `.env` read access worth nothing on a running deployment.
BOOTSTRAP_INSTANCE_ADMIN_DISCORD_ID = (
    int(os.environ["BOOTSTRAP_INSTANCE_ADMIN_DISCORD_ID"])
    if os.environ.get("BOOTSTRAP_INSTANCE_ADMIN_DISCORD_ID", "").strip()
    else None
)

# How long the removal of an instance admin other than yourself waits before it
# takes effect, during which any instance admin can cancel it. The plan's
# figure: "takes effect after a delay, configurable and defaulting to an hour".
# Without it one admin removes every peer down to themselves in a single
# audited but unstoppable action. Self-removal is immediate, as the plan says.
INSTANCE_ADMIN_REMOVAL_DELAY = timedelta(
    seconds=int(os.environ.get("INSTANCE_ADMIN_REMOVAL_DELAY_SECONDS", 60 * 60))
)

# A minimal logging configuration, because Django's default sends application
# logs nowhere a container operator can read: the three application packages log
# at INFO to stdout, which is where compose and the deployment collect them.
#
# `config` is on the list because the scheduled tasks live in
# `config.procrastinate`, and the one line that explains the state of a
# five-minute sweep - "no gateway heartbeat has ever been recorded, so the
# degraded mark is held" - is logged from there at INFO. Under `root` at WARNING
# it reached nothing, so the operator of a deployment whose guilds were not being
# marked had no way to tell the arming state from a broken task.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "{asctime} {levelname} {name} {message}", "style": "{"}},
    # A link's id and a map tile's z/x/y are written as the access logs write them
    # (config.access_log): Django logs each 4xx and 5xx answer's path under django.request.
    "filters": {"logged_path": {"()": "config.access_log.PathFilter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "core": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "pipeline": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Named at the package, so `config.procrastinate` and anything else this
        # package logs from are covered by one entry.
        "config": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # No handler of its own: it still reaches the root's, at WARNING.
        "django.request": {"filters": ["logged_path"]},
    },
}

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# The live/staging schema pair the weekly rebuild swaps between.
#
# Read from the environment so two runs on one host cannot corrupt each other.
# The database name is already an environment variable; the schema names were
# not, so a second test run reached into the first one's `live` and `staging`,
# dropped them mid-test, and left failures that read as code defects - a stale
# database whose next run errors with "relation django_content_type does not
# exist" is not obviously a concurrency problem to whoever hits it.
SEGMENT_SCHEMA_LIVE = os.environ.get("ROUTEMAKER_LIVE_SCHEMA", "live")
SEGMENT_SCHEMA_STAGING = os.environ.get("ROUTEMAKER_STAGING_SCHEMA", "staging")
SEGMENT_SCHEMA_RETIRED = f"{SEGMENT_SCHEMA_LIVE}_old"

# The three names must be three schemas. The rebuild's first stage drops and
# recreates the staging schema, and the swap drops the retired one, so a staging
# name that collides with either of the other two makes the weekly rebuild delete
# the graph it is serving or the one a rollback would put back - before it has
# fetched anything, with no error to read afterwards. `public` is worse again:
# it carries every migrated table, so `DROP SCHEMA public CASCADE` is the users,
# the sessions, the memberships and the audit log. Refused at import, so a
# deployment with the wrong variable set does not start rather than starting and
# destroying something on Tuesday morning.
_SEGMENT_SCHEMAS = {
    "ROUTEMAKER_LIVE_SCHEMA": SEGMENT_SCHEMA_LIVE,
    "ROUTEMAKER_STAGING_SCHEMA": SEGMENT_SCHEMA_STAGING,
    "the retired schema (<live>_old)": SEGMENT_SCHEMA_RETIRED,
}
if len(set(_SEGMENT_SCHEMAS.values())) != len(_SEGMENT_SCHEMAS):
    raise ImproperlyConfigured(
        "the live, staging and retired segment schemas must be three distinct names, "
        f"not {_SEGMENT_SCHEMAS}"
    )
# `public` carries every migrated table, so `DROP SCHEMA public CASCADE` is the
# users, the sessions, the memberships and the audit log. The catalogs are here
# for the same reason one line down: `information_schema` is the view the
# rebuild's own `schema_exists` reads, and `pg_catalog` is the database. The
# same set is refused again in `pipeline.schema.RESERVED_SCHEMAS`, in front of
# the DDL; this layer is the one an operator meets on the next deploy.
_RESERVED_SCHEMAS = {"public", "information_schema", "pg_catalog", "pg_toast"}
_reserved = sorted(set(_SEGMENT_SCHEMAS.values()) & _RESERVED_SCHEMAS)
if _reserved:
    raise ImproperlyConfigured(
        f"no segment schema may be one of {sorted(_RESERVED_SCHEMAS)} - `public` carries "
        f"every migrated table and the rest are PostgreSQL's own - but {_reserved} is: "
        f"{_SEGMENT_SCHEMAS}"
    )

# PostgreSQL truncates identifiers at 63 bytes, silently, and the retired name
# is the live name plus `_old`. At 63 characters `<live>_old` truncates back to
# `<live>`, so the swap's `DROP SCHEMA IF EXISTS <retired> CASCADE` deletes the
# served graph one statement before renaming it - executed against a real
# server. The bound is therefore on the name the suffix is appended to, and it
# is applied to all three so that one number is the rule rather than three.
# `pipeline.schema.validate_schema_name` enforces the same bound in front of the
# DDL; this is the layer that refuses the deployment at import.
_MAX_SEGMENT_SCHEMA_LENGTH = 63 - len("_old")
# The two names an operator sets. The retired one is derived from the live name
# and is allowed to reach the full 63; bounding it here at 59 would refuse a
# 59-character live name for the length of a string this file computed itself.
_too_long = sorted(
    f"{name}={value!r} ({len(value)} characters)"
    for name, value in (
        ("ROUTEMAKER_LIVE_SCHEMA", SEGMENT_SCHEMA_LIVE),
        ("ROUTEMAKER_STAGING_SCHEMA", SEGMENT_SCHEMA_STAGING),
    )
    if len(value) > _MAX_SEGMENT_SCHEMA_LENGTH
)
if _too_long:
    raise ImproperlyConfigured(
        f"a segment schema name may be at most {_MAX_SEGMENT_SCHEMA_LENGTH} characters, "
        "because PostgreSQL truncates identifiers at 63 bytes and the retired schema is the "
        f"live name plus `_old`: {_too_long}"
    )

# The search path has to name both. `live` carries the rebuilt segment tables,
# which are unmanaged and owned by the pipeline; `public` carries everything
# migrations own, including the jurisdiction table the pipeline queries
# unqualified. Without this the unmanaged Segment model is unreadable through
# the ORM in every environment - it resolves to a bare `segment` that exists in
# no schema on the path - and nothing catches it, because the database tests
# reach the same tables through schema-qualified raw SQL.
#
# Set both as a connection option, so a checkout runs correctly without a manual
# grant, and on the role by scripts/devdb.sh and the deploy, so a psql session or
# any tooling that bypasses Django lands on the same path. The comment used to
# claim the role grant happened and nothing performed it.
# public FIRST. PostgreSQL creates an unqualified table in the first *existing*
# schema on the path, and Django migrations are never schema-qualified. With
# `live` first, a deploy onto a box that had already run one rebuild put every
# application table - users, sessions, memberships, overrides, django_migrations -
# inside the schema the weekly swap renames away, and the swap after that dropped
# it with CASCADE. One deploy plus two rebuilds is unrecoverable data loss, and
# it is invisible on a fresh checkout because `live` does not exist yet, so
# migrations land in public and every test passes.
SEARCH_PATH = f"public,{SEGMENT_SCHEMA_LIVE}"

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": os.environ.get("PGDATABASE", "routemaker"),
        "USER": os.environ.get("PGUSER", "routemaker"),
        "PASSWORD": os.environ.get("PGPASSWORD", "routemaker"),
        "HOST": os.environ.get("PGHOST", "127.0.0.1"),
        "PORT": os.environ.get("PGPORT", "5432"),
        "OPTIONS": {"options": f"-c search_path={SEARCH_PATH}"},
        # Persistent connections, which the latency budget assumes: at 0 Django
        # opens and closes one per request and pays a connect round-trip on the
        # preview path. Zero under test, because a connection surviving teardown
        # leaves the test database "being accessed by other users" and the next
        # run fails in a way that looks like a code failure.
        "CONN_MAX_AGE": 0
        if "pytest" in sys.modules
        else int(os.environ.get("DJANGO_CONN_MAX_AGE", "60")),
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
STATIC_URL = "static/"
# collectstatic's destination, and the only reason it can run at all: without a
# STATIC_ROOT the command refuses, and it is not overridable from the command
# line. PLAN.md:64 - "Django's admin and Ninja assets are collected into the
# same named volume, which Caddy serves". That volume is `${DATA_ROOT}/static`,
# which compose mounts into the caddy service at /srv/static read-only, so a
# deploy that points this anywhere else leaves the admin unstyled.
STATIC_ROOT = DATA_ROOT / "static"

# Asserted in CI. A share link is a bearer token in a URL, so a cookie that
# travels cross-site or a page that can be framed is a real leak, not a lint.
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

# Django's own session clock, set so that the application's two clocks are the
# ones that bind.
#
# It was unset, which means 14 days, which is shorter than either figure the plan
# names - "30 days idle, 90 days absolute" - so Django's cookie expired first and
# both application clocks were unreachable. `IDLE_SESSION_LIFETIME` could have
# been any value at all above a fortnight and no session would ever have lived
# long enough to notice; the 90-day absolute cap, which the plan points out
# Django does not implement and which `core.Session` exists to carry, could never
# fire once.
#
# 90 days, matching ABSOLUTE_SESSION_LIFETIME rather than merely exceeding it, so
# the cookie and the row agree on when a session dies of old age instead of one
# of them quietly being the real rule. Asserted against that constant in
# tests/test_settings_security.py rather than restated here as a number.
SESSION_COOKIE_AGE = 90 * 24 * 60 * 60

# And deliberately False, which is the setting that makes the absolute cap
# absolute. Saving on every request re-issues the cookie with a fresh 90 days
# each time, so a session in daily use would never reach its own expiry - a
# rolling cap is not a cap. With this off the cookie expires 90 days after the
# login that set it, which is exactly `created_at + ABSOLUTE_SESSION_LIFETIME`.
#
# Nothing is lost by it: the idle clock is `core.Session.last_seen_at`, which
# SessionEpochMiddleware keeps within a few minutes of the latest request, so the
# idle rule is enforced per request whatever Django's session store does.
SESSION_SAVE_EVERY_REQUEST = False
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# The largest request body Django reads (v0.7.0): a saved route is up to 4 MB
# (core.accounts.ROUTE_MAX_BYTES) and a shared one 2 MB (core.shared_routes.MAX_BYTES), so
# Django's 2.5 MB default refused a long saved route as a 400 before the view's own cap. 5 MiB,
# as the edge allows those paths and /network/, whose figures and data files are up to 4 and 5 MB
# (Caddyfile @routes_body, nginx's matching location); every other path stays at 1 MiB at the
# edge. tests/test_beta_overlay.py holds the three layers together.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
# Stripped for the reason ALLOWED_HOSTS is: " http://b" is an origin no
# browser sends, so every POST from b would be refused as a CSRF failure.
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]
