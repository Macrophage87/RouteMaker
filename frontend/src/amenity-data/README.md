# Public water and restrooms on the map, and places to eat

Two fixtures the front end loads when first needed: water and restrooms the
first time the Water and restrooms layer is shown, and places to eat on the
first "Find food" search (see "Places to eat" at the end). The first is imported
with `?url` (`src/lib/waterRestrooms.ts`); `food.json` is cut into squares by the build
(`src/lib/mapCells.mjs`), and a search loads those it needs (`src/app/foodData.ts`). Each
is its own hashed file under `/assets/` and the edge and
Content-Security-Policy are unchanged, as `federal-data/` is. The directory is not called `data/` because
the repository's `.gitignore` ignores every directory of that name.

| File | What | Source | Licence | Credit on the map |
| --- | --- | --- | --- | --- |
| `water-restrooms.json` | public water (drinking fountains and taps; untreated springs, wells and taps), public restrooms (flush, portable or pit, type not mapped), public bike repair stands, and bike shops (for Go's Repair chip only) in the coverage box | OpenStreetMap, via the project's own extract, by `scripts/build_water_restrooms.py`; plus the open units of `throne-restrooms.json` | **ODbL 1.0** (a produced work of the extract) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| `bike-parking.json` | bike racks: DDOT's public racks in DC with their number of racks (racks within 15 m joined into one place); Baltimore City DOT's installed racks, scooter corrals with bike racks and 2021 public rack inventory in Baltimore (`--baltimore`; a city rack wins within 25 m, except over OSM lockers or a bike room); OpenStreetMap's public amenity=bicycle_parking elsewhere, from the extract with `--pbf` on the PC (a DDOT or Baltimore rack wins within 25 m, except over OSM lockers or a bike room), for Go's rack pins and offers and the racks layer (`lib/bikeParking.ts`) | DC Open Data, DDOT Public Bike Racks (item `650302fe184a4ebf84ca355e6f31fa18`); BCDOT's Baltimore City Bike Racks and Scooter Parking Map (web map `b14d91d49b584dfdb1c6ca3713a30231`); OpenStreetMap via the extract; all by `scripts/build_bike_parking.py` | **CC BY 4.0** (DDOT); **open**, Baltimore City Code Art. 1 §9-1(h) (BCDOT); **ODbL 1.0** (OSM) | the map's existing "DC Open Data (CC BY 4.0, adapted)" and "© OpenStreetMap contributors (ODbL)" |
| `food.json` | places to eat (restaurants, fast food, cafes, ice cream, pubs, beer gardens, food courts, farm stands and markets) in the coverage box, for the planner's Find food search | OpenStreetMap, via the project's own extract, by `scripts/build_food.py` | **ODbL 1.0** (a produced work of the extract) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| `places.json` | places to see (museums, historic sites, lighthouses, gardens, viewpoints, markets, zoos, waterfalls and peaks, bridges, breweries and wineries) in the coverage box, for Plan's Places to see tab, Go's Sights and the Places to see layer | OpenStreetMap, via the project's own extract, by `scripts/build_places.py`; how many wikis cover each place, from Wikidata (`--wikidata`); the brief descriptions of `place-descriptions.json`, kept by hand (`scripts/place_descriptions.py`) | **ODbL 1.0** (a produced work of the extract); **CC0** (Wikidata); our own words (the descriptions) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| `ghost-bikes.json` | ghost bikes, the memorials to riders killed there, each with the person's name, a short text and news links where known; apart from the places to see | OpenStreetMap, via the project's own extract, by `scripts/build_places.py`; plus the entries of `ghost-bikes-found.json` that have a place (`scripts/ghost_bikes.py`) | **ODbL 1.0** (a produced work of the extract); facts with sources (the hand list) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| `ghost-bikes-found.json` | the ghost bikes OpenStreetMap misses, and names, short texts and news links for those it has: a hand list, read by the build, not by the front end | news, bike groups' and memorial pages, each with its URL and the date read; positions from OpenStreetMap's junctions, the US Census Bureau geocoder (public domain) or ghostbikes.org (never Google Maps or Street View) | facts with sources, the texts our own words; no article text copied | none needed; the card links the articles |
| `campsites.json` | campsites a rider with a tent can use, each with its kind (hiker-biker, free, paid and first come, reservation required, details unknown), for the Campsites layer | OpenStreetMap, via the project's own extract; `ridb-campsites.json` (Recreation.gov) and `agency-campsites.json` (a hand list from the managing agencies' own pages, most on the C&O Canal, the Great Allegheny Passage and the Montour Trail); by `scripts/build_campsites.py` | **ODbL 1.0** (OSM); free with the credit (Recreation.gov); **public domain** (NPS); facts with sources (the other agencies) | the "© OpenStreetMap contributors (ODbL)", "Data Source: Recreation.gov", "National Park Service, C&O Canal" "Great Allegheny Passage Conservancy" and "Montour Trail Council" credits |
| `wilderness.json` | federal Wilderness areas, where bikes are not allowed, drawn on the map (`src/app/WildernessOverlay.ts`) | Wilderness Connect, University of Montana, by `scripts/build_wilderness.py` | free for any use, credit requested | "Wilderness Connect, University of Montana" |
| `ferries.json` | ferry crossings, drawn on the map (`src/app/FerriesOverlay.ts`) | OpenStreetMap, by `scripts/build_ferries.py` | **ODbL 1.0** (a produced work of the extract) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| `trail-miles.json` | trail mile markers (posted figures, each with its named trail) and a line from mile 0 for each long trail whose mile 0 is known (its own posts, or a short table of known trails), for the 311 report, "Where am I?", the road panel and the markers on the map | OpenStreetMap, via the project's own extract, by `scripts/build_trail_miles.py` | **ODbL 1.0** (a produced work of the extract) | the map's existing "© OpenStreetMap contributors (ODbL)"; the tap card says "From OpenStreetMap." |
| `throne-restrooms.json` | Throne smart restrooms (Throne Labs) in DC, Maryland and Virginia: a hand list, read by the build, not by the front end | city, county, parks and news pages, each unit with its URL and the date read; positions from the US Census Bureau geocoder (public domain) for the address each source gives | facts with sources; no third-party database copied (never Google Maps) | none needed; a list unit's card says "From Throne Labs and city sources" |

