"""Per-client request limits for the unauthenticated surface.

PLAN, Moderation and abuse limits: limits are "counted in a PostgreSQL
fixed-window table rather than in process memory, since gunicorn runs a worker
per core and in-memory counters would multiply every stated limit by the worker
count; at this scale a Postgres-backed store is adequate and avoids adding Redis
to the stack". That is the mechanism here, and the reason it is correct across
workers is that a request is counted by one statement: an upsert on
`(scope, client)` that either increments the current window's count or, if the
row holds an older window, restarts it at one, and returns the result. The row
lock the upsert takes serialises concurrent requests for the same client, so N
workers see one budget between them, not N. The window is computed from the
database's clock, so workers whose clocks disagree still agree on the window.

Who the client is: the api is only reachable through Caddy (compose.yaml rule
1: only Caddy publishes a port), and Caddy, trusting no upstream proxy, replaces
whatever X-Forwarded-For a client sent with the peer address it saw. So the last
entry of that header is the one address in the request an outside client cannot
choose. IPv6 clients are counted per /64, because a single subscriber is
routinely handed a whole /64 and per-address counting would give one person an
unbounded number of budgets.

What is stored: a keyed digest of that address, never the address, and the row
is purged once it has been idle for `RETENTION` by the worker's membership
sweep (every six hours, `config.procrastinate.membership_sweep`), so no row
outlives about thirty hours. PLAN, Privacy and retention, sets 30 days as the
ceiling for client addresses in the rate-limit store. The table is also
excluded from the nightly dump (`config.procrastinate.BACKUP_EXCLUDED_TABLES`),
since a backup outlives the retention. The digest is keyed with SECRET_KEY, so
it hides the address from a dump but not from someone holding the key, who can
try every IPv4 address; that is the same party that can read the database.

A count per minute does not bound how many of a client's requests run at once,
and a routing request holds a gunicorn worker for as long as the router takes.
So routing also takes an in-flight slot (`in_flight_limited`): a session-level
PostgreSQL advisory lock, one of `total` for the deployment and one of
`per_client` for the client, held for the request and released after it. The
lock lives on the worker's database connection, so it is correct across
workers and dies with a killed worker; a lock that cannot be released closes
that connection, which ends it. `total` is the worker count less two
(`config.settings.routing_concurrency`) less the two geocoding slots
(`GEOCODE_IN_FLIGHT`), so from five workers up, however the router and the
geocoder are loaded, two workers are left to everything else. Stress tile draws
(`TILES_IN_FLIGHT`) take one of those two - `config.settings.tile_concurrency`,
one at compose's seven workers - and one geocoding request may wait up to a
second for a slot on the other. So with everything running, all seven can be
held, and a worker is free again within about a second: the owner's answer of
2026-09-28, "Free within ~1 s (Recommended)". A small worker count still gets
one routing slot and one tile slot, and keeps fewer free.
"""

from __future__ import annotations

import dataclasses
import ipaddress
import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)

# Rows idle longer than this are deleted. Inside the plan's 30-day ceiling.
RETENTION = timedelta(days=1)

_KEY_SALT = "routemaker/rate-limit/v1"

# The first key of every advisory lock this module takes, so nothing else in
# the database that uses advisory locks can collide with these.
_LOCK_CLASS_TOTAL = 0x524D0000
_LOCK_CLASS_CLIENT = 0x524D1000
# Waiting-room places for a limit with a wait (InFlight.max_waiters).
_LOCK_CLASS_WAIT = 0x524D2000

# How long a refused client is told to wait for a slot. An ordinary route takes
# about a second, one near 150 km from a few seconds to over twenty under load,
# and a long ride from a few seconds warm to over forty cold (review round 3:
# 22.15 s and 26.73 s measured, and one cold /route 43.9 s); two seconds is a
# short first wait rather than the expected time, and the whole-deployment
# case asks for longer because it means every slot is busy.
CLIENT_BUSY_RETRY_S = 2
DEPLOYMENT_BUSY_RETRY_S = 5


@dataclass(frozen=True)
class Limit:
    """`requests` per `window_s` seconds per client, counted under `scope`."""

    scope: str
    requests: int
    window_s: int


@dataclass(frozen=True)
class Decision:
    allowed: bool
    # Seconds until the current window ends; 0 when allowed.
    retry_after_s: int


# PLAN, Moderation and abuse limits: routing is 60 per minute per user, and the
# unauthenticated paths are 60 per minute per client address. A signed-out
# planner is both, so it is the one figure.
ROUTING = Limit(scope="route", requests=60, window_s=60)

# The road network around a route, for the phone to search with no signal (POST
# /api/offline/network; off-grid riding, 2026-11-12): fetched once at Start ride and once per new
# route, so a few a minute is plenty. Our default, unmeasured.
OFFLINE_NETWORK = Limit(scope="offline-network", requests=12, window_s=60)
# The region packs' list (GET /api/offline/packs): a small file read, asked when Settings opens
# the packs and before a download. Our default, unmeasured.
OFFLINE_PACKS = Limit(scope="offline-packs", requests=30, window_s=60)
# The docks and stops kept with a fallback map (GET /api/offline/places): one request a square, all
# of a map's squares in one go (the largest has 209), about once a day. Our default, unmeasured.
OFFLINE_PLACES = Limit(scope="offline-places", requests=240, window_s=60)

# Reach (POST /api/reach): counted apart from ROUTING, so a rider trying Reach's settings never
# spends the budget Go's plans and a ride's re-routes need; the routing slots are shared all
# the same (ROUTING_IN_FLIGHT). REACH counts the requests, REACH_ISOCHRONES the router calls
# they make, one each, as each is made (`take`); one answered from the cache costs nothing.
REACH = Limit(scope="reach", requests=60, window_s=60)
REACH_ISOCHRONES = Limit(scope="reach-isochrone", requests=60, window_s=60)

# A superseded plan cancelled (POST /api/route/cancel, core.plan_cancel; routing audit S7,
# the owner 2026-10-27): one per Go edit made while a full plan runs, never more than the
# plans sent, so ROUTING's figure, counted apart so an edit does not spend it twice.
PLAN_CANCEL = Limit(scope="plan-cancel-req", requests=60, window_s=60)

# The page asking which step its plan is on (GET /api/route/progress/<plan id>,
# core.plan_progress): one every two seconds while a plan runs; a read of the shared cache.
PLAN_PROGRESS = Limit(scope="plan-progress", requests=60, window_s=60)

