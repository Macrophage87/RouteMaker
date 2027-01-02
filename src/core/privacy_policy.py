"""The privacy policy (Google Play asks for a privacy policy's web address for the Android app).

One public page, GET /privacy, in the delete-account page's frame (`account_deletion._page`), and
linked from it and from Settings > About. It says, most important first, what the site and the
phone app (mobile/) collect, keep and send, and to whom. Every claim is the code's; where each one
comes from:

- Location: Ride mode's positions stay on the device (frontend/src/RideMode.tsx, "Privacy"); the
  app uses location only while on screen when asked, or during a ride, never with
  background-location permission (mobile/README.md, "Privacy"; mobile/test/config.test.mjs); a
  route request carries points in its body, and the logs keep no query (docs/DEVELOPMENT.md,
  "Logs and the rider's position"); answers are held in memory 2 minutes (core.route_cache), 5
  for a calmer look whose points are all typed places (core.calmer_later.KEEP_TYPED_S), the
  router's own answers for such a plan 30 (core.router_memo.TYPED_TTL_S); the last
  location, rounded, stays on the device so the map opens there (frontend/src/lib/openingView.ts).
- Group and Mass Ride: core.ride_presence (sealed values only, memory only; dots, alerts and a
  leader's path 2 minutes, nothing longer)
  and frontend/src/RideGroup.tsx (only while sharing and the page is in front, near the route);
  every ride link carries a key and is sealed end to end (frontend/src/lib/rideSeal.ts), a ride
  post's link too (core.route_posts.ride_key).
- Discord sign-in: core.discord_oauth (identify scope, no token kept) and core.models.User (the
  Discord id and dates only); the bot's role cache: core.membership.
- What an account keeps: core.models MyGo, AccountSettings (frontend/src/lib/accountSettings.ts,
  weight included), Report311Log, SavedRoute and SavedRouteVersion (an opened GPX file's text as
  it came, frontend/src/lib/gpxImport.ts), SurveyTally (two counts only; the answered spots are
  frontend/src/lib/surveySpots.ts SURVEY_DONE_KEY, on the device), and ConnectorGrant and
  ConnectorDraft (core.connector).
- Trips over the planner's limit: core.long_trips and core.models.LongTrip (KEPT, 7 days after the
  trip's state last changed; the rider's weight and speed are among its dials,
  core.long_trips.DIALS), offered only with settings.LONG_TRIPS, so the text says "where this site
  offers trips over 124 mi". The start and the end are ones the rider typed or picked: the page
  says so (core.api LongTripIn.places), and an assistant's are names, never coordinates
  (mcp/routemaker_mcp.py plan_long_trip).
- Shared links: core.shared_routes (keeping, no weight, owner only) and core.share_preview (Home
  left out of the preview).
- Suggestions: core.suggestions (the tap snapped onto the road), core.junction_suggestions (the
  junction), core.mass_hazards (the spot dropped, the account for the admin only),
  core.suggestion_post (the Discord poll names nobody), approved hazards public on the Mass Ride
  map without the reporter (core.mass_hazards.approved_layer), the audit log's rows for a
  rider's own contributions unlinked on deletion (core.account_deletion.CONTRIBUTIONS),
  core.survey_spots and core.rerate_agent (answers with no account; one answer per spot per day by
  SurveyAnswerCode, a one-way code under the day's SurveyDaySalt, both pruned once their day is
  over, at each answer and nightly, so within 2 days; an agreed re-rate applied
  by `apply_agreed`), core.winter_reports (a spot, a day and
  a level; no account, no time; a per-row digest of the page's random token),
  core.signed_out_suggestions (a salted daily hash, kept 24 hours and pruned at each send and
  nightly, so within 2 days); 311: core.report_log (core.dc311's server send is off: the site
  has no DC311_API_KEY, so the policy names none). Recent places:
  frontend/src/lib/recentPlaces.ts (RECENT_PLACES_DAYS).
- What the browser and the server contact: the Content-Security-Policy (Caddyfile, `connect-src
  'self'`), core.street_photo, core.gbfs, core.wmata_live, core.closure_sources (agencies' feeds
  and the OSM API), core.weather (points rounded to 0.01 degree, answers 2 minutes in memory),
  core.feedback (a post to the project's Discord), the connector's who_lives_along
  (mcp/routemaker_mcp.py tracts_along, ACS_MAX_POINTS to TIGERweb); spoken directions are the
  browser's speechSynthesis (frontend/src/lib/rideOutput.ts), which may use an online voice.
- Device storage: frontend/src/lib/rideResume.ts and rideStats.ts (a ride's totals and the
  streets ridden, each with a point on the route line, never a fix), corridor.ts
  (CORRIDOR_KEEP_MS).
- Daily usage totals: core.usage (a day, a tool's name and a count; nothing else).
- Logs, limits and backups: docker/api-entrypoint.sh and config.access_log (the access log's
  format; tile paths logged as `/tiles/<kind>/:zxy`), core.ratelimit,
  config.procrastinate (BACKUP_KEEP, BACKUP_MAX_AGE, BACKUP_EXCLUDED_TABLES, perform_backup's
  encryption), scripts/beta/backup-s3.sh (the copies at Amazon S3, MAX_AGE_S; fewer on the
  server, RM_BACKUP_LOCAL_KEEP); sessions:
  core.revocation and core.auth_views (Sign out, Sign out everywhere).
- Discord roles: core.membership (PURGE_NEVER_SIGNED_IN_AFTER, 30 days).
- Garmin: core.garmin (the encrypted token, offered only with core.garmin.COURSES_WIRED),
  core.garmin_views (connect, Disconnect, Garmin's deregistration notice), core.garmin_courses
  (the course sent, and GarminLink.courses, which course each saved route was sent as). Garmin's
  developer program reviews this page before an app may connect riders.
- Wahoo: core.wahoo (the encrypted token, offered where the Wahoo keys are set),
  core.wahoo_views (connect, Disconnect, removing the routes sent when the account is deleted),
  core.wahoo_routes (the route sent, and WahooLink.routes, the Wahoo routes sent). Wahoo's API
  agreement asks for a privacy policy and for deletion on request.
- Hosting: settings.PRIVACY_HOSTING, the deployment's own (Garmin asks that every party storing
  riders' data be named).

Change the page when the code changes what it collects. It names no host: every address is a path
on the site itself.
"""

