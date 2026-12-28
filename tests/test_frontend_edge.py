"""The front end's routes at the edge, run: the repository's Caddyfile in the
pinned Caddy, against a small built-app directory made for the test.

What is checked is what the SHARED API CONTRACT asks of the edge: the
single-page app at /, and /api/*, /tiles/*, /auth/*, the admin path, /healthz
and /static/* still going where they went. There is no api container here, so
a path that reaches the proxy answers 502 - which is exactly what tells it
apart from the app's file server (200, or 404 for a file the build lacks).

Skipped, not failed, where there is no Docker daemon or the image is not
already present: this pulls nothing. In CI (`CI` set) a missing image is a failure:
the workflow pulls the image compose.yaml names before pytest (tests-4), so a skip
there would be the edge going untested in silence.
"""

from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
import yaml
from django.conf import settings

REPO = Path(__file__).resolve().parents[1]
IMAGE = yaml.safe_load((REPO / "compose.yaml").read_text())["services"]["caddy"]["image"]
LOCAL_IMAGE = IMAGE.removeprefix("docker.io/library/")

INDEX = b"<!doctype html><title>RouteMaker</title><div id=root></div>"
# Long enough that Caddy's encoder (minimum 512 bytes) compresses it.
SCRIPT = b"console.log('app');\n" * 200
LICENCES = b"# Licenses\n"
STRESS_PAGE = b"<!doctype html><title>How traffic stress ratings work</title>"
# The rest of the rider-facing documentation (the owner, 2026-10-19), beside the stress page.
DOC_PAGES = (
    "how-it-works",
    "using",
    "accessibility",
    "routing",
    "rating-examples",
    "ride-types",
    "mass-ride",
    "trails",
    "coverage",
    "architecture",
    "android-beta",
    "welcome",
    "assistants",
    "acknowledgements",
)
# The worked example's map on the routing page.
EXAMPLE_MAP = b"RIFF\x00\x00\x00\x00WEBPVP8 "


def doc_page(name: str) -> bytes:
    return f"<!doctype html><title>{name}</title>".encode()


STATIC = b"body{}"
WORKER = b"// RouteMaker's service worker\n"
MANIFEST = b'{"name": "RouteMaker"}'
ICON = b"\x89PNG\r\n\x1a\nicon"


def docker_ready() -> bool:
    if not shutil.which("docker"):
        return False
    probe = subprocess.run(
        ["docker", "image", "inspect", LOCAL_IMAGE], capture_output=True, stdin=subprocess.DEVNULL
    )
    return probe.returncode == 0


def caddy_or_skip() -> None:
    """Skip where the pinned Caddy is not present; under CI, which pulls it before pytest,
    fail instead. The edge suites that run this Caddyfile (basemap, tiles, preset links) share
    it."""
    if not docker_ready():
        why = f"needs a Docker daemon and {LOCAL_IMAGE} already present"
        if os.environ.get("CI"):
            pytest.fail(f"CI: {why} (the workflow pulls it before pytest)")
        pytest.skip(why)


@pytest.fixture(scope="module", autouse=True)
def _caddy_present():
    """Before the module's `edge` fixture: autouse fixtures of a scope come first."""
    caddy_or_skip()