# The figures behind the (i) graphs on Plan's ride type card (POST /api/ride-figures,
# core.ride_figures): arithmetic alone, no router or database call. Compare asks twice a pick.
RIDE_FIGURES = Limit(scope="ride-figures", requests=60, window_s=60)

# Go asking whether the calmer-route search's later look found a calmer route (GET
# /api/route/calmer/<token>, core.calmer_later): one every few seconds for at most two minutes
# a plan (five for typed places), counted apart from routing; a read of the shared cache, no
# router call.
CALMER_LATER = Limit(scope="calmer-later", requests=60, window_s=60)

# The nearest bikeshare stations (POST /api/bikeshare/stations, OWNER-DECISIONS 466a): the list is
# asked for when a start or an end is placed or moved, so a minute of dragging a point can ask
# for several; it reads the shared one-minute copy of the operator's feed, never the feed itself.
BIKESHARE_STATIONS = Limit(scope="bikeshare-stations", requests=60, window_s=60)

# The docks in the map's view (GET /api/bikeshare/docks, or /systems zoomed out): asked about
# once a minute while a bikeshare ride type's map is shown, and again after the map moves, so a
# minute of panning asks for several; each reads the shared copies, never the feeds themselves.
BIKESHARE_DOCKS = Limit(scope="bikeshare-docks", requests=120, window_s=60)

# The closures in the map's view (GET /api/closures/map, v0.12.0): after each move and every
# few minutes, like the docks.
CLOSURES_MAP = Limit(scope="closures-map", requests=120, window_s=60)

# The rated junctions in the map's view at its closest zooms (GET /api/junctions/rated): after
# each move there, like the closures.
JUNCTIONS_RATED = Limit(scope="junctions-rated", requests=120, window_s=60)

# What a rated junction's rating rests on (GET /api/junctions/facts): one a card opened, like the
# road panel, which it asks the router as.
JUNCTIONS_FACTS = Limit(scope="junctions-facts", requests=60, window_s=60)
JUNCTIONS_FACTS_BURST = Limit(scope="junctions-facts-10s", requests=20, window_s=10)

# A short map link followed (POST /api/share/resolve, v0.7.0): one per link shared or pasted.
SHARE_RESOLVE = Limit(scope="share-resolve", requests=30, window_s=60)

# The stress tiles, counted apart from routing so that looking at the map never
# spends the routing budget (nor routing the tiles'). PLAN's 60 per minute is a
# figure for requests a person makes one at a time; a map makes them by the
# screenful. A 1920x1080 view of 512-pixel tiles is up to 5 x 4 = 20 tiles,
# and every zoom step or long pan fetches most of a screenful again: a minute
# of zooming in and out four levels and panning, in a 1920x1080 window with an
# empty cache, fetched 87 (2026-09-27, against the first promoted build). 600
# a minute is several times that, for a household or an office behind one
# address; the browser's cache (five minutes, then a 304 that draws nothing) keeps
# a return to a place from counting twice in those minutes. This is above PLAN's
# 60 for unauthenticated paths, which a map could not work inside.
TILES = Limit(scope="tiles", requests=600, window_s=60)

# GET /api/coverage, the covered area the map greys out the rest of: one
# request per page load, so PLAN's figure for unauthenticated paths.
COVERAGE = Limit(scope="coverage", requests=60, window_s=60)

# A rail station's times (GET /api/transit/station-times): one request per station card opened,
# each cached by the browser for a minute, so PLAN's figure for unauthenticated paths.
STATION_TIMES = Limit(scope="station-times", requests=60, window_s=60)

# The map's transit layer (GET /api/transit/stops): one request per pan or zoom that leaves the
# snapped box, at rail or bus zooms, cached by the browser for an hour; like a few tiles a minute.
TRANSIT_STOPS = Limit(scope="transit-stops", requests=120, window_s=60)

# Where the next train or bus is (GET /api/transit/next-vehicle, v0.9.0): asked about every 25 s
# by a page whose rider is waiting at a boarding, so a few a minute; room for a second tab.
NEXT_VEHICLE = Limit(scope="next-vehicle", requests=12, window_s=60)

# Place search (GET /api/geocode), signed out by the owner's decision of
# 2026-09-27. PLAN.md:65's figures for the geocoding proxy: "roughly 5 requests
# per second burst and 60 per minute", "since ... a typeahead box does not need
# more". The burst is counted first, so a request it refuses does not also
# spend the minute.
GEOCODE_BURST = Limit(scope="geocode-s", requests=5, window_s=1)
GEOCODE = Limit(scope="geocode", requests=60, window_s=60)

# Place names for route points (GET /api/reverse). A plan opened from a link
# asks for a name for each of its points at once - up to 25 - so the burst is
# sized to let that through in one go, while the minute keeps PLAN.md:65's 60.
REVERSE_BURST = Limit(scope="reverse-10s", requests=30, window_s=10)
REVERSE = Limit(scope="reverse", requests=60, window_s=60)

# What is known about the road at a map spot (GET /api/segment-info, OWNER-DECISIONS 441a):
# one request per right-click or long press, so PLAN.md:65's 60 a minute, with a burst
# for a rider clicking along a street.
SEGMENT_INFO_BURST = Limit(scope="segment-info-10s", requests=20, window_s=10)
SEGMENT_INFO = Limit(scope="segment-info", requests=60, window_s=60)
# The scenic roads near a point (GET /api/scenic-roads, v0.12.3): an assistant's few asks
# while it shapes a ride, each a wider read than the road panel's, so a budget of their own.
SCENIC_ROADS_BURST = Limit(scope="scenic-roads-10s", requests=5, window_s=10)
SCENIC_ROADS = Limit(scope="scenic-roads", requests=20, window_s=60)
CLIMBS_NEAR_BURST = Limit(scope="climbs-near-10s", requests=5, window_s=10)
CLIMBS_NEAR = Limit(scope="climbs-near", requests=20, window_s=60)
INTERVALS_NEAR_BURST = Limit(scope="intervals-near-10s", requests=5, window_s=10)
INTERVALS_NEAR = Limit(scope="intervals-near", requests=20, window_s=60)
# The Survey spots layer (GET /api/survey/spots, /api/survey/near; core.survey_spots): one per
# map move with the layer on, so the map's own pace; answers are one per spot a rider fills in.
SURVEY_SPOTS = Limit(scope="survey-spots", requests=120, window_s=60)
# The corridor report's ways along a line (POST /api/corridor; core.corridor): one or two a
# report. Our default, unmeasured.
CORRIDOR = Limit(scope="corridor", requests=30, window_s=60)
# The gaps near a spot: a read of up to tens of thousands of ways (our default, unmeasured).
GAPS = Limit(scope="gaps", requests=10, window_s=60)
SURVEY_ANSWERS = Limit(scope="survey-answer", requests=60, window_s=3600)
# The road panel's street photo (GET /api/street-photo, v0.7.0): one per panel opened, as above.
STREET_PHOTO = Limit(scope="street-photo", requests=60, window_s=60)
# The rider's own latest suggestion for the road (GET /api/stress-suggestions/mine): one per
# panel opened by a signed-in rider, as above, kept apart so it never eats the panel's budget.
MY_SUGGESTION = Limit(scope="my-suggestion", requests=60, window_s=60)

