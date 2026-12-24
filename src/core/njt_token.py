"""NJ TRANSIT's daily token, shared by every api worker (for core.live_arrivals).

NJ TRANSIT's realtime feeds are asked for by POST with a token, which its login gives for a user
name and password (the developer portal's guides, read 2026-12-24). Rail and light rail
(raildata.njtransit.com) and buses (pcsdata.njtransit.com) are two services, each with its own
login and token; one account's name and password are assumed to serve both. A token lasts about
24 hours, and the rail login may be asked only 10 times a day.

So each service's token is kept in one row of `bikeshare_feed_cache`
(core.models.BikeshareFeedCache; `Service.row`), replaced in place:

- sealed (AES-GCM) under a subkey of KEY_ENCRYPTION_KEY, as core.wahoo's tokens are;
- renewed once it is `KEEP_S` old, or once the service refuses it, when a login is next allowed;
  until then it is still tried, up to a day old, since the refusal may be an outage;
- renewed by one worker: a login is counted in the row, and committed, before it is sent, and
  none is allowed for `FIRST_GAP_S` after it (twice that after the next one in the same 24 hours,
  and so on), nor once `MAX_LOGINS` have been sent in the last 24 hours, failed ones included. No
  worker waits for another's login: it has no token (`NoToken`), so its card shows the timetable.

NOT VERIFIED, for want of an account: the exact JSON of the login's answer
({"Authenticated": "True", "UserToken": "..."} is expected; `token_in` takes a little more) and how
a feed answers a refused token (core.live_arrivals takes any HTTP error, or a body that is no
feed, as a refusal).

This module sends nothing itself: `token` is given the call that does. The name, password and
token are never logged and never in an exception's words.
"""

from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

DAY_S = 24 * 3600
# Our defaults, unmeasured (NJ TRANSIT's rail login allows 10 a day).
KEEP_S = 23 * 3600
MAX_LOGINS = 8
FIRST_GAP_S = 300


class NoToken(Exception):
    """There is no token to use now."""


@dataclass(frozen=True)
class Service:
    row: str  # its row's key, at most 16 characters
    login_url: str


# By the name systems.json gives (`live.login`).
SERVICES = {
    "njt-rail": Service("njt-rail", "https://raildata.njtransit.com/api/GTFSRT/getToken"),
    "njt-bus": Service("njt-bus", "https://pcsdata.njtransit.com/api/GTFSG2/authenticateUser"),
}

Login = Callable[[str, dict], bytes]


def _credentials() -> tuple[str, str]:
    from django.conf import settings

    return settings.NJTRANSIT_USERNAME, settings.NJTRANSIT_PASSWORD


def configured() -> bool:
    return all(_credentials())


def _cipher():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from django.conf import settings

    return AESGCM(settings.NJTRANSIT_TOKEN_KEY)


def _seal(token: str, service: Service) -> str:
    nonce = os.urandom(12)
    sealed = _cipher().encrypt(nonce, token.encode(), service.row.encode())
    return base64.urlsafe_b64encode(nonce + sealed).decode("ascii")


def _unseal(value: str, service: Service) -> str | None:
    """The token back; None where it does not open (KEY_ENCRYPTION_KEY has changed)."""
    from cryptography.exceptions import InvalidTag

    try:
        raw = base64.urlsafe_b64decode(value)
        return _cipher().decrypt(raw[:12], raw[12:], service.row.encode()).decode()
    except (InvalidTag, ValueError):
        return None


def token_in(answer: bytes) -> str:
    """The token in a login's answer: a JSON object's `UserToken` (or `Token`), in any case.
    Raises `NoToken`, without the answer's words."""
    try:
        found = json.loads(answer)
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise NoToken("the login's answer was not understood")
    fields = {str(name).lower(): value for name, value in found.items()}
    if str(fields.get("authenticated", True)).lower() == "false":
        raise NoToken("the login was refused")
    token = fields.get("usertoken") or fields.get("token")
    if not isinstance(token, str) or not token.strip():
        raise NoToken("the login's answer held no token")
    return token.strip()


def _locked(service: Service):
    """The service's row, locked: for use inside a transaction."""
    from .models import BikeshareFeedCache

    row, _ = BikeshareFeedCache.objects.select_for_update().get_or_create(
        key=service.row, defaults={"payload": {}}
    )
    row.payload = row.payload or {}
    return row


def _claim(service: Service, now: float) -> bool:
    """Count a login and commit it, if one is allowed now."""
    from django.db import transaction

    with transaction.atomic():
        row = _locked(service)
        sent = [at for at in row.payload.get("logins", []) if at > now - DAY_S]
        if len(sent) >= MAX_LOGINS:
            return False
        if sent and now - sent[-1] < FIRST_GAP_S * 2 ** (len(sent) - 1):
            return False
        row.payload["logins"] = [*sent, now]
        row.save(update_fields=["payload"])
    return True


def token(name: str, login: Login, wall: Callable[[], float] = time.time) -> str:
    """The service's token: the kept one, or a new one from `login(url, form)` where that is due
    and allowed. Raises `NoToken`, or what `login` raises."""
    from django.db import transaction

    from .models import BikeshareFeedCache

    service, now = SERVICES[name], wall()
    row = BikeshareFeedCache.objects.filter(key=service.row).first()
    state = (row.payload if row else None) or {}
    kept = None
    if state.get("token") and now - state["got"] < DAY_S:
        kept = _unseal(state["token"], service)
    if kept and not state["refused"] and now - state["got"] < KEEP_S:
        return kept
    if not _claim(service, now):
        if kept:
            return kept
        raise NoToken("no token, and no login is allowed yet")
    username, password = _credentials()
    new = token_in(login(service.login_url, {"username": username, "password": password}))
    with transaction.atomic():
        row = _locked(service)
        row.payload.update(token=_seal(new, service), got=now, refused=False)
        row.save(update_fields=["payload"])
    return new


def refused(name: str, token: str) -> None:
    """The service refused `token`: renew it when a login is next allowed (unless another worker
    already has)."""
    from django.db import transaction

    service = SERVICES[name]
    with transaction.atomic():
        row = _locked(service)
        if row.payload.get("token") and _unseal(row.payload["token"], service) == token:
            row.payload["refused"] = True
            row.save(update_fields=["payload"])
