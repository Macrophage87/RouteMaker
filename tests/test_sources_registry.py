"""The help pages' one citation registry (docs/generator/sources.py REGISTRY, v0.43.0; the owner,
2026-12-16: "Clean up the sources as well, make that proper citations with links"): every entry can
be found again, and no source is listed twice under two keys.
"""

from __future__ import annotations

import sys
from pathlib import Path

GENERATOR = Path(__file__).resolve().parent.parent / "docs" / "generator"
sys.path.insert(0, str(GENERATOR))

import sources  # noqa: E402
import v430  # noqa: E402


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
    keys = [k for slots in v430.PAGE_SOURCES.values() for k, _ in slots] + [
        k for k, _ in v430.STRESS_CITED
    ]
    flat = [k for item in keys for k in ((item,) if isinstance(item, str) else item)]
    flat += v430.STRESS_MORE + list(v430.RESEARCH_ROWS.values())
    assert sorted(set(flat) - set(sources.REGISTRY)) == []