# One climb's elevation profile (GET /api/climbs/{id}/profile): one request per climb card
# opened, a router call the first time a climb is asked for and kept after. PLAN.md:65's 60.
CLIMB_PROFILE = Limit(scope="climb-profile", requests=60, window_s=60)

# One mountain-bike trail's elevation profile (GET /api/trails/{way}/profile): one request per
# trail tapped, a router call the first time a way is asked for and kept after.
TRAIL_PROFILE = Limit(scope="trail-profile", requests=60, window_s=60)

# Who the visitor is (GET /api/me: three yes/no flags the road panel asks once when it
# opens) and the road panel's stress editor (core.stress_edits), both counted per client
# address before anything else about the request is looked at, so a refused or anonymous
# request still costs one upsert and nothing more. The editor's writes are then counted per
# signed-in account as well (STRESS_EDIT_WRITES): 60 an hour, the plan's figure, which is
# far above what one admin changing roads by hand does.
ME = Limit(scope="me", requests=120, window_s=60)
STRESS_EDIT_CLIENT = Limit(scope="stress-edit-ip", requests=120, window_s=60)
STRESS_EDIT_WRITES = Limit(scope="stress-edit", requests=60, window_s=3600)
# A rider's suggestions (core.suggestions): 10 an hour per account, plenty for someone
# reporting the roads of one ride, and a cap on anyone filling the review list.
SUGGEST_WRITES = Limit(scope="stress-suggest", requests=10, window_s=3600)
# An instance admin's review of the suggestions (approve, delete, send to Discord): their own
# count, larger than the editor's 60, so reviewing a backlog never blocks editing.
SUGGEST_REVIEW_WRITES = Limit(scope="stress-suggest-review", requests=200, window_s=3600)
# Review mode's reads (core.stress_review; GET /api/review/*), counted apart from the road
# panel's editor: an admin holding an arrow key in the table asks for a road's card, facts and
# street photo several times a second (the card's fetch waits for the key to settle, but a
# careful pass is still a few requests a road), so 600 a minute per address. Its rulings are
# counted per account (800 an hour: a batch is one request, so far above a working session)
# and per address, each in its own count, never the editor's.
REVIEW_READS = Limit(scope="review-read", requests=600, window_s=60)
REVIEW_RULINGS = Limit(scope="review-ruling", requests=800, window_s=3600)
REVIEW_RULINGS_CLIENT = Limit(scope="review-ruling-ip", requests=240, window_s=60)
# A rider saving their own My Go (core.api my_go_save): one account's own settings, so a cap only on
# a script hammering it; a rider changing them by hand saves a few times.
MY_GO_WRITES = Limit(scope="my-go", requests=60, window_s=3600)
# A rider's saved settings and saved routes (v0.7.0; core.api account_settings_save and the
# /api/me/routes writes): the page saves settings a couple of seconds after a change settles,
# and a rider saves, renames and deletes routes by hand, so 240 an hour is a cap on a script only.
ACCOUNT_WRITES = Limit(scope="account", requests=240, window_s=3600)
# Trips over the planner's limit started or tried again (core.long_trips): each can take the
# standard router's memory for several whole searches. Our default.
LONG_TRIP_STARTS = Limit(scope="long-trip", requests=10, window_s=3600)
# A route shared with its exact line (POST /api/shared-routes, core.shared_routes; v0.7.0): one
# per Share press, signed out or in, so 30 an hour per client is a cap on a script only. Opening
# one (GET /api/shared-routes/{id}) is one per link opened: PLAN's 60 a minute.
SHARED_ROUTE_WRITES = Limit(scope="shared-route", requests=30, window_s=3600)
SHARED_ROUTE_READS = Limit(scope="shared-route-read", requests=60, window_s=60)
# The site's own MCP connector (core.connector; v0.10.0). Its sign-in pages and discovery
# documents per address: an assistant's servers make these calls for many riders from few
# addresses, so the address limits are wide and the work is counted per rider (CONNECTOR_CALLS,
# by the rider's own in-process address, as their plans and saves are).
CONNECTOR_ADDRESS = Limit(scope="connector-ip", requests=600, window_s=60)
# Registration is once per app, not per rider (an identical app gets its first row back), but
# claude.ai registers for every rider from the same few addresses, so the cap is wide.
CONNECTOR_REGISTER = Limit(scope="connector-register", requests=600, window_s=3600)
CONNECTOR_CALLS = Limit(scope="connector-calls", requests=300, window_s=3600)
# Featured routes posts refused through the connector because the route touches the admin's
# Home (core.connector InProcessApi.draft_post): after the third in a day, no post drafts at all
# until the day is out, so the refusal cannot be used to trace the Home circle. Checked at no
# cost before each draft, counted at each such refusal.
CONNECTOR_POST_HOME = Limit(scope="connector-post-home", requests=2, window_s=86400)
# A shared link fetched for its preview (GET /s/{id} and its image, core.share_preview): a chat
# app's fetchers share few addresses, so twice the reads.
SHARE_PREVIEWS = Limit(scope="share-preview", requests=120, window_s=60)
# A shared route's map in another site's page (GET /embed/{id}, core.route_embed): one per map
# shown, apart from the previews' count (our default).
EMBEDS = Limit(scope="route-embed", requests=120, window_s=60)
# A connector draft's picture opened from its link (GET /mcp/gpx/<token>.png, core.route_picture):
# drawn on each open, about a second of a worker or a few on a long ride, so a few a minute from
# one address (our default; a rider shares it, the people they share it with open it once).
ROUTE_PICTURES = Limit(scope="route-picture", requests=6, window_s=60)
# One phone cue image a link (core.cue_cards, about a quarter second each): a route's set opened
# one after another (our default, unmeasured).
CUE_CARDS = Limit(scope="cue-cards", requests=30, window_s=60)
# A kept line checked against the closures in force (POST /api/closures/check): asked when a
# saved or shared route opens, on Start ride and before a download, so a few a minute at most.
CLOSURE_CHECK = Limit(scope="closure-check", requests=30, window_s=60)
# Whether the closures in force changed (GET /api/closures/stamp): asked once a minute by a ride
# (Stephen 2026-11-12), so 20 a minute is a cap on a script.
CLOSURES_STAMP = Limit(scope="closures-stamp", requests=20, window_s=60)
# Weather along a route (POST /api/weather/check, core.weather): asked when a route shows, on Start
# and every 5 minutes in a ride, so 20 a minute is a cap on a script.
WEATHER_CHECK = Limit(scope="weather-check", requests=20, window_s=60)
# POST /api/weather/hours (core.ride_weather): one ask per route shown before Start, so an edit
# in Plan never uses up the weather lines' own limit above. Our default, unmeasured.
WEATHER_HOURS = Limit(scope="weather-hours", requests=20, window_s=60)
# POST /api/usage (core.usage): a ride, walk or run started; a rider starts a few a
# day. Our default, unmeasured.
USAGE = Limit(scope="usage", requests=10, window_s=60)
# A report sent to DC 311 from Ride mode (POST /api/report311, core.dc311; v0.7.0 "Go riding
# fixes" item 3): a rider reports a pothole or two on a ride, so 10 an hour is a cap on a script.
REPORT_311 = Limit(scope="report-311", requests=10, window_s=3600)

