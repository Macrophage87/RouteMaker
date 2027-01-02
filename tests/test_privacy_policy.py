"""The privacy policy (core.privacy_policy; Google Play's privacy-policy link): one public page,
GET /privacy, in the delete-account page's frame, linked from it and from Settings > About.

The page is the same for everyone, names no host, and leads with what matters most.
"""

from __future__ import annotations

import re
from datetime import timedelta
from html import escape
from pathlib import Path

import pytest
from django.test import override_settings
from test_accounts import addr, signed_in

from core import account_deletion, privacy_policy

db = pytest.mark.django_db(transaction=True)
ROOT = Path(__file__).resolve().parents[1]


def get(client) -> tuple[int, str, object]:
    r = client.get(privacy_policy.PATH, **addr())
    return r.status_code, r.content.decode(), r


@db
class TestPage:
    def test_it_is_public_and_says_what_matters_first(self, client) -> None:
        status, body, r = get(client)
        assert status == 200 and r["Content-Type"].startswith("text/html")
        assert f"<h1>{escape(privacy_policy.TITLE)}</h1>" in body
        # Inverted pyramid: no ads and the deletion link come before the first section.
        first_section = body.index("<h2>")
        assert body.index(escape(privacy_policy.NO_ADS)) < first_section
        assert body.index(f'href="{account_deletion.PATH}"') < first_section
        assert body.index(escape(privacy_policy.WHERE_YOU_ARE)) < first_section
        assert body.index(f'<time datetime="{privacy_policy.LAST_UPDATED[0]}">') < first_section
        assert "Last updated: <time" in body

    def test_it_says_you_send_311_reports_yourself_and_the_server_sends_none(self, client) -> None:
        # The owner, 2026-10-29: the server's DC 311 send is not working (no key on the site).
        _, body, _ = get(client)
        assert "send it yourself" in body
        assert "DC 311" not in body

    def test_it_says_a_ride_in_progress_stays_on_the_device_for_at_most_12_hours(
        self, client
    ) -> None:
        # rideResume.ts RESUME_MAX_MS; a followed ride's link and key are kept with it (#727).
        _, body, _ = get(client)
        assert "until End ride or Not now; after 12 hours it is no longer offered" in body
        resume = (ROOT / "frontend/src/lib/rideResume.ts").read_text()
        assert "RESUME_MAX_MS = 12 * 60 * 60_000" in resume

    def test_every_section_is_a_heading_in_order(self, client) -> None:
        _, body, _ = get(client)
        headings = re.findall(r"<h2>([^<]+)</h2>", body)
        assert headings == [escape(h) for h, _ in privacy_policy.SECTIONS]
        needed = ["Your location", "Group and Mass Ride sharing", "If you sign in",
                  "If you connect Garmin", "If you connect Wahoo", "Shared links",
                  "Suggestions and reports",
                  "Who else is contacted", "Cookies and your device", "Server logs",
                  "Where your data is kept", "How long data is kept", "Deleting your account",
                  "Contact"]  # fmt: skip
        assert [h for h in headings if h in needed] == needed

    def test_it_is_the_same_signed_in(self, client) -> None:
        _, signed_out, _ = get(client)
        mine, _user, _csrf = signed_in()
        status, body, _ = get(mine)
        assert status == 200 and body == signed_out

    def test_only_get_and_head(self, client) -> None:
        assert client.head(privacy_policy.PATH, **addr()).status_code == 200
        assert client.post(privacy_policy.PATH, **addr()).status_code in (403, 405)

    def test_it_has_the_deletion_page_s_frame_and_no_link_to_itself(self, client) -> None:
        _, body, _ = get(client)
        assert '<html lang="en">' in body and "<main>" in body
        assert 'name="viewport"' in body and "prefers-color-scheme:dark" in body
        assert f'href="{privacy_policy.PATH}"' not in body
        assert '<a href="/">Back to RouteMaker</a>' in body

    @override_settings(PRIVACY_CONTACT="")
    def test_it_names_no_host_and_no_e_mail(self, client) -> None:
        _, body, _ = get(client)
        assert not re.search(r"https?://", body)
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", body)
        source = (ROOT / "src/core/privacy_policy.py").read_text()
        assert not re.search(r"https?://", source)

    @override_settings(PRIVACY_CONTACT="privacy@example.org")
    def test_a_configured_e_mail_is_the_contact_and_the_only_one(self, client) -> None:
        _, body, _ = get(client)
        assert '<a href="mailto:privacy@example.org">privacy@example.org</a>' in body
        assert escape(privacy_policy.CONTACT) not in body
        others = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", body)) - {"privacy@example.org"}
        assert not others and not re.search(r"https?://", body)

    @override_settings(PRIVACY_CONTACT="https://example.org/contact")
    def test_a_configured_web_address_is_a_link(self, client) -> None:
        _, body, _ = get(client)
        assert '<a href="https://example.org/contact">https://example.org/contact</a>' in body
        assert re.findall(r"https?://[^\s\"<]+", body) == ["https://example.org/contact"] * 2

    @override_settings(PRIVACY_CONTACT='<script>"x"</script>')
    def test_a_configured_contact_is_escaped(self, client) -> None:
        _, body, _ = get(client)
        assert "<script>" not in body and "&lt;script&gt;" in body

    @override_settings(PRIVACY_HOSTING="")
    def test_unset_hosting_says_the_owner_runs_it(self, client) -> None:
        _, body, _ = get(client)
        hosted = body[body.index("<h2>Where your data is kept</h2>") :]
        hosted = hosted[: hosted.index("<h2>", 4)]
        assert escape(privacy_policy.HOSTING) in hosted
        assert escape(privacy_policy.HOSTING_LEAD) not in body

    @override_settings(PRIVACY_HOSTING="Amazon Web Services (AWS)")
    def test_a_configured_host_is_named(self, client) -> None:
        _, body, _ = get(client)
        named = escape(
            privacy_policy.HOSTING_LEAD + "Amazon Web Services (AWS)" + privacy_policy.HOSTING_TAIL
        )
        assert named in body and escape(privacy_policy.HOSTING) not in body

    @override_settings(PRIVACY_HOSTING='<b onclick="x">Host</b>')
    def test_a_configured_host_is_escaped(self, client) -> None:
        _, body, _ = get(client)
        assert "<b onclick" not in body and "&lt;b onclick=" in body

    def test_garmin_s_requirements_are_answered(self, client) -> None:
        """Garmin's developer program asks the policy to say how Garmin data is used, who stores
        it, that it is not sold, whether AI touches it, and how to delete it or withdraw."""
        _, body, _ = get(client)
        garmin = body[body.index("<h2>If you connect Garmin</h2>") :]
        garmin = garmin[: garmin.index("<h2>", 4)]
        text = re.sub(r"<[^>]+>", " ", garmin).replace("&#x27;", "'").replace("’", "'")
        for claim in (
            "your choice, in Settings",
            "encrypted",
            "only to send the courses you choose",
            "never reads your activities, health data",
            privacy_policy.GARMIN_NO_AI,
            "deletes the token and tells Garmin",
            "Deleting your account does the same",
            "nothing else to see, correct or export",
        ):
            assert claim in text, claim

    def test_wahoo_s_requirements_are_answered(self, client) -> None:
        """Wahoo's API agreement asks for a privacy policy saying how its data is handled and that
        a rider's data is deleted on request; the section says what the code keeps and removes."""
        _, body, _ = get(client)
        section = body[body.index("<h2>If you connect Wahoo</h2>") :]
        section = section[: section.index("<h2>", 4)]
        text = re.sub(r"<[^>]+>", " ", section).replace("&#x27;", "'").replace("’", "'")
        for claim in (
            "your choice, in Settings",
            "encrypted",
            "only to send the routes you choose",
            "never reads your rides, workouts, plans",
            privacy_policy.WAHOO_NO_AI,
            "withdraws its access at Wahoo",
            "routes already sent stay in your Wahoo app",
            "up to 100 routes",
            "nothing else to see, correct or export",
        ):
            assert claim in text, claim

    @override_settings(PRIVACY_CONTACT="")
    def test_the_claims_the_code_backs(self, client) -> None:
        _, body, _ = get(client)
        text = re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").replace("&quot;", '"')
        for claim in (
            "never on disk or in a log",  # core.ride_presence
            "2 minutes",  # ride_presence.DOT_TTL_S
            "No position or alert is kept longer",  # ride_presence.KEEP_S
            "Discord account number",  # core.models.User: discord_user_id only
            "Riding with RouteMaker",  # the app's foreground-service notification
            "keeps going with the screen locked",  # the app's foreground service, Start to End
            "bikeshare docks",  # POST /api/bikeshare/stations takes a point
            "until the size-capped log writes over it",  # error logs: compose json-file max-size
            "A note that an account was deleted, and when",  # account_deletion.KEPT
            "never asks for location all the time",  # no ACCESS_BACKGROUND_LOCATION
            "a year after it was last opened",  # shared_routes.KEEP
            "deleted within 2 days",  # signed_out_suggestions.KEEP, pruned at sends and nightly
            "about 30 hours",  # ratelimit.RETENTION and the sweep
            "at most the last seven kept",  # BACKUP_KEEP; backup-s3.sh may keep fewer
            "leaves them within a week",  # procrastinate.BACKUP_MAX_AGE
            "with the next one that succeeds",  # retention.prune_backups keeps the newest
            "kept on the server for less than a week",  # prune_snapshots
            "one a night, encrypted",  # procrastinate.perform_backup, through age
            "30 days unused, or after 90 days",  # revocation's idle and absolute lifetimes
            "Sign out everywhere",  # auth_views.logout_everywhere_view
            "Two cookies",  # the session and CSRF cookies
            privacy_policy.CONTACT,
        ):
            assert escape(claim) in body or claim in text, claim

    @override_settings(PRIVACY_CONTACT="")
    def test_what_else_is_sent_and_kept_is_named(self, client) -> None:
        _, body, _ = get(client)
        text = re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").replace("’", "'")
        for claim in (
            "The Census Bureau, when an AI assistant app asks who lives along a route: up to 20",
            "Some voices run online",  # rideOutput.ts: the browser's speechSynthesis
            "up to 5 while it looks for a calmer route",  # calmer_later.KEEP_TYPED_S
            "in memory for 2 minutes",  # route_cache
            "stay in memory for up to 30 minutes",  # router_memo.TYPED_TTL_S
            "shown to everyone on the Mass Ride map",  # mass_hazards.approved_layer
            "posts what you type to the project's Discord",  # core.feedback
            # live_readers: septa-rail asks by station
            "SEPTA gets the name of the Regional Rail station whose card you open",
            "Your survey count",  # models.SurveyTally
            "Which spots you answered stays on your device",  # surveySpots.ts SURVEY_DONE_KEY
            # gpxImport.ts: the file as it came
            "keeps the file as it came, with any times, heart rate or other data in it",
            "in the audit log too",  # account_deletion.CONTRIBUTIONS
            "Roam's Share live is not",  # App.tsx broadcastRoam keeps no shared route
            "deleted after 30 days",  # membership.PURGE_NEVER_SIGNED_IN_AFTER
            "Map tile requests are logged without which part of the map",  # config.access_log
            "Where a second check agrees, the new rating goes on the map",  # apply_agreed
        ):
            assert claim in text, claim
        assert "Map tile requests show which area" not in text
        assert "done list" not in text and "e-mail" not in text
        assert privacy_policy.LAST_UPDATED == ("2027-01-02", "January 2, 2027")

    @pytest.mark.parametrize("on", [True, False])
    def test_very_long_trips_are_named_whether_or_not_they_are_offered(self, client, on) -> None:
        from config import procrastinate
        from core import long_trips
        from core.models import LongTrip, LongTripStretch

        with override_settings(LONG_TRIPS=on):
            _, body, _ = get(client)
        text = re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").replace("’", "'")
        for claim in (
            "Where this site offers trips over 124 mi (200 km), the server plans one",
            "at places you typed or picked, your Home or a Favorite, never at your live location",
            "until 7 days after planning finishes, stops or waits for you to pick a way",
            "Cancel deletes them at once. They are left out of backups.",
            "Trips over 124 mi (200 km): their places, night stops, settings (your weight's total",
            "save, share or plan a trip over 124 mi (200 km) between, and, while you share",
            "also after you disconnect the app",
        ):
            assert claim in text, claim
        assert LongTrip.KEPT == timedelta(days=7)
        assert {"system_weight_kg", "cycling_speed_kmh"} <= set(long_trips.DIALS)
        for model in (LongTrip, LongTripStretch):
            assert model._meta.db_table in procrastinate.BACKUP_EXCLUDED_TABLES
        assert round(200_000 / 1609.344) == 124

    def test_paragraphs_are_short(self) -> None:
        # Plain and concise: every paragraph and list item outside a details box is short.
        html = privacy_policy.body()
        html = re.sub(r"<details>.*?</details>", "", html, flags=re.S)
        for _, block in re.findall(r"<(p|li)>(.*?)</\1>", html, flags=re.S):
            words = len(re.sub(r"<[^>]+>", " ", block).split())
            assert words <= 60, block[:80]

    def test_the_sent_and_kept_numbers_are_the_code_s(self) -> None:
        import importlib.util

        from core import calmer_later, membership, signed_out_suggestions

        assert calmer_later.KEEP_TYPED_S == 300
        assert membership.PURGE_NEVER_SIGNED_IN_AFTER == timedelta(days=30)
        assert signed_out_suggestions.KEEP == timedelta(hours=24)
        spec = importlib.util.spec_from_file_location("mcp_rm", ROOT / "mcp/routemaker_mcp.py")
        source = spec.loader.get_source("mcp_rm")
        assert "ACS_MAX_POINTS = 20" in source and "tigerweb.geo.census.gov" in source

    def test_the_numbers_are_the_code_s(self) -> None:
        from datetime import timedelta

        from config import procrastinate
        from core import ratelimit, revocation, ride_presence, shared_routes

        assert ride_presence.DOT_TTL_S == 120 and ride_presence.ALERT_TTL_S == 120
        assert ride_presence.KEEP_S == 120 and ride_presence.PATH_TTL_S == 120
        # Every ride is sealed: the server rounds nothing, and refuses plain numbers.
        assert not hasattr(ride_presence, "GRID_M") and not hasattr(ride_presence, "rounded")
        assert procrastinate.BACKUP_KEEP == 7
        assert procrastinate.BACKUP_MAX_AGE < timedelta(days=7)
        # The copies at Amazon S3, deleted by an hourly job at this age.
        s3 = (ROOT / "scripts/beta/backup-s3.sh").read_text()
        assert re.search(r"^MAX_AGE_S=\$\(\(6 \* 86400\)\)$", s3, re.M)
        # Fewer may stay on the server once S3 has them, never more: "at most the last seven".
        assert re.search(r"^LOCAL_KEPT=7$", s3, re.M) and "=~ ^[3-7]$ ]]" in s3
        assert {"app_session", "django_session", "rate_limit_window", "cached_membership"} <= set(
            procrastinate.BACKUP_EXCLUDED_TABLES
        )
        assert revocation.IDLE_SESSION_LIFETIME == timedelta(days=30)
        assert revocation.ABSOLUTE_SESSION_LIFETIME == timedelta(days=90)
        assert ratelimit.RETENTION <= timedelta(hours=30)
        assert shared_routes.KEEP == timedelta(days=365)

    def test_the_encryption_is_spelled_out_behind_its_summary(self, client) -> None:
        # Stephen 2026-10-29: the full technical specification, since nothing is secret but the key.
        _, body, _ = get(client)
        ride = body[body.index("<h2>Group and Mass Ride sharing</h2>") :]
        ride = ride[: ride.index("<h2>", 5)]
        assert f"<details><summary>{escape(privacy_policy.RIDE_CRYPTO_SUMMARY)}</summary>" in ride
        for item in privacy_policy.RIDE_CRYPTO:
            assert escape(item) in ride

    def test_every_ride_link_carries_a_key_ride_posts_too(self, client) -> None:
        from core import ride_presence, route_posts

        _, body, _ = get(client)
        ride = body[body.index("<h2>Group and Mass Ride sharing</h2>") :]
        ride = ride[: ride.index("<h2>", 5)]
        text = re.sub(r"<[^>]+>", " ", ride).replace("&#x27;", "'").replace("’", "'")
        assert "Every ride link carries a key" in text
        assert "anyone who can read the post can see the dots and alerts of that ride" in text
        assert "only as scrambled text it cannot read" in text
        assert (
            "only when it keeps that ride's key: a ride post's ride, or a ride that an AI" in text
        )
        assert "not encrypted this way" not in text and "rounded" not in text
        # The server's own ride links (a ride post's) carry a key as the phone's do.
        assert len(route_posts.new_ride_key()) == 22
        assert route_posts.RIDE_LINK_TYPES == ("mass-ride", "group-ride")
        assert ride_presence.PLAIN_REFUSED

    def test_only_the_nightly_backups_are_said_to_be_unreadable_by_the_server(self) -> None:
        # The pre-update copies stay plain for an on-server rollback (pipeline.retention
        # prune_snapshots), and every sweep that drops them keeps them under a week.
        from config import procrastinate

        text = " ".join(privacy_policy.RIDE_CRYPTO)
        assert "so the server can write a nightly backup but never read one." in text
        assert (
            "The copies taken just before RouteMaker is updated are not encrypted; they stay "
            "on the server for less than a week."
        ) in text
        week = timedelta(days=7)
        # The nightly sweep runs once a day, so a copy can wait up to a day past its age.
        assert procrastinate.SNAPSHOT_MAX_AGE + timedelta(days=1) <= week
        assert (
            "prune_snapshots(settings.BACKUP_DIR, SNAPSHOT_MAX_AGE)"
            in (ROOT / "src/config/procrastinate.py").read_text()
        )
        # receive-data.sh prunes at each copy it writes; auto-release.sh about every 10 minutes.
        receive = (ROOT / "scripts/beta/receive-data.sh").read_text()
        hours = int(re.search(r"^snapshot_max_age_hours=(\d+)$", receive, re.M).group(1))
        assert timedelta(hours=hours) < week
        release = (ROOT / "scripts/beta/auto-release.sh").read_text()
        minutes = re.findall(r"-name 'pre-rollback-\*\.dump' \\\) -mmin \+(\d+)", release)
        assert minutes and all(
            timedelta(minutes=int(m)) + timedelta(hours=1) < week for m in minutes
        )

    def test_the_encryption_details_are_the_code_s(self) -> None:
        from core import route_posts

        seal = (ROOT / "frontend/src/lib/rideSeal.ts").read_text()
        group = (ROOT / "frontend/src/lib/rideGroup.ts").read_text()
        text = " ".join(privacy_policy.RIDE_CRYPTO)
        # A new key is 16 bytes, 22 characters (the owner, 2026-10-29), as the server makes a ride
        # post's; an older link's 43 still opens.
        assert route_posts.RIDE_KEY_BYTES == 16 and "16 random bytes" in text
        assert "export const SECRET_BYTES = 16;" in seal and "const OLD_SECRET_BYTES = 32;" in seal
        assert "22 base64url characters" in text and "43 characters, still works" in text
        assert "lead=, the first 16 bytes of the SHA-256" in text and "32 hex digits" in text
        assert "const NONCE_BYTES = 12;" in seal and "12-byte nonce" in text
        assert 'enc.encode("routemaker ride seal v1")' in seal and "routemaker ride seal v1" in text
        assert 'info: enc.encode("ride id") }, base, 256)' in seal and "256 bits" in text
        assert 'info: enc.encode("ride key")' in seal
        assert '{ name: "AES-GCM", length: 256 },\n    false,' in seal and "non-extractable" in text
        assert "number> = { dot: 128, alert: 512, path: 4096 }" in seal
        assert "128 bytes (a dot), 512 bytes (an alert) or 4,096 bytes (a path)" in text
        assert "additionalData: aad(seal, kind)" in seal and "`${kind}|${seal.ride}`" in seal
        assert 'export const SECRET_PARAM = "k";' in seal and "k=" in text
        assert "Every ride link carries one" in text
        # Phones send their position as measured, to the decimals the page seals them at; no grid
        # or rounding to a coarser spot is claimed.
        assert "20 m" not in text and "grid" not in text and "round" not in text
        assert "Math.round(lon * 1e6) / 1e6" in seal and "6 decimal places" in text
        assert "about 4 in, 0.1 m" in text
        assert "Math.round(p[0] * 1e5) / 1e5" in group and "5 decimal places" in text
        assert "about 3 ft, 1 m" in text
        assert "export const PATH_MAX_POINTS = 600;" in group and "600 points" in text
        # What the server can read: none of it, but for a ride whose key it keeps.
        assert "It cannot read a dot, an alert or the leader's live path, except on a ride" in text
        assert "ride post's Group or Mass Ride link" in text and "AI assistant app" in text
        assert "new Uint8Array(16)" in group and "16 random bytes" in text


