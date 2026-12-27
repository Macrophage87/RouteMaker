"""The test site's address, for an instance admin's app (docs/OPERATIONS.md, "The test box").

TEST_SITE_URL is private: it is given to an instance admin (core.api test_site) and to nobody else.
The app must know whether the test site is up *now*, and only the admin's own phone, on Tailscale,
can tell. The app's own page may not ask another site (its CSP: connect-src 'self'), so the answer
is a small page of its own, whose CSP lets it ask that one address. The app opens it in a hidden
frame and asks from there (frontend/src/lib/testSite.ts); no other page's policy changes.
"""

from __future__ import annotations

import re

from django.conf import settings
from django.http import HttpResponse

# An origin alone. Nothing else is let into the CSP header or the page.
_ORIGIN = re.compile(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::[0-9]{1,5})?")


def address() -> str:
    """TEST_SITE_URL as an origin, or "" when it is unset or is not one."""
    url = settings.TEST_SITE_URL.strip().lower().removesuffix("/")
    return url if _ORIGIN.fullmatch(url) else ""


def page() -> HttpResponse:
    origin = address()
    may_ask = origin or "'none'"
    response = HttpResponse(
        f'<!doctype html><html lang="en"><title>Test site</title><p>{origin}</p></html>'
    )
    response["Content-Security-Policy"] = (
        f"default-src 'none'; connect-src {may_ask}; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    )
    response["X-Frame-Options"] = "SAMEORIGIN"
    return response