# Riders' feedback (POST /api/feedback, core.feedback): a few a client an hour, and a ceiling for
# the whole site so a flood cannot fill the owner's forum (our defaults, unmeasured).
FEEDBACK = Limit(scope="feedback", requests=5, window_s=3600)
FEEDBACK_ALL = Limit(scope="feedback-all", requests=60, window_s=3600)
FEEDBACK_STATUS = Limit(scope="feedback-status", requests=60, window_s=60)
# The same sends per signed-in account (core.dc311: sending is signed in only), so an account
# moving between addresses still has the one budget.
REPORT_311_ACCOUNT = Limit(scope="report-311-user", requests=10, window_s=3600)
# Whether Ride mode's 311 reports go from here (GET /api/report311): asked once when Ride mode
# opens, and it hands out a send ticket; PLAN's 60 a minute for unauthenticated paths.
REPORT_311_STATUS = Limit(scope="report-311-status", requests=60, window_s=60)
# Riders' snow and ice reports (POST /api/winter-reports; core.winter_reports): no account is
# read, so the client's address is the only brake: 30 an hour, a long icy ride's worth (our
# default, unmeasured). The look for a report to clear, asked as the menu opens: PLAN's 60.
WINTER_REPORT = Limit(scope="winter-report", requests=30, window_s=3600)
WINTER_REPORT_NEAR = Limit(scope="winter-report-near", requests=60, window_s=60)
# DC's plow status for the map in a storm (GET /api/plowed-streets): asked beside the reports, so
# a count of its own; PLAN's 60 a minute.
PLOWED_STREETS_NEAR = Limit(scope="plowed-streets-near", requests=60, window_s=60)
# Mass Ride and Group Ride links (/api/rides/*, core.ride_presence): a whole ride's phones can
# share one carrier address. Reads and writes are counted apart. A read keeps nothing, so reads
# may be many: 1,800 a minute per address is 20 marshals reading every 2 s (600) and 100 more
# watching every 5 s (1,200). Writes make riders, so they are fewer: 720 a minute is 20 marshals
# posting every 2 s (600) with room for alerts, and still a ceiling on a script: in a
# dot's 2 minutes one address can make at most 1,440 riders, short of a ride's 1,500
# (ride_presence.MAX_RIDERS_PER_RIDE), so it cannot fill a ride on its own. Writes are
# also counted per ride, in the ride's own state (ride_presence.RIDE_WRITES_PER_MINUTE), so no
# row here names a ride.
RIDE_LINKS = Limit(scope="ride-link", requests=1800, window_s=60)
RIDE_POSTS = Limit(scope="ride-post", requests=720, window_s=60)
# Signing in and out (core.auth_views): a sign-in is two requests (the start and Discord's
# callback), so 30 a minute per address is a cap on a script only.
SIGN_IN = Limit(scope="sign-in", requests=30, window_s=60)
# The approved Mass Ride hazards (GET /api/mass-hazards, core.mass_hazards): the front end
# asks once when the Mass Ride map opens and again after an admin's approval (it does not
# poll), usually a 304; 60 a minute is PLAN's figure for unauthenticated paths.
MASS_HAZARDS = Limit(scope="mass-hazards", requests=60, window_s=60)


def _normalise(candidate: str) -> str | None:
    try:
        address = ipaddress.ip_address(candidate.strip())
    except ValueError:
        return None
    if address.version == 6:
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def client_address(request) -> str:
    """The client this request is counted against; see the module docstring."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded.strip():
        normalised = _normalise(forwarded.split(",")[-1])
        if normalised is not None:
            return normalised
    return _normalise(request.META.get("REMOTE_ADDR", "")) or "unknown"


def client_key(address: str) -> str:
    """A keyed digest of the address: stable per client, not the address."""
    return salted_hmac(_KEY_SALT, address, algorithm="sha256").hexdigest()


_HIT = """
INSERT INTO rate_limit_window AS w (scope, client, window_start, hits)
VALUES (
    %(scope)s,
    %(client)s,
    to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %(window)s) * %(window)s),
    %(cost)s
)
ON CONFLICT (scope, client) DO UPDATE SET
    hits = CASE WHEN w.window_start = EXCLUDED.window_start
        THEN w.hits + %(cost)s ELSE %(cost)s END,
    window_start = EXCLUDED.window_start
RETURNING
    w.hits,
    ceil(extract(epoch FROM w.window_start + make_interval(secs => %(window)s)
                            - clock_timestamp()))::integer
