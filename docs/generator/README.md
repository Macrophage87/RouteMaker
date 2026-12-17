# Help page generator

The pages in `frontend/public/about/` are generated from these Python modules. Edit a module, never
the HTML, then rebuild every page from the repository root:

    python3 docs/generator/build.py

It writes all 13 pages into `frontend/public/about/` for the release in `pyproject.toml`
(`DOCS_RELEASE=0.31.0` builds an older one). A page's module gives its base text; each later
release's changes are gated by a flag in `common.py` (such as `V330`) and applied by the layers
`build.py` lists (`LAYERS`), oldest first: the newest release's layer is last but one, and `mapnow.py` is last. `tests/test_about_pages_build.py` fails when a
committed page is not what the generator builds.

A sentence about a rule only a rebuilt map carries ("From the next map update, ...") is written with
`common.next_map(release, soon, now)`, or listed in `mapnow.py`, so it is said plainly once the map
built for that release is in service: set `MAP_RELEASE` in `common.py` when a release's map goes in,
and rebuild.