from __future__ import annotations

from html import escape

from django.conf import settings
from django.views.decorators.http import require_safe

from . import account_deletion

PATH = account_deletion.PRIVACY_PATH
TITLE = "RouteMaker privacy policy"
# Change with the text: the date a rider reads as when this page last said something new.
LAST_UPDATED = ("2027-01-02", "January 2, 2027")
# Unless the deployment sets PRIVACY_CONTACT (an e-mail address or a web address).
CONTACT = "Questions, or a request about your data: ask the site's owner on Discord."
CONTACT_LEAD = "Questions, or a request about your data: "
# Unless the deployment sets PRIVACY_OPERATOR (who runs the site), the page names nobody.
OPERATOR_LEAD = "RouteMaker is run by "
NO_ADS = "No ads, no tracking, and nothing about you is sold or shared for marketing."
# core.usage (the owner, 2026-11-13: "Yes to anonymous data totals").
USAGE_TOTALS = (
    "The server counts how many times each tool is used each day, such as routes planned, "
    "searches and rides started. Only the day, the tool and the number are kept: no route, place, "
    "account, internet address or time of day."
)
# Every company that gets something about a rider, as the sections below say.
OTHER_COMPANIES = (
    "Other companies get data only where this page says so: Discord (sign-in, feedback posts and "
    "server roles), Google or Apple if you sign in with them, Garmin or Wahoo if you connect them, "
    "an AI assistant app you connect, Anthropic (closure notices, and survey answers with no "
    "account), Amazon (encrypted backups), and your browser’s or phone’s speech and voice "
    "services."
)
IN_THE_US = "RouteMaker is run from the United States, and your data is stored and handled there."
# Unless the deployment sets PRIVACY_HOSTING (the hosting provider's name).
HOSTING = (
    "The site's owner runs the server and its database, at home or with a hosting company, which "
    "stores the data only to run the site."
)
HOSTING_LEAD = "The server and its database run at "
HOSTING_TAIL = ", which stores the data only to run the site."
GARMIN_NO_AI = "Nothing from Garmin is sold, shared, given to AI services, or used to train AI."
WAHOO_NO_AI = "Nothing from Wahoo is sold, shared, given to AI services, or used to train AI."
WHERE_YOU_ARE = (
    "Your location is used on your device to plan and guide your ride. The server keeps no "
    "record of where you are, only places you choose to save, share or plan a trip over 124 mi "
    "(200 km) between, and, while you share a Group or Mass Ride, your encrypted dot and alerts "
    "for 2 minutes."
)


def _p(text: str) -> str:
    return f"<p>{escape(text)}</p>"