"""


def hit(limit: Limit, client: str, cost: int = 1) -> Decision:
    """Count one request by `client` against `limit`, as `cost` requests, and say whether
    it may proceed."""
    with connection.cursor() as cursor:
        cursor.execute(
            _HIT, {"scope": limit.scope, "client": client, "window": limit.window_s, "cost": cost}
        )
        hits, remaining = cursor.fetchone()
    if hits <= limit.requests:
        return Decision(allowed=True, retry_after_s=0)
    return Decision(allowed=False, retry_after_s=min(limit.window_s, max(1, int(remaining))))


_TAKE = """
INSERT INTO rate_limit_window AS w (scope, client, window_start, hits)
VALUES (
    %(scope)s,
    %(client)s,
    to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %(window)s) * %(window)s),
    %(cost)s
)
ON CONFLICT (scope, client) DO UPDATE SET
    hits = CASE WHEN w.window_start = EXCLUDED.window_start
        THEN w.hits + %(cost)s ELSE %(cost)s END,
    window_start = EXCLUDED.window_start
WHERE (CASE WHEN w.window_start = EXCLUDED.window_start
        THEN w.hits + %(cost)s ELSE %(cost)s END) <= %(requests)s
RETURNING w.hits
"""

_LEFT_S = """
SELECT ceil(extract(epoch FROM window_start + make_interval(secs => %(window)s)
                           - clock_timestamp()))::integer
FROM rate_limit_window WHERE scope = %(scope)s AND client = %(client)s
"""


def take(limit: Limit, client: str, cost: int = 1) -> Decision:
    """Count `cost` against `limit` for `client` only where it fits: unlike `hit`, a refusal
    counts nothing, so what was refused is never spent."""
    params = {
        "scope": limit.scope,
        "client": client,
        "window": limit.window_s,
        "cost": cost,
        "requests": limit.requests,
    }
    with connection.cursor() as cursor:
        cursor.execute(_TAKE, params)
        if cursor.fetchone() is not None:
            return Decision(allowed=True, retry_after_s=0)
        cursor.execute(_LEFT_S, params)
        row = cursor.fetchone()
    remaining = limit.window_s if row is None or row[0] is None else row[0]
    return Decision(allowed=False, retry_after_s=min(limit.window_s, max(1, int(remaining))))


def purge_expired() -> int:
    """Delete rows idle for longer than `RETENTION`; returns how many.

    Called by the worker's membership sweep, every six hours.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "DELETE FROM rate_limit_window WHERE window_start < clock_timestamp() - %s",
            [RETENTION],
        )
        return cursor.rowcount


def rate_limited(limit: Limit, cost: int = 1):
    """A view decorator: count the request (as `cost` requests: one that plans more than
    one route), and answer 429 with Retry-After instead of calling the view once the
    client's budget is spent.

    Applied outside any body parsing, so a refused request costs one upsert and
    nothing else.
    """

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            key = client_key(client_address(request))
            decision = hit(limit, key) if cost == 1 else hit(limit, key, cost)
            if not decision.allowed:
                response = JsonResponse(
                    {"error": "Too many requests from this address; try again shortly."},
                    status=429,
                )
                response["Retry-After"] = str(decision.retry_after_s)
                return response
            return view(request, *args, **kwargs)

        wrapped.limits = limit
        return wrapped

    # What it counts, for the test that every route is limited (tests/test_ratelimit.py).
    decorator.limits = limit
    return decorator