What counts as drinking or untreated water, how a restroom's type is read
from `toilets:disposal`, and what is left out (customers-only, private,
disused, historic springs), is in the script's docstring, with the OSM
wiki pages it follows.

Two rules from the owner's requests of 2026-10-10 (relayed in the v0.4.0
work; not yet in an OWNER-DECISIONS file):

- One restroom, not two. An `amenity=toilets` node inside a closed way tagged
  `amenity=toilets` or `building=toilets` is merged into that way: one point,
  with the way's id and position. Tags only one of them has are kept; where both
  have a key, the element with more of the details the layer shows
  (`DETAIL_KEYS`: name, access, fee, wheelchair, opening hours, seasonal,
  disposal, portable, drinking water, bottle) wins, and the node on a tie, as it
  is the element mapped as the restroom itself. Several nodes in one building
  become one place. A building that is not public or not in use is left out
  with what is inside it (unclear access is closed); a non-public node inside a
  public building is left out on its own. A `building=toilets` with no public node inside
  and no `amenity=toilets` stays out, as before.
- A fountain beside a restroom is that restroom's water (the owner, 2026-11-27:
  "2 public flush restrooms weren't marked"; a fountain a few feet away took the
  restroom's spot on the map). A drinking-water point within 50 ft (15 m) of a
  restroom (our default, unmeasured) is folded into the nearest one, which then
  shows the drop; the fountain's bottle filler goes with it. Untreated water,
  repair stands, shops, a fountain with its own season or hours, and restrooms
  placed from a street address are left as they are. `--throne-only` applies it too.
- No historic springs. A `natural=spring` with `historic=*` (any value but
  `no`) or `ruins=yes` is a landmark, not a water source, and is left out unless
  it is also `drinking_water=yes` (or `amenity=drinking_water` or
  `amenity=water_point`), which says it is still usable.

Two more from the owner's requests of 2026-10-11 (RESTROOMS-FIX in the v0.5.0
plan):

- Not where the public can walk in. A point inside an area tagged
  `aeroway=aerodrome` or `aeroway=terminal` (airside), `landuse=military` or
  `military=*` (every value but `no` and `danger_area`, and not on an area also
  tagged `historic=*`, an old fort or battery that is a park now), or
  `amenity=prison` is
  left out, water as well as restrooms. Areas are closed ways and multipolygon
  relations; a point in a hole of the area stays. The build prints how many it
  left out, by kind.