def _ul(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"


def _details(summary: str, items: list[str]) -> str:
    """A section's technical detail, closed until opened (summary first, the rest behind it)."""
    return f"<details><summary>{escape(summary)}</summary>{_ul(items)}</details>"


# The encryption in full (Stephen 2026-10-29: "Put the full technical specification in the expand,
# since nothing is secret except the key"). The code is frontend/src/lib/rideSeal.ts (rides) and
# config.procrastinate perform_backup (backups); test_privacy_policy checks the numbers against it.
RIDE_CRYPTO_SUMMARY = "How sharing and its encryption work (technical details)"
# Group and Mass Ride: how a ride works, in the technical box with the cryptography.
RIDE_DETAILS = [
    "A ride post's Group or Mass Ride link carries its key too, so anyone who can read the post "
    "can see the dots and alerts of that ride. The server keeps that key with the post, and the "
    "post keeps it when its route changes; a post changed between Group Ride and Mass Ride gets a "
    "new one.",
    "Share ride and Share live make you the ride leader, shown as a dot from the start of your "
    "ride. On a shared ride, you and anyone who chooses to be shown are shown on or off the route, "
    "so riders who get separated can find each other. When the ride ends, so does your dot, and "
    "the next ride asks again (a ride leader is shown again when they ride on).",
    "Your dot is sent again as soon as you move on from Home or from a spot you stayed in. The "
    "leader's route and path go about every 2 minutes, and only those with the link see them.",
    "Speak, the microphone at the top of Send alert, uses your browser's speech recognition: the "
    "browser's maker (Google for Chrome, Apple for Safari) turns the recording into text. In the "
    "Android app, the phone's own speech input (Google's on most phones) does. The words stay in "
    "the box until you tap Send. The microphone in Go's Where to? box works the same way: what "
    "you say is turned into text there and searched like typed words.",
]

RIDE_CRYPTO = [
    "The ride's key: 16 random bytes from the browser's cryptographic random source "
    "(crypto.getRandomValues), or, for a ride post's link, from the server's (Python's secrets "
    "module), written as 22 base64url characters in the link's fragment as k= (an older link's "
    "key of 32 bytes, 43 characters, still works). Every ride link "
    "carries one. The fragment, the part after #, is never sent to any server by a browser. "
    "Nothing about the method is secret; only the key is.",
    "From the key, HKDF with SHA-256 (salt “routemaker ride seal v1”) derives two things: with "
    "info “ride id”, 256 bits written as 64 hex digits, the name the server knows the live ride "
    "by; with info “ride key”, an AES-GCM key of 256 bits, which the browser keeps "
    "non-extractable (Web Crypto). The ride id cannot be turned back into the key.",
    "Each dot, alert and leader path is written as JSON, padded with spaces to a whole number "
    "of 128 bytes (a dot), 512 bytes (an alert) or 4,096 bytes (a path), so its size does not "
    "give away a role, an alert's kind or the length of its words, then encrypted with "
    "AES-256-GCM under a fresh random 12-byte nonce. Its kind and the ride id are bound in as "
    "associated data, so a dot cannot be passed off as an alert, or one ride's data as "
    "another's. What is sent is the nonce, the ciphertext and GCM's 128-bit tag, in base64url.",
    "Each phone sends its position as its GPS measures it, to 6 decimal places of a degree "
    "(about 4 in, 0.1 m), encrypted, and an alert's spot the same way; a leader's route and "
    "ridden path go to 5 decimal places (about 3 ft, 1 m), at most 600 points each. A phone "
    "sends nothing outside the map's area, and merges matching alerts as it reads them. The "
    "server refuses a position or alert that is not encrypted.",
    "Each phone posts under its own random code for the ride (16 random bytes). A ride leader's "
    "link also carries lead=, the first 16 bytes of the SHA-256 of the leader's code as 22 "
    "base64url characters (the phone sends the server the same 16 bytes as 32 hex digits), so "
    "riders can tell which dot is the leader's; only the leader's phone, which holds the code, "
    "can post as that dot.",
    "What the server still sees: the ride id, each phone's random code, when and how often "
    "phones send and ask, the padded sizes, each dot's age and which one is the leader's, and "
    "the internet address a request comes from, as for any page. It cannot read a dot, an alert "
    "or the leader's live path, except on a ride whose key it made or was given and keeps: a "
    "ride post's Group or Mass Ride link, and a ride link an AI assistant app planned or opened "
    "(kept with that app's draft). A Share ride or Share live link is also a shared route: its "
    "planned line is kept on the server like any shared link (see Shared links). Roam's Share "
    "live is not: with no planned route, it keeps none.",
    "Nightly database backups are encrypted with age to the owner's X25519 public key; the "
    "matching private key is kept on the owner's computer, not on the server, so the server can "
    "write a nightly backup but never read one. Encrypted copies are also kept at Amazon S3 (the "
    "newest six days) and on the owner's computer (at most seven). The copies taken just "
    "before RouteMaker is updated are not encrypted; they stay on the server for less than a "
    "week.",
    "RouteMaker is open source (MIT license), so anyone can check this: the ride encryption is "
    "frontend/src/lib/rideSeal.ts in github.com/Macrophage87/RouteMaker.",
]


SUMMARY = (
    f'<p>Last updated: <time datetime="{LAST_UPDATED[0]}">{LAST_UPDATED[1]}</time>.</p>'
    + _ul(
        [
            NO_ADS,
            "You can use RouteMaker without an account.",
            WHERE_YOU_ARE,
            "Signing in with Discord, Google or Apple keeps an account number from that service, "
            "not your name or email, and what you choose to save.",
        ]
    )
    + (
        f'<p>You can delete your account at any time: <a href="{account_deletion.PATH}">'
        "Delete your account</a>.</p>"
    )
)

SECTIONS: list[tuple[str, str]] = [
    (
        "Your location",
        _p(
            "RouteMaker uses your location only when you ask: Use my location, Ride mode "
            "(turn-by-turn directions), and sharing your dot on a Group or Mass Ride."
        )
        + _p(
            "In the Android app, location is used while the app is on screen when you ask for "
            "it; from Start ride to End ride it also keeps going with the screen locked, with the "
            "“Riding with RouteMaker” notification showing. The app never asks for "
            "location all the time."
        )
        + _p("Your position goes to the server only for these, and is not stored:")
        + _ul(
            [
                "planning or re-planning a route from where you are;",
                "naming a place, or finding the nearest water, restroom, food, repair, "
                "campsite or bikeshare docks;",
                "a Detour search (a way round something ahead);",
                "the weather along your route;",
                "in Roam (riding with no set route), where you are, every 5 minutes;",
                "with Download maps on Wi-Fi on, which map squares to fetch: the one you are in "
                "and those near it, each about 17 mi (28 km) tall, never your exact position;",
                "finding which 311 website covers a problem you log;",
                "Group or Mass Ride sharing (below).",
            ]
        )
        + _p(
            "The server keeps a route in memory for 2 minutes (up to 5 while it looks for a "
            "calmer route between places you typed or picked), then forgets it."
        )
        + _p(
            "If you typed or picked every point, and none is near your location or Home, the "
            "routing engine’s answers stay in memory for up to 30 minutes."
        )
        + _p(
            "Where this site offers trips over 124 mi (200 km), the server plans one while you are "
            "away, so you can close the page. It can start and end only at places you typed or "
            "picked, your Home or a Favorite, never at your live location."
        )
        + _p(
            "The trip’s places, night stops and route are kept with your account until 7 days "
            "after planning finishes, stops or waits for you to pick a way, then deleted. Cancel "
            "deletes them at once. They are left out of backups."
        )
        + _p(
            "A route’s link holds its points, so a route planned from your location carries "
            "it to whoever you send the link to; RouteMaker says so before you share."
        ),
    ),
    (
        "Group and Mass Ride sharing",
        _ul(
            [
                "Off until you choose to show yourself as a dot, and only while RouteMaker is on "
                "screen and you are within a quarter mile (400 m) of the route.",
                "Your position is encrypted on your phone, kept only in the server’s memory, "
                "never on disk or in a log, and dropped 2 minutes after it was sent.",
                "Other riders on the same ride see an unnamed dot. No account or name is sent: "
                "your phone makes a new random code for each ride.",
                "An alert you send keeps your spot, encrypted, for 2 minutes, or until you clear "
                "it.",
                "Every ride link carries a key: Share ride, Share live (in Roam too) and every "
                "Group or Mass Ride link. The key is in the part of the link after #, which "
                "browsers never send to a server.",
                "Your phone encrypts your dot, your alerts and the leader’s path with that key "
                "before sending them. The server holds them only as scrambled text it cannot "
                "read. It still sees when a phone on the ride sends or asks, as for any page.",
                "The server can read a ride only when it keeps that ride’s key: a ride post’s "
                "ride, or a ride that an AI assistant app you connected planned or opened.",
                "Your dot is not sent within 500 ft (150 m) of the Home you saved, or after an "
                "hour in one spot.",
                "As leader, your phone also sends your route and the path you have ridden, less "
                "its first 650 ft (200 m). The server keeps each in memory for 2 minutes.",
            ]
        )
        + _details(RIDE_CRYPTO_SUMMARY, RIDE_DETAILS + RIDE_CRYPTO),
    ),
    (
        "If you sign in",
        _ul(
            [
                "RouteMaker asks Discord only for your identity.",
                "It keeps your Discord account number and when your account was made; each "
                "sign-in records when it was last used.",
                "Not your name, email, picture or servers.",
                "Discord’s sign-in tokens are thrown away, not kept.",
            ]
        )
        + _p(
            "If the site’s owner connects a Discord server, its bot keeps which of that "
            "server’s roles each member has, as numbers, to decide what they may do on the site. "
            "For members who have never signed in, this is deleted after 30 days."
        )
        + _p(
            "The bot also reads road closure notices that the server’s owner posts or forwards to "
            "one channel, or that come from a channel it follows. Anthropic’s Claude reads the "
            "words, not who wrote them, to put closures on the map."
        )
        + _p(
            "If you sign in with Google or Apple, or link them to your account, RouteMaker asks "
            "only for an account number. It keeps that number scrambled with a secret key, so it "
            "matches your next sign-in and can't be looked up anywhere else, and when it was "
            "linked."
        )
        + _p("It keeps no Google or Apple name, email, picture or token. Unlinking deletes it.")
        + _p("With your account, RouteMaker keeps what you save, private to you:")
        + _ul(
            [
                "Saved routes: the line, its streets, start, end and stops, ride type and "
                "settings, name and date, your tags, whether it is archived, when you last opened "
                "it, and earlier versions. When My routes is full, a new save deletes the route "
                "archived longest ago; Add GPX never does.",
                "Saved routes are checked against new road closures, so My routes can warn you.",
                "A route from a GPX file you opened or added also keeps the file as it came, with "
                "any times, heart rate or other data in it.",
                "Settings: favorite ride types, the ride types you make, ride type and dials, map "
                "layers, the layers you save by name or for a ride type, your riding speed for "
                "each ride type, your units, and your rider and bike weight.",
                "My Go: the view the app opens in, your ride type, and Home (one point and its "
                "label).",
                "Favorites: the places you save, Work among them (each one point and its name).",
                "Trips over 124 mi (200 km): their places, night stops, settings (your weight’s "
                "total and riding speed too, if set) and route, for 7 days. One you save to My "
                "routes is kept like any saved route.",
                "Your 311 log (below).",
                "Your survey count (two numbers). Which spots you answered stays on your device.",
                "The AI assistant apps you connected, with the routes each one planned that you "
                "have not saved (drafts), for a week.",
            ]
        )
        + _p(
            "Your weight is optional. It is used only to estimate speed and effort on your "
            "routes, never to judge your health, and you can clear it at any time in Settings."
        )
        + _p(
            "Only your weight’s total, rounded to whole kilograms, goes with a route request; it "
            "is never in a link, a shared route or a log. Signed out, all of these stay on your "
            "device instead."
        ),
    ),
    (
        "If you connect Garmin",
        _p("Connecting a Garmin account is your choice, in Settings. It works like this:")
        + _ul(
            [
                "Send to Garmin then adds the course to your Garmin Connect account directly, "
                "without opening the Garmin Connect app.",
                "RouteMaker keeps only Garmin’s sign-in token for your account, encrypted, "
                "your Garmin account number, which Garmin course each saved route was sent as (so "
                "sending it again updates that course), and when you connected and last sent a "
                "course.",
                "It uses them only to send the courses you choose.",
                "Other than your account number, it never reads your activities, health data or "
                "anything else from Garmin.",
                GARMIN_NO_AI,
                "Settings shows whether you are connected. Disconnect there at any time: "
                "RouteMaker deletes the token and tells Garmin. Deleting your account does the "
                "same. Disconnect in Garmin Connect instead, and RouteMaker deletes it when Garmin "
                "says so.",
                "That connection is all RouteMaker keeps from Garmin, so there is nothing else to "
                "see, correct or export. To fix it, disconnect and connect again.",
            ]
        ),
    ),
    (
        "If you connect Wahoo",
        _p("Connecting a Wahoo account is your choice, in Settings. It works like this:")
        + _ul(
            [
                "Send to Wahoo then adds the route to your Wahoo app directly, with its turn "
                "cues, and the app sends it to your Wahoo bike computer.",
                "RouteMaker keeps only Wahoo’s sign-in token for your account, encrypted, your "
                "Wahoo account number, which Wahoo routes it sent (so sending a saved route again "
                "updates it, and deleting your account removes them), and when you connected and "
                "last sent a route.",
                "It uses them only to send the routes you choose.",
                "Other than your account number, it never reads your rides, workouts, plans or "
                "anything else from Wahoo.",
                WAHOO_NO_AI,
                "Settings shows whether you are connected. Disconnect there at any time: "
                "RouteMaker deletes the token and withdraws its access at Wahoo. The routes "
                "already sent stay in your Wahoo app.",
                "Deleting your account does the same, and also deletes from Wahoo up to 100 routes "
                "RouteMaker sent through that connection; any it could not reach stay in your "
                "Wahoo app, to delete there.",
                "That connection is all RouteMaker keeps from Wahoo, so there is nothing else to "
                "see, correct or export. To fix it, disconnect and connect again.",
            ]
        ),
    ),
    (
        "If you connect an AI assistant app",
        _ul(
            [
                "The routes it plans go to that app and its maker, under their own privacy policy.",
                "It can plan routes, add them to My routes, and read your saved routes when you "
                "ask it to plan from one (an app connected before it could do this cannot, until "
                "you connect it again).",
                "If you allow it when you connect, it can also tag, archive and restore your saved "
                "routes, and when My routes is full, a route it saves replaces your "
                "longest-archived one. Otherwise it cannot change or delete them.",
                "When you ask about light and weather for a ride, it uses the same weather check "
                "as Ride.",
                "Each route it plans gets a link that opens it, and a GPX download link if asked; "
                "anyone with a link can open it. Both work for a week.",
                "A trip over 124 mi (200 km) it plans is kept with your account as one you plan is "
                "(see Your location), also after you disconnect the app.",
                "Disconnecting the app in Settings, or signing out everywhere, deletes its unsaved "
                "routes at once, and their links stop working.",
            ]
        ),
    ),
    (
        "Shared links",
        _ul(
            [
                "Share keeps the route under a random link. Anyone with the link can open it.",
                "Shared signed in, the link records your account, so only you can turn it off. "
                "Shared signed out, it records nothing of you.",
                "Your weight is taken out. A route from a GPX file you opened keeps the file as "
                "it came, with any times, heart rate or other data in it, and anyone with the "
                "link can download it.",
                "When a route starts, ends or stops at your Home, the preview a chat app shows "
                "leaves out the part near it.",
                "Copy embed code makes a shared link too. Any website can show its map, visitors "
                "can open the route with its name, stop names and notes, and each view counts as "
                "an open. Routes that start, end or stop at your Home can't be embedded.",
                "A link is kept a year after it was last opened, unless, signed in, you choose "
                "to keep it permanently or until a date.",
                "A link you turn off loses its route and only says it was turned off.",
            ]
        ),
    ),
    (
        "Suggestions and reports",
        _ul(
            [
                "A suggestion for a road or junction, or a Mass Ride hazard, keeps the road, your "
                "level and your reason. Signed in, your account is kept with it for the site’s "
                "admin only.",
                "A road suggestion also keeps the point on the road nearest where you tapped; a "
                "junction suggestion keeps the junction; a Mass Ride hazard keeps no spot.",
                "Once approved, a Mass Ride hazard is shown to everyone on the Mass Ride map, with "
                "its level, its road and your reason, never who sent it.",
                "The admin may post a suggestion as a poll on Discord. The poll names nobody.",
                "Signed out, a suggestion keeps no account. To limit sends, your device is counted "
                "by a one-way code made from your internet address and the day, deleted within 2 "
                "days. Email addresses and phone numbers are taken out of what you type.",
                "Sent from the end of a ride (a road that felt different from its rating, or a "
                "road you found closed), a suggestion keeps the road and the day, never the time "
                "or your path, and no account. Your device's count for the day keeps the road only "
                "as a one-way code, deleted within 2 days.",
                "A survey spot is a road riders are asked to check. An answer keeps the spot, the "
                "day, your answers and a time range such as AM rush, never the time or your "
                "account. A one-way code of your account and the spot, deleted within 2 days, "
                "stops a second answer the same day.",
                "Each night an AI rater (Anthropic's Claude) reads a spot's recent answers, with "
                "no account, and may re-rate the road. Where a second check agrees, the new "
                "rating goes on the map.",
                "A snow or ice report keeps the spot (to about 3 ft, 1 m), the day (never the "
                "time) and the level you picked, and no account, signed in or not.",
                "For a week, every rider sees a report on the map, to about 36 ft (11 m). Reports "
                "are deleted after two years.",
                "Opening the report menu sends your spot once, to see whether there is a report "
                "to clear; it is not kept.",
                "The 311 log keeps each problem you log: what it is, the road’s name, its GPS "
                "position, the day (not the time) and your note. It stays on your device, and with "
                "your account when signed in. RouteMaker shows which city or county 311 website "
                "takes it; you send it yourself.",
                "Ride posts (Featured routes) are the site owner’s own write-ups of rides. Their "
                "photos show where they were taken. If you are in one and want it removed or "
                "blurred, contact the owner and it will be.",
                "Send feedback (Settings, About) posts what you type to the project’s Discord "
                "server, with the app’s version, your browser’s name, the ride type, the language, "
                "and whether you were in Go or Plan and in the Android app. Never where you are.",
                "This site keeps none of your feedback; Discord keeps the post, and those who can "
                "read that channel see it.",
            ]
        )
        + _details(
            "Snow and ice reports (technical details)",
            [
                "A report shows with its level and its age in days. Routes near it cost more, "
                "less each day; a report from today or yesterday plans a route through it for "
                "ice.",
                "For two years, a spot reported on several days counts a little as a place that "
                "ices; then the reports are deleted. A report that the spot is clear marks it "
                "cleared and takes it off the map.",
                "The app sends a random mark it makes each time it opens, so that two reports "
                "of one spot from one phone on one day count once.",
                "The server keeps only a one-way digest of that mark and the report's own "
                "random key, different on every report, so it cannot link your reports to each "
                "other or to you. The mark itself is never kept.",
            ],
        ),
    ),
    (
        "Who else is contacted",
        _p(
            "Your browser and the app talk only to this site: the map, place search and routing "
            "run on the site’s own servers."
        )
        + _p(
            "The exceptions: Discord’s, Google’s or Apple’s pages when you sign in, Garmin’s or "
            "Wahoo’s pages when you connect them, links you choose to open (such as Google Street "
            "View, a street photo on Mapillary or a 311 website), and a course file you hand to "
            "Garmin Connect."
        )
        + _p(
            "Spoken directions use your browser’s or phone’s own voice. Some voices run online "
            "at the browser’s or phone’s maker (Google’s voices in Chrome, for one), so the "
            "words of each direction may go there."
        )
        + _p("The site’s server contacts, with nothing about you:")
        + _ul(
            [
                "Mapillary, for a street photo: a small box around a point on the road, never "
                "your position.",
                "WMATA and other transit agencies’ live feeds and timetables, for trains, buses "
                "and elevator outages. SEPTA gets the name of the Regional Rail station whose "
                "card you open, nothing about you.",
                "The National Weather Service and Open-Meteo, for weather alerts, rain and the "
                "hourly forecast along your route: points on it rounded to about 0.7 mi (1.1 km), "
                "never your exact position. Answers are kept 2 minutes, by the rounded point.",
                "NOAA, for tide times where your route runs by tidal water: asked by tide "
                "station only. To find the station, the server reads points along your route "
                "every 0.25 mi (400 m); it keeps and logs none of them.",
                "The bikeshare operator’s public feeds, for docks and bikes.",
                "Road, park and transit agencies’ closure notices, and OpenStreetMap, for "
                "closures and roadworks.",
                "The Census Bureau, when an AI assistant app asks who lives along a route: up to "
                "20 points along that route.",
                "Discord, to finish your sign-in, for the bot (roles and closure notices), and for "
                "feedback you send.",
                "Anthropic’s Claude, to read closure pages and notices, and survey answers with no "
                "account.",
                "Google or Apple, to finish a sign-in with them.",
            ]
        )
        + _p("Where you connect Garmin, the server also contacts Garmin:")
        + _ul(
            [
                "Your Garmin sign-in token: to finish connecting, to keep you connected, and to "
                "end the connection when you disconnect.",
                "A course you choose to send: the route’s line with its heights, its name, "
                "distance, climb and descent, and the kind of ride.",
            ]
        )
        + _p(
            "Where you connect Wahoo, the server also contacts Wahoo, with your Wahoo sign-in "
            "token and a route you choose to send: its course file with turn cues, its name, "
            "start, distance, climb and descent."
        ),
    ),
    (
        "Cookies and your device",
        _p(
            "Two cookies, both needed for the site to work: one keeps you signed in, one protects "
            "forms. No advertising or tracking cookies."
        )
        + _p(
            "RouteMaker does not track you across websites, sell your data or share it for "
            "advertising, so there is nothing for Do Not Track or Global Privacy Control to "
            "switch off."
        )
        + _p(
            "A sign-in ends after 30 days unused, or after 90 days. Sign out ends it on the "
            "server at once. Sign out everywhere (Settings, Account) ends every sign-in to your "
            "account on every device, and disconnects your AI assistant apps."
        )
        + _p("Your browser or the app keeps, until you clear its storage:")
        + _ul(
            [
                "your settings, Home, weight, offline routes, 311 log and which survey spots you "
                "answered;",
                "your last location, to about 0.7 mi (1.1 km), so the map opens there; it is never "
                "sent;",
                "the last few places you picked in search, for 30 days after each was last picked;",
                "while you are signed in, a copy of your account's Home, Work and favorites, for "
                "searching without a connection, removed when you sign out;",
                "a ride in progress, so it can resume: its planned route and its totals so far "
                "(distance, time, climb and the streets ridden), never your GPS track, with the "
                "link and key of a ride you follow;",
                "the map along your last ride’s route, for riding with no signal, for 24 hours;",
                "the fallback maps you download, with their bikeshare docks and transit stops, "
                "and a list of which parts your rides used and when; the list is never sent;",
                "squares of map data you have looked at, or along a route you kept or rode, each "
                "about 38 mi (61 km) wide, for use with no signal;",
                "in the Android app, the site address.",
            ]
        )
        + _p(
            "A ride in progress is kept until End ride or Not now; after 12 hours it is no longer "
            "offered, and it is removed the next time the app opens."
        )
        + _p(
            "The Android app has no analytics or crash reporting, and its data is left out of "
            "phone backups."
        ),
    ),
    (
        "Server logs",
        _ul(
            [
                "The access logs keep the time, the page asked for without its query, the result, "
                "its size, how long it took and the browser’s name.",
                "No internet address, and no request body, so no route points or positions.",
                "Map tile requests are logged without which part of the map was viewed.",
                "The app’s own logs are capped in size, so old lines are overwritten.",
                "When a request fails, an error log may keep more of it, including the internet "
                "address, until the size-capped log writes over it.",
                "Request limits count a one-way code made from your internet address (or, for "
                "some, your account), deleted within about 30 hours.",
                USAGE_TOTALS,
            ]
        ),
    ),
    # The hosting provider is the deployment's (`hosting`), filled in at request time.
    ("Where your data is kept", ""),
    (
        "How long data is kept",
        _ul(
            [
                "What you save with your account: until you delete it, or the account.",
                "Trips over 124 mi (200 km): 7 days, as above, or until you cancel them.",
                "Group and Mass Ride positions, alerts and a leader's path: 2 minutes. No "
                "position or alert is kept longer.",
                "Shared links: as above.",
                "Survey answers: kept, as the map's evidence. They hold no account. The one-way "
                "code that stops a second answer the same day: within 2 days.",
                "Snow and ice reports: two years.",
                "Daily totals of how often each tool is used: kept. They hold no route, place, "
                "account or time of day.",
                "Database backups: one a night, encrypted, at most the last seven kept, with "
                "copies at Amazon S3 and on the owner's computer. Deleted data leaves them within "
                "a week or, if backups fail for longer, with the next one that succeeds.",
                "Copies taken just before RouteMaker is updated are not encrypted, and are kept "
                "on the server for less than a week. Sign-ins, request limits, the Discord role "
                "list, trips over 124 mi and Garmin and Wahoo connections are left out of backups.",
                "Suggestions already decided stay as the map’s history, with nothing linking "
                "them to you once your account is deleted, in the audit log too.",
                "A note that an account was deleted, and when, under an account number, so a "
                "deleted account cannot be mistaken for a new one.",
            ]
        ),
    ),
    (
        "Deleting your account",
        f'<p><a href="{account_deletion.PATH}">Delete your account</a> on the web, or in the app '
        "under Settings, Account, Delete account. It says what is deleted and what is kept, and "
        "asks once.</p>",
    ),
    (
        "Why RouteMaker may use your data",
        _ul(
            [
                "To give you what you ask for: planning, guiding, saving and sharing routes, and "
                "your account.",
                "With your choice: your location, your weight, and Garmin, Wahoo and AI assistant "
                "connections. You can take that choice back at any time in Settings.",
                "To keep the site working and safe: request limits, error logs, backups, and "
                "keeping decided map suggestions as the map’s history.",
            ]
        )
        + _p(
            "In European law, these are contract, consent and legitimate interests (GDPR "
            "Article 6(1)(b), (a) and (f))."
        ),
    ),
    (
        "Your rights",
        _p(
            "You can ask for a copy of what RouteMaker holds about you, in a reusable format, ask "
            "for it to be corrected or deleted, or ask that it stop or limit using it."
        )
        + _p(
            "Write to the contact below; you get an answer within 30 days, and asking never "
            "changes how RouteMaker treats you. If you disagree with the answer, reply asking for "
            "another look, and you get a second answer within 45 days."
        )
        + _p("In the EU or UK you may also complain to your data protection authority."),
    ),
    (
        "Children",
        _p(
            "RouteMaker is not meant for children under 13, and does not knowingly collect their "
            "data. If you believe a child has given RouteMaker data, contact the owner and it will "
            "be deleted."
        )
        + _p(
            "Where the app mentions kids or children (such as how comfortable a road is for "
            "children), it is meant for parents, guardians and other caretakers planning rides "
            "for the children in their care, not for the children themselves."
        ),
    ),
    (
        "Changes to this page",
        _p(
            "When this page changes, the date at the top changes, and a big change is announced "
            "in the app and on Discord before it takes effect."
        ),
    ),
    # The contact is the deployment's (`contact`), filled in at request time.
    ("Contact", ""),
]


def operator() -> str:
    """Who runs the site: settings.PRIVACY_OPERATOR as a sentence, or, unset, nothing."""
    value = (getattr(settings, "PRIVACY_OPERATOR", "") or "").strip()
    return _p(f"{OPERATOR_LEAD}{value}.") if value else ""


def contact() -> str:
    """The Contact section: who runs the site (settings.PRIVACY_OPERATOR), then
    settings.PRIVACY_CONTACT as a link (an e-mail address or a web address) or as text, or, unset,
    the Discord wording."""
    return operator() + _contact_line()


def _contact_line() -> str:
    value = (getattr(settings, "PRIVACY_CONTACT", "") or "").strip()
    if not value:
        return _p(CONTACT)
    if value.partition(":")[0] in ("https", "http"):
        shown = f'<a href="{escape(value)}">{escape(value)}</a>'
    elif "@" in value and " " not in value:
        shown = f'<a href="mailto:{escape(value)}">{escape(value)}</a>'
    else:
        shown = escape(value)
    return f"<p>{escape(CONTACT_LEAD)}{shown}.</p>"


def hosting() -> str:
    """The Where your data is kept section: settings.PRIVACY_HOSTING named as the host, or, unset,
    the owner-run wording; then that it is all in the United States."""
    value = (getattr(settings, "PRIVACY_HOSTING", "") or "").strip()
    if not value:
        return _p(HOSTING) + _p(OTHER_COMPANIES) + _p(IN_THE_US)
    return _p(f"{HOSTING_LEAD}{value}{HOSTING_TAIL}") + _p(OTHER_COMPANIES) + _p(IN_THE_US)


# The sections whose text is the deployment's, made at request time.
FILLED = {"Contact": contact, "Where your data is kept": hosting}


def body() -> str:
    return SUMMARY + "".join(
        f"<h2>{escape(h)}</h2>{FILLED[h]() if h in FILLED else content}" for h, content in SECTIONS
    )


@require_safe
def page(request):
    """GET or HEAD: the policy, the same for everyone, signed in or not."""
    return account_deletion._page(body(), title=TITLE, privacy=False)