def user_rate_limited(limit: Limit):
    """Like `rate_limited`, but counted per signed-in account rather than per address:
    an admin changing roads from a phone and a laptop shares one budget, and two accounts
    behind one address do not. The key is a digest of the application's own user id (never
    the Discord id), the way an address is kept as a digest. Applied after the session is
    checked; a request with no account falls back to its address."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            user = getattr(request, "user", None)
            who = (
                f"user:{user.pk}"
                if user is not None and getattr(user, "is_authenticated", False)
                else client_address(request)
            )
            decision = hit(limit, client_key(who))
            if not decision.allowed:
                response = JsonResponse(
                    {"error": "Too many changes in the last hour; try again later."},
                    status=429,
                )
                response["Retry-After"] = str(decision.retry_after_s)
                return response
            return view(request, *args, **kwargs)

        wrapped.limits = limit
        return wrapped

    # What it counts, for the test that every route is limited (tests/test_ratelimit.py).
    decorator.limits = limit
    return decorator


@dataclass(frozen=True)
class InFlight:
    """At most `per_client` requests per client, and at most the deployment's
    `settings.<total_setting>` requests in all, running at once under `scope_id`.

    A client's slots beyond its first are granted only while the pool is
    roomy: a further slot is taken only if at least `ROOM_FOR_OTHERS` of the
    deployment's slots would still be free after it. On a pool of three - the
    compose default - that means one route per client, so filling the pool
    takes three addresses rather than two; on a larger host a household behind
    one NAT address gets a second route while the pool has room for everyone
    else.
    """

    scope_id: int
    per_client: int
    total_setting: str
    client_busy: str = "This address already has a route being planned; try again shortly."
    deployment_busy: str = "The planner is busy; try again in a few seconds."
    client_retry_s: int = CLIENT_BUSY_RETRY_S
    deployment_retry_s: int = DEPLOYMENT_BUSY_RETRY_S
    # How long a request waits for a slot before it is refused, polling every
    # WAIT_STEP_S. Routing refuses at once (0): a route holds its slot for
    # seconds, and the planner waits out the Retry-After instead. Geocoding
    # waits: its slots are held for tens of milliseconds, so a short wait turns
    # a collision into a slightly slower answer rather than "busy".
    wait_s: float = 0.0
    # How many requests may wait at once, across the deployment. A waiting
    # request holds a gunicorn worker without holding a slot, so an unbounded
    # waiting room spends the workers the slots keep free: with Photon stalled
    # and 12 searches waiting, /healthz took 5.4 s (round-2 review). Beyond
    # this many, a request is refused at once.
    max_waiters: int = 0
    # Another pool's scope_id whose deployment slots this one takes, or None for its own:
    # a lower-priority pool sharing another's slots, with clients of its own.
    total_scope_id: int | None = None
    # How many of the deployment's slots must still be free once this request holds one
    # (at most all but one of a smaller pool, `_free_beside`); fewer, and it is refused at
    # once (503). 0: no such rule.
    leave_free: int = 0
    # A lower pool's scope_id (one slot per client) whose slots `leave_free` does not count as
    # taken: it gives way to this one at once (the calmer-route look, core.calmer_later).
    outranks: int | None = None

    @property
    def total(self) -> int:
        return int(getattr(settings, self.total_setting))

    @property
    def total_class(self) -> int:
        """The advisory-lock class of the deployment slots this pool takes."""
        return _LOCK_CLASS_TOTAL + (
            self.scope_id if self.total_scope_id is None else self.total_scope_id
        )


def search_slots() -> tuple[int, ...]:
    """Place search may take any geocoding slot, the last first."""
    return tuple(reversed(range(GEOCODE_IN_FLIGHT.total)))


def name_slots() -> tuple[int, ...]:
    """Point names take only the first geocoding slot, so a plan being named
    - up to 25 lookups in a row - never holds the slot a search needs (the
    round-1 review's two-visitor probe: 5 of 10 searches "busy" while another
    visitor's link was named). With one slot in all, names share it."""
    return (0,)


# A client's second slot must leave at least this many deployment slots free.
ROOM_FOR_OTHERS = 2

# Up to two per client while the pool is roomy (see InFlight). The front end
# keeps one route in flight and sends the next only when it has an answer, so a
# single visitor never needs the second; it is there for several people behind
# one address.
#
# A plan refused because every routing slot is taken is told to try again in
# ROUTING_BUSY_RETRY_S, not DEPLOYMENT_BUSY_RETRY_S (routing speed 2026-12-13, item 5):
# an ordinary plan holds its slot for about a second, so five seconds was mostly
# waiting. Retry-After is whole seconds, so 2, not 1.5; it is the same pace as a
# client's own busy refusal (CLIENT_BUSY_RETRY_S), and each retry is refused at once
# for the price of the slot lock's queries, inside ROUTING's 60 a minute.
ROUTING_BUSY_RETRY_S = 2
ROUTING_IN_FLIGHT = InFlight(
    scope_id=1,
    per_client=2,
    total_setting="ROUTING_CONCURRENCY",
    deployment_retry_s=ROUTING_BUSY_RETRY_S,
)

# Go's More direct and Calmer (POST /api/route/neighbours): routing's own deployment slots,
# at the lowest priority, so they never delay or refuse a plan or a ride's re-route (on a
# pool of two, beta's, only the rider's own: another rider's plan meanwhile can be held
# back up to its Retry-After). One per
# client, in a client class of their own (a route from the same rider is not refused for
# them). A slot is taken only while the pool is idle enough that ROOM_FOR_OTHERS slots stay
# free beside it (on a pool of two, beta's, one: `_free_beside`), last slot first, and the
# request is refused at once otherwise: the page leaves the options out.
NEIGHBOURS_IN_FLIGHT = InFlight(
    scope_id=5,
    per_client=1,
    total_setting="ROUTING_CONCURRENCY",
    total_scope_id=ROUTING_IN_FLIGHT.scope_id,
    leave_free=ROOM_FOR_OTHERS,
    # Never refused for the calmer-route look (CALMER_LATER_IN_FLIGHT), which gives way to them.
    outranks=7,
    client_busy="Route options are already being planned for this address.",
    deployment_busy="The planner is busy; route options are left out.",
)


def neighbour_slots() -> tuple[int, ...]:
    """Routing's deployment slots, the last first, for the route options."""
    return tuple(reversed(range(NEIGHBOURS_IN_FLIGHT.total)))


# The calmer-route search's later look (core.calmer_later; the owner, 2026-12-19): routing's
# own deployment slots at the lowest priority, as the route options take them, and one look
# at a time in the whole deployment (every look takes the one client lock, `SITE_WIDE`). Taken
# from a thread of the plan's worker, after the plan's own slot is given back.
CALMER_LATER_IN_FLIGHT = InFlight(
    scope_id=7,
    per_client=1,
    total_setting="ROUTING_CONCURRENCY",
    total_scope_id=ROUTING_IN_FLIGHT.scope_id,
    leave_free=ROOM_FOR_OTHERS,
)
SITE_WIDE = 0


# The container's memory as the kernel counts it (cgroup v2, then v1): (limit file, stat file, the
# stat's line for memory in use that cannot be dropped as cache).
MEMORY_FILES = (
    ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.stat", "anon"),
    (
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
        "/sys/fs/cgroup/memory/memory.stat",
        "total_rss",
    ),
)
# Past this share of its limit the container's memory is tight (our default, unmeasured). The
# OOM killer acts on the container's total, so that is what is read. Not lower: beta's api sat
# near 76% with its six workers holding memory from earlier plans (2026-12-23), so 75% would
# have kept the corridor read and the far look off most of the time.
MEMORY_TIGHT_SHARE = 0.9


def memory_tight() -> bool:
    """Whether the container uses past MEMORY_TIGHT_SHARE of its memory limit (anonymous memory,
    not cache); False where there is no limit or it cannot be read."""
    for limit_file, stat_file, line in MEMORY_FILES:
        try:
            with open(limit_file) as f:
                limit = f.read().strip()
            with open(stat_file) as f:
                used = next((int(v) for k, v in (r.split() for r in f) if k == line), None)
        except (OSError, ValueError):
            continue
        # cgroup v1 writes "no limit" as a huge number.
        if not limit.isdigit() or int(limit) >= 1 << 60 or used is None:
            return False
        return used > MEMORY_TIGHT_SHARE * int(limit)
    return False


def take_background(limit: InFlight, client: int) -> list | None:
    """`limit`'s slots for work no request waits on, on this thread's connection: the pairs
    held, to hand to `release`, or None (nothing held) where they cannot be had now."""
    held: list = []
    try:
        if _take(limit, client, held):
            return held
    except BaseException:
        release(held)
        raise
    release(held)
    return None


def deployment_free(limit: InFlight) -> int:
    """How many of the deployment slots `limit` takes are free now."""
    with connection.cursor() as cursor:
        return limit.total - _held_in_class(cursor, limit.total_class)


def routing_crowded(request=None) -> bool:
    """Whether no routing slot is free beside the plan's own: a long trip then waits its turn
    (api `_long_queued`). Counted free: the lower-priority work (the calmer-route look, which
    gives way at once, and the route options), and the slot of the plan `request` replaces
    (`replaces_plan`), cancelled already, while that plan still holds it. Never on a pool of
    one."""
    limit = ROUTING_IN_FLIGHT
    if limit.total <= 1:
        return False
    with connection.cursor() as cursor:
        taken = _held_in_class(cursor, limit.total_class)
        for lower in (CALMER_LATER_IN_FLIGHT, NEIGHBOURS_IN_FLIGHT):
            taken -= _held_in_class(cursor, _client_class(lower))
        if request is not None and getattr(request, "replaces_plan", False):
            client = _client_lock_id(client_key(client_address(request)))
            # The client's routing plans beside this one: the replaced plan's at most.
            taken -= max(0, min(1, _held_by_client(cursor, limit, client) - 1))
    return limit.total - taken < 1


def riders_planning(own_long: bool = False) -> bool:
    """Whether a rider's plan, or their route options, holds a routing slot now: a very long trip
    (core.long_trips) waits for them. Not the calmer-route look, which waits as it does.
    `own_long`: the long-ride slot is the asker's own."""
    with connection.cursor() as cursor:
        held = _held_in_class(cursor, ROUTING_IN_FLIGHT.total_class)
        held -= _held_in_class(cursor, _client_class(CALMER_LATER_IN_FLIGHT))
        held += _held_in_class(cursor, LONG_ROUTING_IN_FLIGHT.total_class) - own_long
    return held > 0


def _held_by_client(cursor, limit: InFlight, client: int) -> int:
    """How many of `limit`'s client slots `client` holds now (`_take`'s client locks)."""
    classes = [_client_class(limit) + slot for slot in range(limit.per_client)]
    cursor.execute(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted "
        "AND objsubid = 2 AND classid = ANY(%s::oid[]) AND objid = %s::bigint::oid "
        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())",
        # The lock's second key as pg_locks shows it: unsigned.
        [classes, client & 0xFFFFFFFF],
    )
    return int(cursor.fetchone()[0])


