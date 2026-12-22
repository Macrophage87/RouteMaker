"""Build the /about/ help pages from these modules (never edit the HTML by hand).

    python3 docs/generator/build.py [OUT_DIR] [PAGE ...]

OUT_DIR defaults to frontend/public/about; with no PAGE, every page is built. The release the
pages describe is pyproject.toml's version unless DOCS_RELEASE is set (common.py).
tests/test_about_pages_build.py rebuilds them all and fails when a committed page differs.
"""

import importlib
import pathlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import bcastfix  # noqa: E402
import livemap  # noqa: E402
import mapnow  # noqa: E402
import nextfix  # noqa: E402
import sharefix  # noqa: E402
import upcoming  # noqa: E402
import v330  # noqa: E402
import v340  # noqa: E402
import v350  # noqa: E402
import v360  # noqa: E402
import v370  # noqa: E402
import v380  # noqa: E402
import v390  # noqa: E402
import v400  # noqa: E402
import v410  # noqa: E402
import v420  # noqa: E402
import v421  # noqa: E402
import v430  # noqa: E402
import v440  # noqa: E402
import v450  # noqa: E402
import v460  # noqa: E402
import v470  # noqa: E402
import v470_using  # noqa: E402
import v470_routing  # noqa: E402
import v470_stress_trails  # noqa: E402
import v470_ridetypes  # noqa: E402
import v470_arch  # noqa: E402
import v470_other  # noqa: E402
import v130fix  # noqa: E402
import v131fix  # noqa: E402
import v132fix  # noqa: E402
import v140fix  # noqa: E402
import v152fix  # noqa: E402
import v153fix  # noqa: E402

# Every page in frontend/public/about, in build order.
PAGES = [
    "how-it-works", "using", "accessibility", "stress", "routing", "ride-types", "architecture",
    "assistants", "acknowledgements", "mass-ride", "trails", "welcome", "android-beta",
]  # fmt: skip
# Each release's later changes, applied over the page module's html, oldest first.
LAYERS = [
    livemap, sharefix, bcastfix, v130fix, v131fix, v132fix, v140fix, nextfix, upcoming,
    v152fix, v153fix, v330, v340, v350, v360, v370, v380, v390, v400, v410, v420, v421, v430, v440, v450, v460, v470,
    v470_using, v470_routing, v470_stress_trails, v470_ridetypes, v470_arch, v470_other, mapnow,
]  # fmt: skip
DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "public" / "about"


def render(name: str) -> str:
    html = importlib.import_module(name.replace("-", "_")).html
    for layer in LAYERS:
        html = layer.apply(name, html)
    return html


def main(argv: list[str]) -> int:
    out = DEFAULT_OUT
    if argv and argv[0] not in PAGES:
        out = pathlib.Path(argv[0])
        argv = argv[1:]
    unknown = [n for n in argv if n not in PAGES]
    if unknown:
        print("unknown page:", ", ".join(unknown), file=sys.stderr)
        return 2
    for name in argv or PAGES:
        html = render(name)
        (out / f"{name}.html").write_text(html, encoding="utf-8")
        print(name, len(html))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
