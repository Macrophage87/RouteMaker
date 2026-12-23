"""The help pages' one citation registry (docs/generator/sources.py REGISTRY, v0.43.0; the owner,
2026-12-16: "Clean up the sources as well, make that proper citations with links"): every entry can
be found again, and no source is listed twice under two keys.
"""

from __future__ import annotations

import sys
from pathlib import Path

GENERATOR = Path(__file__).resolve().parent.parent / "docs" / "generator"
sys.path.insert(0, str(GENERATOR))

import build  # noqa: E402
import common  # noqa: E402
import sources  # noqa: E402


def test_every_entry_has_a_title_a_link_and_a_date() -> None:
    missing = {}
    for key, s in sources.REGISTRY.items():
        gaps = [
            f
            for f, ok in (
                ("title", s.title),
                ("url", s.url or s.unpublished),
                ("year or accessed", s.year or s.accessed),
            )
            if not ok
        ]
        if gaps:
            missing[key] = gaps
    assert missing == {}


def test_no_url_is_listed_twice() -> None:
    seen: dict[str, str] = {}
    twice = []
    for key, s in sources.REGISTRY.items():
        for url in [s.url] + [u for _, u in s.also]:
            if not url:
                continue
            if url in seen and seen[url] != key:
                twice.append((url, seen[url], key))
            seen.setdefault(url, key)
    assert twice == []


def test_links_are_https_and_titles_are_words() -> None:
    for key, s in sources.REGISTRY.items():
        for label, url in [(s.title, s.url)] + list(s.also):
            if url:
                assert url.startswith("https://"), (key, url)
                assert "://" not in label, (key, label)


def test_one_format_title_as_the_link() -> None:
    assert sources.cite("mekuria") == (
        'Mekuria, Furth and Nixon. <a href="https://transweb.sjsu.edu/sites/default/files/'
        '1005-low-stress-bicycling-network-connectivity.pdf">'
        "Low-Stress Bicycling and Network Connectivity</a> "
        "(Report 11-19, 2012). Mineta Transportation Institute."
    )


def test_every_key_a_page_lists_is_in_the_registry() -> None:
    keys = []
    for name in build.PAGES:
        refs = getattr(build.importlib.import_module(name.replace("-", "_")), "REFS", None)
        for item in refs.items if refs else []:
            if isinstance(item, common.Text):
                keys.append(item.key)
            else:
                keys += [item] if isinstance(item, str) else list(item)
    assert keys and sorted(set(keys) - set(sources.REGISTRY)) == []


def test_a_title_ending_in_a_question_mark_takes_no_full_stop() -> None:
    text = sources.cite("strava_climbs")
    assert "climbs?</a>." not in text and "climbs?</a>" in text


def test_pages_print_no_accessed_date() -> None:
    assert sources.REGISTRY["odot_apm"].accessed
    assert "Accessed" not in " ".join(sources.cite(k) for k in sources.REGISTRY)


def test_routemakers_own_files_are_cited_compactly() -> None:
    text = sources.cite_all(("rm_flow_code", "rm_dcbp_counts"))
    assert text.startswith("RouteMaker source: <a href=")
    assert text.endswith(f"(v{sources.common.VERSION}).")
    assert text.count("RouteMaker source:") == 1 and "DC Bike Party" in text
    assert "MIT" not in text and "RouteMaker Mass Ride" not in text


def test_one_authors_sources_cited_together_name_the_author_once() -> None:
    text = sources.cite_all(("valhalla", "valhalla_costing"))
    assert text.count("Valhalla contributors.") == 1
    assert text.count("MIT.") == 1
    assert text.count(sources.REGISTRY["valhalla"].version) == 1