def get(base: str, path: str, **headers: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(
        base + path, headers={k.replace("_", "-"): v for k, v in headers.items()}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as refused:
        return refused.code, dict(refused.headers), refused.read()


@pytest.fixture(scope="module")
def edge(tmp_path_factory):
    root = tmp_path_factory.mktemp("frontend-edge")
    frontend = root / "frontend"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_bytes(INDEX)
    (frontend / "favicon.svg").write_bytes(b"<svg/>")
    (frontend / "favicon.ico").write_bytes(b"ico")
    (frontend / "assets" / "index-abc123.js").write_bytes(SCRIPT)
    (frontend / "licenses.txt").write_bytes(LICENCES)
    (frontend / "about").mkdir()
    (frontend / "about" / "stress.html").write_bytes(STRESS_PAGE)
    for name in DOC_PAGES:
        (frontend / "about" / f"{name}.html").write_bytes(doc_page(name))
    (frontend / "about" / "route-example.webp").write_bytes(EXAMPLE_MAP)
    (frontend / "sw.js").write_bytes(WORKER)
    (frontend / "sw-kill.js").write_bytes(b"// kill\n")
    (frontend / "manifest.webmanifest").write_bytes(MANIFEST)
    (frontend / "icons").mkdir()
    (frontend / "icons" / "icon-192.png").write_bytes(ICON)
    static = root / "static"
    (static / "admin").mkdir(parents=True)
    (static / "admin" / "base.css").write_bytes(STATIC)
    for path in [root, *root.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)

    name = f"rm-test-frontend-edge-{uuid.uuid4().hex[:8]}"

    def logs() -> str:
        out = subprocess.run(
            ["docker", "logs", name], capture_output=True, text=True, stdin=subprocess.DEVNULL
        )
        return out.stdout + out.stderr

    try:
        subprocess.run(
            [
                "docker", "run", "-d", "--name", name, "--label", "rm-test=frontend-edge",
                "-p", "127.0.0.1::80",
                "-e", "CADDY_SITE_ADDRESS=:80",
                "-v", f"{REPO / 'Caddyfile'}:/etc/caddy/Caddyfile:ro",
                "-v", f"{frontend}:/srv/frontend:ro",
                "-v", f"{static}:/srv/static:ro",
                LOCAL_IMAGE,
            ],
            check=True, capture_output=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
        mapped = subprocess.run(
            ["docker", "port", name, "80/tcp"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
        if mapped.returncode != 0 or not mapped.stdout.split():
            pytest.fail(f"caddy published no port ({mapped.stderr.strip()}): {logs()}")
        base = f"http://127.0.0.1:{int(mapped.stdout.split()[0].rsplit(':', 1)[1])}"
        deadline = time.monotonic() + 20
        while True:
            try:
                get(base, "/favicon.svg")
                break
            except OSError:
                if time.monotonic() > deadline:
                    pytest.fail(f"caddy never answered: {logs()}")
                time.sleep(0.2)
        yield base
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, stdin=subprocess.DEVNULL)


def test_the_app_is_served_at_the_root(edge) -> None:
    status, headers, body = get(edge, "/")
    assert status == 200, (status, headers)
    assert body == INDEX
    # Revalidated on every load, so a deploy is seen at once.
    assert "no-cache" in headers.get("Cache-Control", ""), headers
    status, headers, body = get(edge, "/index.html")
    assert (status, body) == (200, INDEX)
    assert "no-cache" in headers.get("Cache-Control", ""), headers


def test_the_favicon_and_the_licence_notices_are_the_apps(edge) -> None:
    status, _, body = get(edge, "/favicon.svg")
    assert (status, body) == (200, b"<svg/>")
    status, headers, body = get(edge, "/favicon.ico")
    assert (status, body) == (200, b"ico")
    assert "max-age=86400" in headers.get("Cache-Control", ""), headers
    status, headers, body = get(edge, "/licenses.txt")
    assert (status, body) == (200, LICENCES)
    assert "no-cache" in headers.get("Cache-Control", ""), headers


def test_the_installable_apps_files_are_the_apps(edge) -> None:
    """WEB-NAV-plan.md section 8 (P1): unlisted, these fell through to the API (502 here)."""
    status, headers, body = get(edge, "/sw.js")
    assert (status, body) == (200, WORKER), (status, headers)
    assert "javascript" in headers.get("Content-Type", ""), headers
    assert headers.get("Cache-Control") == "no-cache", headers
    status, headers, body = get(edge, "/manifest.webmanifest")
    assert (status, body) == (200, MANIFEST), (status, headers)
    assert headers.get("Content-Type", "").startswith("application/manifest+json"), headers
    assert headers.get("Cache-Control") == "no-cache", headers
    status, headers, body = get(edge, "/icons/icon-192.png")
    assert (status, body) == (200, ICON), (status, headers)
    assert headers.get("Cache-Control") == "public, max-age=86400", headers
    # A missing icon is the file server's 404, and is not kept a day.
    status, headers, _ = get(edge, "/icons/missing.png")
    assert status == 404 and "max-age" not in headers.get("Cache-Control", ""), headers
    # The kill switch is copied over sw.js on disk, never served under its own name.
    status, _, _ = get(edge, "/sw-kill.js")
    assert status == 502


class _Unfollowed(urllib.request.HTTPRedirectHandler):
    """A redirect handed back as it came, so its status and Location are what is checked."""

    def redirect_request(self, *args, **kwargs):
        return None


def unfollowed(base: str, path: str) -> tuple[int, dict[str, str]]:
    try:
        with urllib.request.build_opener(_Unfollowed).open(base + path, timeout=5) as response:
            return response.status, dict(response.headers)
    except urllib.error.HTTPError as answered:
        return answered.code, dict(answered.headers)


def test_the_stress_page_is_served_with_the_apps_policy_and_its_short_paths_redirect(edge) -> None:
    """OWNER-DECISIONS 461: the rider-facing page on how ratings work, linked from
    the legend and the road panel, is a file of the app's, not the API's."""
    status, headers, body = get(edge, "/about/stress.html")
    assert (status, body) == (200, STRESS_PAGE), (status, headers)
    assert headers.get("Content-Type", "").startswith("text/html"), headers
    assert "no-cache" in headers.get("Cache-Control", ""), headers
    assert "default-src 'self'" in headers.get("Content-Security-Policy", ""), headers
    # A 302, as the preset links (a browser keeps a 301 for good), to exactly the page;
    # Caddy's `path` matcher ignores case, and so does the beta's nginx (`~*`).
    for short in ("/about/stress", "/about/stress/", "/About/Stress"):
        status, headers = unfollowed(edge, short)
        assert (status, headers.get("Location")) == (302, "/about/stress.html"), (short, headers)
        # Followed, it ends at the page, not at the API (502).
        status, _, body = get(edge, short)
        assert (status, body) == (200, STRESS_PAGE), short
    # Its neighbours are not the page's: they still reach the API.
    for near in ("/about", "/about/", "/about/stressx", "/about/stress.html/"):
        status, _, _ = get(edge, near)
        assert status == 502, (near, status)


def test_the_documentation_pages_are_served_with_the_apps_policy(edge) -> None:
    """The owner, 2026-10-19: documentation linked from the app, served as the stress page is;
    a name that is not one of them still reaches the API."""
    for name in DOC_PAGES:
        status, headers, body = get(edge, f"/about/{name}.html")
        assert (status, body) == (200, doc_page(name)), (name, status, headers)
        assert headers.get("Content-Type", "").startswith("text/html"), headers
        assert "no-cache" in headers.get("Cache-Control", ""), headers
        assert "default-src 'self'" in headers.get("Content-Security-Policy", ""), headers
    status, headers, body = get(edge, "/about/route-example.webp")
    assert (status, body) == (200, EXAMPLE_MAP), (status, headers)
    assert headers.get("Content-Type", "").startswith("image/webp"), headers
    for near in ("/about/how-it-works", "/about/other.html", "/about/how-it-works.html/"):
        status, _, _ = get(edge, near)
        assert status == 502, (near, status)


def test_the_app_carries_its_content_security_policy(edge) -> None:
    """PLAN.md:246 asks for `default-src 'self'`; the app makes no request off
    this site, so the policy can say so, and it refuses framing."""
    _, headers, _ = get(edge, "/")
    policy = headers.get("Content-Security-Policy", "")
    directives = {part.split()[0]: part.split()[1:] for part in policy.split(";") if part.strip()}
    assert directives.get("default-src") == ["'self'"], policy
    assert directives.get("script-src") == ["'self'"], policy
    assert directives.get("connect-src") == ["'self'"], policy
    assert directives.get("frame-ancestors") == ["'none'"], policy
    assert directives.get("object-src") == ["'none'"], policy
    for directive, sources in directives.items():
        assert "*" not in " ".join(sources), f"{directive} allows a wildcard: {policy}"


def test_the_app_is_compressed_for_a_client_that_asks(edge) -> None:
    status, headers, body = get(edge, "/assets/index-abc123.js", Accept_Encoding="gzip")
    assert status == 200
    assert headers.get("Content-Encoding") == "gzip", headers
    assert gzip.decompress(body) == SCRIPT


def test_the_app_keeps_the_referer_the_basemap_guard_needs(edge) -> None:
    """MapLibre fetches the archive, glyphs and sprites on the page's thread,
    and /basemap/* refuses a request whose Referer is not a page on this site.
    `no-referrer` (or any policy that strips a same-origin Referer) would blank
    the map."""
    _, headers, _ = get(edge, "/")
    policy = headers.get("Referrer-Policy", "")
    assert policy, "the app is served without a Referrer-Policy"
    assert policy in {
        "same-origin",
        "strict-origin-when-cross-origin",
        "origin-when-cross-origin",
    }, f"Referrer-Policy {policy!r} does not send the full same-origin Referer"


def test_hashed_assets_are_cached_for_good(edge) -> None:
    status, headers, body = get(edge, "/assets/index-abc123.js")
    assert (status, body) == (200, SCRIPT)
    control = headers.get("Cache-Control", "")
    assert "immutable" in control and "max-age=31536000" in control, control
    assert headers.get("X-Content-Type-Options") == "nosniff"


def test_a_missing_asset_is_the_file_servers_404_not_the_api(edge) -> None:
    status, headers, _ = get(edge, "/assets/gone.js")
    assert status == 404
    # A 404 cached for a year would outlive the deploy that fixes it.
    assert "immutable" not in headers.get("Cache-Control", ""), headers


@pytest.mark.parametrize(
    "path",
    [
        "/api/route",
        "/api/openapi.json",
        "/tiles/stress/12/1171/1566.pbf",
        "/auth/login",
        "/auth/callback",
        "/healthz",
        f"/{settings.ADMIN_PATH}",
        f"/{settings.ADMIN_PATH}core/scheduledrun/",
        "/some/unknown/path",
    ],
)
def test_everything_else_still_reaches_the_api(edge, path) -> None:
    """No api container is running, so reaching the proxy is a 502."""
    status, _, _ = get(edge, path)
    assert status == 502, f"{path} answered {status}, so it did not reach the api proxy"


def test_static_is_still_served_from_the_collected_assets(edge) -> None:
    status, _, body = get(edge, "/static/admin/base.css")
    assert (status, body) == (200, STATIC)


def test_the_basemap_is_still_not_encoded(edge) -> None:
    """Encoding belongs to the app's block only; the archive's byte ranges
    must reach the reader as stored (tests/test_basemap.py reads the text,
    this reads the answer)."""
    _, headers, _ = get(edge, "/basemap/region.pmtiles", Accept_Encoding="gzip")
    assert "Content-Encoding" not in headers, headers
