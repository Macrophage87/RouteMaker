"""The Discord login flow, as views.

`discord_oauth` holds the protocol logic and no Django. This is the half that
touches the request: it stores the state against the session, exchanges the code
once, and mints the application's own session row.

Minting that row is the point. The epoch middleware rejects any request whose
session has no row, so before this existed a person could not have stayed signed
in even if a login had been reachable - and no login was, since nothing routed to
the callback at all.

No Discord token is retained. The exchange yields a user id and the access and
refresh tokens are discarded rather than stored, so there is no Discord credential
anywhere in this deployment: nothing to encrypt, refresh, leak, or revoke on
deletion. (The per-user third-party credentials kept are a rider's own Garmin and Wahoo
connections, made in Settings and encrypted; see core.garmin and core.wahoo.)
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.http import (
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    HttpResponseRedirect,
)
from django.utils import timezone
from django.utils.encoding import iri_to_uri
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from routemaker import lang

from . import ratelimit
from .discord_oauth import (
    STATE_LIFETIME,
    LoginRequest,
    OAuthStateError,
    begin_login,
    scopes_are_minimal,
)
from .models import BanTombstone, Session, User
from .page_language import worded
from .revocation import bump_session_epoch, tombstone

STATE_SESSION_KEY = "discord_login_request"
# A signed-out visitor's session holds only the login in progress: it lasts as long as that can
# (`STATE_LIFETIME`) and a little more, not the 90 days of a signed-in one, so an unfinished
# sign-in leaves nothing kept for long. A finished one goes back to the default at login.
PENDING_SESSION_S = int(STATE_LIFETIME.total_seconds()) + 5 * 60
USER_URL = "https://discord.com/api/users/@me"
TOKEN_URL = "https://discord.com/api/oauth2/token"

# Named on every request to Discord. Its API sits behind Cloudflare, which
# refuses urllib's default "Python-urllib/3.x" with a 403 ("error code: 1010",
# a banned client signature) before Discord sees the request - so the first
# sign-in on a real host failed at the token exchange with "HTTP Error 403",
# whatever the credentials. Discord's API documentation asks clients to send a
# descriptive User-Agent.
USER_AGENT = "RouteMaker (https://github.com/Macrophage87/RouteMaker, 1)"


class LoginRefused(RuntimeError):
    """The login cannot proceed, for a reason the person may be told."""


def safe_redirect_target(request, candidate: str | None) -> str:
    """The post-login destination, or `/` if it points off this deployment.

    `?next=` went into the session unvalidated and came back out as a `Location`
    header, which is a credential-phishing primitive rather than an untidiness:
    the link starts on the real host, passes a genuine Discord consent - silent,
    since the authorize URL sends `prompt=none` - and lands wherever the attacker
    chose, with the person having seen nothing but their own site and Discord.
    The people this deployment is for are mass-ride and assembly organizers, and
    a convincing "sign in again" page is the whole attack.

    Checked in both places rather than once. `login_start` validates what it
    stores, and the callback validates what it read back, because the stored
    value is what is actually used and a session survives a deploy, a settings
    change, and anything else that could put an unchecked value in it. The check
    is cheap and the two run at different times against different ALLOWED_HOSTS.

    `require_https` follows the request rather than being hardcoded, so a value
    that downgrades an HTTPS session to http:// is refused in production and
    local development over http still works.
    """
    if not candidate:
        return "/"
    if url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host(), *settings.ALLOWED_HOSTS},
        require_https=request.is_secure(),
    ):
        # iri_to_uri is what Django's own login view applies, and it is what
        # stops a newline or a control character in the value from splitting the
        # response header.
        return iri_to_uri(candidate)
    return "/"


def sign_in_available() -> bool:
    """Whether this deployment can sign anyone in: both Discord keys are set.

    Sign-in is on by default (v0.7.0 plan, "Discord sign-in on"): the owner turns
    it on by putting the application's client id and secret in the server's
    environment, and nothing else. With either missing the authorize URL would
    name no application (or the exchange could never succeed), so the login is
    refused here and /api/me tells the page not to offer it.
    """
    return bool(
        str(settings.DISCORD_CLIENT_ID or "").strip()
        and str(settings.DISCORD_CLIENT_SECRET or "").strip()
    )


def sign_in_off() -> str:
    return lang.es("Sign-in is not set up on this server. Planning works without it.")


@require_http_methods(["GET"])
@ratelimit.rate_limited(ratelimit.SIGN_IN)
@worded()
def login_start(request):
    if not sign_in_available():
        return HttpResponse(sign_in_off(), status=503, content_type="text/plain; charset=utf-8")
    # With Google or Apple set up too (core.sign_in_views), the app's Sign in buttons, which link
    # here, open the choice; the choice's Discord button comes back with `pick=discord`.
    if request.GET.get("pick") != "discord" and request.GET.get("link") != "1":
        from urllib.parse import urlencode

        from .sign_in_views import offered

        if len(offered(request)) > 1:
            asked = {"next": request.GET.get("next"), "lang": request.page_lang}
            query = urlencode({name: value for name, value in asked.items() if value})
            return HttpResponseRedirect("/auth/sign-in" + (f"?{query}" if query else ""))
    url, pending = begin_login(
        client_id=settings.DISCORD_CLIENT_ID,
        redirect_uri=settings.DISCORD_REDIRECT_URI,
        now=timezone.now(),
        redirect_after=safe_redirect_target(request, request.GET.get("next")),
    )
    user = getattr(request, "user", None)
    # Link this Discord account to the signed-in account (core.sign_in_views, 2026-11-13).
    link = request.GET.get("link") == "1" and user is not None and user.is_authenticated
    request.session[STATE_SESSION_KEY] = {
        "state": pending.state,
        "issued_at": pending.issued_at.isoformat(),
        "redirect_after": pending.redirect_after,
        "link_user": user.pk if link else None,
        **({"lang": request.page_lang} if request.page_lang else {}),
    }
    if user is None or not user.is_authenticated:
        request.session.set_expiry(PENDING_SESSION_S)
    return HttpResponseRedirect(url)


@require_http_methods(["GET"])
@ratelimit.rate_limited(ratelimit.SIGN_IN)
@worded(STATE_SESSION_KEY)
def login_callback(request, exchange=None):
    """Complete the login. `exchange` is injected so the tests never call out."""
    if not sign_in_available():
        return HttpResponse(sign_in_off(), status=503, content_type="text/plain; charset=utf-8")
    stored = request.session.pop(STATE_SESSION_KEY, None)
    pending = (
        LoginRequest(
            state=stored["state"],
            issued_at=timezone.datetime.fromisoformat(stored["issued_at"]),
            redirect_after=stored.get("redirect_after", "/"),
        )
        if stored
        else None
    )

    try:
        from .discord_oauth import verify_state

        pending = verify_state(pending, request.GET.get("state", ""), timezone.now())
    except OAuthStateError as error:
        return HttpResponseBadRequest(str(error))

    code = request.GET.get("code", "")
    if not code:
        return HttpResponseBadRequest("no authorization code")

    try:
        discord_user_id, granted_scopes = (exchange or exchange_code)(code)
    except LoginRefused as error:
        return HttpResponseBadRequest(str(error))

    # A grant carrying more than identify means the authorize URL was tampered
    # with or the application's configuration drifted. The extra scope is not
    # used, and its presence is worth refusing rather than ignoring.
    if not scopes_are_minimal(granted_scopes):
        return HttpResponseForbidden("the grant carried more than the identify scope")

    if stored and stored.get("link_user") is not None:
        from .sign_in_views import link_discord

        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or user.pk != stored["link_user"]:
            return HttpResponseBadRequest("the link was started by another account")
        return link_discord(request, discord_user_id)

    if BanTombstone.objects.filter(
        tombstone=tombstone(discord_user_id, settings.TOMBSTONE_KEY)
    ).exists():
        # Enforced before the account is created, so a deleted-then-returning
        # banned account does not get a fresh row and a fresh start.
        return HttpResponseForbidden(lang.es("this account is not permitted to sign in"))

    user, _created = User.objects.get_or_create(discord_user_id=discord_user_id)
    if user.is_banned or user.is_deleted:
        return HttpResponseForbidden(lang.es("this account is not permitted to sign in"))

    django_login(request, user, backend="core.auth_backend.DiscordStandingBackend")
    # The login request's short life is carried over by the key cycle: the default again.
    request.session.set_expiry(None)
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    issue_session(request, user)
    return HttpResponseRedirect(safe_redirect_target(request, pending.redirect_after))


@require_http_methods(["POST"])
@ratelimit.rate_limited(ratelimit.SIGN_IN)
def logout_view(request):
    """Sign out of this session, on the server: its row and Django's session row both go, so
    a copy of the cookie kept elsewhere stops working too. Signing out everywhere bumps the
    epoch instead (`logout_everywhere_view`, below)."""
    if request.session.session_key:
        Session.objects.filter(session_key=request.session.session_key).delete()
    django_logout(request)
    return HttpResponseRedirect("/")


@require_http_methods(["POST"])
@ratelimit.rate_limited(ratelimit.SIGN_IN)
@csrf_protect
def logout_everywhere_view(request):
    """Sign out everywhere: end every session of the signed-in account, and its assistant apps'
    grants, through the epoch (`revocation.bump_session_epoch`). Only that account's: the user
    is the session's, never a field of the form. This device's session ends with the rest.
    Then "/", which loads signed out."""
    if not request.user.is_authenticated:
        return HttpResponseRedirect("/")
    bump_session_epoch(request.user, "signed out everywhere", actor=request.user)
    django_logout(request)
    return HttpResponseRedirect("/")


def issue_session(request, user) -> Session:
    """Record the application's own session row, carrying the epoch.

    Django's session table has no user column, so nothing in it can enumerate one
    person's sessions and the only global lever is rotating the secret key, which
    signs everybody out. This row is what makes ban, suspension, deletion and
    sign-out-everywhere mean anything.
    """
    request.session.cycle_key()
    now = timezone.now()
    return Session.objects.create(
        session_key=request.session.session_key,
        user=user,
        issued_epoch=user.session_epoch,
        created_at=now,
        last_seen_at=now,
    )


def exchange_code(code: str) -> tuple[int, str]:
    """Exchange the authorization code for a user id, keeping nothing else."""
    body = urllib.parse.urlencode(
        {
            "client_id": settings.DISCORD_CLIENT_ID,
            "client_secret": settings.DISCORD_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.DISCORD_REDIRECT_URI,
        }
    ).encode()
    try:
        with urllib.request.urlopen(  # noqa: S310 - a constant https endpoint
            urllib.request.Request(
                TOKEN_URL,
                data=body,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": USER_AGENT,
                },
            ),
            timeout=10,
        ) as response:
            token = json.load(response)
        with urllib.request.urlopen(  # noqa: S310 - a constant https endpoint
            urllib.request.Request(
                USER_URL,
                headers={
                    "Authorization": f"Bearer {token['access_token']}",
                    "User-Agent": USER_AGENT,
                },
            ),
            timeout=10,
        ) as response:
            profile = json.load(response)
        # Inside the same `try`, and that is the whole of this fix. The handler
        # already names `KeyError` and `ValueError` because a malformed response
        # is the expected failure here, but the two lines that actually read the
        # payload sat outside it: a profile with no `id` raised KeyError and one
        # whose `id` was not numeric raised ValueError, and both reached the
        # client as a 500 instead of the 400 every other malformed-exchange
        # shape gets. `int()` on a `json.load` result is not a safe expression -
        # the value is whatever the other end sent - so it belongs where the
        # other parsing of that payload already is.
        #
        # The tokens go no further than this function. Nothing returns them,
        # nothing stores them, and the only thing kept is the id.
        discord_user_id = int(profile["id"])
        granted_scopes = token.get("scope", "")
    # urlopen wraps only the sending in URLError: a reply that is slow (TimeoutError), dropped
    # (ConnectionResetError, an OSError) or cut off (http.client.HTTPException) arrives unwrapped,
    # and is the same failed exchange.
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        http.client.HTTPException,
        KeyError,
        ValueError,
        TypeError,
    ) as error:
        raise LoginRefused(f"the Discord exchange failed: {error}") from error

    return discord_user_id, granted_scopes
