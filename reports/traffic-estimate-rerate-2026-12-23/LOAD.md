# PC: load the traffic-estimate re-rate (Stephen's go: "Load the 153 solid ones", then "Add the 27", 2026-12-23)

Do NOT run before the map now building is approved and swapped in on the PC (the ratings freeze). Change only these streets' levels: 204 ways, 163 streets (16 of the 153 were held back in review). No beta load, no map build.

Files, in `reports/traffic-estimate-rerate-2026-12-23` (copy them to `~/cloud-runs/traffic-rerate-20261223/`; stop if a sha256 differs):

- `2026-12-23-traffic-estimate-rerate.json` b6e874a5412c8f880de9939121772b668ca294a2ec14d4d807b937c4beeee477
- `expected-current-levels.json` 587ff85ab721fa3955cde20937dca45c9294b872647a238f79fa7cc7e0d1aa10
- `complete.py` 5e0d80401497c63dfc39ded91483c1bb6307a0c905c34d256cb29bbdd4083531

1. From the checkout the live stack runs from, dump the override and stress-edit tables (last resort undo). Check the dump lists both tables.
2. Read only, for the draft's 204 ways:
   - `live-rows.jsonl`: each `Override` with `kind="stress"`, `approved=True`, `superseded_by=None`: `osm_way_id`, `source`, `value`, `reason`, `evidence`, one JSON object a line.
   - `live-levels.jsonl`: from the live `segment` table after the swap, `osm_way_id` and `level` (`stress_tier`, plus 0.5 where `stress_half`), one object a segment.
3. `python3 complete.py 2026-12-23-traffic-estimate-rerate.json expected-current-levels.json live-rows.jsonl live-levels.jsonl .` writes `final.json` and `undo.json`, and leaves alone any way that changed or was set by hand. Stop and report if more than 20 ways are left alone.
4. In the api container: `manage.py load_access_overrides - --actor <his id> < final.json`, dry. Expect one create a kept way, one retire a kept way that had a row, no conflicts. Then with `--confirm`, then dry again: nothing left to do.
5. Dry run `undo.json` too (never `--confirm` it unless he asks).
6. Report ways loaded, ways left alone and why, override ids, and where the dump and `undo.json` are. Send `final.json` back: it goes into `fixtures/overrides/` and the manifest as a reviewed change.

Levels show on the map and in routes after the next map build.
