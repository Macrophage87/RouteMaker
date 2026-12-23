# Help page generator

The pages in `frontend/public/about/` are generated from these Python modules. Edit a module, never
the HTML, then rebuild every page from the repository root:

    python3 docs/generator/build.py

It writes all 13 pages into `frontend/public/about/`. `tests/test_about_pages_build.py` fails when a
committed page is not what the generator builds.

Each page is one module (`how-it-works.html` is `how_it_works.py`), holding the page as the current
release describes it: one string per section, in page order, its diagrams in `figures/<page>.py`.
To change a page, edit its module directly. Never add a layer that patches a page for a later
release: the old wording lived on in one layer while a later one restated it (the drift report,
2026-12-23), and the test fails on one.

- A citation is `c("key")`, a key of the page's `REFS` list; the list draws each source from
  `sources.REGISTRY`.
- A long section folds behind "More" by itself (`common.fold`).
- A promise of what the next map brings goes through `common.next_map(release, soon, now)`, so it
  is said plainly once that map is in service. Set `MAP_RELEASE` in `common.py` when a release's
  map goes in, and rebuild.