def running(limit: InFlight) -> int:
    """How many of `limit`'s requests hold their slots now (by their first client lock)."""
    with connection.cursor() as cursor:
        return _held_in_class(cursor, _client_class(limit))


def _client_class(limit: InFlight) -> int:
    return _LOCK_CLASS_CLIENT + limit.scope_id * 64


# Long rides (owner decision of 2026-09-26: planned, with a signed-out visitor
# asked to confirm first) hold a worker for up to 50 s each. How many run at
# once is the implementation's choice, not the owner's: at most one per client
# and one in the whole deployment, on top of the ordinary slots.
LONG_ROUTING_IN_FLIGHT = InFlight(
    scope_id=2,
    per_client=1,
    total_setting="LONG_ROUTING_CONCURRENCY",
    client_busy="A long ride is already being planned from this address; try again shortly.",
    deployment_busy="A long ride is already being planned; try again in a few seconds.",
)

# Stress tiles drawn from the segment table rather than served from the tile
# cache (core.tile_cache). A draw holds a gunicorn worker for as long as
# PostgreSQL takes, and the ops review of round 1 measured one address, inside
# its 600 a minute, holding all five workers with cold z10 draws for 50 s -
# routing and /healthz with them. So a draw takes a slot: at most
# `settings.TILE_CONCURRENCY` in the deployment (what routing's and
# geocoding's slots leave of the worker count less one, at least one), at most
# two per client while the
# pool is roomy. A refused tile
# is answered at once with Retry-After: 1, and the front end asks again later,
# backing off, with at most two tile requests of its own in flight
# (frontend/src/lib/stressProtocol.ts), so a refusal is a wait and not a blank
# tile. Cache hits take no slot.
TILES_IN_FLIGHT = InFlight(
    scope_id=3,
    per_client=2,
    total_setting="TILE_CONCURRENCY",
    client_busy="This address is already drawing stress tiles; try again in a moment.",
    deployment_busy="The stress map is busy; try again in a moment.",
    client_retry_s=1,
    deployment_retry_s=1,
)


# The road network around a route for the phone's offline way back (POST /api/offline/network,
# off-grid riding): a PostGIS read of up to 5 s and a few MB built in Python, so it takes a
# slot as a tile draw does, from the tiles' own deployment slots (TILE_CONCURRENCY: no worker
# beyond what the pools already hold), one per client, in a client class of its own. Refused
# at once; the phone asks again after the Retry-After (frontend lib/offlineWayBack.ts). Load
# protection: a burst of these never holds more workers than the tile pool's.
OFFLINE_NETWORK_IN_FLIGHT = InFlight(
    scope_id=6,
    per_client=1,
    total_setting="TILE_CONCURRENCY",
    total_scope_id=TILES_IN_FLIGHT.scope_id,
    client_busy="The road network for offline riding is already being fetched for this address.",
    deployment_busy="The road network for offline riding is busy; try again in a moment.",
    client_retry_s=2,
    deployment_retry_s=2,
)


# Place search and place names, one slot per client and `GEOCODE_CONCURRENCY`
# in all (two, see settings), so a stalled Photon holds two workers at most,
# plus at most `max_waiters` waiting for them. The front end keeps one
# geocoding request in flight at a time.
GEOCODE_IN_FLIGHT = InFlight(
    # 3 is wip/tiles's TILES_IN_FLIGHT; tests/test_ratelimit.py holds every
    # InFlight's scope_id apart, since two pools on one id share their locks.
    scope_id=4,
    per_client=1,
    total_setting="GEOCODE_CONCURRENCY",
    client_busy="A place search from this address is already running; try again shortly.",
    deployment_busy="Place search is busy; try again in a moment.",
    wait_s=1.0,
    # One: on 7 workers 3 routes + 2 lookups leave two, one of them the tile
    # draw's; the waiter may hold the other for up to a second, and a worker is
    # free again within that second (the owner's answer of 2026-09-28, "Free
    # within ~1 s"). With two waiters both spare workers were held and /healthz
    # waited 5.4 s behind them (round-3 stall probe).
    max_waiters=1,
)

# How often a waiting request tries for a slot again.
WAIT_STEP_S = 0.05

# A plan that replaces one of the same client's still running (core.plan_cancel; routing
# audit S7, approved by the owner 2026-10-27): the plan it replaces has been told to stop and
# gives its slots back within about one router call, so instead of being refused at once the
# new plan may wait a moment for them, as geocoding does. On beta's pool of two the old plan
# holds the client's slot, and the new plan would otherwise be refused (429, or 503 with
# another rider on the other slot) and held back for its Retry-After. One such waiter in the
# deployment, so the workers the slots leave free stay free within about a second.
REPLACE_WAITERS = 1


def replacing(limit: InFlight, wait_s: float) -> InFlight:
    """`limit` for a request that replaces one of its client's still running: the same
    slots, with a wait of `wait_s` and a waiting room of REPLACE_WAITERS."""
    return dataclasses.replace(limit, wait_s=wait_s, max_waiters=REPLACE_WAITERS)


def _client_lock_id(client: str) -> int:
    """The client's key as a signed 32-bit integer, the advisory lock's second key."""
    value = int(client[:8], 16)
    return value - (1 << 32) if value >= 1 << 31 else value


