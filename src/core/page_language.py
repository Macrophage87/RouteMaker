"""The language of a page the server words itself, with no app catalog (the sign-in pages, an
embedded map): English or Spanish, the two the app is whole in (the owner, 2026-12-31).

The app's own choice first, as its links carry it (`?lang=es`, frontend/src/lib/signIn.ts), else the
first of the browser's languages that is either; English for any other.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps

from django.utils.translation.trans_real import parse_accept_lang_header

from routemaker import lang

LANGUAGES = ("en", "es")


def page_language(request, chosen: str | None = None) -> str:
    """`chosen` is the app's choice where the page has it; anything but "es" there is English, as
    the app's other languages have no page of ours."""
    if chosen:
        return "es" if chosen == "es" else "en"
    for tag, _ in parse_accept_lang_header(request.META.get("HTTP_ACCEPT_LANGUAGE", "")):
        base = tag.split("-")[0]
        if base in LANGUAGES:
            return base
    return "en"


def worded(pending_key: str | None = None) -> Callable:
    """A sign-in view run in its page's language. The app's choice is `lang` in the address or the
    form, or, on the way back from a provider, what the sign-in under way kept in the session under
    `pending_key`; it is left on `request.page_lang` ("" with none) for the page's own links."""

    def wrap(view):
        @wraps(view)
        def run(request, *args, **kwargs):
            chosen = request.POST.get("lang") or request.GET.get("lang")
            if not chosen and pending_key:
                pending = request.session.get(pending_key)
                chosen = pending.get("lang") if isinstance(pending, dict) else None
            found = page_language(request, chosen)
            request.page_lang = found if chosen else ""
            with lang.speaking(found):
                return view(request, *args, **kwargs)

        return run

    return wrap