class TestLinks:
    def test_the_deletion_page_links_here(self, client, db) -> None:
        body = client.get(account_deletion.PATH, **addr()).content.decode()
        assert f'<a href="{privacy_policy.PATH}">Privacy policy</a>' in body

    def test_settings_links_here(self) -> None:
        sign_in = (ROOT / "frontend/src/lib/signIn.ts").read_text()
        assert f'PRIVACY_PAGE = "{privacy_policy.PATH}"' in sign_in
        sheets = (ROOT / "frontend/src/app/Sheets.tsx").read_text()
        about = sheets[sheets.index('<h3 id="settings-about-heading">') :]
        about = about[: about.index("</section>")]
        assert "<a href={PRIVACY_PAGE}" in about and "Privacy policy" in about
        assert "PRIVACY_PAGE}" not in sheets[: sheets.index('<h3 id="settings-about-heading">')]

    def test_the_url_is_routed(self) -> None:
        from django.urls import resolve

        assert resolve(privacy_policy.PATH).func is privacy_policy.page


@pytest.mark.django_db
class TestLawRequiredParts:
    """What GDPR (Arts. 6, 13, 15-22, 77), CalOPPA (Do Not Track, changes) and COPPA ask a policy
    to say, and that it never claims no other company gets data (Discord, Garmin, Wahoo, AI
    assistant apps and speech services do)."""

    @pytest.mark.parametrize("hosting", ["", "Amazon Web Services (AWS)"])
    def test_the_required_parts_are_there(self, client, hosting) -> None:
        with override_settings(PRIVACY_HOSTING=hosting):
            _, body, _ = get(client)
        text = re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").replace("’", "'")
        assert "No other company" not in text
        for claim in (
            "Other companies get data only where this page says so",
            "Google or Apple if you sign in with them",  # oidc_login.NAMES (release review)
            "stored and handled there",  # in the United States
            "Why RouteMaker may use your data",
            "contract, consent and legitimate interests",
            "Your rights",
            "within 30 days",
            "within 45 days",
            "data protection authority",
            "children under 13",
            "parents, guardians and other caretakers",
            "Do Not Track or Global Privacy Control",
            "Changes to this page",
            "never to judge your health",
            "removed or blurred",
        ):
            assert claim in text, claim


@pytest.mark.django_db
class TestOperator:
    """Who runs the site comes from the deployment (PRIVACY_OPERATOR), so the repository names
    nobody; GDPR Article 13(1)(a) asks the policy to say who the controller is."""

    @override_settings(PRIVACY_OPERATOR="A. Rider")
    def test_a_configured_operator_is_named_in_contact(self, client) -> None:
        _, body, _ = get(client)
        contact = body[body.index("<h2>Contact</h2>") :]
        assert escape(privacy_policy.OPERATOR_LEAD + "A. Rider.") in contact

    @override_settings(PRIVACY_OPERATOR="")
    def test_unset_names_nobody(self, client) -> None:
        _, body, _ = get(client)
        assert escape(privacy_policy.OPERATOR_LEAD) not in body

    @override_settings(PRIVACY_OPERATOR='<i onclick="x">Me</i>')
    def test_a_configured_operator_is_escaped(self, client) -> None:
        _, body, _ = get(client)
        assert "<i onclick" not in body and "&lt;i onclick=" in body