- Throne smart restrooms. The owner: "missing some restrooms that were
  established by Throne Labs, which are often along major biking routes";
  "They are in Maryland and Virginia too". OSM has few of them and no DC open
  dataset lists them, so `throne-restrooms.json` holds each unit found with a
  name, position, jurisdiction, status (`open`, `opens soon`, `unverified`), how
  it was placed and its sources with the date read. Only `open` units are
  merged into the map's file. A unit within 50 ft (15 m) of an OSM restroom, or
  within 1,000 ft (300 m) of one already tagged as a Throne (operator, brand or
  name), is that restroom: the OSM point stays and is marked `op: "Throne"`
  (and `tu`, the unit's id, when OSM does not tag it a Throne itself). Each OSM
  restroom stands for one unit at most. The wide reach is because the list's
  positions are street addresses: the three OSM nodes below lie 90 to 700 ft
  (28 to 215 m) from the units they look like.
  Otherwise the unit is added with its `throne-...` id as a flush restroom,
  free and wheelchair accessible, as Throne describes every unit
  (<https://thronelabs.co/how-it-works>, read 2026-10-11). The card and lists
  then say how to open the door (the app, a text to 202-751-3694, or a free
  entry card; 10 minutes a visit). An added unit carries `ap: 1` unless the
  list marks it `"exact": true` (placed from OSM or imagery), and its card says
  the location is approximate: placed from the site's street address, so the
  unit may be a block or so from the pin.

One from the owner's report of 2026-12-25 ("restrooms on private areas are now shown, such
as golf courses"):

- Not on private land: areas tagged `access=private`, `no`, `residents` or `members`, gated
  neighborhoods, summer and scout camps, and golf courses not shown to be public. A point's
  own public `access` tag wins. Details: the script's docstring.
- Only where a rider could stop (the owner, the same day: "if it's not something that you'd be
  likely able to just stop and use on a ride, hide it"): not at theme parks and other ticketed
  sights, motorway rest areas, schools, hospitals, hotels, industrial sites, campgrounds and marinas for guests only,
  or indoors on a campus. Details: the same docstring (`stop_kind`).

The list found 17 of the 18 units the owner's Throne app shows (sweep of
2026-10-11):

| Unit | Jurisdiction | Status |
| --- | --- | --- |
| Dupont Circle | DC | open |
| Columbia Heights Civic Plaza | DC | open |
| Indiana Plaza by DC Superior Court | DC | open |
| Alethia Tanner Park | DC | open |
| Oxon Run Park | DC | open |
| Eastern Market Metro plaza | DC | open |
| Ellington Plaza (7th and T St NW) | DC | unverified (FY2026 plan) |
| Watkins Recreation Center | DC | unverified (FY2026 plan) |
| Starburst Plaza | DC | unverified (FY2026 plan) |
| Marvin Gaye Park | DC | unverified (FY2026 plan) |
| Yards Park | DC | unverified (2024 source) |
| Perry Street Park and Ride, Mount Rainier | MD | open |
| University Hills Duck Pond Park, Hyattsville | MD | open |
| 38th Avenue Neighborhood Park, Hyattsville | MD | opens soon |
| Old Town Square, Fairfax | VA | open |
| Van Dyck Park, Fairfax | VA | open |
| Fairfax Blvd (former Hy-Way Motel lot) | VA | unverified (2023 source; may have moved) |

Not found: a second unit near Navy Yard, and two or three more in the
Hyattsville and University Park area, which the owner's app screenshots show.
Positions are the site's street address, not the exact unit (Mount Rainier's
is across the street from its address point), so each added unit's card says
the location is approximate. When
someone confirms a unit, set its status to `open` (or move it to the spot seen)
and run `--throne-only` (below). Throne's app has a live map; a location feed
from Throne would replace this list.

The file is one point per line, short keys:

| Key | Meaning |
| --- | --- |
| `id` | OSM element, `n` node or `w` way, then its id; or `throne-...`, a unit from `throne-restrooms.json` |
| `x`, `y` | longitude, latitude (5 decimals, about 3 ft (1 m); a way's mean node) |
| `w` | water: `p` drinking water, `n` untreated (filter or treat first); left out for none |
| `t` | restroom: `f` flush, `b` portable, pit, composting or other basic toilet, `u` type not mapped; left out for none |
| `n` | `name` |
| `fee` | `fee=yes` or `no` |
| `wc` | `wheelchair=yes`, `limited` or `no` |
| `h` | `opening_hours`, as mapped |
| `s` | `seasonal`, unless `no` |
| `b` | 1 for `bottle=yes` on drinking water |
| `op` | `Throne` for a Throne smart restroom |
| `tu` | the Throne list unit that marked an OSM restroom not tagged a Throne in OSM (so `--throne-only` can unmark it) |
| `ap` | 1 for an approximate position (a Throne list unit placed from a street address) |
| `rs` | a public bike repair stand (`amenity=bicycle_repair_station`): its kit as letters, `p` pump, `t` tools, `c` chain tool; `""` when none is mapped |
| `bs` | 1 for a bike shop (`shop=bicycle`): Go's Repair chip lists it; it is never drawn on the map |
| `web` | a bike shop's `website` (or `contact:website`), only an `http(s)://` address |

The file also has `"also"`, naming the Throne list as the second source.

## Status

Latest refresh (2027-01-01, `scripts/refresh_places.py` run on the cloud box by add38b90, from the 2027-01-01 extract of build 20270101T111657Z: northern Pennsylvania, New York City and North Jersey, New England and upstate New York added to the areas before; DDOT's and BCDOT's racks kept from 2026-12-20), taken whole from the run's `after-build.tar`. OpenStreetMap renamed the National Archives, so its entry in place-descriptions.json took the new name and `scripts/place_descriptions.py` laid the list over places.json again. ghost-bikes.json came out the same as the file of 2027-01-01 (`scripts/refresh_ghost_bikes.py`, Overpass). The refresh ran without `--wikidata`, so the 12,384 new places have no wiki count, Wikipedia article or description, and no peak is among them: `--wikidata` needs the build's own extract, for each place's `wikidata` tag. Taken out by hand on 2027-01-02, and kept out of the next build: 16 campsites at Scout, youth, members' and residents' camps (`leave_out` in agency-campsites.json) and a cafe whose name was an email address (`build_food.EMAIL`). The dated figures below each section are their first builds.

| File | Entries | Bytes | sha256 |
|---|---|---|---|
| water-restrooms.json | 17,837 | 1,184,586 | `ed249105291ebc3e3bd02fc48bab578d9d697bb0eea4133d1ef3e4f1a2cce115` |
| food.json | 112,906 | 15,519,964 | `00e0ee565b701733d6fb835417b07e0d8676fdd4a75a1aa86b826bf656d4015f` |
| places.json (one description kept, above) | 20,120 | 2,767,171 | `e0613c64e50ac92ee8e1a25bd0781e78a285e314f0795d97336eae48c54cdc5c` |
| ghost-bikes.json (2027-01-02, Overpass) | 406 | 141,343 | `52cea92c15c809f10b0543e6d1f4506e53e7be2e65163de91a64c2d8d114b5ab` |
| trail-miles.json | 403 markers | 134,585 | `7a72a9c9c7d96465a1605f8a7394a97c42432554b9133e28e5a87881c95a2793` |
| bike-parking.json | 27,734 | 1,491,458 | `3d1b5c61f4c01e747cdff356c2279e8f7a1476042c2e702ddef46994e85ce2c3` |
| campsites.json | 1,732 | 228,650 | `7658290f9a6b8c4b329d13b9f8b33be4f79df2fd435c68a5e1084297eacb68a4` |

The refresh before it (2026-12-27, from the extract of build 20261227T015857Z) held 7,746, 48,889, 7,737, 303 (2027-01-01), 305 markers, 10,169 and 814.

Generated on the build host on 2026-10-18 for v0.9.0, from the 2026-10-09 extract
(`<DATA_ROOT>/extracts/source.osm.pbf`), with the rules above and the v0.7.0 stands
and shops: 2,442 points, 162,605 bytes, sha256
`002888ea89425f139146b7931b7205fe7dfb6d480fe5371b0c8af9eda8dbb92f`. 109 left out
inside airports, military sites and prisons (airport 92, military 17). Throne: 6
units added from the list and 4 matched to OSM restrooms (the `operator=Throne`
merge above); 7 listed units not open or not confirmed are left off the map.

| Kind | Points |
| --- | --- |
| drinking water | 734 (20 of them at a restroom, so the rows add to 2,462) |
| untreated water | 176 |
| flush restroom | 173 |
| portable, pit or composting toilet | 284 |
| restroom, type not mapped | 807 |
| bike repair stand | 161 |
| bike shop | 127 |

To rebuild, from the repository root on that host:

    .venv311/bin/python scripts/build_water_restrooms.py \
        --pbf <DATA_ROOT>/extracts/source.osm.pbf

then update the figures above and commit the file.

To merge the Throne list again without an extract (after a unit's status or
position changes), anywhere with the repository:

    .venv311/bin/python scripts/build_water_restrooms.py --throne-only

It keeps the file's OSM points and replaces its Throne units. An OSM point
marked as a Throne by its own tags in a full build is matched again only within
50 ft (15 m) here, as the file does not keep those tags.

### Repair stands and bike shops (v0.7.0)

The v0.7.0 build reads `amenity=bicycle_repair_station` and `shop=bicycle` too
(the rules are in the script's docstring). The 2026-10-18 build above is the
first with them: 161 stands and 127 shops, in the table.

## Refresh

After each map rebuild, refresh every file here at once from the rebuild's extract with
`scripts/refresh_places.py` (docs/OPERATIONS.md, "Refreshing the places after a map rebuild");
it also writes `as-of.json`, the extract's day each file was built from, which Settings' About
shows riders ("Places and racks from Oct 9, 2026"). Running one builder alone still works, but
then `as-of.json` no longer says that file's day: prefer the refresh. Nothing else changes: the
map reads the file as it is.

Update the figures and digest in "Status" and commit the file. The test
`test_bundled_file_is_well_formed` checks the result; the front end needs no
change.

## Places to eat

`food.json` is the Find food search's data (`src/lib/food.ts`; FOOD-SEARCH in
the v0.5.0 plan, owner 2026-10-11: "search for a midride crab restaurant or
pizza place"; "Mostly let's do a map search for it. People are willing to
detour for good food."). What counts (the OSM tags, public access, the
secured-site rule shared with the water layer, duplicates merged by name
within 200 ft (60 m)) is in the docstring of `scripts/build_food.py`. No
ratings: there is no open source for them, and Google's data is never copied.

One place per line, short keys:

| Key | Meaning |
| --- | --- |
| `id` | OSM element, `n` node, `w` way or `r` relation, then its id |
| `x`, `y` | longitude, latitude (5 decimals; a way or relation at its outer ring's mean) |
| `k` | kind: `r` restaurant, `f` fast food, `c` cafe, `i` ice cream, `p` pub, `b` beer garden, `fc` food court, `fs` farm stand (`shop=farm`), `m` market (`amenity=marketplace`) |
| `n` | `name` (or `brand` where there is no name) |
| `c` | `cuisine`, normalised: lower case, `_` for spaces, `;` between values, no repeats, at most 6 |
| `h` | `opening_hours`, as mapped |
| `web` | `website` (or `contact:website`), only an `http(s)://` address |

### Status

Generated on the build host on 2026-10-18 for v0.9.0, from the 2026-10-09
extract (`<DATA_ROOT>/extracts/source.osm.pbf`): 15,663 places, 12,940 of them
with a cuisine; 197 left out inside airports, military sites and prisons
(airport 133, military 63, prison 1). 2,284,887 bytes (562,745 with `gzip -9`),
sha256 `89956469a3819fa1ceeffed7c75955399fcfdf7bd3dd536b3aa709997a1b4cd4`.

| Kind | Places |
| --- | --- |
| restaurant | 8,040 |
| fast food | 5,061 |
| cafe | 1,537 |
| ice cream | 496 |
| pub | 300 |
| market | 116 |
| farm stand | 67 |
| food court | 34 |
| beer garden | 12 |

To rebuild, on the build host, from the repository root:

    .venv311/bin/python scripts/build_food.py \
        --pbf <DATA_ROOT>/extracts/source.osm.pbf

It prints the places by kind, how many have a cuisine, how many were left out
inside airports, military sites and prisons, and the file's size (and warns
over 3,000,000 bytes, as the front end fetches the whole file on the first
search). Record the counts, size and sha256 here and commit the file. `test_bundled_file_is_well_formed` in
`tests/test_build_food.py` checks it.

The v0.7.0 build adds farm stands (`shop=farm`, `fs`) and markets
(`amenity=marketplace`, `m`); the 2026-10-18 build above is the first with them
(67 farm stands, 116 markets).

## Places to see

`places.json` is Plan's Places to see tab, Go's Sights (behind More) and the
Places to see map layer (`src/lib/places.ts`; the owner, 2026-10-14: "Let's
categorize by things like museums, lighthouses, gardens, farmers markets,
etc."). What counts, by category, and what is left out (unnamed places,
private or unclear access, small plaques, production-only breweries, secured
sites) is in the docstring of `scripts/build_places.py`.

One place per line, short keys:

| Key | Meaning |
| --- | --- |
| `id` | OSM element, `n` node, `w` way or `r` relation, then its id |
| `x`, `y` | longitude, latitude (5 decimals; an area, a closed way or a relation, at the point deepest inside it over all its outer rings, and an open way halfway along it: `build_places.representative_point`) |
| `k` | category: `museum`, `historic`, `lighthouse`, `garden`, `viewpoint`, `market`, `zoo`, `nature`, `bridge`, `drink` |
| `n` | `name`; a covered bridge's `bridge:name` where it has one |
| `t` | what it is, where the category's own word is not exact: `gallery`, `farm`, `peak`, `memorial`, `war`, `statue`, `monument`, `ruins`, `battlefield`, `fort`, `botanical` (`build_places.kind_of`) |
| `h` | `opening_hours`, as mapped |
| `web` | `website` (or `contact:website`, or `url`), only an `http(s)://` address |
| `cv` | `1` on a covered bridge (`bridge=covered`), left out otherwise: the Scenic layer (v0.8.0, `src/lib/scenicLayer.ts`) draws the covered bridges and the viewpoints from this file |
| `s` | how many Wikipedias and sister wikis cover the place (Wikidata's sitelinks count for its OSM `wikidata` item), left out at none: the map shows the best known first |
| `w` | the title of its English Wikipedia article, where one is known |
| `c` | its mapped town, else a city within 5 miles (8 km), else the nearest town or village: for the card's first line where there is no `d`, and the web search where there is no `web` or `w` |
| `d` | a brief description, from `place-descriptions.json` |

Every place has a link (2026-12-26): 1,044 a website, 771 an article (319 of them both), 3,220 only the web
search. Four websites taken over by casino or betting pages are left out (`build_places.TAKEN_OVER`). An article comes from the place's Wikidata item or `wikipedia` tag; 65 are matched by an equal name
within 500 m, or 150 m where the title says more than the name. All 66 first found were read against
Wikidata's description and position: 65 are the place (a farmers market's is on the neighborhood it is in), and
the 150 m came from the wrong one, a statue.

`place-descriptions.json` is kept by hand (the owner, 2026-12-26: "Links and a brief description"), one entry
per OSM element: `n`, the place's name when the text was written; `d`, the text, one line of at most 25 words
that ends with a period; `s`, what it was written from: `wikipedia`, `wikidata`, `website` (the place's own) or
`osm` (its tags). The texts are in our own words and say only what that source says. A place that is renamed or
gone loses its text. `python3 scripts/place_descriptions.py [part.json ...]` checks the list, joins new texts
to it and lays it over `places.json`, with no extract or network; `scripts/build_places.py` lays it too.

A peak is kept only when at least 3 wikis cover it (`PEAK_WIKIS`, our default, unmeasured); the other
3,250 named peaks of 2026-12-25 are left out, and every named waterfall is kept.

`ghost-bikes.json` holds the ghost bikes (`memorial=ghost_bike`), which are not sights (the owner,
2026-12-26), one per line: `id`, `x`, `y`, `n` (the person's name), `a` (a short text) and `l` (links:
`u` address, `t` title, `p` publisher, `d` date), the last three left out where not known, and `g` on one
drawn as an outline (`r` removed, `u` not confirmed), and `q`, `1` where the place is approximate. Of the
406 on 2027-01-02, 150 are OpenStreetMap's and 256 are from the hand list (30 removed, 158 not confirmed); 363
have a name and 291 a text.

`ghost-bikes-found.json` is kept by hand (the owner, 2026-12-26: "See if you can extend the ghost bikes",
"news articles, etc, maybe a short summary"). `scripts/ghost_bikes.py` checks it and lays it over
OpenStreetMap's:

| Key | What |
| --- | --- |
| `id` | `ghost-...`, ours |
| `osm` | the OpenStreetMap ghost bike the entry adds to; its `name` wins. Left out on one OpenStreetMap misses |
| `name` | the person's name, left out when no source gives it |
| `status` | `standing`: a source from 2021 or later shows it, or OpenStreetMap has it. `unverified`: older or thinner word. `unplaced`: no source says where, or that it was ever put there. `removed`: a source says so. `unverified` and `removed` are drawn as an outline, `unplaced` not at all |
| `lat`, `lon`, `placement` | where, and how that was found: the corner a source names, not the bike's own spot |
| `approximate` | `true` where the source names a road, a block or the crash site, not the corner |
| `about` | at most 35 words: who the person was, where and when, only as its links say. No injuries, blame, drivers or family names, and no age for anyone under 18 |
| `links` | at most 3 pages, news first |
| `last_seen`, `sources`, `notes` | our evidence, never shown |

A cyclist's death is not a ghost bike: an entry needs a source that says one was put there. When a mapper
adds one to OpenStreetMap, the build joins the two: the same surname within 1,600 ft (500 m), or an unnamed
one within 160 ft (50 m) (our defaults, unmeasured); it is then a standing one. To add one, or to mark one gone, change this file and
run `python3 scripts/refresh_ghost_bikes.py --write`. `searched` names each map area we have looked in, and
when (docs/OPERATIONS.md, "Ghost bikes: a new area, and the monthly check").

### Status

Generated on the build host on 2026-10-18 for v0.9.0, from the 2026-10-09
extract (`<DATA_ROOT>/extracts/source.osm.pbf`): 2,105 places; 154 left out
inside airports, military sites and prisons (airport 11, military 143).
220,768 bytes, sha256
`81325c2ec570034b2a86dd08dec67aa08d5bca2f55341f633996f94581171c76`.

| Category | Places |
| --- | --- |
| historic sites and monuments | 810 |
| museums and galleries | 416 |
| gardens and arboretums | 260 |
| waterfalls and peaks | 211 |
| farmers markets and farm stands | 184 |
| viewpoints | 154 |
| lighthouses | 25 |
| covered and notable bridges | 16 |
| breweries, wineries and cideries | 15 |
| zoos, aquariums and nature centers | 14 |

To rebuild, on the build host, from the repository root:

    .venv311/bin/python scripts/build_places.py \
        --pbf <DATA_ROOT>/extracts/source.osm.pbf [--wikidata]

Without `--wikidata` each place keeps the count and the article in the file; with it both are asked for
again (network, about 130 questions), which a map with a new area needs, or its places have none and its peaks are left out.

It prints the places by category, how many were left out inside airports,
military sites and prisons, and the file's size. Record the counts, size and
sha256 here and commit the file. `test_bundled_file_is_well_formed` in
`tests/test_build_places.py` checks it.

## Campsites

`campsites.json` is the Campsites layer (`src/lib/campsites.ts`; the owner, 2026-12-23), fetched
when the layer is on, and when a ride or Roam starts. What counts, what is left out, how the three sources are merged and how
the kind is set are in the docstring of `scripts/build_campsites.py`. The managing agency's page
wins, then Recreation.gov, then OpenStreetMap; a fact none states is left out, and the card says it
is unknown. A campsite only OpenStreetMap has is kept only when somebody answers for it (a public
or trail operator, public land, or a stated fact), so fewer pins, each to be relied on. The Appalachian
Trail is closed to bicycles, so its shelters and camps no road or bikeable trail reaches are left out.

One campsite per line, short keys:

| Key | Meaning |
| --- | --- |
| `id` | OSM element (`n`, `w` or `r` and its id), else `rg` and Recreation.gov's id, or the hand list's id |
| `x`, `y` | longitude, latitude |
| `k` | kind: `h` hiker-biker, `f` free, `p` paid and first come, `r` reservation required, `u` details unknown |
| `n` | name |
| `hb` | `1` hiker-biker |
| `fee` | `y`, `n` |
| `r` | reservations: `y` required, `a` taken, `n` none |
| `w`, `ws` | water: `p` drinking water, `t` treat it, `n` none; its season: `c` off mid-November to mid-April, `s` in season only |
| `t`, `s` | toilets, showers: `y`, `n` |
| `g`, `pm` | `1` groups only; `1` a permit needed |
| `nt`, `mi` | the most nights a stay (one or two); the trail's mile |
| `h`, `web` | the months it is open ("Apr-Oct"), never clock hours; the agency's, booking or own page |
| `ap` | `1` where the point is rounded to a minute of a degree |
| `by` | its sources: `a` agency page, `r` Recreation.gov, `o` OpenStreetMap |

`agency-campsites.json` is kept by hand: each page's address, the day it was read and what it says.
Its `leave_out` boxes hold places a page rules out (reached only by boat, closed, youth groups
only), and its `links` the addresses that have moved (or died: null).
Read the pages again each spring, when the canal's water comes back on. `ridb-campsites.json` is the
cut of Recreation.gov's export for every area, served or not; `--fetch-ridb` (or
`refresh_places.py --campgrounds`) makes it again, and one under 80% of the last is refused.

### Status

Generated 2026-12-23 from that day's OpenStreetMap extracts (openstreetmap.fr's us-south and
us-northeast, clipped to the four served areas by the builder): 249 campsites, 41,721 bytes, sha256
`df7f9d90b8fdd481fdd9118cd5fc1df9850c869b5b46cb4c1b1964a852bf2cf0`; 36 left out inside airports
and military sites, and 9 reached on foot by the Appalachian Trail. No source states a fee for 107
of them, or water for 153.

| Area | Hiker-biker | Free | Paid, first come | Reservation required | Details unknown | All |
| --- | --- | --- | --- | --- | --- | --- |
| dc-baltimore | 17 | 0 | 0 | 24 | 31 | 72 |
| western-md-pittsburgh | 21 | 2 | 10 | 8 | 85 | 126 |
| virginia | 0 | 0 | 0 | 0 | 15 | 15 |
| southwest-florida | 0 | 0 | 0 | 1 | 35 | 36 |

All 31 of the canal's hiker-biker campsites are placed: 30 by OpenStreetMap, and Opequon Junction by
Recreation.gov. The Great Allegheny Passage's High Bridge site is in the hand list but not on the
map: no source gives its place.

## Trail mile markers

`trail-miles.json` is the trail mile markers (`src/lib/trailMiles.ts`; OWNER-DECISIONS
465: "some trails like the MBT and CCT should have mile markers as they can go
a distance without crossing a road"; Stephen, 2026-10-16: "Make sure the mile
markers are added to 311 when built"). The 311 report, "Where am I?" and the
road panel name a trail's nearest posted marker, or its computed mile, worked
out on the device; the map draws the markers from zoom 14 in, and on each line
a computed mark at every whole mile with no post of that trail within half a mile
(our default, unmeasured). Each is a small sign with the number in it, never a
circle (the route's own mile dots are): a post brown with a white number, a
computed mile white with a brown edge and number, its tap card saying "About
mile 12.". The signs sit beside the line, clear of a route mile dot on the same spot, and
are drawn just over the route's names (placed before them, so a name never hides
a sign) and under its mile dots. What counts as a
marker and as a trail, how a trail's line is found and which end is mile 0 is
in the docstring of `scripts/build_trail_miles.py`. App fetches it once the map
reaches zoom 14, a ride starts or the road panel opens; it is precached (not a
lazy asset), so a ride has it offline.

Two lists, one row per line, short keys:

| Key | Meaning |
| --- | --- |
| `trails[].n` | the trail's OSM `name` |
| `trails[].s` | the metres at the line's first point: from the posts where they fit (one or more), else 0 at a known trail's mile-0 end |
| `trails[].l` | the line from mile 0, `[lon, lat]` pairs, simplified to about 30 ft (10 m), 5 decimals |
| `markers[].id` | the OSM node, `n` then its id |
| `markers[].x`, `y` | longitude, latitude (5 decimals) |
| `markers[].t` | the name of the trail it stands on (the nearest named trail within 80 ft, 25 m) |
| `markers[].m` | the posted figure, in miles |

### Status

Generated on the build host on 2026-10-16, from the 2026-10-09 extract the
live stack builds from (`<DATA_ROOT>/extracts/source.osm.pbf`): 10 trail lines
over 2 miles and 52 markers on 5 trails; 32 left out as not on a named trail
and 1 as nearer a main road than the trail (the Washington, Baltimore &
Annapolis Trail's mile 0, `n8960887982`, 49 ft (15 m) from the trail; its line
still starts at mile 0 from the other posts). No interstate's posts (I-66,
I-495, I-270) are among the markers. 25,052 bytes, sha256
`81765e6da213ecc5cb3bcd44db35e26bf630b9b542bcd1bf57eabd2a676cc341`.

| Trail | Markers | Lines (mile at the first point) |
| --- | --- | --- |
| Chesapeake and Ohio Canal Trail | 44 | 4 (0.33 at Georgetown; 22.1, 54.8, 93.4 from posts) |
| Torrey C. Brown Trail | 3 | 1 (0, from posts) |
| Washington, Baltimore & Annapolis Trail | 3 | 2 (0, from posts) |
| Chesapeake and Ohio Canal Towpath | 1 | 1 (19.6, from its post) |
| Washington & Old Dominion Trail | 1 | 1 (0.10 at Shirlington) |
| Capital Crescent Trail | 0 | 1 (0 at Georgetown, 7.5 mi to Bethesda) |
| Great Allegheny Passage (2026-12-20, below) | 17 | 30 (0 at Cumberland; 5-mile pieces, from posts and anchors) |
| Montour Trail (2026-12-20, below) | 0 | 10 (0 at Coraopolis; 5-mile pieces, from the Council's posts) |
| Mount Vernon Trail (2026-12-20, below) | 0 | 1 (0 at the Mount Vernon estate, 18.0 mi) |

2026-12-20: GAP lines (Cumberland to Pittsburgh, 5-mile pieces) and its 17 Maryland posts
added by hand from OSM relations 1369277 and 2962355. The next full build with
`western-md-pittsburgh` replaces them.

2026-12-20, likewise: the Mount Vernon Trail's line (relation 1161688, 18.0 mi
from mile 0 at the Mount Vernon estate, the National Park Service's "Mount Vernon
Trail Mile 0") and the Montour Trail's (relation 2273484, 10 pieces, 46.7 mi from
Coraopolis to Clairton, its miles following the Montour Trail Council's own posts
every 5 miles, `MILE_ANCHORS`). 77,700 bytes (from 64,876), sha256
`4db330cdbb5900cd12015f9ef8d67ffefa97ed6f34757616e84b8f6f7ce3a625`.

2026-12-23: the High Bridge Trail's line taken out by hand, as the script now leaves it out:
its one post, mile 0 at Farmville, stands in the middle of the line, so the miles on either side
are not known. The post stays.
Not added (no agency mile 0 found): Western Maryland Rail Trail, Legacy Trail, B&A Trail, Panhandle Trail, Three Rivers Heritage Trail, Anacostia River Trail.

2026-12-26: lines added by hand, from OSM relations 1392951 and 9773990 (the C&O) and 8010285 (the
Virginia Capital Trail) and the file's own posts, as the script now draws them: the C&O from mile 106.5
to Cumberland (184.6 measured) and from 9 to 19.6, and the Virginia Capital Trail from 20.6 to Richmond.
The script had dropped the two long ones because their measured miles drift from the posts. The other
lines and the posts are unchanged. The next full build replaces them.
Later that day the file was built whole by the merged script from the extract of build
20261225T141750Z: the same C&O and Virginia Capital Trail lines, and Gordons Pond Trail and RiverWalk
in the new areas (82 lines).

The Metropolitan Branch Trail has no line yet: in OSM its Union Station piece
(1.6 mi) and its Brookland piece (1.8 mi) are about 2,500 ft (760 m) apart,
near 38.926 to 38.932 N, more than the quarter-mile join, and each is under
2 miles.

To rebuild, from the repository root on that host:

    .venv311/bin/python scripts/build_trail_miles.py \
        --pbf <DATA_ROOT>/extracts/source.osm.pbf

It prints the trail lines kept, the markers and the trails they are on (the
eight with most), how many were left out as not on a named trail or as a main
road's milepost, and the file's size. Over 600,000 bytes it fails (exit 1) and
writes nothing, as the front end keeps the file offline. Lines are drawn only
from cycleways and `bicycle=yes`/`designated` ways (and any way of a table
trail), and only where mile 0 is known: the trail's own posts, or the script's
`MILE_ZERO` table (the C&O Canal towpath and the Capital Crescent Trail from
Georgetown, the Metropolitan Branch Trail from Union Station, the W&OD from
Shirlington, the GAP from Cumberland, the Mount Vernon Trail from the Mount
Vernon estate) or, for the Montour Trail, its `MILE_ANCHORS`. Check that those
are there and their mile 0 is the right end, and that no road's posts (I-66,
I-495) are on a trail; record the counts, size and sha256 here and commit the
file. Add a trail to `MILE_ZERO` only from the managing agency's own published
mile 0, with its source in a comment (the Custis Trail's is not yet).
`test_bundled_file_is_well_formed` in `tests/test_build_trail_miles.py` checks
it. No map rebuild is needed: the tiles and the routing graph do not change.