def _try(cursor, pair) -> bool:
    cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", list(pair))
    return bool(cursor.fetchone()[0])


def _take_one(cursor, candidates) -> tuple[int, int] | None:
    for pair in candidates:
        if _try(cursor, pair):
            return pair
    return None


def _held_in_class(cursor, lock_class: int) -> int:
    """How many advisory locks of `lock_class` are held in this database, by
    anyone. pg_locks shows the whole server's, and an advisory lock is per
    database, so another database's locks in the same class are not ours."""
    cursor.execute(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted "
        "AND objsubid = 2 AND classid = %s::oid "
        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())",
        [lock_class],
    )
    return int(cursor.fetchone()[0])


def _release(pairs) -> None:
    """Unlock each pair; if one cannot be unlocked, close the connection.

    A session lock lasts as long as its connection, and with CONN_MAX_AGE the
    connection outlives the request, so a slot that could not be released
    would stay taken for that worker's next requests. Closing the connection
    ends every lock it still holds - whether the failure was a lost connection,
    which has released them already, or anything else - and Django opens a new
    one on next use.
    """
    for pair in pairs:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s, %s)", list(pair))
        except Exception:  # noqa: BLE001 - whatever failed, closing ends the locks
            logger.warning(
                "could not release in-flight slots %s; closing the connection to end them",
                pairs,
                exc_info=True,
            )
            try:
                connection.close()
            except Exception:  # noqa: BLE001 - Django has dropped the connection anyway
                logger.warning("closing the connection failed too", exc_info=True)
            return


def _busy(status: int, retry_after_s: int, message: str) -> JsonResponse:
    response = JsonResponse({"error": message}, status=status)
    response["Retry-After"] = str(retry_after_s)
    return response


def acquire(
    request, limit: InFlight, *, slots: tuple[int, ...] | None = None
) -> tuple[list, JsonResponse | None]:
    """Take a deployment slot and a client slot for `request` under `limit`.

    Returns the pairs held, to hand to `release`, and a refusal to send
    instead of running the request, or None. On a refusal nothing is held.
    The deployment slot is taken first, so the count of what is free already
    includes this request. `slots` names the deployment slots this request
    may take, in the order it tries them (all of them by default); a limit
    with a `wait_s` tries again until that has passed.
    """
    client = _client_lock_id(client_key(client_address(request)))
    deadline = time.monotonic() + limit.wait_s
    waiting: list = []
    try:
        return _acquire(limit, client, slots, deadline, waiting)
    finally:
        release(waiting)


def _waiting_room(limit: InFlight, waiting: list) -> bool:
    """Take one of `limit`'s waiting places into `waiting`; false if all are taken."""
    if limit.max_waiters <= 0:
        return True
    with connection.cursor() as cursor:
        place = _take_one(
            cursor, [(_LOCK_CLASS_WAIT + limit.scope_id, n) for n in range(limit.max_waiters)]
        )
    if place is None:
        return False
    waiting.append(place)
    return True


def _acquire(limit: InFlight, client: int, slots, deadline: float, waiting: list):
    first = True
    while True:
        held: list = []
        try:
            if _take(limit, client, held, slots):
                return held, None
        except BaseException:
            # A failure between the two takes would otherwise leave the first
            # held on a connection that outlives the request.
            release(held)
            raise
        deployment_full = not held
        release(held)
        if time.monotonic() + WAIT_STEP_S > deadline:
            break
        if first and not _waiting_room(limit, waiting):
            break
        first = False
        time.sleep(WAIT_STEP_S)
    if deployment_full:
        return [], _busy(503, limit.deployment_retry_s, limit.deployment_busy)
    return [], _busy(429, limit.client_retry_s, limit.client_busy)


def _take(limit: InFlight, client: int, held: list, slots=None) -> bool:
    """Take the slots into `held`; true if the request may run. False with
    nothing held means the deployment is full, false with the deployment slot
    held means the client is."""
    total_class = limit.total_class
    client_class = _client_class(limit)
    order = range(limit.total) if slots is None else slots
    with connection.cursor() as cursor:
        shared = _take_one(cursor, [(total_class, slot) for slot in order])
        if shared is None:
            return False
        taken = _held_in_class(cursor, total_class)
        if limit.outranks is not None:
            taken -= _held_in_class(cursor, _LOCK_CLASS_CLIENT + limit.outranks * 64)
        if limit.leave_free and limit.total - taken < _free_beside(limit):
            # Too few left beside it: refused as a full deployment, holding nothing.
            _release([shared])
            return False
        held.append(shared)
        if _try(cursor, (client_class, client)):
            held.append((client_class, client))
            return True
        free_after = limit.total - _held_in_class(cursor, total_class)
        if free_after >= ROOM_FOR_OTHERS:
            mine = _take_one(
                cursor,
                [(client_class + slot, client) for slot in range(1, limit.per_client)],
            )
            if mine is not None:
                held.append(mine)
                return True
    return False


def _free_beside(limit: InFlight) -> int:
    """How many deployment slots must stay free beside one this pool takes: its
    `leave_free`, but never the whole rest of a smaller pool. Beta's 6 workers give
    routing 2 slots, and leaving 2 free beside a third that does not exist refused
    Go's route options every time (the owner, 2026-10-26: "I have yet to get any other
    option for Go than the default"). One is always left, so a pool of one is never
    taken."""
    return max(1, min(limit.leave_free, limit.total - 1))


def release(held) -> None:
    _release(held)


def in_flight_limited(limit: InFlight, slots=None, wait_for=None):
    """A view decorator: hold `limit`'s slots for the request, or refuse it -
    429 when this client already has its routes running, 503 when the
    deployment has `total` running. `slots`, a callable, names the deployment
    slots the request may take (see `acquire`). `wait_for`, a callable given the
    request: seconds it may wait for a slot (`replacing`), 0 for `limit`'s own."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            wait_s = wait_for(request) if wait_for is not None else 0
            taking = replacing(limit, wait_s) if wait_s > 0 else limit
            if slots is None:
                held, refusal = acquire(request, taking)
            else:
                held, refusal = acquire(request, taking, slots=slots())
            if refusal is not None:
                return refusal
            try:
                return view(request, *args, **kwargs)
            finally:
                release(held)

        wrapped.limits = limit
        return wrapped

    # What it counts, for the test that every route is limited (tests/test_ratelimit.py).
    decorator.limits = limit
    return decorator
