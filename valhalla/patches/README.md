# RouteMaker's patches to Valhalla

Patches against Valhalla at the version in `../vendor/VERSION` (3.9.1). Each one is meant
to go upstream; a patch is dropped from here once the version we pin carries it.

Nothing here is in production yet. Every router container still runs the stock
`ghcr.io/valhalla/valhalla:3.9.1` image (compose.yaml, compose.beta.yaml), and the Python
side sends none of the options a patch adds.

## 0001-bicycle-sidewalk-speed.patch

Adds a `sidewalk_speed` bicycle costing option (km/h, default 0 = off; range 0 to 60). When
set, an edge whose use is `sidewalk` (`footway=sidewalk`) is timed at no more than that
speed; it only lowers the speed Valhalla computes from `cycling_speed`, surface and grade,
and the edge's cost follows its time. Other edges and requests without the option are
unchanged.

Why: the owner's 6 mph on sidewalks (2026-12-10, `sidewalks.SIDEWALK_SPEED_KMH`). Stock
3.9.1 times a sidewalk like the road beside it, so RouteMaker works around it three ways (#1701):
`routing._sidewalks_router` asks the router again with `linear_cost_factors` pricing the
route's sidewalks at 6 mph (only the plans the search skips), `refine.sidewalk_time_s` adds the
6 mph time to the search's ranking, and `routing._sidewalks_timed` (`sidewalks.duration_s`)
re-times the sidewalk metres of the route shown. With the option the router chooses and times
every route on the same speed in its first answer, with no second ask and no map rebuild: the
edge's use is already in the tiles. Approved by the owner 2026-12-13.

Not in this patch: a speed for mountain-bike singletrack (Mountain Bike's
`mtbmode.SINGLETRACK_SPEED_KMH`). The tiles carry nothing that marks singletrack:
upstream's parser never sets the `mountain_bike` use, and `mtb:scale` only becomes a
surface value shared with other rough ways. It needs a tag the graph keeps (a use, or the
Lua setting one) before an option can select it, so it is a separate change.

Files: `proto/descriptors/options.proto` (field 98, a plain `float` like `use_lit`),
`src/sif/bicyclecost.cc` (parse, store, cap in `EdgeCost`, inline range test),
`test/gurka/test_bicycle_sidewalk_speed.cc`, the API reference, OpenAPI and CHANGELOG.

Tested: built at 3.9.1 (Release, Ubuntu 24.04, GCC 13, 2026-12-13); `cost_inline_tests` and
`gurka_bicycle_sidewalk_speed` pass. On that test's 900 m sidewalk the route time goes from
231 s unset to 337.5 s with `sidewalk_speed: 9.6` (900 m at 9.6 km/h). `valhalla_service`
itself was not built there (prime_server was not available), so no HTTP `/route` check yet.

Upstream status: not yet offered. The draft PR description is kept with the project's
plans (valhalla-edge-speeds/UPSTREAM-PR.md); field number 98 and the CHANGELOG line need a
rebase onto upstream master before it is opened.

## How a build applies them

`scripts/build_valhalla_image.sh` (a draft, run by hand) clones the pinned tag into a
scratch directory, stops unless the tag is the commit the script pins for it, checks then
applies every `*.patch` here in name order, and builds upstream's own `docker/Dockerfile` into
`ghcr.io/macrophage87/routemaker-valhalla:<version>-rm<patch count>`. It pushes nothing.

What changes when this is switched on (not done in this change):

- **Build box / CI:** build and push the image above (an hour or more on 4 cores), and
  pin it by digest like every other image.
- **compose.yaml and compose.beta.yaml:** every `ghcr.io/valhalla/valhalla:3.9.1@sha256:...`
  service (the routers and the tile-build steps) names the patched image. The tiles do not
  change, so no rebuild is needed; the tile builder may stay on the stock image.
- **Python:** the bicycle costing sends `sidewalk_speed = sidewalks.SIDEWALK_SPEED_KMH`, and
  #1701's workarounds are retired (or made no-ops when the router already applies the speed),
  so no sidewalk is charged twice: `routing._sidewalks_router` (and its
  `SIDEWALK_ROUTER_*` limits), the sidewalk time `refine.sidewalk_time_s` adds to the ranking,
  and the display re-timing in `routing._sidewalks_timed` / `sidewalks.duration_s`. That is a
  separate, reviewed change, after the image is live on beta.
- **PC (local dev):** pull or build the same image; `docker compose` picks it up from the
  compose files.
- **Upgrading Valhalla:** pin the new tag's commit in the script and re-run the build; a
  patch that no longer applies stops the build, and one upstream has merged is deleted from here.
