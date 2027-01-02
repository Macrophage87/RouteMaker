# Commuter streets

What the map shows first zoomed out (zoom 10 and 11), by the streets commuters would ride
(Stephen, 2027-01-02). One file a metro area; read by the rebuild from its image
(`pipeline.commuter_streets`). Anywhere with no file keeps the map's other rules. Display only.

A file is `{"version": 1, "area", "map", ...}` (`map`: the build it was worked out on) and four
lists of OSM way ids, each way in one list at most:

- `show_from_10`, `show_from_11`: busy connecting streets, drawn from that zoom as the top popular
  class (`bike_popular` 3), so from zoom 12 in a city too.
- `hide_to_10`, `hide_to_11`: little-used lines, left out at that zoom and further out. A named
  trail or a top popular corridor never is.

A way OSM splits or renumbers falls out of its list and goes back to the other rules, so work the
file out again with a new map from time to time.

## How the lists were made

Every home-to-work pair in the Census LODES 2024 data with both ends in the metro and 10 straight
miles or less apart is routed on the calmest way, and the riders on each street added up; rides to
and from rail stations are added for longer commutes. Then, at each zoom:

- Named trails, top corridors and country roads stay. Any other line averaging under 250 (zoom 10)
  or 100 (zoom 11) commuters is left out.
- A street at LTS 3 or calmer with 4,500 commuters or more is added, busiest first, unless it runs
  within 300 m beside a drawn line, or more than 1.5 (zoom 10) or 2 (zoom 11) miles of line are
  already drawn within half a mile of it. This keeps a downtown clear.
- A loose end is carried on by up to half a mile of calm street to the next drawn line, or a short
  tail cut back.

Every figure is our default, unmeasured.

| File | Area |
|---|---|
| `2027-01-02-dc.json` | DC, Montgomery, Prince George's, Arlington, Alexandria, Fairfax and Loudoun; homes for the rail rides also from Prince William, Frederick, Howard and Anne Arundel. |
