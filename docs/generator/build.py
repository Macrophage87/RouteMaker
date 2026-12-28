"""Build the /about/ help pages from these modules (never edit the HTML by hand).

    python3 docs/generator/build.py [OUT_DIR] [PAGE ...]

OUT_DIR defaults to frontend/public/about; with no PAGE, every page is built. Each page is its own
module (how-it-works is how_it_works.py), written as the release describes it; never add a layer that
patches a page for a later release (docs/generator/README.md).
tests/test_about_pages_build.py rebuilds them all and fails when a committed page differs.
"""

import importlib
import pathlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

# Every page in frontend/public/about, in build order.
PAGES = [
    "how-it-works", "using", "accessibility", "stress", "rating-examples", "routing", "ride-types", "architecture",
    "assistants", "acknowledgements", "mass-ride", "trails", "coverage", "welcome", "android-beta",
]  # fmt: skip
DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "public" / "about"


def render(name: str) -> str:
    return importlib.import_module(name.replace("-", "_")).html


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
