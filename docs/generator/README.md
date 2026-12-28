# Help page generator

The pages in `frontend/public/about/` are generated from these Python modules. Edit a module, never
the HTML, then rebuild every page from the repository root:

    python3 docs/generator/build.py

It writes all 15 pages into `frontend/public/about/`. `tests/test_about_pages_build.py` fails when a
committed page is not what the generator builds.

Each page is one module (`how-it-works.html` is `how_it_works.py`), holding the page as the current
release describes it: one string per section, in page order, its diagrams in `figures/<page>.py`.
To change a page, edit its module directly. Never add a version layer that patches a page; the
test fails on one (drift report, 2026-12-23). Keep the 15 pages separate; never merge them (the
owner, 2026-12-23).

- A citation is `c("key")`, a key of the page's `REFS` list; the list draws each source from
  `sources.REGISTRY`. A new source goes in `sources.REGISTRY`, Acknowledgements and `docs/SOURCES.md`.
- A long section folds behind "More" by itself (`common.fold`).
- A time-bound promise ("from the next map update", "from v0.48.0") goes through
  `common.next_map(release, soon, now)` or `common.next_release(release, soon, now)`, so it is said
  plainly once that release is in service. Set `MAP_RELEASE` in `common.py` when a release's map
  goes in, and rebuild. The test fails on the usual other wordings; the docs reviewers catch the rest.
- Something done outside the code (a data load, a paused job, an app store release) is written as
  it stands; the release's docs review checks it (docs/releases/README.md).
- `rating-examples` is the one page with a script: its maps, drawn by `/post.js` (`frontend/src/post/spotMaps.ts`)
  from the shapes in `rating-examples.json`. Its ratings are a December 2026 test's and are not refreshed.
