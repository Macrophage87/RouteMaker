# Data sources

Every data source RouteMaker shows the work of, with its full reference
(OWNER-DECISIONS 301: "Even if the license doesn't require crediting them, sources
need citing"; 306: "keep it brief and put the full information in documentation.
Sort of like how you'd cite in a paragraph").

The map, the route answer and the GPX export carry only the short credit given
under each source here, as an in-text citation would; this page is the reference
list. Where a licence fixes the wording, the credit keeps it: OpenStreetMap's ODbL
form "© OpenStreetMap contributors". Where it asks for the licence and the change to
be named (CC BY 4.0), the short credit says both ("DC Open Data (CC BY 4.0,
adapted)") and this page gives the rest. A source with no credit line is used
inside the project only and is shown nowhere.

`tests/test_credits.py` holds every credit the API and the front end display
(`routing.ATTRIBUTION`, `geocode.ATTRIBUTION`, `frontend/src/lib/credits.json`) to a
`Credit:` line on this page, and the fuller records (raw-file sizes and sha256,
item metadata, the licence texts verbatim) are in the fixture READMEs named below.

## OpenStreetMap

- Credit: `© OpenStreetMap contributors`
- What it is used for: every route, its roads, paths and facilities, the stress
  tiers' road attributes, the base map, place names and place search, the MARC Penn
  Line stations and the Metro elevators DC does not list, the public drinking water,
  restrooms and bike repair stands layer, Go's Repair chip (stands and bike shops), Find food
  (with farm stands and markets), the places to see (Plan's Places to see, Go's Sights), and the
  trail mile markers (the 311 report, "Where am I?", the road panel and the map).
  The Scenic layer (v0.8.0) reads three things from it: the East Coast Greenway and the US
  Bicycle Routes, from route relations (`type=route`, `route=bicycle`, `network=ncn`,
  `ref="USBR N"`, per <https://wiki.openstreetmap.org/wiki/WikiProject_U.S._Bicycle_Route_System>,
  and the forms also in use: a bare `ref=N` with `cycle_network=US:US` or `US`, or a name
  "U.S. Bicycle Route N";
  USBR 1 is relation 3022887, USBR 11 is 12126554, USBR 50 is 2532740; the Greenway is relation
  1774795, `network=ncn` with no USBR ref, and a section relation takes its parent's name;
  the ids are the sources note's, to be confirmed on the extract, docs/OPERATIONS.md);
  covered bridges, `bridge=covered` (<https://wiki.openstreetmap.org/wiki/Key:covered>: not
  `covered=yes`), named by `bridge:name`; and viewpoints, `tourism=viewpoint`. Read
  2026-10-16. Maryland's covered bridges per the Maryland Manual are Roddy Road, Loy's
  Station and Utica Mills in Frederick County and Jericho in Baltimore and Harford counties;
  whether OSM maps each as `bridge=covered` was not checked.
- Also: **climb names** (v0.10.0; on the map from the next map update), made when the map is
  built by `pipeline.climb_names`: the `name` or `ref` of the roads a climb rides; the named
  `natural=saddle` (or `mountain_pass=yes`), `peak`, `hill`, `volcano`, `ridge` or `arete` it
  runs up (<https://wiki.openstreetmap.org/wiki/Key:natural>,
  <https://wiki.openstreetmap.org/wiki/Key:mountain_pass>); else the nearest named `place`
  (<https://wiki.openstreetmap.org/wiki/Key:place>) within 3 mi (5 km). Credit: the
  OpenStreetMap credit above.
- Dataset: OpenStreetMap, the regional extract from Geofabrik
  (<https://download.geofabrik.de/>), fetched again at each map rebuild (docs/OPERATIONS.md,
  "The weekly rebuild"; the weekly timer is paused during active development, so rebuilds are
  run by hand).
- Publisher: OpenStreetMap contributors (OpenStreetMap Foundation).
- Licence: Open Database License 1.0 (<https://opendatacommons.org/licenses/odbl/1-0/>);
  credit form per <https://www.openstreetmap.org/copyright>.
- Retrieved: at each map rebuild; the extract's date is the rebuild's (`check_operations`).
- Records: `frontend/src/rail-data/README.md` (the MARC and elevator fixtures);
  `frontend/src/amenity-data/README.md` (public drinking water and restrooms, the Water and
  restrooms layer, by `scripts/build_water_restrooms.py`); the same README's "Places to
  eat" (restaurants, cafes and the like, farm stands and markets, the planner's Find food
  search, by `scripts/build_food.py`); and its "Places to see" (points of interest by
  category, and the ghost bikes, by `scripts/build_places.py`, with the hand list
  `frontend/src/amenity-data/ghost-bikes-found.json`, each entry with its news or memorial pages, read 2026-12-26); its "Campsites" (`scripts/build_campsites.py`); and
  its "Trail mile markers" (posted trail mile
  markers and the long named trails' lines, for the 311 report, "Where am I?", the road panel and
  the markers on the map, by `scripts/build_trail_miles.py`; their mile 0 and posts from the
  National Park Service's "Mount Vernon Trail Mile 0"
  (<https://www.nps.gov/places/mount-vernon-trail-mile-0.htm>), the Montour Trail Council's
  posts map (<https://montourtrail.org/maps-v-2/>) and gaptrail.org's "150 miles"
  (<https://gaptrail.org/>), each read 2026-12-20). The water file also holds bike repair stands and
  bike shops (`scripts/build_water_restrooms.py`). The layer's Throne smart
  restrooms are not OSM: a hand list, `frontend/src/amenity-data/throne-restrooms.json`, each
  unit with its city, county, parks or news source URL and the date read (2026-10-11), placed
  with the US Census Bureau geocoder (<https://geocoding.geo.census.gov/>, public domain).
- Also: **the District of Columbia's boundary** on the Mass Ride map (OWNER-DECISIONS 418,
  418a: the grey outside DC, the capacity tiles' clip, the route's "outside DC" notice). It is the
  extract's `boundary=administrative`, `admin_level=4`, `ISO3166-2=US-DC` relation, joined into rings
  by the rebuild's own `pipeline.states` code and simplified to about 30 ft (10 m) by
  `scripts/build_dc_boundary.py`; nothing was downloaded for it. Written 2026-10-05 from the
  2026-10-03 extract (`district-of-columbia-latest.osm.pbf`; the merged extract gives the same
  bytes): 1 polygon, 163 vertices, 3,630 bytes, about 68.3 sq mi (177 km², land and water).
  The two copies, `frontend/src/massride-data/dc-boundary.json` (the map) and
  `src/core/geodata/dc-boundary.geojson` (the tiles), are the same bytes
  (`tests/test_mass_tiles.py`). Credit: the line above, on the map, and "District of Columbia
  boundary: © OpenStreetMap contributors (ODbL)." under the Mass Ride legend.
- Also: **the outlines of Pennsylvania, West Virginia, Delaware and Virginia** (OSM relations 162109,
  162068, 162110 and 224042, ODbL), simplified together to about 0.001 degrees, read from
  polygons.openstreetmap.fr on 2026-12-23, in `src/core/geodata/state-outlines.geojson`: a ride is
  told only of the closure sources of the states it enters (`core.workzones.SOURCE_STATES`). The
  outlines of New Jersey, New York and the six New England states beside them are not OSM's: US Census
  Bureau TIGER/Line 2023 states, public domain, to about 0.002 degrees, read 2026-12-24, by
  `scripts/build_state_outlines.py`; those of North Carolina, South Carolina, Georgia and Florida
  are from the same file, read 2027-01-02.
- Also: **the Washington Monument grounds and Constitution Gardens** (v0.12.4,
  `src/routemaker/mallgrounds.py`): the grounds' two outlines and the six walk-only places
  (the Monument's plaza, the Vietnam Veterans Memorial, the Three Soldiers, the Vietnam Women's
  Memorial, Signers Island and a band along the Tidal Basin), drawn from OSM ways and a relation read
  from the API 0.6 on 2026-10-25. Why the walk-only places close: National Mall and Memorial Parks'
  superintendent's compendium, 36 CFR 4.30
  (<https://home.nps.gov/nama/learn/management/superintendent-s-compendium.htm>, read 2026-10-25).
  Records, ids and sha256: `fixtures/mall_grounds/README.md`. Credit: the OpenStreetMap credit above.

## Protomaps base map

- Credit: `Protomaps`
- What it is used for: the base map's vector style and the tile archive layout
  (`@protomaps/basemaps`, light flavour), served from `/basemap/region.pmtiles`.
- Publisher: Protomaps (<https://protomaps.com/>); the data in the archive is
  OpenStreetMap's (above), with Natural Earth (<https://www.naturalearthdata.com/>, public
  domain) for the low-zoom land, water and boundaries. Acknowledgements credits both.
- Version: the daily build `20261218` (`PROTOMAPS_BUILD` in `scripts/fetch_basemap.sh`,
  <https://build.protomaps.com/20261218.pmtiles>), cut to the region; retrieved 2026-12-19.
  The style package is `@protomaps/basemaps` 5.7.2 (`frontend/package.json`).
- Licence: `@protomaps/basemaps` is BSD-3-Clause (in the shipped `licenses.txt`).
- Records: docs/DEPLOYMENT.md (`scripts/fetch_basemap.sh`); docs/OPERATIONS.md, "The
  base map".

## DC Open Data (District of Columbia)

- Credit: `DC Open Data (CC BY 4.0, adapted)`
- Publisher: the District of Columbia, Open Data DC (<https://opendata.dc.gov/>),
  each layer's credit field as recorded.
- Licence: Creative Commons Attribution 4.0 International
  (<https://creativecommons.org/licenses/by/4.0/>), each item's licence text recorded
  verbatim in the READMEs below. "Adapted": the counts are normalised, the street
  attributes conflated onto OSM ways, the polygons merged and simplified.
- The layers, each with its own reference:
  - **2024 Traffic Volume** (District Department of Transportation; the layer's own
    name is `Traffic_Volume_-_2024`): annual average daily traffic, the stress tiers'
    District counts. Retrieved 2026-09-25; the file installed is
    `ddot-aadt-2024.geojson`, 19,021,354 bytes, sha256
    `e85b6024a1eeb6864f235f1cd12bad8f190d9ef332584a7cd74ca522225f0d0b`. The item id and
    the query URL were not recorded at ingest; the next refresh records them here.
    docs/PLAYBOOK.md, "The three reference inputs"; docs/DEVELOPMENT.md, "Reference
    data".
  - **Bicycle Level of Traffic Stress, 2020** (District Department of Transportation),
    downloaded with `scripts/fetch_agency_layer.py` as `ddot-lts-2020`; approved as a
    rating source (`routemaker.agency_lts.AGENCIES`, ranked with a county's). Installed
    into `reference/agency-lts.json` by `scripts/install_agency_lts.py` (docs/OPERATIONS.md,
    "Agency stress ratings (agency-lts.json)"); the road panel names "DDOT" beside its
    level. Item id, size, sha256 and the licence text verbatim: the download's README, to
    be copied here. The item, confirmed 2026-12-16 from its ArcGIS item JSON (owner DDOTGIS,
    title "Bicycle Level of Traffic Stress (LTS)", "LTS by LRS segment updated for the 2020
    moveDC update", feature service LTS_Segments_2020): 9c802555362e402c8cedfbcc26643824,
    <https://www.arcgis.com/home/item.html?id=9c802555362e402c8cedfbcc26643824>; that the
    download came from this item is still to be checked against its README. The help pages cite it.
  - **DDOT Bike Lane Projects** (District Department of Transportation),
    https://bikelanes.ddot.dc.gov/, read 2026-11-13: the Completed Projects tables
    (2020-2024) and the 2025-2026 project pages, by street, block range, facility type
    and year. Facts only (which streets got which bikeway, when), cited; the site's text
    and images are not copied. Read where the District's street record and OSM disagree
    about a bike facility (`routemaker.ddot_projects`; the owner, 2026-11-13: "When
    there's a mismatch in data, we search for the project's own data").
    `fixtures/ddot-projects/completed-bikeways.json`.
  - **DDOT Central Business District** (District Department of Transportation), item
    `32143ca8983d4476b64f4202162bf61e`, retrieved 2026-09-30; decides which sidewalks
    bicycles may not ride. Record and sha256: `fixtures/cbd/README.md`.
  - **Architect of the Capitol jurisdiction** (DC GIS), item
    `d9e8c786c9694e47979ef71a5c2f1a7a`, retrieved 2026-09-30, sha256
    `03e440f70147d42515dafe8bcc52eac3f88fd59d8ed824706ccbb776d1298d5f`; the Capitol
    grounds' sidewalks, and the Capitol polygon of the federal-land overlay.
    `fixtures/cbd/README.md`.
  - **Roadway Block** (District Department of Transportation / DC GIS), item
    `6fcba8618ae744949630da3ea12d90eb`, retrieved 2026-10-01, sha256
    `45066cff69065adeb0fb3ba3376abaaf58862bd37e3baba63d92062e68bb8108`; posted speed,
    lanes, one-way streets, bike lanes, parking and fallback counts in the District;
    and, since OWNER-DECISIONS 404, the Mass Ride capacity map's usable widths in the
    District (travel-lane, bike-lane and parking widths and lanes by direction,
    `routemaker.massflow`), credited on the Mass Ride legend in the credit line's own
    words with OpenStreetMap beside it. `fixtures/datasets/README.md`. The block's
    reversible-lane count is NOT trusted for the Mass Ride width (OWNER-DECISIONS
    405): the District ended Connecticut Avenue NW's reversible lanes in 2020, so the
    layer's count is stale there, and reversible lanes count as zero for the width
    everywhere unless a reviewed block is allowlisted. The LTS classifier and the
    crossing stress do count them, in each direction (OWNER-DECISIONS 425: "These tend
    to be high stress commuter roads"), except on Connecticut Avenue NW. The reason, and the owner's source for
    it: DCist, "Say goodbye to reversible lanes on Connecticut Avenue and hello to a
    bike-friendly redesign", 2021-12-15 (dcist.com), credited here. Connecticut Avenue
    NW north of Calvert St is then given three travel lanes each way by the owner's own
    knowledge (OWNER-DECISIONS 412, 2026-10-05: "Connect is 3 but one is sometimes used
    for parking, though double and even triple parking also happens."), overriding the
    layer's 1 + 1 plus 2 reversible: `fixtures/lane_overrides/`. The owner is the source;
    the Dupont Circle underpass's bike access and LTS 4 are decision 416.
  - **Metro Stations Regional** (<https://opendata.dc.gov/datasets/metro-stations-regional>;
    ArcGIS layer `DCGIS_DATA/Transportation_Rail_Bus_WebMercator/MapServer/51`) and
    **Metro Station Entrances (Regional)** (the same service, layer 111), retrieved
    2026-09-27, 13:39 UTC, sha256
    `b18dbfe0b4e2aadf9892a690d06099fdbce53f5a93279c5b7389bfa684265991` and
    `332ef7bb9b1d62b27e980304636bfa13683a2699a5037e2f2433bab42341bd34`; the station and
    entrance markers. The ArcGIS item ids were not recorded; the layer paths above are
    what was queried. `frontend/src/rail-data/README.md`.
  - **Traffic Signals** (District Department of Transportation; the layer's own name is
    "DDOT Traffic Signals"), item `ca6ad078a6f6415389e220704b7698ac`, ArcGIS layer
    `DCGIS_DATA/Transportation_Signs_Signals_Lights_WebMercator/MapServer/170`
    (<https://opendata.dc.gov/datasets/traffic-signal>); licence CC BY 4.0 (the item's,
    read 2026-10-19), item modified 2026-10-05, 1,597 signals, every `STATUS` Active.
    Marks the junctions at a District signal OSM does not map as one (v0.10.0;
    `pipeline.agency_signals`, docs/OPERATIONS.md "Agency traffic signals"); a record
    with `HAWK` yes marks the crosswalk it stands at. Fetched at rebuild time; size and
    sha256: the download's README, to be copied here.
  - **Planimetrics 2023: Sidewalks** (layer 11) and **Traffic Barrier** (layer 13) (DC GIS;
    <https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Planimetrics_2023/MapServer>),
    queried read-only per way on 2026-12-12, with the "Curb" layer (3): each sidewalk's width
    edge to edge, and whether a barrier or guardrail stands between it and the traffic lanes,
    for the DC bridge-sidewalk re-rate (#1682;
    `fixtures/overrides/2026-12-12-dc-bridge-sidewalk-rerate.json`, its `annotations`). Facts
    read into reviewed ratings; no geometry kept. The ArcGIS item ids were not recorded.
  - **National Parks** (NPS Map A: Park Service and other government-owned land; DC
    GIS), item `14eb1c6b576940c7b876ebafb227febe`, retrieved 2026-10-03, sha256
    `d2038ab8bb43ab947c8b377e01f47fb58e4b2cd16acd6d6dfe992a66b9184310`;
    **Reservations** (U.S. Reservations; District of Columbia), item
    `0ac4302b2e354fad986f07199e73a19e`, retrieved 2026-10-03, sha256
    `e4e34e2c425a052b40b04eef142448042cde6a57000b4ba5d81daea8168c364f`; **Military
    Bases** (DC Office of the Chief Technology Officer), item
    `21ee426eddc14014b80535cd6b8316e7`, retrieved 2026-10-03, sha256
    `951c9119eebfd879474bc03f305b5fff8941420b5edc15458a4e7def032407c5`. The Mass Ride
    map's federal-land shading (`frontend/src/federal-data/federal-land.json`, sha256
    `773f230f94c5a5b5ce576b17c09b83a3a4e10d5b8627f1d2c0e972d2b10ce4af`).
    `fixtures/datasets/README.md`, "Federal land".
  - **Public Bike Racks** (District Department of Transportation), item
    `650302fe184a4ebf84ca355e6f31fa18`, layer
    <https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Transportation_Bikes_Trails_WebMercator/MapServer/168>;
    licence CC BY 4.0 (the item's licence field; data.gov's record, updated 2026-10-27).
    Retrieved 2026-11-01 with `scripts/build_bike_parking.py --ddot`: 4,862 racks, each a
    point and its number of racks (`NUMBERRACKS`), joined into 3,914 places (racks within
    15 m are one place, their racks added up; "adapted"). Go's bike racks (Stephen, 2026-11-01):
    pins and "Ride to the bike rack" on a tapped spot's card, "End at the bike rack" under
    a route's card, and the racks layer drawn with Water and restrooms
    (`frontend/src/amenity-data/bike-parking.json`; `lib/bikeParking.ts`). DC's racks win
    over OpenStreetMap's within 25 m (from 2026-11-04 OSM lockers and bike rooms are always kept). OpenStreetMap's public amenity=bicycle_parking fills the
    rest of the region: `--pbf` on the PC, 2026-11-01, from the 2026-10-31 extract, 2,753
    places, 439 dropped for a DDOT rack within 25 m, 2,314 kept (ODbL 1.0); 6,228 places in all.
  - **Shared Mobility No Parking Zones** (District Department of Transportation), layer
    <https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Transportation_Shared_Mobility_WebMercator/MapServer/7>;
    catalog page <https://catalog.data.gov/dataset/shared-mobility-no-parking-zones>; licence CC BY
    4.0. 252 areas "where parking is prohibited" for shared scooters and permitted e-bikes, fetched
    2026-12-27 with `scripts/build_no_parking_zones.py` into `src/core/geodata/no-parking-dc.json`,
    each outline simplified by at most 3 ft (0.9 m). Used only to withhold the offer to leave a
    Capital Bikeshare e-bike outside a dock there (`core.no_parking`; v0.53.0). Unconfirmed: whether
    they match the shaded areas in Capital Bikeshare's app, which its licence bars us from copying,
    so the app tells riders to check it. DC alone: none were found for Virginia or Maryland. New
    since OWNER-DECISIONS 305, which found no published map.
    Baltimore City DOT's racks added 2026-11-04 (see Open Baltimore below): 6,351 places.
  - **Boundary Stones Location** (Office of the Chief Technology Officer; layer 42 of
    <https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Property_and_Land_WebMercator/MapServer>): the 2011
    GPS survey of the original District's boundary stones, good to 5 cm. Retrieved 2026-12-27: 39 points, all but
    SE 4. 38 of them place the stones in `frontend/src/lib/boundary-stones.json`; SE 9 has moved since.

## Nation's Capital Boundary Stones Committee (DC's boundary stones)

- What: what stands at each stone (`frontend/src/lib/boundary-stones.json`), and the places of SE 4 and SE 9, set or moved
  in 2016. Nothing is copied: the cards state the facts in our own words and link each stone's page.
- Source: <https://dcstones.org/>, its page on each stone, its map (updated 2026-09-11) and its May 2026 photos, and
  <https://www.boundarystones.org/>, all read 2026-12-27.
- To check again: SE 7, in storage since April 2024.

## DDOT Pavement Condition Index (DC-PCI)

- Credit: `DDOT Pavement Condition Index (DC GIS)`
- Dataset: **Pavement Condition Index FY-25**, layer 5 of DC GIS's
  `DDOT/PavementConditionIndex` FeatureServer
  (<https://rh.dcgis.dc.gov/dcgis/rest/services/DDOT/PavementConditionIndex/FeatureServer/5>;
  layers 0 to 5 are FY-12 to FY-25). Polylines with `PCI` (0 to 100), `PCICTEGORY`,
  `ROUTENAME`, `FROMSTREET`/`TOSTREET`, `ROUTEID`, `FROMMEASURE`/`TOMEASURE` and three
  unlabelled date fields, `DATE1`, `CONST_DATE` and `LSTMJRWRKD`; 1,000 records a
  page. Read from the service's metadata and two sample records on 2026-10-11 (the
  sample's `DATE1` values are 2026-02-27 and 2026-03-02). The District streets'
  smoothness reading, over OSM's `smoothness` (the owner, 2026-10-11: "DC score in
  most cases takes priority over OSM data"): 70 and over good, 55 to 69 fair (a small
  penalty), under 55 poor (rough), on streets only; alleys and trails keep OSM's.
  The road panel also shows the street's score and survey date as its Pavement line
  (`segment.pavement_pci`, `pavement_surveyed`; `core.segment_info.road_facts`), even where a
  newer OSM `smoothness` keeps OSM's reading for routing (not where a correction overrides it).
  Fetched at rebuild time with `scripts/fetch_agency_layer.py` (docs/OPERATIONS.md,
  "DC pavement condition (DC-PCI)"); not yet downloaded, so no size or sha256 yet.
- Publisher: District Department of Transportation and DC GIS (the service's
  `accessInformation`: "DDOT and DC GIS").
- Licence: the District's data terms
  (<https://dc.gov/page/terms-and-conditions-use-district-data>, "Terms and Conditions
  of Use for District Data", sent by the owner 2026-10-16): CC0 1.0 by default, CC BY
  4.0 where an item says so; credited either way, as the owner asked ("The distinction
  doesn't matter here as we're going to cite them"). This layer's own `copyrightText`,
  description and `licenseInfo` are empty (read 2026-10-11). Owner confirmation
  2026-10-16; `routemaker.pavement.LICENCE_CONFIRMED` is True.
- Assumption to confirm: `DATE1` is taken as the survey date; the service does not
  say which date field is which.
- Records: the download's README; `fixtures/pavement/overrides.json` for the owner's
  corrections; the rebuild's `dc-pavement-pci.csv` report.

## DDOT Bus Lanes

- Credit: `DDOT Bus Lanes (DC GIS)`
- Dataset: **Bus Lanes** ("Bus lanes in the District as of Dec 30, 2025"), ArcGIS item
  `d6fda75b60964b36b3363f3a5858d6d5`, feature layer
  <https://services.arcgis.com/neT9SoYxizqTHZPH/arcgis/rest/services/Bus_Lanes/FeatureServer/0>
  (layer name `Existing_Bus_Lanes_20230216`), in the City of Washington, DC's ArcGIS
  organization (DC GIS), owned by a dc.gov account, public. It is the layer DDOT's bus
  priority page draws (<https://buspriority.ddot.dc.gov/pages/buslanes>, through the web map
  `37906ceb0a374268b14436ca2f664b63` and the "Active Bus Lanes" dashboard
  `c26fc86cddf84796a9f3c93acbab73d7`). Not on opendata.dc.gov or maps2.dcgis.dc.gov (searched
  2026-12-21). 12 polylines, read 2026-12-21, with three fields of their own: `Corridor`,
  `Extents` and `Hours` (some hours name a direction, "Southbound: ..."). No side of the street
  and no bike field. H St NW: Penn Ave NW to 13th St NW, 7 am - 7 pm Mon - Sat; 13th St to 4th
  St NW and 2nd St NW to North Capitol St, 7 - 9:30 am and 4 - 6:30 pm Mon - Fri.
  Direction is only in the free text: a `Hours` (or `Extents`) segment starting "Westbound
  only:" or "Southbound:" holds only for the ways carrying traffic that way.
- Bikes: DDOT's own rule on the bus priority page, verified 2026-12-21 in the JSON of the hub
  page it renders (ArcGIS Hub page item `62d2488047b24affb11602cf0333f922`, "Bus Lanes", slug
  `buslanes`, of the bus priority site `63a719bc933b4c119a2d48784de6f821`):
  <https://www.arcgis.com/sharing/rest/content/items/62d2488047b24affb11602cf0333f922/data?f=json>.
  Its text, verbatim: "Authorized vehicles include the following: Public transit buses, tour
  buses, school buses, and streetcars; Bikes, e-bikes, and scooters; Maintenance vehicles (DC
  or WMATA vehicles that are actively making repairs); Emergency vehicles (while responding to
  an emergency); and Accessible transportation service vehicles [...]". Every record is stored
  as bikes allowed on that rule, credited to DDOT's page. The same page's hours table gives some
  directions the layer leaves out (H St NW Penn Ave to 13th St "Eastbound", I St NW
  "Westbound", Columbia Rd NW "Eastbound"); the rebuild reads the layer only.
- Use: facts for the road panel and the raters only (`pipeline.bus_lanes`,
  `segment.ddot_bus_lane`, `core.segment_info` "Bus lane"), labeled "DDOT bus lanes", with
  OSM's reading beside it where the two disagree (the owner, 2026-12-21). Never a level, a
  price or a graph tag. Fetched with `scripts/fetch_agency_layer.py --slug ddot-bus-lanes` and
  installed with `scripts/install_reference_data.py --ddot-bus-lanes`; not yet downloaded for a
  rebuild, so no size or sha256 yet.
- Publisher: District Department of Transportation, DC GIS.
- License: No license stated on the layer; used under the District's open data terms, pending
  confirmation. The item's `licenseInfo` and `accessInformation` are empty (read 2026-12-21).
  **For the owner to confirm.**

## HPMS traffic figures (FHWA)

- Credit: `FHWA Highway Performance Monitoring System (HPMS)`
- Dataset: **HPMS Spatial All Sections - 2024**, data.transportation.gov `42um-tgh5`
  (<https://data.transportation.gov/d/42um-tgh5>): every state's road sections with the daily
  traffic it reported (`aadt`, and the date behind it, `aadt_d`). Read 2026-12-23.
- Publisher: Federal Highway Administration, Office of Highway Policy Information.
- License: Public Domain U.S. Government (`USGOV_WORKS`, <https://www.usa.gov/government-works>),
  as the dataset's own record states.
- Use: a labeled traffic estimate on roads no agency counted (`pipeline.traffic_estimates`,
  `segment.volume_estimate`), for the road panel and the raters. Never a count, a level, a price or
  a graph tag. The rest get the median and usual range of this build's counted roads
  of the same class, setting, lanes and speed, and, where known, homes and jobs nearby
  (`census`; `roads` where homes and jobs were not used). It rests on at least 20 separate streets.
- Averages: many states report one number for a county's local roads (506 a day on 99% of
  local routes in a Pittsburgh sample), so local roads and repeated numbers say "may be an area
  average".
- Maryland: an estimate from Maryland's counts or its HPMS sections is left out of the open data
  download, as its counts are.
- Checked 2026-12-23. Matching: on DC, Maryland and Virginia roads that have an agency count, HPMS
  was within a factor of two on 92% to 100% of ways in every group; both likely come from the same
  state counts, so this checks the matching, not the counts. Like-roads estimate, on counted streets
  left out of it: within a factor of two on 67% (primary 77%, tertiary 57%, residential 54%,
  unclassified 38%), and inside its range on 78%. With a whole state left out: Pennsylvania 62%,
  Virginia 59%, Maryland 63%, Florida 40% (no homes or jobs in that test). Counted small roads are often the
  busier ones, so quiet streets may be estimated high.
- Fetched with `scripts/fetch_hpms.py`, installed with `scripts/install_reference_data.py --hpms`
  (OPERATIONS.md, "Traffic estimates (HPMS)"). Not yet installed for a rebuild.

## VDOT traffic volume

- Credit: `VDOT`
- Dataset: VDOT's annual traffic volume (AADT) export, Virginia Roads open data
  portal (<https://www.virginiaroads.org/>), `vdot-aadt-2024.geojson`; the stress
  tiers' Virginia counts up to the 2026-12-23 map. Retrieved 2026-09-25; the file installed is 100,789,629 bytes,
  sha256 `aa298951bb3707c2c2dd4e640679fd1c348eb9935d1ffa2ef4b89a567bac5204`. The
  dataset's own URL on the portal was not recorded at ingest. It is a cut to Northern
  Virginia (38.13 to 39.32 N), not the state. The statewide 2025 layer replaced it on
  2026-12-24, for the next map (`vdot-aadt-2025.geojson`, 417,407,834 bytes,
  sha256 `732290d10d4dffbc9b5887565fbac693dadbe0acb969b814e267b90993679926`):
  <https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/VDOT_Bidirectional_Traffic_Volume_2025/FeatureServer/0> (item `558fde82244b440294d831a3f815338f`; 126,011 sections, 129 with
  no line). Its terms are VDOT's disclaimer, which also says the files "are for use in performing
  the official business of the Commonwealth of Virginia". So the data release only links VDOT's
  counts, speeds and lanes (the owner, 2026-12-31: "Link only"; `routemaker.open_data`).
- Publisher: Virginia Department of Transportation.
- Licence: an open portal with the disclaimer above (PLAN.md, "Licensing").
- Records: docs/PLAYBOOK.md, "The three reference inputs"; docs/DEVELOPMENT.md,
  "Reference data".
- Dataset: **HMMS Traffic Signals (2023 Snapshot)** (v0.10.0), ArcGIS item
  `0d4c36cd061f4be280691d9ff6d36419`
  (<https://www.virginiaroads.org/datasets/0d4c36cd061f4be280691d9ff6d36419_0>), layer
  <https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/HMMS_Traffic_Signals_Flat_NEW/FeatureServer/0>,
  from VDOT's Traffic Engineering Division: "a snapshot of Traffic Signal data recorded in
  VDOT HMMS up through October 2023" (signal records have since left HMMS, so it is not
  updated). 3,153 records on 2026-10-19; `ASSET_SUBTYPE` Traffic Signal and Pedestrian
  Hybrid Beacon with `STATUS` Active are read, Intersection Flashers left out. **Report
  only** (`pipeline.agency_signals.REPORT_ONLY`): being stale, it marks nothing; the
  rebuild's `reports/agency-signals.csv` lists each signal OSM lacks as "would add", for
  comparison (the owner, 2026-10-19: "Since it's stale, just report it for comparison.
  It's likely OSM is better."). Licence: the item's VDOT disclaimer
  (sent by the owner 2026-10-19: use "at its own risk", "provided without any guarantee
  of accuracy, timeliness or completeness"), the portal's terms as for the counts above.
  Fetched at rebuild time; size and sha256: the download's README, to be copied here.

## VDOT posted speed limits

- Credit: the `VDOT` credit above (one publisher, one credit).
- Dataset: **VDOT Posted Speed Limits on State-Maintained Roads**, ArcGIS item
  `4a41cef6e60e4ba09ac545fdf62c27a3`, layer
  <https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/VDOT_Posted_Speed_Limits/FeatureServer/0>
  ("Posted Speed Limits on VDOT maintained highways in Virginia. Updated weekly."), shown
  on VDOT's own Speed Limits Map. Not read by the build: queried 2026-10-31 at the
  midpoint of each Fairfax way in `fixtures/overrides/2026-10-31-owner-virginia-ratings.json`
  (within 20 m), and only ways it posts at 35 mph keep a row, each citing the one limit
  and route (the owner, 2026-10-31: "Keep 32, cite VDOT"). Licence: VDOT's portal
  disclaimer, as for the counts above. Read by the build for the Virginia area since v0.37.0
  (`scripts/install_reference_data.py --vdot-speed`, `routemaker.agency_roads.parse_vdot_speed`):
  `CAR_SPEED_LIMIT` is the posted limit and wins over OSM's on the state road classes it
  is held to; variable zones (`SPEEDZONE_TYPE_DSC` "Variable School", "Variable Others")
  are left out. Fetched over the Virginia area's boxes only.

## VDOT lane inventory

- Credit: the `VDOT` credit above.
- Dataset: VDOT's `NUMOFLANES` layer,
  <https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/NUMOFLANES/FeatureServer/0>
  (about 560,000 records statewide; state routes and the city and town streets VDOT
  inventories). Read by the build for the Virginia area (`--vdot-lanes`,
  `routemaker.agency_roads.parse_vdot_lanes`): `NUMBEROFLANE` by `FACILITY` (3 undivided,
  4 divided; one-way and reversible records are left to OSM). VDOT publishes no field
  notes; how a divided road's count is read (one carriageway where the other direction has a
  divided record within 200 m, our default, unmeasured; both ways otherwise) was worked out
  from the layer on 2026-12-08. The speed column is not read. ArcGIS item
  `fe9cfcf2db17448683a1a802d40de300`. License: VDOT's portal disclaimer, as above.
- Both VDOT layers reach only ways mapped as a state road's class (tertiary and above,
  `agency_roads.STATE_ROAD_HIGHWAYS`): the records name a route, not a street, so a
  residential or unclassified street, including most secondary routes (600 and up),
  keeps OSM's facts.

## FDOT Roadway Characteristics Inventory (Southwest Florida)

- Credit: `FDOT`
- Shown in the map's credits (`frontend/src/lib/credits.json`) since Southwest Florida was turned on
  for riders on the beta (the owner, 2026-12-08).
- Publisher: Florida Department of Transportation, Transportation Data and Analytics
  Office (TDA), on FDOT's ArcGIS organisation (`services1.arcgis.com/O1JpcwDW8sjYuddV`),
  updated weekly from the Roadway Characteristics Inventory (RCI). State roads and the larger
  county roads (Three Oaks Parkway is one).
- Layers read by the rebuild (`scripts/install_reference_data.py --fdot`, `--volume
  --volume-source fdot`; `routemaker.agency_roads.parse_fdot_rci`):
  `Maximum_Speed_Limit_TDA` (item `4a61f17ab4784202ae10d7d5fb3bf9de`, `SPEED`),
  `Number_Of_Lanes_TDA` (item `3f217f88f25347709458ee7f9f651e03`, `LANE_CNT`) and
  `Annual_Average_Daily_Traffic_TDA` (item `ceb698fb86d446c08f0b8e54acab6293`, `AADT`).
  `Bike_Lane_TDA` (item `32b8fa6d23974ed7bed110ea93341a79`, `DESCR` by `ROAD_SIDE`; from 0.53).
  The posted speed and lane count are the state's record and win over OSM's on the state road
  classes they are held to. The bike lane fills only roads with no `cycleway` tag in OSM,
  where it covers nearly all of the mapped road. Sharrows are not lanes; separated lanes are
  read as buffered, since the record does not say what separates them.
- Licence: Florida public records (Florida Constitution article I, section 24; Florida Statutes chapter 119), which a state agency may not
  copyright without a statute allowing it: public domain (the owner, 2026-11-26, citing the
  Department of State's public records presentation,
  <https://soe.dos.state.fl.us/pdf/GC_Presentation-Public_Records-Final_20191210.pdf>). Published in the public data release with FDOT's "NO WARRANTIES
  ... DISCLAIMER OF LIABILITY" text kept beside it.
- Downloaded 2026-11-23 for the Southwest Florida box, each with its README (source,
  licence text, time, count, sha256), to the project files `data/fdot-2026-11-23-wide/`
  (the wider box, Sarasota to Shark Valley; `data/fdot-2026-11-23/` is the first, smaller box).

## Lee and Sarasota county street files (Southwest Florida)

- Credit: `Lee County, Florida`
- Credit: `Sarasota County, Florida`
- Layers, both ArcGIS feature services, whole county, fetched 2026-12-26 with
  `scripts/fetch_agency_layer.py` to the project files `data/fl-county-speeds-2026-12-26/`:
  - Lee County GIS, "Road Centerlines with Address Ranges" (item
    `c0bbf975391043dc856b462088478f0e`, 80,294 rows), `SpeedLimit`. `SPEED_DISPATCH` is for
    emergency vehicles and is not read.
  - Sarasota County, "Street" (item `aac0a6700a8f42398682e691de2f5348`, 35,089 rows),
    `speedlimit`; its server needs `--order-by objectid`.
- Read by the rebuild for the speed only (`scripts/install_reference_data.py --fl-county`;
  `routemaker.agency_roads.parse_fl_county`). Neither county says its figures are posted, so they
  fill a road only where FDOT and OpenStreetMap give no limit, only on a way of the same name,
  and the road card says "recorded by the county".
- Left out: each county's default (25 in Lee, 71% of rows; 30 in Sarasota, 68%), the
  City of Venice's (25 in Sarasota's file) and figures under 25. On those streets the speed stays an estimate.
- Checked 2026-12-26 by miles matched, exact figure (OpenStreetMap's Florida extract of that week;
  FDOT's 2026-11-23 layer, freeways left out):

  | | Against OSM's limits | Against FDOT's |
  | --- | --- | --- |
  | Lee, figures kept | 76% of 622 mi | 81% of 531 mi |
  | Lee, the default 25 | 22% of 141 mi | 3% of 32 mi |
  | Sarasota, figures kept | 87% of 213 mi | 80% of 252 mi |
  | Sarasota, the default 30 | 22% of 121 mi | 52% of 38 mi |

  Many of OSM's Florida limits name FDOT's 2011 layer as their source, so the two columns are not
  independent. Roads given a limit neither source had: about 1,000 mi in Lee, 730 in Sarasota.
- License: Florida public records, public domain (the owner, 2026-11-26; "FDOT Roadway
  Characteristics Inventory" above). Both counties disclaim accuracy and liability; the text is in
  each download's README.
- Collier County publishes no speed layer we found; Charlotte County only gives limits at about 240
  count stations.

## PennDOT road layers (Western Maryland and Pittsburgh)

- Credit: `PennDOT`
- Publisher: Pennsylvania Department of Transportation, its Roadway Management System (RMS) and
  local roads, on PennDOT's own ArcGIS Server,
  `https://gis.penndot.gov/arcgis/rest/services/opendata/<layer>/MapServer/0`. No ArcGIS Online
  item; codes from PennDOT's RMS data dictionaries on PASDA (`RMSSEG.pdf`, `RMSADMIN.pdf`,
  `RMSTRAFFIC.pdf`, read 2026-12-17).
- Layers read by the rebuild (`scripts/install_reference_data.py --penndot`, `--volume
  --volume-source penndot`; `routemaker.agency_roads.parse_penndot`, `penndot_count`):
  `roadwaysegments` (`LANE_CNT` by `FAC_TYPE`, 1 one-way or one carriageway, 2 two-way;
  `SURF_TYPE`), `roadwayadmin` (`SPEED_LIMIT`, `FHWA_FUNC_CLS`), `roadwayshoulder`
  (`SHLD_PAVE_WIDTH`, each side, `SHLD_SIDE_IND`), `roadwaytraffic` (`CUR_AADT`,
  `BASE_ADT_YR`; `DIR_IND` N, S, E or W is one carriageway's count, added to the other
  carriageway's beside it (taken twice where there is none), except on a ramp, a route
  numbered 8000 to 8999) and
  `pennsylvanialocalroads` (the surface only, from its miles of each kind, and only on a way
  whose street name agrees, or is the same street-type words ("Street Road"); its speed,
  lanes and sidewalks are almost all empty). The speed and lanes win over OSM's on the state road
  classes (`agency_roads.STATE_ROAD_HIGHWAYS`); the shoulder (each side's) and the
  surface fill only what OSM leaves unsaid. Not read: bike lane (Y/N, no side or kind), parking,
  divider, total width, urban/rural (the Census urban areas decide), pavement condition, truck
  percentage. The layers share one centerline, so each installed file (and each side of the
  shoulders) is matched to the ways on its own (`RoadFeature.layer`).
- License: the services say only "PennDOT Open Data"; no terms text found. Used and cited, the raw
  record kept private; the public data
  release only links it, its speeds, lanes and counts blank there (`routemaker.open_data`:
  not in `OPEN_ROAD_AGENCIES`).

## DelDOT road inventory (Maryland and Delaware)

- Credit: `DelDOT`
- Shown since the area's first map (v0.52.0).
- Publisher: Delaware Department of Transportation, on the State's FirstMap ArcGIS Server,
  `https://enterprise.firstmap.delaware.gov/arcgis/rest/services/Transportation/`. No ArcGIS
  Online item (`accessInformation` "DelDOT"); the layers carry no domains (values read
  2026-12-22).
- Layers read by the rebuild (`scripts/install_reference_data.py --deldot`, `--volume
  --volume-source deldot`; `routemaker.agency_roads.parse_deldot`, `deldot_count`):
  `DE_Roadways_Main/MapServer/15` "SPEED LIMIT" (`SPEED_LIMIT` only where `VALUE_TEXT` is
  "Posted Signage" or "Resolution": "Delaware Code" rows are the statutory default and
  "Unknown" ones unsourced), `DE_Roadways_Main/MapServer/20` "ROADWAY LANE SHOULDER MEDIAN"
  (`THRU_LANES` by `DIVIDED_STATUS`; a divided record is one carriageway's where the other
  direction, `ROAD` ending `-R` for `-F`, is recorded within 200 m, both ways otherwise; one-way
  records are left to OSM; `SURFACE_TYPE`), and `DE_Assets/MapServer/10` "TRAFFIC COUNTS LAST 10
  YEARS" (`CURRENT_AADT`, both directions, dated by `YEAR_LAST_COUNTED`, the count it is grown
  from). Speed and lanes win over OSM's on the state road classes only
  (`agency_roads.STATE_ROAD_HIGHWAYS`). Not read: shoulders, median, DelDOT's own bicycle LTS
  (`DE_Bicycle_Network_Model`, comparison only).
- License: none named; the Delaware Open Data Portal terms
  (<https://opendatacouncil.delaware.gov/open-data-portal-terms-of-service/>) are "as is", with no
  license or attribution rule. Used and cited, the raw record kept private; the public data
  release only links it, its speeds, lanes and counts blank there (`routemaker.open_data`:
  not in `OPEN_ROAD_AGENCIES`).

## WVDOH road inventory (West Virginia)

- Credit: `WVDOH`
- Shown since the area's first map (v0.52.0).
- Publisher: West Virginia Division of Highways, its linear referencing system ("the County
  based referencing LRS for the entire state of WV ... all state and nonstate routes ... updated
  twice annually"),
  `https://gis.transportation.wv.gov/arcgis/rest/services/Roads_And_Highways/Publication_LRS/MapServer`.
- Layers read by the rebuild (`--wvdoh`, `--volume --volume-source wvdoh`;
  `routemaker.agency_roads.parse_wvdoh`, `wvdoh_count`), each fetched with `RH_TO_DATE IS NULL`
  (the layers keep every event's history) and read only where `LocError` is "NO ERROR": 63
  "Speed Limit" (`SPEED_LIMIT_MPH`), 74 "Through Lanes" (`NUM_THROUGH_LANES`, the road's
  total both ways, also on a `ROUTE_ID` ending NB, SB, EB or WB: each direction's record
  repeats it, every interstate's NB and SB records saying 4 where I-79 is two lanes each
  way), 70 "Surface Type" (`SURFACE_TYPE`, by the layer's own domain) and 2 "AADT" (`AADT`,
  `AADT_YEAR`; both ways, on a carriageway's record too: I-64's EB and WB records near
  Charleston carry 93,500 for 2025 and 75,900 for 2020; where the other direction's record
  beside it is newer, the older keeps its own line and takes the newer count and year; the 2021 records with an empty `REAL_ESTIMATE`
  and no `PREVIOUS_AADT` are one stand-in figure per county and are not read). Speed and lanes win
  over OSM's on the state road classes only; the surface fills what OSM leaves unsaid.
- License: WVDOT's disclaimer only (<https://transportation.wv.gov/disclaimers>; general
  information, no warranty). Used and cited, the raw record kept private; the public data
  release only links it, its speeds, lanes and counts blank there (`routemaker.open_data`:
  not in `OPEN_ROAD_AGENCIES`).

## State road layers, Pennsylvania to Maine

- Credit: `NJDOT`
- The others' credits, each agency and FHWA HPMS, are added to the map's credits
  (`frontend/src/lib/credits.json`) and the Acknowledgements page with their areas' first map; not
  used before then.
- Whole-state files fetched 2026-12-24, read through one table (`routemaker.state_layers.ROADS`,
  `pipeline.agency_signals.STATE_SIGNALS`) by `scripts/install_reference_data.py --state-layer`.
  Speeds and lanes are held to the state road classes (`agency_roads.STATE_ROAD_HIGHWAYS`).

- The data release only links all of these but the federal file (`src/routemaker/linked_sources.csv`): none is in
  `routemaker.open_data.OPEN_ROAD_AGENCIES`. That CSV also lists the state, county and city files only
  the raters read; add a row there for each new one (state, publisher, name, use, license, link).

| Agency | Speed | Lanes | Count | Signals | Terms |
| --- | --- | --- | --- | --- | --- |
| PennDOT | `roadwayadmin`, `JURIS` 1, 2 and 5 only | `roadwaysegments` | `roadwaytraffic` | live list, DVRPC's, not read yet; the 2021 export only reported | none stated |
| NJDOT | federal | federal | `njdot-aadt` | none | no liability |
| NYSDOT | its roadway layer | the same | the same, where a year was counted | three-color signals in use | **not accepted** |
| CTDOT | `ctdot-speed`, and federal | federal | `ctdot-aadt`, `COMB` rows | `ctdot-intersections`, not read yet | information only, no warranty, own risk |
| RIDOT, MassDOT | federal | federal | none | none | |
| VTrans | `vtrans-speed`, with a certificate, no school or seasonal zone; and federal | federal | both layers, status A or E | state and town, not read yet | none stated: **not accepted** |
| NHDOT | federal | federal | `nhdot-roads`, actual counts only | none | none stated: **not accepted** |
| MaineDOT | `mainedot-roads`, posted only | federal | the same, actual counts only | signals, not beacons; not read yet | none stated: **not accepted** |

- **Federal** is each state's own report to FHWA (HPMS 2024, "HPMS traffic figures" above), main
  roads only (classes 1 to 6). Its speeds and its lanes only fill a road OSM has none for, and
  yield to an agency's own (`agency_roads.REPORTED`, `WayFacts.lanes_reported`): nothing says the
  speeds are posted, and a lane count is for a whole section, not each street of it. Left out as likely
  defaults: Maine's speeds (it reports 25 or 45 on 212 unposted miles), Rhode Island's 25 on town roads (9
  in 10 are 25), and New York's 55 in town off the principal roads.
- **PennDOT's 25**: all 168,293 local records (`JURIS` 4) and all but 21 of `JURIS` 3 say 25, a
  filled default. `--state-layer` leaves them out; the older `--penndot` still reads them.
- **VTrans' speeds**: every record with no certificate (`CERT_NO`) holds `SPEED_LIMIT_DEFAULT`, a
  filled default, so only the 1,279 with one (and no special zone) are read.
- **Counts** are both directions together. One side's figure is added to the other side's beside
  it, for PennDOT, VTrans' limited-access layer, NHDOT and MaineDOT. With no other side beside it,
  PennDOT's and an interstate's are taken twice and any other is left out. Also left out: in
  Maine, a street with a second road number within 45 m (Russell Street, Lewiston), and a route's
  two directions on two streets (Rockland); in New Hampshire, one counter's figure on both sides
  (the Spaulding Turnpike, where it is the whole road's; elsewhere it is half). NHDOT's
  `aggregate_aadt` is not used: on some roads it is one side's again. A Vermont E is grown from a
  count in the last six years
  (<https://vtrans.vermont.gov/sites/aot/files/documents/ROUTELOGAADT2023.pdf>). Counts whose year
  the layer does not give (VTrans, NHDOT, MaineDOT) carry none.
- **Not read**: New Jersey's centerline speeds (one figure per road class, two counties), MassGIS's roads
  (counts from 2016 or before; its terms have users hold the State harmless), Connecticut's modeled
  counts, shoulders outside Pennsylvania, and one-way flags.
- **Terms**: the owner to confirm each. A signal list is installed but not read until its source is
  True in `agency_signals.LICENCE_CONFIRMED`; none of these is. New York's two layers (the New York
  State Terms of Use, a contract in which the user indemnifies the State) and the road layers of
  VTrans, NHDOT and MaineDOT (none stated) are refused without `--accept-terms`. The raw records stay private, as VDOT's do.
- **For the raters only** (the owner, 2026-12-25: "Use state road data without a license as research
  for rating not distribution"): those four states' records, and city, county and regional files, are
  set beside the roads to rate by `rating_records` (docs/OPERATIONS.md). They never reach a column of the data
  release, which links them; a Why note may cite one. DVRPC's license asks for credit
  (<https://catalog.dvrpc.org/dvrpc_data_license.html>, read 2027-01-01): Acknowledgements gives it.

## State road layers, North Carolina to Florida

### North Carolina and South Carolina

- Off until `RM_COVERAGE_AREAS` names the state. Whole-state files fetched 2027-01-02 to the project files
  `data/nc-2027-01-02/` and `data/sc-2027-01-02/`, each layer with its README (source, terms, count
  against the service's, checksum, share filled, checks).
- Read through `routemaker.state_layers.CAROLINAS` and `pipeline.agency_signals.STATE_SIGNALS`
  (`--state-layer`), held to the state road classes. Before the first map that uses them: credit `NCDOT`,
  `SCDOT` and FHWA HPMS in `frontend/src/lib/credits.json` and on the Acknowledgements page.

| | Speed | Lanes | Counts | Signals | Shoulders |
| --- | --- | --- | --- | --- | --- |
| North Carolina | `ncdot-roads`, ordinances only; federal | the same; federal | the same | `ncdot-signals`, `ncdot-intersections` | the same, raters only |
| South Carolina | `scdot-speed`; federal | `scdot-lanes`; federal | `scdot-aadt`, 2025 | `scdot-signals`, 2021, only reported | 2023, raters only |

- **NCDOT's speeds**: a number in `SpeedLimitID` is a traffic ordinance, and is read (30,126 miles). "Statutory"
  is the legal default filled in, 35 in towns and 55 outside (57,924 miles), and is not. Against OSM's limits
  in Raleigh, Wilson and Asheville the ordinances agree on 981 of 1,084 and the filled 35s on 417 of 861.
  The federal file's 35s and 55s are mostly the same defaults (74% and 84%), so they are left out.
- **NCDOT's lanes** are one direction's on a divided road and both on any other, by comparison with the
  federal file. Its **counts** are both directions together, held on one side of a divided road. All are dated
  2025, but a station not counted that year is grown from an earlier count; most are counted every two years.
- **NCDOT's signals**: flashers and rapid-flash beacons are left out. The intersection inventory adds 1,478
  signals, nearly all local ones. Its page says it was made for traffic safety analysis; it holds no crash records.
- **SCDOT's speeds** (`Regulatory`) agree with OSM's on 2,149 of 2,613. They cover few secondary roads (3,054 records).
  Figures under 25, on 144 very short sections, are left out. Its **lanes** and **counts** are both directions together.
- **Federal** is HPMS 2024. The 2025 edition has no more local counts: 91 sections in North Carolina, and in
  South Carolina 184,622 of 186,543 are marked as estimates.
- **Terms**: all but the federal files need `--accept-terms`, and the signal lists also their source True in
  `agency_signals.LICENCE_CONFIRMED`. NCDOT states only that it is not liable for errors. SCDOT's layers state none; its
  website (<https://www.scdot.org/disclaimer.html>, read 2027-01-02) says "You may not modify, publish,
  transmit, display, ... create derivative works or in any way exploit, any of the content, in whole
  or in part, without the express written permission of SCDOT".
- **For the raters only**: paved shoulders, and street files of Raleigh, Durham, Greensboro, Columbia,
  Greenville and Greenville County (`data/nc-sc-local-2027-01-02/`).
- Not read: Charleston's and Charleston County's speeds (46% and 26% agree with SCDOT's), SCDOT's newer signal
  list and Mecklenburg County's (Charlotte's) streets (their servers' robots.txt).

### Georgia and Florida road data

- Off until `RM_COVERAGE_AREAS` names `georgia` or `florida`. Whole-state files fetched 2027-01-02 to the
  project files `data/ga-2027-01-02/` and `data/fl-2027-01-02/`, each layer with its README (source,
  terms, count against the service's, checksum, share filled).
- Before the first map that uses them: credit each publisher in `frontend/src/lib/credits.json`, on the
  Acknowledgements page and, for Florida's, in `routemaker.open_data.INCLUDED`.
- Read through `routemaker.state_layers.GEORGIA_FLORIDA` and
  `pipeline.agency_signals.GEORGIA_FLORIDA_SIGNALS` (`--state-layer`); FDOT's own four layers are
  read as before (`--fdot`, `--volume`), from the whole-state files.

| | Speed | Lanes | Counts | Signals | Shoulders |
| --- | --- | --- | --- | --- | --- |
| Florida | FDOT; county and city files (below) | FDOT | FDOT, 2025 | FDOT, Miami-Dade, Palm Beach, Orange | FDOT, raters only |
| Georgia | federal file, main roads; five counties, raters only | federal file, main roads | GDOT's 2025 in the federal file, main roads | none with open terms | a sample, raters only |

#### Florida

- **FDOT's shoulders** (`Outside_Shoulder_Type_TDA`, `Outside_Shoulder_Width_TDA`) are not read by the
  build. The raters' records add up the paved bands (types 1 and 2) from the lane outward. FDOT counts
  a designated bike lane and paved parking in them (RCI Handbook, chapter 7, feature 214,
  <https://ftp.fdot.gov/public/file/f4AjZDYOkUuiQbGMNaRD6g/FDOT_RCI_Handbook_Chapter_7.pdf>).
- **FDOT's posted speed** on a street with no sign is the legal 30 or 55, which its collectors enter (the
  same handbook). Of the 21,556 counts, all dated 2025, 10,885 are flagged as computed from that
  year's count (`AADTFLG` C); the rest are estimates or grown from older ones. The reader does not look
  at the flag.
- **Signals**: FDOT's `Traffic_Signal_Locations_TDA`, types 02, 03 (mid-block, for people on foot) and 05,
  not beacons or emergency signals; it holds mostly state roads. Miami-Dade, Palm Beach and Orange
  counties' lists, signals in service only. Broward's needs `--accept-terms broward-signals`: its Terms of
  Use (<https://www.broward.org/Terms/Pages/Default.aspx>, read 2027-01-02) say "You may not reproduce,
  distribute, display, transmit, modify ... the content of the Site without the prior written
  permission of Broward County".
- **License**: Florida public records, public domain ("FDOT Roadway Characteristics Inventory" above),
  as for Lee and Sarasota.

##### Florida county and city street files

Read for the speed only, as Lee's and Sarasota's are: a speed fills a street of its own name that
neither FDOT nor OpenStreetMap gives a limit. None but Hillsborough's says its figures are posted. Each
figure was checked on 2027-01-02 by miles matched, and kept where about 70% or more agreed exactly;
each file's default is left out.

| File | Kept | Against OSM's limits | Left out |
| --- | --- | --- | --- |
| Hillsborough, "Posted Speed Limit" (edited 2022-11) | 25 and over | 86% of 645 mi (FDOT's: 88% of 1,069) | |
| Miami-Dade, "Street Maintenance" | 30 and 40 on larger streets, 25 on local ones | 78%, 86% and 74% | 30 on local streets (the default), 35 (57%), 45 (49%), state roads |
| Palm Beach, street file | county 30, 40, 45, 50; town 30, 40, 45 | 79 to 97% | 35 (65% county, 41% town), 25, private roads and special districts |
| Orlando, street centerlines | 30 to 50 | 73 to 95% | 25 (the default, 62% of rows), 55 (17%) |
| St. Petersburg, "StreetsData" | 25 to 45 | 79 to 99% | 30 on residential streets: Florida's limit where no sign says another (Fla. Stat. 316.183(2)) |

OSM's limits are not always independent: St. Petersburg's 25s agree on 99% of 414 miles, more likely
copied than seen.

Not read: Broward's BSAP file (FDOT's speeds on state roads, class defaults elsewhere), Duval's (a 911
file; 58% agree), Orange County's (sheriff's dispatch speeds). Pinellas County publishes none we found;
Tampa's server refuses requests.

#### Georgia

Georgia lacks, as open data: posted limits on county and city streets, a statewide signal list, counts on most
local streets, and shoulders beyond a sample.

- **Federal file** (`hpms-ga`, HPMS 2024, "HPMS traffic figures" above): GDOT's speeds and lanes on the
  main roads, as gap fillers; the speeds are nearly all on state routes. Its local "counts" are a few averages (2,250 on
  77,825 sections) and are treated as such. The 2025 edition is no better there: 250 local sections have a count.
- **Counts** (`gdot-hpms-counts-2025`, FHWA's `HPMS_FULL_GA_2025`, public domain as its page says): the figures
  marked A in `aadt_vt`. No page we found explains the mark. Against the 2024 file, 74% of the B
  figures are the older one times 1.00 to 1.03, and the A ones follow no factor, so A is read as counted in 2025.
  Both directions together (HPMS Field Manual, item 21).
- **GDOT's 2023 counts** (`gdot-aadt-2023`, statewide, republished by the Atlanta Regional Commission):
  `Statistics_Type` Actual only, 15,015 of 45,979. No terms stated: `--accept-terms`.
- **Signals**: Atlanta, DeKalb, Athens, Columbus, and the Atlanta region's 2021 list (reported only,
  being old). None has open terms, so each needs `--accept-terms`, and its source True in
  `agency_signals.LICENCE_CONFIRMED`.
- **For the raters only**: speeds from Gwinnett, Coweta, Clayton, Athens-Clarke and Forsyth (no open terms), and GDOT's
  paved shoulders on about 1,100 sampled miles (Road Inventory 2025, "as is").
- Not used: Atlanta's, Fulton's and Columbus' speeds (33 to 48% agree), DeKalb's (one figure per road class), Augusta's (its
  page forbids reproduction), GDOT's crash layers.

## NOAA tide predictions (the beach path)

- Credit: `NOAA` (added to the map's credits if the beach path is turned back on; it is off since 2026-12-02, so the map
  draws no tide; the beach note in Go is kept short)
- Publisher: NOAA Center for Operational Oceanographic Products and Services (CO-OPS,
  <https://tidesandcurrents.noaa.gov/>; API documentation <https://api.tidesandcurrents.noaa.gov/api/prod/>,
  read 2026-12-16), `api.tidesandcurrents.noaa.gov/api/prod/datagetter`, `product=predictions`,
  `interval=hilo`, `datum=MLLW`, `time_zone=gmt`, `units=english`.
- Stations: eight on the open Gulf by the Southwest Florida beaches
  (`scripts/build_tides.py` `STATIONS`, from NOAA's station list, 2026-11-23).
- Licence: a US Government work, public domain. Kept in the repository as
  `frontend/src/tide-data/tides.json` (low tides only, about 400 days).

## NOAA tide predictions (the ride weather sheet)

- Credit: `Tides: NOAA`, in the ride weather sheet's sources when a tide shows (Stephen 2026-12-05: "Add tides,
  which matters for some rides close to the coast, but these are minor").
- Station list: CO-OPS metadata API,
  `api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions` (about 3,500 stations), kept
  a day in the server's memory. A route gets the nearest station within 1.5 km of its line (our default, unmeasured),
  from samples about every 400 m the page sends with the weather points (`core.tides`).
- Predictions: the same `datagetter` call as above (`interval=hilo`, `datum=MLLW`, GMT), for 120 hours (yesterday to four days ahead),
  kept 6 hours by station. NOAA is asked for a station id only, never a place.
- Use: a high tide within 90 minutes of the rider passing the station is a minor line (rank 15, our default), and
  the highs and lows from 3 hours before leaving to 3 hours after the finish are the summary's Tide row.
- Licence: a US Government work, public domain.

## Florida Greenways and Trails, Existing Trails (trail uses)

- Credit: `Florida DEP (Office of Greenways and Trails)`
- Shown in the map's credits since Southwest Florida was turned on for riders on the beta (the owner, 2026-12-08).
- Layer: **Florida Greenways and Trails System - Existing Trails**, Florida Department of
  Environmental Protection open data
  (<https://ca.dep.state.fl.us/arcgis/rest/services/OpenData/OGT/MapServer/3>). The
  field `TYPE` names each trail's uses; any type that lists Biking (such as "Biking",
  "Hiking/Biking" or "Biking/Equestrian"), and "Multi-Use", opens the trail ways OSM is silent about
  for bicycles (`routemaker.trail_uses`; the owner, 2026-11-25, "Most of the trails that
  are advertised for biking are closed for biking"). A way's own `bicycle` tag wins.
  `SURFACE` gives a trail way's hard surface where OSM has none.
- Installed with `scripts/install_reference_data.py --fl-trail-uses` as
  `trail-uses.json`; fetched with `scripts/fetch_agency_layer.py` after the owner
  approves the download (2026-11-26: 5,732 records, project files
  `data/fl-ogt-2026-11-26/`).
- Licence: Florida public records (Florida Constitution article I, section 24; Florida Statutes chapter 119), which a state agency may not
  copyright without a statute allowing it: public domain (the owner, 2026-11-26, citing the
  Department of State's public records presentation,
  <https://soe.dos.state.fl.us/pdf/GC_Presentation-Public_Records-Final_20191210.pdf>). Published in the public data release.

## Wikidata (how well known a place is, and its article)

- Dataset: Wikidata's count of the Wikipedias and sister wikis covering an item (`wikibase:sitelinks`),
  from its query service, <https://query.wikidata.org/>, for the items OpenStreetMap's `wikidata`
  tags name, and the titles of the English Wikipedia articles on them, or on a place of the same name
  at the same spot; retrieved 2026-12-26.
- Use: which places to see the map shows first, which peaks count as one, and the Wikipedia link on a
  place's card (`scripts/build_places.py --wikidata`; `s` and `w` in `frontend/src/amenity-data/places.json`);
  also facts for the brief descriptions, below.
- Licence: CC0 (<https://www.wikidata.org/wiki/Wikidata:Licensing>). No credit is required.

## Descriptions of places to see

- What: a sentence on a place's card, kept in `frontend/src/amenity-data/place-descriptions.json`, each with the
  kind of source it was written from. Written from 2026-12-26 on.
- Sources: the place's English Wikipedia article (text CC BY-SA 4.0; none is copied, and the card links the
  article), its Wikidata item (CC0), its own website (the card links it), or its OpenStreetMap tags (ODbL 1.0).
- Licence: our own words, stating facts from those sources.

## Recreation.gov (campsites)

- Credit: `Data Source: Recreation.gov`
- Dataset: the Recreation Information Database (RIDB) full export, CSV,
  <https://ridb.recreation.gov/downloads/RIDBFullExport_V1_CSV.zip> (no key; the export of
  2026-12-21, retrieved 2026-12-23).
- Use: the federal campgrounds of the Campsites layer (`scripts/build_campsites.py`): which exist,
  whether they take reservations, a fee where the text states one, water, toilets and showers, and
  the booking page. The cut is `frontend/src/amenity-data/ridb-campsites.json`.
- Licence: free to use with the credit above, in those words.

## C&O Canal campsites

- Credit: `National Park Service, C&O Canal`
- Pages, read 2026-12-23: "Primitive Campsites"
  <https://www.nps.gov/choh/planyourvisit/primitive-campsites.htm> and the reservable campgrounds
  <https://www.nps.gov/choh/planyourvisit/reservable-campgrounds.htm>.
- Use: the canal's 31 hiker-biker campsites and 6 campgrounds in the Campsites layer: fee,
  reservations, water and its season, toilets, the one-night limit and the mile
  (`frontend/src/amenity-data/agency-campsites.json`, each with its page). Their places are
  OpenStreetMap's, or Recreation.gov's where OpenStreetMap has none.
- Licence: works of the US government, public domain.

## Great Allegheny Passage campsites

- Credit: `Great Allegheny Passage Conservancy`
- Pages, read 2026-12-23: each trailside hiker-biker campground's own under
  <https://gaptrail.org/amenities/>, listed in `agency-campsites.json`.
- Use: the same facts for the trail's hiker-biker campgrounds, each linked from its card.
- Facts only, with a link to the page; no text or picture is republished.

## Montour Trail campsites

- Credit: `Montour Trail Council`
- Page, read 2026-12-23: <https://montourtrail.org/campsites/>.
- Use: the same facts for the trail's three hiker-biker campsites (Boggs, Kurnick, Gill Hall).
- Facts only, with a link to the page; no text or picture is republished.

## Other agencies' campsite pages

- Pages, read 2026-12-23, each listed in `agency-campsites.json` with what it says: the National
  Park Service's on Greenbelt Park and the Everglades, Maryland DNR's on Green Ridge State Forest,
  Hart-Miller Island, Point Lookout and Cunningham Falls, and those of Prince George's County
  Parks, NOVA Parks and Florida State Parks.
- Use: facts for Greenbelt and Green Ridge, and why a few places are left out (reached only by
  boat, closed, or youth groups only).
- Facts only; no text or picture is republished.

## NPS National Capital Region road centerlines (36 CFR 4.30)

- Credit: `National Park Service, National Capital Region`
- Layer: **NCR Road Centerlines (Public View)**, ArcGIS item `b7f8cb2a84ee42c4bab76549a5d6ec86`
  (<https://www.arcgis.com/home/item.html?id=b7f8cb2a84ee42c4bab76549a5d6ec86>), service
  <https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NCA_Road_Centerlines_(Public_View)/FeatureServer/0>.
  Retrieved 2026-12-13 (1,905 lines, sha256 `9adb969d0c009a30f67e0df0939b280cd4d8e0fba9af25b02da34a3478340741`;
  stored with its provenance README in `~/rmdata/datasets/federal/nps-ncr-road-centerlines/`).
- Use: the field `OPENTOPUBLIC` (with `RDSTATUS`) says whether a park road in the region's units
  (the C&O Canal, Rock Creek Park, the GW Memorial Parkway, Catoctin, Prince William Forest,
  Manassas, Antietam, National Capital Parks-East ...) is open to the public's cars. The
  National Park Service rule (36 CFR 4.30, `restricted_areas.nps_closures`) reads it over OSM's
  tags for that one attribute (the owner, 2026-12-13): `Yes` (not temporarily closed or
  decommissioned) opens an unpaved road, "No Public Vehicles | Yes Pedestrians and Bicycles"
  opens it as designated for bicycles, `No` and "Authorized Vehicles Only" close it unless
  something designates it, and `Unknown`/`Other`/blank leave it to the tags. A judged way
  matches a line when half or more of it lies within 15 m of lines with the same answer, on the
  same rough bearing (`pipeline.nps_roads`). The road panel's source line names it
  (`segment_info.ATTR_SOURCES["nps-ncr-roads"]`).
- Installed with `scripts/install_reference_data.py --nps-ncr-roads` as `nps-roads.json`.
  The weekly rebuild refuses to run without it (`ReferenceData.load(require_ncr_roads=...)`,
  docs/OPERATIONS.md); `RM_ALLOW_NO_NCR=1` builds without it, with a warning, the rule then
  reading the OSM tags alone.
- Licence: the item's licence text is only an NPS disclaimer (no warranty; not a legal
  document). A work of the US federal government, public domain (17 USC 105); credited all the
  same.

## National Park Service bike rules (36 CFR 4.30) and the parks' pages

- 36 CFR 4.30 (<https://www.ecfr.gov/current/title-36/chapter-I/part-4/section-4.30>): bicycles
  in a National Park System unit only on park roads and parking areas open to the public's cars,
  and on routes designated for bicycles. Facts and law, no credit; the road panel cites it.
- Each park's designated routes, read from its own page on 2026-12-13
  (`restricted_areas.NPS_PARK_RULES`): Shenandoah
  (<https://www.nps.gov/shen/planyourvisit/biking.htm>: Skyline Drive and paved areas, and the
  Rapidan Fire Road for about a mile to a signed turnaround), Everglades
  (<https://www.nps.gov/ever/planyourvisit/bicycling.htm>: main park roads, the Shark Valley
  tram road, the Old Ingraham Highway, the Long Pine Key Nature Trail, the Snake Bight and Rowdy
  Bend trails; the page was last updated in 2018 and calls the last three not maintained) and
  Big Cypress National Preserve (<https://www.nps.gov/bicy/planyourvisit/bicycling.htm>: the
  Fire Prairie Trail, Bear Island Grade, Nobles Grade, established roads and the designated
  off-road vehicle trails). No public Big Cypress ORV trail layer was found (2026-12-13); its
  ORV trails are read from OSM's tags, and its unnamed tracks are read as ORV trails (the
  owner, 2026-12-13); the Florida Trail stays closed but for its levee sections.
- South Florida Water Management District levees (Big Cypress, Everglades): open to bicycles,
  the owner, 2026-12-13, citing <https://floridahikes.com/biking-the-florida-trail/> (checked
  2026-12-13): "Cyclists can follow the levees built and maintained by the South Florida Water
  Management District and used by the Florida Trail". Read from OSM's tags; no data taken.
- Pending: the NPS proposed rule "Bicycle Use in Park Areas", Federal Register document
  2026-17902 (1 September 2026; comments closed 2 November 2026; no final rule known as of
  2026-12-13). It would make it easier for parks to designate service roads, paths and, under
  conditions, natural-surface trails for bicycles; Class 2 e-bikes are left out and Wilderness
  is unchanged. It does not change the open-to-cars-or-designated test, but designations may
  change: recheck it before each release (docs/OPERATIONS.md) and add new designations to the
  park table.

## Federal wilderness boundaries (Wilderness Connect) and the bicycle rules

- Credit: `Wilderness Connect, University of Montana`
- Dataset: **Wilderness Areas in the United States**, ArcGIS item
  `52c7896cdfab4660a595e6f6a7ef0e4d`, redrawn yearly from the agencies' own boundaries. Fetched
  2026-12-24 by `scripts/build_wilderness.py`: the 58 areas that touch the map's areas (fetched again 2027-01-02, with North
  Carolina to Florida: 109), simplified
  to about 5 m in `src/core/geodata/wilderness.geojson` (the rebuild's rule,
  `restricted_areas.wilderness_closures`; its `boxes` are the map boxes asked for) and about 10 m in
  `frontend/src/amenity-data/wilderness.json` (the map).
- Licence: "This data is available for public use of any kind. Crediting Wilderness Connect is
  requested."
- The rules, facts and law, no credit, read on ecfr.gov and law.cornell.edu 2026-12-24: the
  Wilderness Act, 16 U.S.C. 1133(c) (<https://www.law.cornell.edu/uscode/text/16/1133>): "no other
  form of mechanical transport"; 36 CFR 261.18(b)
  (<https://www.law.cornell.edu/cfr/text/36/261.18>), national forests: "Possessing or using a
  hang glider or bicycle" is prohibited; 36 CFR 4.30(h)(2)
  (<https://www.law.cornell.edu/cfr/text/36/4.30>), parks: "Possessing a bicycle in a wilderness
  area established by Federal statute" is prohibited; 50 CFR 35.5
  (<https://www.law.cornell.edu/cfr/text/50/35.5>), wildlife refuges: "no other form of mechanized
  transport".

## New York's own wilderness (PAD-US) and its bicycle rules

- Credit, from the upstate New York map on (docs/OPERATIONS.md, "The build that adds the last four"): `U.S. Geological Survey, Protected Areas Database of the United States (PAD-US) 4.1`
  (<https://doi.org/10.5066/P96WBCHS>), asked for as a citation, not required.
- Dataset: the USGS's own layer of PAD-US 4.1, ArcGIS item `d1c464bac63d44bc88a4a059dc69d259`. Fetched
  2027-01-01 by `scripts/build_wilderness.py` into the same two files as the federal areas: 25
  wilderness areas (20 in the Adirondacks, 5 in the Catskills), and, for the rebuild's rule alone,
  the Adirondacks' primitive areas and St. Regis Canoe Area. They are DEC's boundaries of 2021-10-13,
  as the New York Natural Heritage Program gave them to the USGS; land classified since is missing.
- Licence: the USGS's metadata, Access Constraints: "These data are in the public domain."; its
  ScienceBase item, Rights: "Public Domain." (both read 2027-01-01). PAD-US's notes name no limit on
  New York's part.
- Not used: DEC's own layer ("Secondary Distribution of the data is not allowed"); the Adirondack Park
  Agency's land classification, whose page gives no licence and copies of which say "Do not publish or
  redistribute these data ... without written permission"; OpenStreetMap's areas (ODbL), which are
  DEC's too and match PAD-US's to better than 99% on the four compared, but anyone may edit them.
- The rules, facts and law, no credit, read 2027-01-01: 6 NYCRR 196.7
  (<https://www.law.cornell.edu/regulations/new-york/6-NYCRR-196.7>; the state's own site was not
  read): "The operation of bicycles is prohibited" in 16 named Adirondack wilderness areas (b), and in
  25 named primitive areas (c) and St. Regis Canoe Area (d) "except on existing roads legally open to
  the public or where specifically allowed by the department". The Adirondack Park State Land Master
  Plan, November 2025 (<https://apa.ny.gov/files/laws/APSLMP.pdf>), covers the areas classified since:
  in wilderness "Public use of bicycles will be prohibited"; in primitive and canoe areas the same but
  for public roads, the administrative roads DEC designates and, in the Essex Chain Lakes Primitive
  Area, former all-season roads (so that area is left out). The Catskill Park State Land Master Plan,
  August 2008 (<https://extapps.dec.ny.gov/docs/lands_forests_pdf/cpslmp.pdf>): in wilderness, public
  use of "bicycles, and other wheeled or mechanized transportation devices ... will be prohibited",
  but for four Primitive Bicycle Corridors (Diamond Notch, Dutcher Notch, Mink Hollow, Overlook
  Turnpike), "where bicycles are permitted": 100 ft gaps in the wilderness shapes. The Catskills have
  no primitive or canoe areas, and no regulation like 196.7 was found for them.
- Opened by DEC, read 2027-01-01: the St. Regis Canoe Area Unit Management Plan, June 2006, p. 83
  (<https://extapps.dec.ny.gov/docs/lands_forests_pdf/srcafinal.pdf>): "Open the Fish Pond Truck Trail and
  the St. Regis Pond Truck Trail to mountain bike use", as far as the circle at Fish Pond and the landing by
  the St. Regis Pond fish dam (`restricted_areas.STATE_OPENED_WAYS`).
- Left closed: Crane Pond Road, in the Pharaoh Lake Wilderness. The Adirondack plan (p. 76) leaves its
  right-of-way out of the wilderness, but says in the same paragraph that the state closed the road by order on
  December 4, 1989, upheld in court; DEC's page calls it the Crane Pond Trail. No source found opens it to bicycles.

## Land and open water past the map's edge (Census Bureau, Natural Earth)

`src/core/geodata/land.geojson`, by `scripts/areas/build_land.py`, fetched 2026-12-27: the map greys
out only land outside its areas, so open water shows as water. Both sources are public domain, no
credit required.

- US Census Bureau, 2023 cartographic boundary file `cb_2023_us_state_500k`: the states' shores.
- Natural Earth 1:10m land, lakes and countries (<https://www.naturalearthdata.com/>): land outside the
  United States, such as Canada, Cuba and the Bahamas.

`src/core/geodata/land-world.geojson`, by the same script, fetched 2027-01-02: Natural Earth 1:110m land
and lakes, for the land further off at the widest zooms.

The ferry crossings (`frontend/src/amenity-data/ferries.json`, by `scripts/build_ferries.py`) are
OpenStreetMap's, read 2027-01-02, ODbL. Operators' websites OpenStreetMap lacks are listed by hand
in that script, and so are the seasonal ferries' first and last days (`SEASONS`), each with the page
it was read on 2027-01-02: the operator's own, but for a few where it gives none (a park's, a state's
or a local paper's). Read them again each spring.

The southeastern ferries' bike rules, each on the operator's own page, read 2027-01-02:

| Ferry | Bikes |
|---|---|
| NCDOT car ferries: Hatteras, Currituck-Knotts Island, Aurora-Bayview, Cherry Branch-Minnesott Beach, Southport-Fort Fisher (<https://www.ncdot.gov/travel-maps/ferry-tickets-services/Pages/ticket-prices.aspx>) | Yes, $2 with the rider |
| NCDOT Cedar Island, Swan Quarter and Ocracoke (same page) | Yes, $3 with the rider |
| NCDOT Ocracoke Express, passengers only (same page) | Yes, $1 on top of the $7.50 fare |
| St. Johns River Ferry, Jacksonville (<https://jtafla.com/transit-services/st-johns-river-ferry/>) | Yes, $1 |
| Savannah Belles Ferry (<https://www.catchacat.org/getting-around/savannah-belles-ferry/>) | Yes, free |
| Cumberland Island (<https://www.nps.gov/cuis/planyourvisit/biking.htm>) | Yes, $10, 15 a trip; reserve |
| Cape Lookout's ferries (<https://www.nps.gov/calo/planyourvisit/ferry.htm>) | Each operator's own; may charge |
| Key West Express (<https://www.keywestexpress.net/faq/>) | Yes, $100 round trip, reserved; no e-bike, tandem or recumbent |

No rule was found on the operator's page for Bald Head Island, Daufuskie, Sapelo, Fort Sumter,
Caladesi Island, Egmont Key or Fort Matanzas. OpenStreetMap says no bikes to the Dry Tortugas, Cayo
Costa, Sunset Key and Anclote Key. Check that the Tampa Cross-Bay Ferry still runs.

## Time zones (49 CFR 71 and the Census Bureau)

The line between Eastern and Central time, one table in three places (`src/routemaker/zone_line.json`,
`frontend/src/lib/zoneLine.json`, `ZONE_LINE` in `mcp/routemaker_mcp.py`), by
`scripts/build_time_zone_line.py`, read 2027-01-02. All public domain, no credit required.

- The rule: 49 CFR 71.5 (<https://www.ecfr.gov/current/title-49/subtitle-A/part-71>), which names the
  counties on each side.
- The counties: Census Bureau TIGER/Line 2023 (`tl_2023_us_county`).
- Gulf County, Florida, is split along the Jackson River and the Intracoastal Waterway: TIGER/Line 2023
  linear water for the county.

Simplified to about 55 m (180 ft), then rounded to 11 m (36 ft).

## Pennsylvania's sidewalk law (75 Pa.C.S. 3508 and 102)

- No credit: law. Read 2026-12-24 on the General Assembly's site. Section 3508(b)
  (<https://www.legis.state.pa.us/WU01/LI/LI/CT/HTM/75/00.035.008.000..HTM>) bars riding a
  bicycle on a sidewalk in a business district "unless permitted by official traffic-control
  devices"; section 102
  (<https://www.legis.state.pa.us/WU01/LI/LI/CT/HTM/75/00.001.002.000..HTM>) defines the
  district by its frontage. The rebuild measures it from OpenStreetMap
  (`pipeline.business_districts`); no other data taken.

## Places that bar riding on every sidewalk

- No credit: law. Read 2026-12-24; the rebuild closes the sidewalks (`pipeline.business_districts`).
- Baltimore City Code, Article 31, section 18-8
  (<https://codes.baltimorecity.gov/us/md/cities/baltimore/code/31/18-8>): "It is unlawful for any
  person to ride a bicycle on any sidewalk or footway of this City"; walking one is allowed. State
  law leaves the choice to each city. The owner chose to follow it, 2026-12-24.
- Philadelphia Code 12-808, as the city's 2022 bicycle map states it
  (<https://www.phila.gov/media/20220511131100/Bicycle-Map_2022.pdf>): "If you are over the age of
  12, sidewalk riding is illegal". The code itself was not read.
- New York City, 34 RCNY 4-07(c)(3) and Administrative Code 19-176, in the city's rules summary
  (<https://www.nyc.gov/html/dot/downloads/pdf/bicyclerules-english.pdf>): no riding on
  sidewalks "unless sign allows", or unless the rider is 12 or younger on wheels under 26 inches.
- New Hampshire, RSA 265:26-a (<https://gc.nh.gov/rsa/html/XXI/265/265-26-a.htm>): "No person
  shall drive any vehicle upon a sidewalk"; RSA 265:143 gives a rider a driver's duties. The
  statute does not name bicycles; the state's 2009 rider brochure cites it for "don't ride on
  sidewalks" (seen in a search summary, not opened).
- Georgia, O.C.G.A. 40-6-144, and Charleston SC, City Code 19-125: under "Default speed limits" below,
  read 2027-01-02.

## Maryland traffic counts (MDOT SHA)

- Credit: `State of Maryland (MDOT SHA)`
- Dataset: **MDOT SHA Annual Average Daily Traffic (AADT)**, ArcGIS item
  `77010abe7558425997b4fcdab02e2b64`, layer 1 "MDOT SHA Annual Average Daily Traffic
  (AADT) Segments"
  (<https://services.arcgis.com/njFNhDsUCentVYJW/arcgis/rest/services/MDOT_SHA_Annual_Average_Daily_Traffic/FeatureServer/1>),
  also listed on Maryland iMAP. The stress tiers' Maryland counts where no other
  count reaches a road (FOLLOWUP-MDOT-AADT, OWNER-DECISIONS 429; first case MD 185,
  Connecticut Ave, from the DC line to MD 410, which the layer counts at 39,141 a day,
  OBJECTID 161492). The field `AADT` is the latest year, both directions together;
  the layer's description, read 2026-10-11, says it "is for the year 2024". Download
  approved by the owner for the v0.5.0 rebuild (2026-10-10); fetched at rebuild time
  with `scripts/fetch_agency_layer.py` (docs/OPERATIONS.md, "Maryland traffic counts
  (MDOT SHA)"), which records the size, sha256 and the item's licence text verbatim
  in the download's README. Downloaded for the v0.5.0 rebuild on 2026-10-11 at
  17:57 UTC, clipped to the coverage box: `mdot-sha-aadt.geojson`, 31,486,316 bytes,
  sha256 `494667299550afca312d20dfe47e4c62bdc45db92321fc231c11ba19182cb8e1`, 8,625
  features (the service reported 8,625; item modified 2026-08-27), installed as 8,625
  count lines.
- Publisher: Maryland Department of Transportation State Highway Administration
  (the item's `accessInformation` also names the Traffic Monitoring System team and
  Maryland iMAP).
- Licence: Maryland iMAP's terms, which PLAN.md ("Licensing") records verbatim: "The
  Data can be freely distributed as long as the metadata entry is not modified or
  deleted. Any data derived from the Data must acknowledge the State of Maryland in
  the metadata." The item's own `licenseInfo` (read 2026-10-11) is a disclaimer: the
  data is provided "AS IS" without warranty. So the credit names the State of
  Maryland, and the conditional arrangement in PLAN.md stands: every segment a
  Maryland count reached carries `volume_source = 'mdot-sha'`. The open data download
  (v0.21.0, `routemaker.open_data`; docs/OPERATIONS.md, "The open data download") leaves
  those counts out of its columns and links this layer instead, as it does MDOT's Bicycle
  LTS and Scenic Byways: its levels are RouteMaker's own (the owner, 2026-11-05: "For
  Maryland, we have used our ratings and only consulted the state numbers for agreement
  ... We can cite all these agency data as fair use", "In our why's"; "I had the whole map
  reviewed"), so a row carries the map's reviewed level, says how it was set and whether
  MDOT SHA agrees, and a Why note may cite a figure.
- Records: the download's README; docs/DEVELOPMENT.md, "Reference data".

### Maryland Bicycle Level of Traffic Stress (MDOT SHA, v0.8.1)

- Credit: the line above, `State of Maryland (MDOT SHA)`; the road panel names "MDOT SHA"
  beside its level.
- Dataset: **Maryland Bicycle Level of Traffic Stress (LTS)** (2022), on Maryland's open
  data portal (item `fc3c7b650076475ba9a4b0232f6d8655`), downloaded with
  `scripts/fetch_agency_layer.py` as `mdot-lts`, clipped to the coverage box. Approved as
  a rating source (`routemaker.agency_lts.AGENCIES`, rank state), comparison-only since
  2026-11-13 (`COMPARISON_ONLY`): its level is shown beside ours and never sets a tier; its
  bicycle ban still closes the way.
  Field `LTS_ADJUSTED`, per MDOT's "Bicycle Level of Traffic Stress (LTS) Metadata and
  Methodology" (<https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf>);
  installed into `reference/agency-lts.json` by `scripts/install_agency_lts.py`
  (docs/OPERATIONS.md, "Agency stress ratings (agency-lts.json)"). Size and sha256: the
  download's README, to be copied here. Its 5 ("Bicycle access is prohibited by managing
  roadway agency") closes a road to bicycles (v0.9.1; the owner, 2026-10-19), and the
  road panel's Bike access row credits it to the line above.
- Publisher: Maryland Department of Transportation.
- Licence: Maryland iMAP's terms, as for the counts above; the download's README keeps
  the item's licence text verbatim.

### Maryland Scenic Byways (MDOT SHA, v0.8.0)

- Credit: the line above, `State of Maryland (MDOT SHA)`, on the map since v0.8.0; the
  road panel's Scenic row names "MDOT SHA".
- Dataset: **MDOT SHA Scenic Byways**, ArcGIS item `dc571b56e48a4f4292986c97a119e88a`
  (<https://www.arcgis.com/home/item.html?id=dc571b56e48a4f4292986c97a119e88a>), layer
  <https://services.arcgis.com/njFNhDsUCentVYJW/arcgis/rest/services/MDOT_SHA_Scenic_Byways/FeatureServer/0>,
  on Maryland iMAP. The Scenic layer's "`<name>` Scenic Byway" (a name that already ends
  in "Byway" is kept as it is), matched to the roads it lies along; never a stress input.
  Found 2026-10-16 (the v0.8.0 sources note); the service lists only JSON, so whether it
  answers `f=geojson` is unverified. Fetched with `scripts/fetch_agency_layer.py`, clipped
  to the coverage box (docs/OPERATIONS.md, "The Scenic layer (v0.8.0)"); not yet
  downloaded, so no size or sha256 yet.
- Publisher: Maryland Department of Transportation State Highway Administration.
- Licence: Maryland iMAP's terms, as for the counts above: "The Data can be freely
  distributed as long as the metadata entry is not modified or deleted." The download's
  README keeps the item's metadata unedited.
- Dataset: **MDOT SHA Traffic Signals** (v0.10.0), ArcGIS service
  `UtilitiesCommunication/TrafficSignals_Maryland_MDOTSHA`, layer 0
  (<https://gisportalapps.sha.maryland.gov/arcgis/rest/services/UtilitiesCommunication/TrafficSignals_Maryland_MDOTSHA/MapServer/0>),
  owned by the MDOT SHA Office of Traffic & Safety, updated weekly (Friday evenings).
  5,803 traffic control devices on 2026-10-19, 3,403 of them traffic control signals
  (`TCD_Type` 1, the only ones read as signals; `OWNER_DESC` Proposed left out); county and city
  signals included, none in Baltimore City. Marks the junctions at a Maryland signal OSM
  does not map as one (`pipeline.agency_signals`). Its Intersection Control Beacons
  (`TCD_Type` 2, 221) and Warning Beacons (`TCD_Type` 3, 674) are read too: a junction
  OSM maps with a signal at one is priced with no signal
  (`core.flashing_signals`; docs/OPERATIONS.md, "Flashing beacons"). Fetched at rebuild time; size and
  sha256: the download's README, to be copied here.
- Licence: Maryland iMAP's terms, as for the counts above. The layer is on SHA's own map
  server rather than iMAP and its `licenseInfo` is empty, as the counts' is; the same
  publisher (MDOT SHA OIT Enterprise Information Services), so the owner took it under the
  same terms (2026-10-19).

## Open Baltimore

- Credit: `Open Baltimore`
- Publisher: City of Baltimore (Open Baltimore, <https://data.baltimorecity.gov/>).
- Datasets: **Street Centerline (Native)**, item `69d9eb1e37044f1c9cc9941df1797c43`,
  sha256 `b386865bca7d95826008a0b825d035926453db2ac51a0f103ecabb6bf67f9dd8`;
  **DOT BMC Bike Facilities** (Baltimore City Department of Transportation), item
  `dbef46a0caf948debba8516f0d95fe4c`, sha256
  `29ea6582753bc920f091c02c4a4b80861da6f482d38947cbca416abf12d8b639`; **Multiuse
  Trails** (Department of Recreation & Parks, Department of Transportation), item
  `34260bfb3df74d3994e0c73fde47630b`, sha256
  `a0346799b9e519e56b7add57e186f484f051f8ba555adca334e7fe4023ed7eed`; all retrieved
  2026-10-01. Baltimore's speeds where OSM has none, its one-way streets, and the
  bike lanes and trail access the 2026-10-01 override file corrects.
- Bike racks: the Baltimore City Department of Transportation's **Baltimore City Bike Racks
  and Scooter Parking Map** (web map `b14d91d49b584dfdb1c6ca3713a30231`, linked from
  <https://www.baltimorecity.gov/transportation/our-work/bike-baltimore/bike-and-scooter-parking>):
  **BCDOT Installed Bike Racks** (item `688603423f30439395c0956be800d9c5`, Installed=Yes and
  `Rack_Count` only; the layer's requester names and contacts are never fetched), **Scooter
  Corrals** (item `25f5c095fd68418b814840f13f1c5989`, only those with bike racks) and the map's
  own **Bike Racks Additional** (2021 inventory of racks open to the public, with rack count and
  covered). Retrieved 2026-11-04 with `scripts/build_bike_parking.py --baltimore` (Stephen,
  2026-11-04: "Also, add in the bike racks from BCDOT"): 111 installed racks, 2 corrals and 149
  inventory racks, 246 places after joining and an installed rack winning within 25 m; they win
  over OpenStreetMap's stands within 25 m (123 OSM stands dropped; OSM lockers and bike rooms are
  always kept). Their own licence fields are empty and they sit outside the portal; the owner
  (2026-11-04): "Baltimore city data is public domain, just like DC. It's in the city code."
  Credit: Baltimore City Department of Transportation (its own row on the Acknowledgements page,
  linked to the parking page above).
- City review layers (the 2026-11-04 Baltimore City rating review,
  `fixtures/overrides/2026-11-04-owner-baltimore-city-review.json`): four Baltimore City layers,
  read 2026-11-04 beside the Street Centerline (Native) and matched to its blocks, as facts for
  each block's rating and its public note:
  - Truck routes (Baltimore City Department of Transportation, 2024): the class on the block,
    `Thru` or `Local`, cited in the rows' evidence as "Baltimore City DOT truck route class Thru
    (2024)" and said in the notes as "a city through-truck route" or "a city truck route for
    deliveries".
  - Restricted-hours routes (Baltimore City Department of Transportation): the rush-hour
    parking-ban streets, with their hours, peak lanes, 2019 daily count and bus lane; cited as
    "Baltimore City DOT restricted-hours route" and said in the notes as a rush-hour route.
  - Speed humps (Baltimore City Department of Transportation): the humps on the way's own
    blocks, counted in the rows' reasons ("2 speed humps"); no public note names them.
  - The city's planning LTS (the Baltimore City Department of Transportation's bicycle level
    of traffic stress, field `LTS`): compare-only, like MDOT SHA's LTS; the skeptic checked each
    difference from it, and the rows' reasons quote it ("city planning LTS 1/2/4"). It sets no
    level and no public note quotes it.
  The review was run outside the repository; the four layers' item ids, sizes and sha256 were
  not kept, and are to be copied here when the layers are next fetched. Credit: Open Baltimore,
  as above; its Acknowledgements row reads "Bike facilities, truck and rush-hour routes, speed
  humps and planning stress ratings in Baltimore".
- Licence: open, by Baltimore City Code Art. 1 §9-1(h)
  (<https://codes.baltimorecity.gov/us/md/cities/baltimore/code/1/9-1#(h)>), which names the Open Data
  Portal; the rack layers, outside it, rest on the owner's reading above, and so do the four
  review layers wherever they sit (the owner, 2026-11-04: "Baltimore city data is public domain,
  just like DC. It's in the city code.").
- Records: `fixtures/datasets/README.md` for the portal items. The three rack layers have no row there
  (no hash was kept): their record is the retrieval date and counts above and the `source` line of
  `frontend/src/amenity-data/bike-parking.json`, rebuilt by `scripts/build_bike_parking.py --baltimore`.

## City of Alexandria

- Credit: `City of Alexandria`
- Publisher: City of Alexandria, Virginia, GIS (ArcGIS organisation "City of
  Alexandria GIS", owner `AlexGIS_AlexGIS`), on the city's OpenData portal
  <https://cityofalexandria-alexgis.opendata.arcgis.com/>, linked from
  <https://www.alexandriava.gov/gis/open-data>.
- Licence: CC0 (City of Alexandria OpenData portal), confirmed by Alex311 reply
  2026-10-16, request 26-00041150: "Any of the data found on our OpenData portal is
  under the CC0 license and is allowed to be used for your application."
- Datasets:
  - **Transport Streets**, item `dccf9eda6b6c443b8133abf2542854b1`
    (<https://services2.arcgis.com/ChYV69FhfjwkvRmy/arcgis/rest/services/Transport%20Streets/FeatureServer/0>,
    modified 2026-04-07), retrieved 2026-10-01, sha256
    `5e8f8765cb368243cf9a231cc858f4951840050b9022222ec66c1e7306c8f1f0`. On the portal
    (<https://cityofalexandria-alexgis.opendata.arcgis.com/datasets/AlexGIS::transport-streets>,
    and in the group "Open Data Group for the City of Alexandria, Virginia"; checked
    2026-10-16). Its item licence field reads only "City of Alexandria, VA GIS", which
    is why it was internal comparison only until the city's reply (OWNER-DECISIONS
    153, 155). Used for: the posted speed (`SPEED_LIMIT`) of a street where OSM maps
    none (PLAN.md item 183; `agency_roads.parse_alexandria_transport_streets`). Its
    one-way record is not read.
  - **Bike Lane Routes**, item `74341781de91444a8f03620efc5c0514`
    (<https://services2.arcgis.com/ChYV69FhfjwkvRmy/arcgis/rest/services/Transit_BikeLaneRoutes/FeatureServer/0>),
    retrieved 2026-10-01, sha256
    `138de101daaee5074853d6e3d1648a4271e8ffdee5862a5fdbdff78dc2a914c5`; its item
    licence field is "cc0", and it is on the same portal. A cross-check of OSM's bike
    lanes (`reports/data-comparison/alexandria-bike-lanes-check.md`); nothing in the
    map is read from it.
  - **Smart Mobility Data**, layers 9 (signalised intersections, "Single point file
    representing intersections with signals throughout the city") and 0, which
    serve the same 257 intersections (2026-10-20); the HAWKs are the 4 whose
    `signal_type` is HAWK, the other 253 signals
    (<https://geoportal.alexandriava.gov/server/rest/services/Hosted/Smart_Mobility_Data/FeatureServer>),
    on the city's GIS portal. Marks the
    junctions at a city signal OSM does not map as one (v0.10.0;
    `pipeline.agency_signals`). Its item licence field is empty; the portal's CC0
    reply above covers it. Fetched at rebuild time; size and sha256: the download's
    README, to be copied here.
- Records: `fixtures/datasets/README.md`.

## Montgomery County Planning

- Credit: `Montgomery County Planning Department`
- Dataset: **Bicycle Level of Traffic Stress**, item
  `fb903d1ffbc84b219bdb47629bd02b82`, retrieved 2026-10-01, sha256
  `89be5b63b86a69329d696e999565ac1a498ffed5a8bdf736d277f24a89a7505e`; its LTS 5 roads
  are loaded as LTS 4.5 (OWNER-DECISIONS 181, read as 4.5 since the owner's
  2026-10-19 call; Darnestown Road is an owner row at 4).
- Publisher: Montgomery County Planning Department (M-NCPPC).
- Licence: open with attribution ("please provide attribution to the Montgomery
  County Planning Department"), recorded verbatim in `fixtures/datasets/README.md`.
- Also (v0.8.0): **Rustic Roads**, ArcGIS item `0aa34f13d8fb4e4c9500e363ad5a4e07`
  (<https://www.arcgis.com/home/item.html?id=0aa34f13d8fb4e4c9500e363ad5a4e07>), layer
  <https://montgomeryplans.org/server/rest/services/Overlays/Rustic_Roads/MapServer/1>
  (lines, GeoJSON, 2,000 a request). `CLASSLABEL2` is "Rustic Road" or "Exceptional Rustic
  Road"; the Scenic layer and the road panel say "Rustic Road (Montgomery County)" or
  "Exceptional Rustic Road (Montgomery County)", matched to the roads the lines lie along;
  never a stress input. Licence, from the item (recorded in the v0.8.0 sources note, 2026-10-16;
  the download's README keeps it verbatim): "You can copy, modify,
  distribute, and perform analysis on the data, even for commercial purposes"; credit to
  Montgomery County Planning is requested, so the road panel's Scenic row names it and the
  map credit above stands. Not yet downloaded, so no size or sha256 yet (docs/OPERATIONS.md,
  "The Scenic layer (v0.8.0)").

## Scenic designations checked and left out (v0.8.0, 2026-10-16)

No credit: nothing from these is used.

- **Virginia Rural Rustic Roads**: VDOT's Rural Rustic Roads are a paving programme, not a
  scenic designation, and no statewide or county layer was found (Loudoun, Fauquier, Prince
  William, Fairfax and Clarke checked; absence unverified). Loudoun's Unpaved Roads item
  (`7e52417b213f439c887090c20d77a3cb`) has a disclaimer only, so reuse is unclear.
- **Virginia's Byways (VDOT)**, item `1ffabeb189414cb0a83bcd77056ebf34`: the disclaimer
  limits it to "official Commonwealth of Virginia business", and DCR's copy says
  "Copyrighted to VDOT. Permission for duplication is required". Left out without VDOT's
  written permission.
- **Frederick County draft rustic roads**
  (<https://services5.arcgis.com/o8KSxSzYaulbGcFX/arcgis/rest/services/Rustic_Roads/FeatureServer>):
  a draft with no licence; left out unless the county gives one.
- **WVDOT Byways & Backways**: no licence stated.

## USGS 3D Elevation Program

- Credit: `USGS 3DEP`
- Dataset: 3DEP one-arcsecond elevation tiles (<https://www.usgs.gov/3d-elevation-program>,
  fetched from `prd-tnm.s3.amazonaws.com` by the rebuild's ELEVATION stage); the
  climb, the effort model and the Hills slider. Retrieved by each rebuild's ELEVATION
  stage, which records the tiles and their dates in its run's log; never fetched on the
  development host (docs/OPERATIONS.md says why). A cell USGS does not publish (open sea) is
  written as sea level, 0 m.
- Dataset: 3DEP 1/3 arc-second DEM (about 33 ft (10 m) a pixel), the one-degree cells over every box
  of the areas a deployment serves (the home box first took n40w078, n40w077, n39w078, n39w077; the
  plan lists them all, `scripts/build_contours.py --print-plan`) at
  <https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/> (listed 2026-10-11:
  370 to 500 MB each, last modified 2026-04-09 to 2026-05-12); the Topo lines map layer's contours,
  made by `scripts/build_contours.py` on the build host (docs/OPERATIONS.md, "Topo lines").
- Publisher: U.S. Geological Survey.
- Licence: U.S. public domain.
- Records: docs/OPERATIONS.md (the ELEVATION stage).

## FHWA National Bridge Inventory (bridge sidewalk widths, v0.41.0)

- Credit: none on the map, since nothing the rebuild reads comes from it; named on the about pages'
  Acknowledgements.
- Dataset: the National Bridge Inventory (<https://www.fhwa.dot.gov/bridge/nbi.cfm>), item 50
  (curb or sidewalk widths), read only where the structure carries the walk's own road and item
  42A allows pedestrians. Used for the widths in the reviewed ratings of bridge sidewalks outside
  the District (#1709, `fixtures/overrides/2026-12-13-region-bridge-sidewalk-rerate.json`; method
  in the project files, `reports/sidewalk-bridge-rerate-region-2026-12-13/SUMMARY.md`). Not read
  by the rebuild.
- Publisher: Federal Highway Administration, U.S. Department of Transportation.
- Licence: U.S. public domain (a work of the U.S. Government).

## U.S. Census Bureau

- Credit: `U.S. Census Bureau`
- Dataset: **TIGER/Line 2024 Urban Areas** (`tl_2024_us_uac20`, converted with
  `ogr2ogr -f GeoJSON -t_srs EPSG:4326`, installed as
  `<DATA_ROOT>/reference/urban-areas.json`); the stress tiers' urban and rural
  defaults (`routemaker.stress`). Retrieved 2026-09-25: `tl_2024_us_uac20.zip`,
  73,763,076 bytes, sha256 `efa943399ad65d81421167502732a0ee3774be663da499681b25e0b412cd81f9`;
  the GeoJSON made from it, 9,086,929 bytes, sha256
  `ee1aceeaa74792b95561276aff977deda81d75220b547a57cb2bf9c85a6b63c0`.
- Publisher: U.S. Census Bureau (<https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html>).
- Licence: U.S. public domain.
- Records: docs/PLAYBOOK.md, "The three reference inputs".
- Dataset: **TIGER/Line 2024 Places** (`tl_2024_36_place`, `tl_2024_25_place`, `tl_2024_42_place`,
  `tl_2024_24_place`, `tl_2024_45_place`): New York City (GEOID 3651000), Boston (2507000),
  Philadelphia (4260000), Baltimore (2404000) and Charleston SC (4513330), the cities whose own
  default speed limit or sidewalk ban is read inside their limits (`state_law.PLACE_LAW`, `pipeline.states.way_places`), in
  `src/core/geodata/place-outlines.geojson` (265,636 bytes, sha256
  `cd32aa37161e9a6400f3ad55abcdb050a63b0916fad7a3fde37238ac1820c5d0`). The TIGER/Line file, not the
  cartographic one, because its limits run over the water, so a bridge is inside. Made with
  `ogr2ogr -t_srs EPSG:4326 -where "GEOID='3651000'" -simplify 0.0001 -lco COORDINATE_PRECISION=5`, one
  feature per city with its `PLACE_LAW` code. Retrieved 2026-12-24 from
  <https://www2.census.gov/geo/tiger/TIGER2024/PLACE/>: `tl_2024_36_place.zip`, 3,379,741 bytes, sha256
  `2dbe5718443425dc454034ada84cec7ef936beed286289a5110c99c31d634424`; `tl_2024_25_place.zip`, 1,190,711
  bytes, sha256 `79c5b9084a3e5cd123331ec76529a21735e74f9e89b72f3413e1857f21eb6ca3`;
  `tl_2024_42_place.zip`, 4,571,180 bytes, sha256
  `d6312bfcbffadeb20ac1843cf3ca3246a4e106a8e0fa9b3ac992a07beebf8350`;
  `tl_2024_24_place.zip`, 2,713,494 bytes, sha256
  `5622093f62dbb5b3b6433ff9680dab796bfb9d473cdd33d60fb4af7bb5fe564c`; and 2027-01-02
  `tl_2024_45_place.zip`, 5,198,656 bytes, sha256 `af62ae0436293c3ce8e97705e8240d993a3d150c24f5e1161892cfd8adb859d6`.
- Dataset: **TIGER/Line 2024 Counties** (`tl_2024_us_county.zip`, 83,913,260 bytes, sha256
  `04e668d3502757c837c13444730547cd967f28a2c49aeffb873d1792ab2cb97b`, from <https://www2.census.gov/geo/tiger/TIGER2024/COUNTY/>, retrieved 2027-01-02):
  the reports' county names (`<DATA_ROOT>/reference/counties.geojson`).
- Dataset: **2024 cartographic boundary file, counties, 1:5,000,000**: the metro areas the open data
  download is split by (`core.open_data_export`), joined from whole counties by
  `scripts/build_metro_areas.py` in `src/core/geodata/metro-areas.geojson` (588,547 bytes, sha256
  `a6c85b458f4e673ee36afcec61fb31fde3303deb7b60e3101d96175ae09fc1ab`). Retrieved 2026-12-29 from
  <https://www2.census.gov/geo/tiger/GENZ2024/shp/>: `cb_2024_us_county_5m.zip`, 2,982,952 bytes,
  sha256 `a867f8734059b45d1d54a0ba56189dd7e73c42eb451418fa56de44c35232614b`.
- Dataset: **2023 cartographic boundary files, places and counties, 1:500,000**, with the 2020
  population base of the city estimates (`sub-est2023.csv`, 6,714,548 bytes, sha256
  `493161c5f342e587b10fcbfbfca6768f8b828c80ff9ac2283ef16225ccd653e9`, from
  <https://www2.census.gov/programs-surveys/popest/datasets/2020-2023/cities/totals/>): the 44
  major cities besides the District from Florida to Maine, those of 100,000
  people or more and 3,500 or more a square mile (`core.city_limits`), whose signals take the
  cities' shorter waits (`routemaker.junction_delay`; the owner, 2026-11-08). Written by
  `scripts/build_city_boundaries.py`, simplified to 0.0001 degrees with the topology kept and
  snapped to 1e-5 degrees, in `src/core/geodata/city-boundaries.geojson` (132,135 bytes, sha256
  `07b1a9471c2a0a2235cc6294bc9a51b5ec785c45ed571b61fe9ff10983c8fe64`). Retrieved 2026-12-24:
  `cb_2023_us_place_500k.zip`, 22,856,787 bytes, sha256
  `27562072c8e7890cafa6b3ac7a44e5e394b34da210501b48500052bc56b8a18d`, and
  `cb_2023_us_county_500k.zip`, 11,630,077 bytes,
  sha256 `99d6597b1fc7767deef62e01d28d8b5dcbd578e151855f7dc0d173cbf5bf0868`, from
  <https://www2.census.gov/geo/tiger/GENZ2023/shp/>. The District is OpenStreetMap's boundary
  (above). The same 2023 cartographic boundary files give the joined areas' road clips, buffered 2 km
  and cut to each area's boxes less the home box (`src/config/areas/*-outline.geojson`): the
  state file for Virginia, and the county file for Western Maryland and Pittsburgh (Garrett,
  Allegany and Washington MD; Allegheny, Armstrong, Beaver, Butler, Fayette, Greene, Somerset,
  Washington and Westmoreland PA; Monongalia WV; v0.37.0), and the state file
  again for the rest of Virginia, the rest of West Virginia, and Delaware with the rest of Maryland
  (`virginia-rest`, `west-virginia`, `maryland-delaware`; v0.47.0, on since v0.52.0; drawn by
  `scripts/areas/draw_outlines.py`). The areas from Pennsylvania to Maine take the TIGER/Line
  2023 counties and states instead (`tl_2023_us_county.zip`, `tl_2023_us_state.zip`, public domain,
  from <https://www2.census.gov/geo/tiger/TIGER2023/>, read 2026-12-24), which run out over the water
  and hold the Canadian line (`scripts/areas/draw_north_outlines.py`). Pennsylvania's
  OpenStreetMap extract comes from Geofabrik like the others when that area is on.
  The whole county file, simplified, also draws the maps on the help page Where it works
  (`docs/generator/coverage-map.json`, by `scripts/areas/draw_coverage_map.py`; 2026-12-23).
- Dataset: **2023 cartographic boundary files, 1:500,000**: places for Delaware, Florida, Maryland,
  Virginia and West Virginia (`cb_2023_<10, 12, 24, 51, 54>_place_500k`; Delaware's added
  2026-12-22), county subdivisions for Pennsylvania
  (`cb_2023_42_cousub_500k`), and, retrieved 2026-12-24, for New Jersey, New York and New England
  (`cb_2023_<09, 23, 25, 33, 34, 36, 44, 50>_cousub_500k` and `cb_2023_36_place_500k`), and, retrieved
  2027-01-02, places for North Carolina, South Carolina and Georgia (`cb_2023_<37, 45, 13>_place_500k`). The outlines of the cities and towns with a 311 website of their own,
  for the 311 log (`core.report_log.town`), in `src/core/geodata/report311-towns.geojson`, by
  `scripts/build_report311_towns.py`. Retrieved 2026-12-21 from
  <https://www2.census.gov/geo/tiger/GENZ2023/shp/>. The websites themselves are listed in
  `frontend/src/lib/report311Sites.ts`.
- Dataset: **TIGER/Line 2020 blocks** (`TABBLOCK20`, one file per state:
  `tl_2020_<state FIPS>_tabblock20.zip` from <https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/>),
  read for each block's 2020 Census people (`POP20`), homes (`HOUSING20`) and internal point,
  and **LEHD LODES 8 Workplace Area Characteristics** (`<state>_wac_S000_JT00_2023.csv.gz` from
  <https://lehd.ces.census.gov/data/lodes/LODES8/>), read for each block's jobs (`C000`). Counted
  within half a mile of each way into `<DATA_ROOT>/reference/setting.json`
  (`scripts/install_reference_data.py --census-blocks --lodes-wac`, `routemaker.setting`): the
  road panel's Setting line (remote, rural, suburban, urban, dense core) with the people and
  jobs near the road; the owner, 2026-11-13. A label only, never a stress input. Checked
  reachable 2026-11-13 (`tl_2020_11_tabblock20.zip`, 4,694,165 bytes; `dc_wac_S000_JT00_2023.csv.gz`,
  113,247 bytes); the full set is not yet downloaded, so no sizes or sha256 yet. A cloud run with
  `--census` downloads each state's pair and logs its sha256 (OPERATIONS.md, "The Census setting
  file on the box").
  The Calm routes simulation (OPERATIONS.md) reads the same blocks files, the LODES files of 2022
  and the **TIGER/Line 2020 county outlines** (`tl_2020_us_county.zip` from
  <https://www2.census.gov/geo/tiger/TIGER2020/COUNTY/>), for its own reports alone.
  The commuter streets (`fixtures/commuter-streets/README.md`) were worked out from the LODES 2024
  home-to-work files; the repository holds only the resulting OSM way ids.

## Photon

- Credit: `Photon`
- What it is: the place-search engine (Photon 1.3.0, image
  `docker.io/rtuszik/photon-docker:2.4.0`) over an index of OpenStreetMap's places
  (above).
- Publisher: komoot (<https://github.com/komoot/photon>).
- Licence: Apache 2.0 (the software); the places are OpenStreetMap's, ODbL.
- Records: docs/DEPLOYMENT.md, "Photon".

## id-tagging-schema (the words for kinds of place)

- What: some of the tags and words in `frontend/src/lib/place-kinds.json` ("drugstore", "gasolinera"), the rest
  chosen by hand. Spanish only: its other languages are unreviewed and left out.
- From: `@openstreetmap/id-tagging-schema` 7.4.0 (<https://github.com/openstreetmap/id-tagging-schema>, read 2026-12-29).
- Licence: ISC, "Copyright (c) iD Contributors". Its notice is `frontend/notices/id-tagging-schema.txt`, served in
  `/licenses.txt`.

## Capital Bikeshare

- Credit: `Capital Bikeshare`
- Dataset: station information, station status, free-floating e-bike status, pricing plans and
  system alerts, from the operator's official GBFS 1.1 feed (discovery feed
  <https://gbfs.capitalbikeshare.com/gbfs/gbfs.json>, which lists the feeds on `gbfs.lyft.com`);
  the Bikeshare ride type's docks and bike counts and its lists of the nearest stations
  (`core.gbfs`, `core.bikeshare`); from v0.51.0, its link into the operator's app
  (`rental_uris`), opened as given when a rider at the dock presses the button named for the service; and, from v0.7.0, the docks and free e-bikes drawn on the map
  while their Layers switch is on (by default in the bikeshare ride types only), for the rider's map view only (`core.micromobility`, GET
  /api/bikeshare/docks: a bounded view, capped counts, no bike ids, nothing kept; zoomed out, GET
  /api/bikeshare/systems: each system's name, stations and bikes now, its card linking to the operator's
  app in the phone's store, <https://capitalbikeshare.com/how-it-works>), a live
  display and not the data handed on as a dataset. From v0.54.0, where its docks are (id, name and place, no counts) is kept on the phone with a
  fallback map, for the app to use while our server cannot be reached (`core.offline_places`, GET
  /api/offline/places: one square of the map, to this site's own pages only), a part of the app and not
  offered as a dataset. Read live while a rider plans, about once a minute for the whole
  deployment, kept as one shared latest copy and never as history; there is no raw-file record and
  no sha256, because nothing is downloaded to keep. The sampled test fixtures
  (`tests/data/gbfs`) are a test sample, not a dataset.
- Publisher: Capital Bikeshare, operated by Lyft. Named in text only, as a factual description of
  where the data comes from: no logo, no wording of affiliation or endorsement
  (OWNER-DECISIONS 304, 466).
- Licence: the Capital Bikeshare Data License Agreement
  (<https://capitalbikeshare.com/data-license-agreement>, read 2026-10-04; the owner read it again 2026-10-09,
  OWNER-DECISIONS 300, 466). Non-exclusive, royalty-free, perpetual, any lawful purpose. It forbids
  hosting, distributing or selling the data as a stand-alone dataset, using the operator's marks
  without written permission, stating or implying affiliation or endorsement, data mining or other
  extraction, correlating the data with personal information, and access other than through the
  provided interface. No attribution is required: the credit is the owner's choice (item 301). The
  operator may terminate at will. Not legal advice.
- Trip history (v0.11.0, the popular bike corridors): the monthly trip files at
  <https://s3.amazonaws.com/capitalbikeshare-data/index.html>, under the same agreement.
  `scripts/build_bikeshare_trips.py` counts trips between each pair of docks (12 or more trips over
  the period; round trips to the same dock and dockless trips left out) into
  `reference/bikeshare-trips.json`, and the rebuild routes those counts over the street network
  (`pipeline.bikeshare_corridors`) into each street's corridor class. Only the class reaches the
  tiles; the trip files and the counts file are never in the repository or published, because the
  agreement forbids handing the data on as a stand-alone dataset. First built 2026-10-21 from October
  2025 to September 2026: 870 docks, 42,133 dock pairs, about 11,900 trips a day. The trip files hold
  docks and times, never the path ridden, so the corridors are modelled, not observed.
- Out-of-dock e-bike parking (v0.53.0): its e-bike page
  (<https://capitalbikeshare.com/how-it-works/ebike>, read 2026-12-27) lets an e-bike be locked to a
  public bike rack in the service area for an extra fee. The amounts are not in the feed, so the app
  says "Extra fee" and links the page.
- Not used: the operator's no-parking zones, which exist only inside its app (OWNER-DECISIONS 305;
  its feeds still list no `geofencing_zones`, 2026-12-27). DC's own zones are used instead: "Shared
  Mobility No Parking Zones", under "DC Open Data";
  its undocumented map endpoints and its points values (OWNER-DECISIONS 451).
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; docs/DEVELOPMENT.md, "Bikeshare".

## POGOH

- Credit: `POGOH`
- Dataset: station information, station status and vehicle types from POGOH's official GBFS 2.3
  feed (discovery feed <https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json>, all
  its feeds on the same host; about 60 docks with classic bikes and e-bikes, 2026-12-19). From
  v0.45.0 its docks are drawn on the map with Capital Bikeshare's, under the same Layers switch and
  with the same defaults (on in the bikeshare ride types), for the rider's map view only,
  as Capital Bikeshare's are (`core.micromobility`, GET /api/bikeshare/docks: a bounded view, capped
  counts, nothing kept), and it is asked only for a view near Pittsburgh. A dock's e-bikes are its
  electric bicycles in `vehicle_types_available`, since the feed has no `num_ebikes_available`
  (`core.gbfs.parse_status`); where neither can be read, the map says the e-bikes are unknown,
  not 0. From v0.53.0 the bikeshare ride types also plan with it near Pittsburgh, from one reading
  shared by the api workers (`core.gbfs`). Its feed lists `geofencing_zones` with no areas in it, and its
  bikes go back to a station, so no ending outside a dock is offered. The sampled test fixtures
  (`tests/data/gbfs_pogoh`) are a test sample.
- Publisher: Bike Share Pittsburgh, which runs POGOH (<https://pogoh.com>). Named in text only:
  no logo, no wording of affiliation or endorsement.
- Licence: CC BY 4.0 (<https://creativecommons.org/licenses/by/4.0/>). That is the label on the
  Mobility Database's listing of the feed (<https://mobilitydatabase.org/feeds/gbfs/gbfs-pittsburgh>);
  the feed itself carries no `license_url`, and that label is the database's default for a feed
  that states none, not a grant from the operator (found 2026-12-27). The county's open data portal
  (WPRDC) lists POGOH's data as "License not specified". POGOH's own data page says "We invite
  planners, developers, researchers and anyone interested ... to examine this data". The owner confirmed the licence on 2026-12-19 ("It's
  CC-BY 4.0"). Attribution required: the map's credits name "POGOH (CC BY 4.0)", linked to the
  licence, and a dock's card says "Source: POGOH open data." Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress host).

## RVA Bike Share

- Credit: `OpenStreetMap` (one map credit with the section on OpenStreetMap)
- Dataset: the places and names of RVA Bike Share's docks in Richmond, Virginia, from OpenStreetMap
  (`amenity=bicycle_rental`, `network=RVA Bike Share`), committed as `src/core/geodata/docks-rva.json`
  by `scripts/build_bikeshare_docks.py` (17 docks, 2026-12-27; v0.53.0). A dock is named by the
  streets it stands at when OpenStreetMap has no name for it. Four mapped docks that are gone are
  left out, listed in the script. Five stations open today are not in OpenStreetMap, so not here:
  East End Library, Abner Clay, Carter Jones, Oak Grove and Blackwell. No live feed was found, so
  bikes, e-bikes and free slots are unknown, never 0: the bikeshare ride types plan to the nearest
  docks and say so, and Dock not working moves the rider to the next closest one. Riders get a link
  to the system's own live map, <https://rvabikes.com/map>, which opens on its site: it is not framed,
  fetched or copied here.
- Its bikes are all e-bikes, so a classic bike is refused there: "a fleet of 300 pedal assisted electric
  bikes" (City of Richmond, 2023-08-18,
  <https://rva.gov/press-releases-and-announcements-public-works/news/rva-bikeshare-program-returns-august-21>;
  the U.S. DOT has the same, <https://www.itskrs.its.dot.gov/2023-b01738>). Nothing newer was found. Not
  read from the operator's site.
- Publisher: OpenStreetMap contributors. RVA Bike Share is named in text only, as a description:
  no logo, no wording of affiliation or endorsement.
- Licence: ODbL 1.0 (<https://www.openstreetmap.org/copyright>), locations only. The operator's own
  site bars automated scripts and showing or copying its content without written consent
  (<https://rvabikes.com/terms-of-use>, read again 2026-12-27; its live map is part of it), so nothing
  here ever reads it and its counts are not shown.
- Records: docs/OPERATIONS.md, "Bikeshare feeds" and "Refreshing the places after a map rebuild".

## Indego

- Credit: `Indego`
- Dataset: station information and station status from Indego's GBFS 2.1 feed, Philadelphia
  (discovery feed <https://gbfs.bcycle.com/2/bcycle_indego/gbfs.json>, all its feeds on the same
  host; 331 stations, 2026-12-27; v0.53.0). Used as Capital Bikeshare's is: docks on the map, the
  bikeshare ride types near Philadelphia. It is
  asked only for a place near Philadelphia, about once a minute, and only the latest reading is
  kept. Its e-bikes are in a field of its own (`core.gbfs`). A station outside its area, such as
  the event entry "Philadelphia Marathon", is left out.
- Publisher: the City of Philadelphia owns Indego; Revolution BTS runs it. Named in text only: no
  logo, no wording of affiliation or endorsement.
- Licence: not stated in the feed. The owner chose to use it, credited to Indego, on 2026-12-27,
  knowing that ("Use it"). What was found that day: the
  City (OTIS) told an OpenStreetMap mapper it has "no objections to the use of geodata derived from
  publicly available sources such as the GBFS feeds" (<https://www.openstreetmap.org/user/jcoscia/diary>);
  the Mobility Database labels the feed CC BY 4.0, its default for a feed that states none;
  OpenDataPhilly says the City "reserves all rights in the database" and gives it "as is"; the
  terms of Indego's website bar commercial use of the website. Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress host).

## Citi Bike

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `Citi Bike`
- Dataset: station information and station status, New York City, Jersey City and Hoboken, from the
  official GBFS 2.3 feed (discovery feed <https://gbfs.citibikenyc.com/gbfs/2.3/gbfs.json>, which lists
  the feeds on `gbfs.lyft.com`; 2,520 stations, 2027-01-01; v0.56.0). Used as Capital Bikeshare's is,
  once New York is on the map; asked only for a place there, only the latest reading kept.
- Publisher: Lyft, which runs Citi Bike. Named in text only: no logo, no wording of affiliation.
- Licence: the NYCBS Data Use Policy (<https://citibikenyc.com/data-sharing-policy>, read 2026-12-24), the same terms as Capital Bikeshare's
  above (both are Lyft's): any lawful use in an app, no handing the data on as a stand-alone dataset,
  no marks, no implied affiliation. Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress hosts).

## Bluebikes

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `Bluebikes`
- Dataset: station information and station status, Boston and its neighbors, from the official GBFS 2.3
  feed (discovery feed <https://gbfs.bluebikes.com/gbfs/2.3/gbfs.json>, which lists the feeds on
  `gbfs.lyft.com`; 600 stations, 2027-01-01; v0.56.0). Used as Citi Bike's is, once New England is on
  the map.
- Publisher: Lyft, which runs Bluebikes for its towns. Named in text only: no logo, no wording of affiliation.
- Licence: the Bluebikes Data License Agreement (<https://www.bluebikes.com/data-license-agreement>, read 2026-12-24), the same terms as Capital Bikeshare's
  above (both are Lyft's): any lawful use in an app, no handing the data on as a stand-alone dataset,
  no marks, no implied affiliation. Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress hosts).

## Wolf Ride

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `Wolf Ride`
- Dataset: station information, station status and vehicle types, Stony Brook University, Long Island,
  from its GBFS 2.3 feed (discovery feed
  <https://stonybrook.publicbikesystem.net/customer/gbfs/v2/gbfs.json>, all its feeds on the same host; 14
  stations, 2027-01-01; v0.56.0). Used as POGOH's is, once New York is on the map. Classic bikes only
  (no e-bike in its feed). For "students, faculty, staff and visitors", April 1 to December 15
  (<https://www.stonybrook.edu/mobility-and-parking/transportation/sustainability/bike-share.html>, read
  2026-12-24); hidden January to March, and its feed says what is out in December.
- Publisher: Stony Brook University. Named in text only: no logo, no wording of affiliation.
- Licence: none stated. The Mobility Database labels the feed CC BY 4.0, its default for one that states
  none; the owner's rule for an operator with no page on its feed is "We can use the one from the
  mobility database" (2026-12-19). Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress host).

## Reddy Bikeshare

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `Reddy Bikeshare`
- Dataset: station information, station status and free bikes, Buffalo and Niagara Falls, from its GBFS
  1.0 feed (discovery feed <https://reddybikeshare.socialbicycles.com/opendata/gbfs.json>; 144 stations,
  2027-01-01; v0.56.0). Used as Capital Bikeshare's is, once upstate New York is on the map. The feed
  lists its addresses as http; they are asked only on https. Its clock was 34 minutes slow on 2026-12-24
  and 2027-01-01, so a station's last report is timed by the feed's own clock (`core.gbfs`, `slow_clock`).
  On a winter pause, back in "early Spring" (its site, 2026-12-24; March 17 in 2026): hidden December to
  February, our default.
- Publisher: Shared Mobility Inc. Named in text only: no logo, no wording of affiliation.
- Licence: none stated; as for Wolf Ride, the Mobility Database's CC BY 4.0 label by the owner's rule
  (2026-12-19). Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds"; deploy/beta/env.beta.template (the egress host).

## Ithaca Bikeshare

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `Ithaca Bikeshare`
- Dataset: the middles of its 224 hubs, from the map on its own site (<https://ithacabikeshare.org/>,
  "Last updated Nov 3, 2026", read 2026-12-24; v0.56.0), committed as `src/core/geodata/docks-ithaca.json`
  by `scripts/build_bikeshare_docks.py --points`. The site names no hub, so each is named by its streets,
  from the Census Bureau's TIGERweb (public domain). Counts are unknown until the operator gives us a key
  (the owner, 2026-12-31: "put the dock locations on as a fallback until they do"). All e-bikes, which may end
  outside a hub for a fee the page gives. No winter closure found.
- Publisher: the Center for Community Transportation. Named in text only: no logo, no wording of affiliation.
- Licence: none stated, and no term against this found on its site; only the places are used. Not legal
  advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds".

## ValleyBike

- Credit, from its area's first map on (docs/OPERATIONS.md, "Bikeshare feeds"): `ValleyBike`
- Dataset: 69 stations from Springfield to Northampton and Amherst, MA (v0.56.0), committed as
  `src/core/geodata/docks-valleybike.json` the same way: 66 places from its own site
  (<https://valleybike.org/>, read 2026-12-24), most named by MassDOT's 2022 station list, and 3 in
  Westfield from OpenStreetMap (ODbL). Counts unknown, as for Ithaca. All e-bikes.
- **Check that it still runs before New England goes on the map.** On 2027-01-01 its site's address led
  to an empty parked page, though its app was updated on December 11, 2026 and no news of an end was
  found. Hidden December to March, our default: earlier operators put it away for some winters.
- Publisher: the City of Northampton, for its towns; run by Drop Mobility. Named in text only: no logo,
  no wording of affiliation.
- Licence: none stated, by it or on MassDOT's list; only the places and names are used. Not legal advice.
- Records: docs/OPERATIONS.md, "Bikeshare feeds".

## Apps at the dock

The button at a bikeshare's dock opens the operator's app (`frontend/src/lib/bikeshareApps.ts`, v0.53.1).
Links only: nothing is read from these apps, nothing of the rider's is sent, and names are used in text
only, with no logo. All were found and answered on 2026-12-27, and the owner opened them on Android that day.
Our Android app opens the installed app by its package name instead (v0.54.0), except Capital Bikeshare's.

- Capital Bikeshare: the link its feed gives at all 883 stations (`rental_uris`).
- POGOH: PBSC, from <https://pogoh.com/blog/its-official-are-you-ready-to-pogoh/>.
- RVA Bike Share: Wegoshare's "Official RVA Bike Share" (last updated August 2025), the app its own site gives
  (the owner looked, 2026-12-27). Look again before a later release: Drop Mobility, which the city says runs the system
  (<https://www.rva.gov/public-works/pedestrian-bicycling-and-trails>), lists its own "The Official RVA
  Bikeshare" (Google Play, December 11, 2026).
- Indego: Indego, from <https://www.rideindego.com/how-it-works/>. Its feed's `rental_uris` redirect to
  a page for the BCycle app that does not name Indego, so they are not used.
- Danville Rides, Chestertown Bike Share, SusqueCycle, Hershey Bike Share, Bike It Lancaster and
  WYOways: Movatic, from each one's page on <https://www.tandem-mobility.com>. The link is Movatic's own,
  <https://qr.movatic.co/movatic>: its site declares that address for its iPhone app and the whole site for its
  Android app (`com.movatic.userapp`), and it leads to the app store on a phone without the app.
- Meadville Bikeshare: Koloni, from <https://www.catabus.org/bike-share>.

Added in v0.56.0, each store page read 2027-01-01, none yet opened on a phone:

- Citi Bike and Bluebikes: the links their feeds give at every station, as Capital Bikeshare's.
- Wolf Ride: PBSC, from the university's page (above).
- CDPHP Cycle!, Ride New Haven and Ithaca Bikeshare: their own apps, from <https://www.cdphpcycle.org/>,
  <https://ridenewhaven.com/> and <https://ithacabikeshare.org/>.
- Project MOVER and ValleyBike: their own apps, by the same maker (Drop Mobility).
- Minuteman, Port and Portland: Movatic, as the other systems Tandem Mobility runs.
- Reddy Bikeshare: Social Bicycles, whose site and feed it uses.

## Bureau of Transportation Statistics

- Credit: `Bureau of Transportation Statistics`
- Dataset: where the docks of thirteen public bikeshares with no open live feed are, from "Bikeshare
  Docked Stations" (<https://data.bts.gov/d/7m5x-ubud>, the 2026 rows, as of 2026-08; v0.53.0;
  Stephen, 2026-12-27: "Generally, add every transit system and bikeshare with the map"). Committed
  as `src/core/geodata/docks-<id>.json` by `scripts/build_bikeshare_docks.py --bts`. Bikes and free
  slots are unknown, never 0, as in Richmond.

  | System | Docks | Left out of its rows | Closed (our default, unmeasured), and what it rests on |
  | --- | --- | --- | --- |
  | Danville Rides, VA | 5 | Danville Holding (storage) | None found |
  | Chestertown Bike Share, MD | 2 | | December to February: its bikes go in "during peak winter months" (Chestertown Spy, 2026-09-15) |
  | SusqueCycle, Harrisburg, PA | 10 | | December to March: its 2025 report speaks of "extending the operating season", with no dates |
  | Hershey Bike Share, PA | 9 | | None found |
  | Bike It Lancaster, PA | 18 | Warehouse (likely storage) | None found |
  | WYOways, Wyomissing, PA | 4 | | December to March: "closed for the Season" on its page, read 2026-12-24, with no dates |
  | Meadville Bikeshare, PA | 8 | Oil Heritage, Clarion, Buhl Park, Conneaut Lake and Lake Wilhelm: one dock each, too far off to ride between | December to March: April to November in a Shared-Use Mobility Center case study (2022, revised 2025) |
  | Project MOVER, Westchester, NY | 54 | | January to March: paused December 19, 2025, back April 2026 (Yonkers Times, 2026-05-05) |
  | Ride New Haven, CT | 43 | | None found |
  | Minuteman Bike Share, Acton and Concord, MA | 4 | | December to March: April 1 to November 30 (Acton's page, read 2026-12-24) |
  | Port Bikeshare, Newburyport, MA | 5 | | December to March: "returns this spring" (April 2026), with no dates |
  | Portland Bikeshare, ME | 40 | | December to March: out "seven months out of the year" (Bicycle Coalition of Maine, April 2025) |
  | CDPHP Cycle!, Albany to Lake George, NY | 179 | | December to March: opened April 1, 2026, put away November 23, 2025 (CDTA) |

  The last six are from v0.56.0, shown once their areas are on the map. Three of Minuteman's seven
  stations are not in the list: South Acton, Maynard and Lincoln.

  A closed system is not on the map, in the ride types or in routes; a trip from its area is told it is
  closed for the season, with no dates.

  Kinds of bike, from each one's page (read 2026-12-27). A kind a system is known not to have is refused;
  where its page does not say, both are accepted:
  - Chestertown: classic only, "10 pedal bikes" (<https://www.tandem-mobility.com/bikeshare-town-of-chestertown>).
  - Lancaster: both, with a rate for each (<https://www.tandem-mobility.com/bike-it-lancaster>).
  - Project MOVER and Ride New Haven: e-bikes only; Minuteman: classic only (4 and an adaptive one a station).
  - CDPHP Cycle!: both. Its page lets an e-bike end outside a rack for a fee (<https://www.cdphpcycle.org/>,
    read 2027-01-01).
  - Not said: Port, Portland, Danville, SusqueCycle, Hershey and WYOways (`danville`, `susquecycle`, `hershey-bikes` and
    `wyoways` on the same site), and Meadville (<https://www.catabus.org/bike-share>).

  Eight of Lancaster's docks are
  over 500 ft (150 m) from any in the city's own map layer; its operator lists them, so they are kept.
- Publisher: the Bureau of Transportation Statistics, U.S. Department of Transportation. The systems
  are named in text only: no logo, no wording of affiliation or endorsement.
- Licence: "Public Domain U.S. Government", on the dataset's page.
- Records: docs/OPERATIONS.md, "Bikeshare feeds" and "Refreshing the places after a map rebuild".

## Docked bikeshares left out

Looked at on 2026-12-24 to 27 for the areas mapped then, and Pennsylvania and South Jersey. One is
added when it is open to the public, has two or more docks, and their places come from a source whose
terms allow it. Left out:

- No source we may use: Reading Hospital Bike Share, PA (2 docks), and goLehigh, Bethlehem, PA
  (3 stations), are only on their operators' pages, which state no license.
- One dock, or one we can place: Wheeling, WV; downtown Salem, VA; Gloucester Township, NJ; Oil
  Heritage, Titusville and Franklin, PA (one of its five has a place).
- Loans from a desk, or a library's: Cape Henlopen and Trap Pond, DE; Camden County and Collingswood,
  NJ; Bike Schuylkill, Pottstown, PA; Lackawanna, PA (also off this map).
- Students, staff or residents only: Washington College SGA, MD; George Mason, VA; Janelia, VA;
  Marshall, WV; Stockton, NJ; Allegheny College, Franklin & Marshall, Muhlenberg, Shippensburg and
  Lynnewood Gardens, PA.
- Gone, or never opened, as far as we found: Towson, MD; West Virginia Wesleyan, WV; York, PA (closed 2020).
- Southwest Florida (Sarasota to Naples and Shark Valley): no docked system found.

For New York, North Jersey, northern Pennsylvania and New England (2026-12-24 to 2027-01-01):

- No places found: Rideable Nashua, NH (its hubs are only in its app; season over).
- Not shown to be running: JOCO, New York; Woodbridge and Mercer County, NJ; Canandaigua, NY.
- Private, for members of a school, or brought back to where it was taken: Duke Farms, NJ; Binghamton
  University, NY; Metro Mobility and CargoB, Boston; libraries' and colleges' own.

## Other bikeshare and e-bike operators (left out)

The services on the map and in routes are the sections above (`core.micromobility.OPERATORS`); a trip
uses the one where it starts. The dockless e-bike operators in DDOT's and the counties' permit
programs were left out because neither has usable terms (the owner, 2026-10-15):

- Lime: its feed is internal-only; there is no public feed with terms to use.
- Veo: it publishes no data terms.

Neither is listed, fetched or shown, and the Layers sheet has no switch for either. Another
operator is added only once its public GBFS feed and its licence or terms have been read, the owner
has confirmed them (as for Capital Bikeshare and POGOH; for a docked system on the map whose terms
plainly allow display, the owner's go of 2026-12-27, "add every transit system and bikeshare with the
map", is that), and a section for it is added here with its Credit,
Dataset and Licence lines; then it is listed with `licensed` set in `core.micromobility`
(tests/test_micromobility.py holds every licensed operator to its section here). A feed whose terms
do not allow display stays out.

## Work zones (WZDx: Maryland DOT SHA and VDOT)

- Citation: in the heads-up of each zone on a route, `Source: Maryland DOT SHA work zones (WZDx,
  CC0).` or `Source: VDOT work zones (WZDx, SmarterRoads).`, and in the answer's `work_zones.sources`;
  plain text, no logo, no wording of affiliation (OWNER-DECISIONS 301, 346). Not a line of the
  map's attribution, because most routes pass no zone.
- Dataset: the live Work Zone Data Exchange (WZDx) feeds, read by the worker about every five
  minutes and kept as one shared latest copy, never as history (`core.workzones`,
  `routemaker.workzones`); nothing is downloaded to keep, so there is no raw-file record and no
  sha256. Feeds, from the WZDx Feed Registry (datahub.transportation.gov, read 2026-10-11):
  - Maryland: <https://filter.ritis.org/wzdx_v4.1/mdot.geojson>, WZDx v4.1, refreshed every minute,
    no key.
  - Virginia: VDOT's WZDx v4 feed through SmarterRoads,
    `https://data.511-atis-ttrip-prod.iteriscloud.com/smarterRoads/workzone/workZoneJSON/current/workZone.json`,
    with the owner's key as `token` (`SMARTERROADS_TOKEN`, on the worker only). Off without it.
  - Delaware: <https://wzdx.e-dot.com/del_dot_feed_wzdx_v4.1.geojson>, DelDOT's WZDx v4.1 published
    by HaulHub, CC0 (its `feed_info.license`, read 2026-12-22), no key; read only once
    `maryland-delaware` is served (`core.workzones.FEED_AREAS`). Nearly every zone gives
    `vehicle_impact` "unknown", read as "lane closures not stated".
  The field names are WZDx v4.2's (<https://github.com/usdot-jpo-ode/wzdx>, read 2026-10-11). The
  proxy this was built behind reached neither feed, so the parser has been run on hand-made
  fixtures (`tests/data/workzones`) only; docs/OPERATIONS.md, "Work zones", has the first check.
- Publishers: Maryland Department of Transportation State Highway Administration (through RITIS);
  Virginia Department of Transportation (through SmarterRoads).
- Licence: Maryland's feed is CC0 (OWNER-DECISIONS 342(1)). VDOT's under the SmarterRoads Data
  Sharing Use Agreement, accepted by the owner (OWNER-DECISIONS 343, 346): the key stays on the
  server; polling about every five minutes; attribution notices kept, as a plain-text citation
  only; no name, logo or implied relationship; a work-zone disclaimer on the site; the planner
  says when the feed is unavailable; any public announcement about using VDOT data allows for
  VDOT's review. Not legal advice.
- Disclaimer (346), with every route that passes a zone: "Work zones are the transportation
  agencies' own data, read every few minutes. They may be out of date or wrong, and are not a
  guarantee the way is open or closed."
- Not used: VDOT's road closures, planned events, incidents and weather streams (347-349:
  follow-ups, FOLLOWUP-WORKZONES in PLAN.md). DC's TOPS permits, left out on 2026-10-11, came in
  with v0.7.0 (below, "DC closures").
- Records: docs/OPERATIONS.md, "Work zones".

## DC closures (v0.7.0: DDOT TOPS permits, MPD, AlertDC, NPS; v0.12.4: DDOT project advisories)

The WZDx registry has no DC feed, so DC's closures come from four sources (v0.7.0 plan, "DC
closures source"), read by the worker (`core.closure_sources`, `routemaker.dc_closures`) and
kept as one shared latest copy, never as history; from v0.12.4 a fifth, DDOT's project
advisories, is read by hand (below). They feed the same closure model as the work
zones: on the route's map (a red closed stretch, amber for a blocked bike lane, a park marker),
in the route's words, and in the closure check (`POST /api/closures/check`). From v0.12.0 the map
also shows the closures in force now in its view with no route (`GET /api/closures/map`: red
closed, orange for a blocked bike lane or a rideable work zone, gone once past their end; from v0.56.0
also violet with a clock for one that starts later today or tomorrow, `soon=true`), and
DDOT's permits and planned work there only with Plan's Potential closures switch on. None of the four fed
hosts was reachable from the cloud container this was built in; the readers were built on saved
sample pages (`tests/data/closures`), and docs/OPERATIONS.md, "DC closures", has the first check.

### DDOT project traffic advisories (v0.12.4)

- Credit: `DDOT project traffic advisory`
- Pages: each DDOT project's "Traffic Advisories" or "Construction Updates" page on its ArcGIS
  Hub site (for example
  <https://connave-streetscape.ddot.dc.gov/pages/78fb1314de114494be3228f97b1eddc6>), found
  through ArcGIS Online's public search (`scripts/ddot_advisories.py watch`). The releases are
  read by a person; what a release closes to bicycles is kept as dates, a reason and links in
  `src/core/geodata/ddot-advisories.json`, its lines OpenStreetMap's (ODbL).
- Use: closures routed around, whole days, gone after the last day (`routemaker.ddot_advisories`).
- Publisher: District Department of Transportation. The facts of a press release (which block,
  which days) are used with a link to the release; no release text is republished.

### Purple Line construction updates (v0.13.0)

- Credit: `Purple Line construction update`
- Page: <https://purplelinemd.com/updates> (Maryland Transit Administration and Purple Line
  Transit Partners), with its linked PDF notices. Read by a person; what a closure shuts to
  bicycles is kept as dates, a reason and links in `src/core/geodata/purple-line-closures.json`,
  its lines OpenStreetMap's (ODbL).
- Use: closures routed around, whole days, gone after the last day (`routemaker.purple_line`).
- The facts of a notice (which block, which days) are used with a link to the page; no notice
  text is republished.

### Posted trail hours (v0.57.0)

- Credit: `Posted trail hours`
- Pages, read by a person 2027-01-02: Smithsonian's National Zoo and Conservation Biology
  Institute, "Parking and Directions" (<https://nationalzoo.si.edu/visit/parking-directions>, the
  Zoo Loop Trail's hours) and "Hours" (<https://nationalzoo.si.edu/visit/hours>, the grounds'
  seasons). The hours are kept in `src/core/geodata/trail-hours.json`, the line OpenStreetMap's
  (ODbL).
- Use: the trail is a closure outside its hours, every year (`routemaker.trail_hours`), and its
  road card gives the day's hours.
- The facts (which hours, which days) are used with a link to the page; no page text is
  republished.

### Fairfax County bike map, for survey spots (v0.32.0)

- Named in a survey spot's reason ("Fairfax County's bike map shows a bike lane here"), not a map
  credit.
- Layer: <https://services1.arcgis.com/ioennV6PpG5Xodq0/arcgis/rest/services/Bicycle_Route_Classification/FeatureServer/0> ("Bicycle Route Classification", Fairfax County), read 2026-11-29. It publishes
  no licence or terms; Fairfax's layer is not approved as a rating input (see agency-lts above).
- Use: only to place survey spots where the county shows a bike lane and our map has none
  (`fixtures/survey/lane-gaps.json`, `scripts/make_survey_spots.py`). The fixture keeps the
  road's name, OSM way ids, lengths and our own levels, never the county's geometry or records.
  A rider's answer is the evidence for an OSM edit or a rating; the county map alone never is.

### Fairfax County Park Authority park alerts (v0.22.0)

- Credit: `Fairfax County Park Authority park alerts`
- Page: <https://www.fairfaxcounty.gov/parks/park-alerts> ("Park Alerts: Park Status Notices",
  Fairfax County Park Authority), one item a park, in words. Until v0.31.0 a trail or bridge
  closure was read by a person and kept in `src/core/geodata/fcpa-closures.json`; since then the
  hourly closure agent (`core.closure_agent`, source `fcpa`) reads the page and closes what it
  can place, its lines OpenStreetMap's (ODbL), and from v0.33.1 a closed bridge, boardwalk,
  underpass or ford at one place too.
- Use: closures routed around, whole days, gone after the last day (`routemaker.fcpa`).
- The facts of an alert (which trail or bridge, which days) are used with a link to the page; no
  alert text is republished.

### Park agency trail alerts (v0.26.0)

- Credit: `Park agency trail alerts`
- Pages, each in words with no feed (read 2026-11-12):
  - NOVA Parks (the W&OD Trail): the alerts linked from <https://www.novaparks.com/>, one page an
    alert (`https://www.novaparks.com/alert/...`).
  - NPS, C&O Canal National Historical Park: "Towpath and Park Conditions",
    <https://www.nps.gov/choh/planyourvisit/conditions.htm>, each place by its milepost. A
    work of the US government, public domain.
  - Anne Arundel County Recreation and Parks: "Closings, Cancellations, & Delays",
    <https://www.aacounty.org/recreation-parks/about-us/closings-cancellations> (the B&A Trail).
- New items are listed by `scripts/park_alerts.py watch`; a trail closure is read by a person and,
  as the owner's rule for these says, kept as dates, a reason and links in
  `src/core/geodata/park-closures.json`, its lines OpenStreetMap's (ODbL): the OSM ways, or for
  the C&O the towpath between the named mileposts cut from the trail mile lines
  (`trail-miles.json`, also OSM).
- Use: closures routed around, whole days, gone after the last day (`routemaker.park_alerts`).
  Each closure names its agency and links its alert.
- The facts of an alert (which trail, which miles, which days) are used with a link to the page;
  no alert text is republished. Not legal advice.

### Montgomery Parks trail status and park pages (v0.42.0)

- Cited in the map's credits as `Park agency trail alerts` (above), and named in that
  Acknowledgements row.
- Pages, each in words with no feed, read every hour by the closure agent (`core.closure_agent`
  SOURCES):
  - "Rainout Line: Trails Operating Status",
    <https://www.montgomeryparks.org/activities/park-trails/rainoutline-trails-operating-status/>
    (source `mcparks`): weather status only.
  - Each stream valley park's own page, where a trail's construction closures are posted (from
    v0.42.0, after the Rock Creek Trail bridge closure between Randolph Hills Park and Dewey Park
    was missed):
    - Rock Creek Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/rock-creek-stream-valley-park/> (`mcrcsv`)
    - Rock Creek Regional Park,
      <https://www.montgomeryparks.org/parks-and-trails/rock-creek-regional-park/> (`mcrcrp`)
    - Sligo Creek Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/sligo-creek-stream-valley-park/> (`mcsligo`)
    - Northwest Branch Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/northwest-branch-stream-valley-park/>
      (`mcnwb`)
    - Paint Branch Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/paint-branch-stream-valley-park/>
      (`mcpaint`)
    - Cabin John Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/cabin-john-stream-valley-park/>
      (`mccabin`)
    - Little Falls Stream Valley Park,
      <https://www.montgomeryparks.org/parks-and-trails/little-falls-stream-valley-park/>
      (`mclfalls`)
- Use: a closure the agent can place is routed around, its lines OpenStreetMap's (ODbL); each
  names Montgomery Parks and links the page it came from.
- The facts of a notice (which trail, which stretch, which days) are used with a link to the
  page; no notice text is republished. Not legal advice.

### Closure agent pages for more areas (2026-12-18)

- The owner, 2026-12-18: "...add them." Pages with no feed, read hourly by the closure agent
  where the map serves the area; each checked with the agent's request that day:
  - DC to Baltimore:
    - NPS, Mount Vernon Trail Rehabilitation (added 2026-12-31),
      <https://www.nps.gov/gwmp/learn/management/mount-vernon-trail-rehabilitation.htm> (`mvtrehab`)
    - Frederick County Highway Operations, Roads Closed, <https://www.frederickcountymd.gov/5052/Roads-Closed> (`fredco`)
    - Harford County Public Works, Road Closures, <https://www.harfordcountymd.gov/1164/Road-Closures> (`harford`)
    - Washington County (Maryland) Highway Department, traffic news, <https://www.washco-md.net/news_category/traffic/> (`washco`)
    - M-NCPPC Prince George's Parks, Nixle alerts, <https://local.nixle.com/m-ncppc-department-of-parks-and-recreation/> (`pgparks`): **paused** 2026-12-24 (`closure_agent.PAUSED`), as [Nixle's terms](https://www.everbridge.com/products/nixle/resident-terms-of-service/) bar automated reading; not read until Everbridge answers
    - Loudoun County news flash, roads, <https://www.loudoun.gov/CivicAlerts.aspx?CID=10> (`loudoun`)
    - Loudoun County news flash, parks, <https://www.loudoun.gov/CivicAlerts.aspx?CID=7> (`loudprcs`)
  - Virginia (`virginia`):
    - Virginia Capital Trail Foundation, Trail Alerts, <https://www.virginiacapitaltrail.org/trailalerts> (`vacap`)
    - USFS, George Washington and Jefferson National Forests, Alerts, <https://www.fs.usda.gov/r08/gwj/alerts> (`gwj`)
    - Virginia State Parks, High Bridge Trail, <https://www.dcr.virginia.gov/state-parks/high-bridge-trail> (`highbrdg`)
    - Virginia State Parks, New River Trail, <https://www.dcr.virginia.gov/state-parks/new-river-trail> (`newriver`)
    - City of Charlottesville news flash, traffic, <https://www.charlottesville.gov/CivicAlerts.aspx?CID=11> (`cville`)
    - Roanoke County news flash, roads, <https://www.roanokecountyva.gov/CivicAlerts.aspx?CID=18> (`rococo`)
    - Henrico Recreation and Parks, Notices and Closures, <https://henrico.gov/rec/parks/notices/> (`henrico`)
    - Richmond, James River Park System, <https://www.rva.gov/parks-recreation/james-river-park-system> (`jrps`)
  - Southwest Florida (`southwest-florida`):
    - FDOT District One RoadWatch, Sarasota, Lee, Collier, Charlotte and Manatee counties, <https://www.swflroads.com/roadwatch/County/Sarasota> (fdotsar, fdotlee, fdotcol, fdotcha, fdotman; one page a county)
    - South Florida Water Management District, Recreation, <https://www.sfwmd.gov/community-residents/recreation> (`sfwmd`)
    - Charlotte County news, <https://www.charlottecountyfl.gov/news/> (`charco`)
    - City of Sanibel news flash, <https://www.mysanibel.com/CivicAlerts.aspx> (`sanibel`)
  - Western Maryland, Pittsburgh and West Virginia (`western-md-pittsburgh`, not read until served):
    - Left out: Garrett County Roads, <https://www.garrettcountymd.gov/public-works/roads>. Its
      robots.txt bars Claude-User (removed 2026-12-24).
    - Great Allegheny Passage Conservancy, Updates, <https://gaptrail.org/updates/> (`gap`)
    - Montour Trail Council, Trail Alerts, <https://montourtrail.org/trail-alerts/> (`montour`)
    - WV511, Possible Travel Delays, <https://wv511.org/TravelConditions/TravelDelay.aspx> (`wv511`)
    - USFS, Monongahela National Forest, Alerts, <https://www.fs.usda.gov/r09/monongahela/alerts> (`monnf`)
    - PennDOT District 9, Detours, <https://www.pa.gov/agencies/penndot/regional-offices/district-9/detours> (`pdd9det`; added 2026-12-20)
    - Ross Township news flash, <https://www.ross.pa.us/CivicAlerts.aspx> (`ross`; added 2026-12-20)
    - Butler Freeport Community Trail Council, Notices, <https://butlerfreeporttrail.org/category/notices/> (`bfct`; added 2026-12-20)
  - Added 2026-12-22 (the owner: the rest of Virginia, all of West Virginia, "All of the delmarva
    peninsula"), each read as plain text that day:
    - Home area: USFWS, Blackwater National Wildlife Refuge, <https://www.fws.gov/refuge/blackwater> (`blackw`)
    - The rest of Virginia (`virginia-rest`; `newriver` and `rococo` moved here):
      USFWS refuges Chincoteague, Back Bay, Great Dismal Swamp and Eastern Shore of Virginia,
      <https://www.fws.gov/refuge/chincoteague> and the like (`chinco`, `backbay`, `dismal`, `esva`);
      Virginia Beach Public Works, <https://pw.virginiabeach.gov/> (`vbpw`); news flash pages of
      Norfolk, Suffolk, Danville (www.danvilleva.gov), Bristol (www.bristolva.gov), Montgomery County
      (www.montgomerycountyva.gov) and Christiansburg, `https://<site>/CivicAlerts.aspx` (`norfolk`,
      `suffolk`, `danville`, `bristol`, `montva`, `cburg`)
    - Delaware and Maryland's Eastern Shore (`maryland-delaware`): USFWS Prime
      Hook and Bombay Hook (`primehk`, `bombay`); Maryland DNR, Assateague State Park,
      <https://dnr.maryland.gov/publiclands/Pages/eastern/assateague.aspx> (`asisp`); City of Newark
      news flash, <https://newarkde.gov/CivicAlerts.aspx> (`newarkde`)
    - NPS units read by their alerts once served: Assateague Island, First State (`maryland-delaware`);
      New River Gorge, Gauley River, Bluestone (`west-virginia`); Appomattox, Booker T. Washington, Fort
      Monroe, Blue Ridge Parkway and Cumberland Gap now `virginia-rest`.
    - Left out, refused by bot screens: Roanoke city, Roanoke Valley Greenways, Lynchburg,
      Blacksburg, Chesapeake, Wilmington, Delaware State Parks, WV State Parks, WV DNR, DelDOT's pages.
  - Added 2026-12-26, as the map came to serve the rest of Virginia, West Virginia and the Delmarva
    (the owner, 2026-12-18: "update closure lists as we expand"): the gaps the 2026-12-24
    closure-source survey found, each read as plain text that day with the agent's request, its
    robots.txt allowing it:
    - The rest of Virginia (`virginia-rest`): NPS, Blue Ridge Parkway, Road Status and Closures,
      <https://www.nps.gov/blri/planyourvisit/roadclosures.htm> (`blri`, read with the Parkway's
      alerts); Virginia Creeper Trail, Damascus area trail updates,
      <https://visitdamascus.org/2025/10/24/damascus-area-trail-updates/> (`creeper`; a dated post,
      so check it is still the one updated); Tobacco Heritage Trail, <https://tobaccoheritagetrail.org/>
      (`tobacco`); Virginia State Parks False Cape, First Landing and Wilderness Road,
      `https://www.dcr.virginia.gov/state-parks/<park>` (`falsecp`, `firstlnd`, `wildrd`); City of
      Virginia Beach, Road Closures,
      <https://virginiabeach.gov/services/transit-and-transportation/road-closures> (`vabeach`,
      beside Public Works' `vbpw`)
    - West Virginia (`west-virginia`): Greenbrier River Trail Association, Trail Alerts,
      <https://www.greenbrierrivertrail.com/trail-alerts/> (`grrt`, closures by milepost); City of
      Wheeling news, <https://www.wheelingwv.gov/news/category/416/> (`wheeling`)
    - Maryland's Eastern Shore (`maryland-delaware`): Worcester County news,
      <https://www.worcestermd.gov/news> (`worc`)
    - Read now, in areas already served: Maryland DNR, Park Status Dashboard, every state park,
      <https://dnr.maryland.gov/Pages/park-status-dashboard.aspx> (`mdparks`); Talbot County, Road
      Closures, <https://www.talbotcountymd.gov/news/road-closures/> (`talbot`); Virginia State
      Parks Pocahontas and York River (`pocahon`, `yorkriv`)
    - Left out: WV State Parks' pages (readable now, but the Greenbrier River Trail's did not
      carry the trail's bridge closures); Delaware State Parks and New Castle County (403);
      Morgantown, Ocean City, Wicomico and Queen Anne's counties, Newport News, Salem and Radford
      (their robots.txt bars Claude's agents); WV511's Road Closure Report (no closures in its
      plain text; `wv511` reads Possible Travel Delays); the Virginia Creeper Trail Conservancy's
      home page (it does not name the closed stretch's ends).
    - Feeds found but not read, each needing a reader and a person's decision: DelDOT's TMC
      advisories and restrictions (<https://tmc.deldot.gov/json/advisory.json>; no terms stated),
      Wilmington's road closures layer (ArcGIS), Maryland CHART's events (overlapping the Road
      Closure Reporter, already read statewide), VDOT 511 incidents through SmarterRoads (the
      token's agreement; the work zones' key, `SMARTERROADS_TOKEN`).
  - Added 2026-12-27 for Pennsylvania and South Jersey (`pennsylvania-south-jersey`; the owner,
    2026-12-18, as above), each opened that day with the agent's request, its robots.txt allowing it:
    - South Jersey and Mercer County: Gloucester County, Road Work Updates,
      <https://www.gloucestercountynj.gov/561/Road-Work-Updates> (`glouco`); North Wildwood's
      boardwalk reconstruction, <https://northwildwood.com/boardwalk-reconstruction-notice-winter-2026-27/>
      (`nwildwd`, one winter's page: drop it after March 2027); Princeton news,
      <https://www.princetonnj.gov/m/newsflash> (`princetn`); West Windsor Township, Road Notices,
      <https://www.westwindsortwp.gov/departments/engineering/road_notices.php> (`wwindsor`); Edwin
      B. Forsythe refuge, <https://www.fws.gov/locations/edwin-b-forsythe-national-wildlife-refuge>
      (`forsythe`)
    - The Delaware: Joint Toll Bridge Commission, <https://www.drjtbc.org/newsroom/> (`drjtbc`);
      Friends of the Delaware Canal, Current Conditions,
      <https://fodc.org/category/current-conditions/> (`delcanal`, closures by milepost)
    - Philadelphia and its suburbs: special event road closures,
      <https://www.phila.gov/departments/office-of-special-events/events/upcoming-special-event-road-closures/>
      (`phlroads`); John Heinz refuge,
      <https://www.fws.gov/locations/john-heinz-national-wildlife-refuge-tinicum> (`heinz`); Chester
      County's Chester Valley, Schuylkill River and Struble trails,
      `https://www.chesco.org/<4643/Chester-Valley-Trail | 4644/Schuylkill-River-Trail | 4645/Struble-Trail>`
      (`chescocv`, `chescosr`, `chescost`); Montgomery County's Trail Alerts and Closures and
      Detours, `https://www.montgomerycountypa.gov/departments/...` (`montcotr`, `montcord`); East
      Goshen, <https://eastgoshen.org/news/> (`egoshen`); Lower Providence,
      <https://www.lowerprovidence.org/m/newsflash> (`lowprov`); Whitemarsh,
      <https://www.whitemarshtwp.org/m/newsflash> (`whitemar`); Willistown,
      <https://www.willistown.pa.us/AlertCenter.aspx> (`willisto`); Phoenixville,
      <https://www.phoenixville.org/2614/Borough-Capital-Projects> (`phoenixv`); Pottstown,
      <https://www.pottstown.org/AlertCenter.aspx> (`pottstwn`)
    - The rest of Pennsylvania: York County, <https://yorkcountypa.gov/m/newsflash> (`yorkco`); City
      of York, <https://www.yorkcity.org/city-services/departments/public-works/street-closings/>
      (`yorkcity`); Londonderry Township,
      <https://www.londonderrypa.org/departments_services/road_closures.php> (`londond`); Indiana
      Borough, <https://www.indianaboro.com/news/categories/road-alerts> (`indiana`); Rails to Trails
      of Central Pennsylvania (the Lower Trail), <https://rttcpa.org/news.shtml> (`rttcpa`); DCNR's
      Rothrock, Michaux, Bald Eagle and Cornplanter state forests,
      `https://www.pa.gov/agencies/dcnr/recreation/where-to-go/state-forests/find-a-forest/<forest>/advisories`
      (`rothrock`, `michaux`, `baldeagl`, `cornplan`)
    - NPS: Valley Forge's conditions page, <https://www.nps.gov/vafo/planyourvisit/conditions.htm>,
      with its alerts (`vafo`); by alerts alone, Independence, Gettysburg, Eisenhower, Hopewell
      Furnace, Lower Delaware, Great Egg Harbor River, New Jersey Pinelands and Allegheny Portage
      Railroad (moved here from `western-md-pittsburgh`, whose boxes stop short of it)
    - Left out: closures by night only, which would be drawn all day (Cherry Hill, Burlington County
      Bridge Commission, Schuylkill Banks); the Delaware River Port Authority's walkway page (one of
      the Ben Franklin Bridge's two is often closed, and the page could close the bridge); the
      Philadelphia streets and parks departments (titles only); pages with no ends or no days
      (Strasburg and Upper Providence, Delaware County, townships; CAGA; Berks and Salem counties);
      Galloway (empty that day); New Garden and Millcreek (long news pages); Mercer and Atlantic
      counties and New Jersey's state parks (refused the agent).
    - Feeds found but not read, each needing a reader: Harrisburg's road closures layer (ArcGIS),
      PennDOT District 6's bulletin (a sheet), Camden County's weekly road work (RSS), Philadelphia's
      street permits, SEPTA's bus detours, PennDOT's closed bridges layer, Montgomery County's road
      conditions, 511NJ's RSS and New Jersey's work zones (its `vehicle_impact` is not usable).
  - Added 2027-01-01 for the next map (the owner, 2026-12-18, as above), each opened that day with
    the agent's request, its robots.txt allowing it, each read only once its area is served:
    - Northern Pennsylvania (`northern-pennsylvania`): Lower Macungie Township,
      <https://www.lowermac.com/m/newsflash> (`lowermac`); Allentown, Street Closures,
      <https://www.allentownpa.gov/en-us/Government/Departments/Public-Works/Street-Maintenance/Street-Closures>
      (`allentwn`); DCNR's Loyalsock, Tioga and Sproul state forests, at the address above
      (`loyalsck`, `tiogasf`, `sproul`)
    - New York City, Long Island and North Jersey (`new-york-city`): Hudson River Park,
      <https://hudsonriverpark.org/advisories/> (`hudrivpk`, the Greenway's agency from the Battery
      to 59th Street); Westchester County Parks, <https://parks.westchestercountyny.gov/>
      (`westchpk`); Palisades Interstate Park in New Jersey, <https://njpalisades.org/advisories/>
      (`njpalis`); Franklin Township, Somerset County, <https://www.franklintwpnj.org/m/newsflash>
      (`franktwp`, the D&R Canal's bridges)
    - New England (`new-england`): news or alert pages of Lexington,
      <https://www.lexingtonma.gov/m/newsflash> (`lexingtn`); Concord,
      <https://www.concordma.gov/m/newsflash> (`concord`); Malden,
      <https://www.cityofmalden.org/AlertCenter.aspx> (`malden`); Northampton,
      <https://northamptonma.gov/m/newsflash> (`northamp`); Amherst,
      <https://www.amherstma.gov/AlertCenter.aspx> (`amherst`, the Norwottuck Rail Trail's closure);
      Pittsfield, <https://www.pittsfieldma.gov/m/newsflash> (`pittsfld`); Yarmouth,
      <https://www.yarmouth.ma.us/m/newsflash> (`yarmouth`); Bar Harbor,
      <https://www.barharbormaine.gov/m/newsflash> (`barharbr`); Simsbury,
      <https://www.simsbury-ct.gov/m/newsflash> (`simsbury`); and Rhode Island DOT,
      <https://www.dot.ri.gov/travel/traveladvisories.php> (`ridot`)
    - Upstate New York (`upstate-new-york`): the Canal Corporation's Canalway Trail Alerts,
      <https://www.canals.ny.gov/Trails/Canalway-Trail-Alerts> (`canals`); the Empire State Trail,
      <https://empiretrail.ny.gov/trail-closures> (`empiretr`; its stretch through the city and the
      lower Hudson too, so read only once upstate is on); Essex County,
      <https://apps.essexcountyny.gov/ECRoadAdvisories.html> (`essexny`); Cattaraugus County,
      <https://www.cattco.gov/road-closures> (`cattco`); Chemung County,
      <https://www.chemungcountyny.gov/m/newsflash> (`chemung`)
    - NPS: Delaware Water Gap's and Cape Cod's conditions pages, `https://www.nps.gov/<dewa |
      caco>/planyourvisit/conditions.htm`, with their alerts; 28 more units by alerts alone
      (`routemaker.nps_units`)
    - Left out: closures mostly by night, which would be drawn all day, or of lanes (New York City
      DOT's weekly advisory, Connecticut DOT, VTrans, Ithaca, South Burlington); news pages over the
      agent's 60,000 characters (Sussex County NJ, Burlington VT, Wellfleet); pages that name no
      ends or no days, or only parts of a park (PennDOT District 2's detours, Bergen and Union
      counties, Weiser and Pinchot state forests, Dennis, Orleans, Central Park, Brooklyn Bridge
      Park); pages with no closure that day (the Wallkill Valley Rail Trail, the Eastern Trail,
      Gateway's conditions, Moshannon and Delaware state forests). No closure page was found, or
      none could be reached, for the D&L, Minuteman, Harlem Valley, Farmington Canal and Airline
      trails, the East Coast Greenway and New York's state parks
    - Refused the agent (403, or robots.txt bars it), so a person would have to watch them: New York
      City Parks, Massachusetts DCR and MassDOT, Maine's state agencies, the White and Green
      Mountain and Allegheny national forests, Nassau, Suffolk, Rockland, Orange, Ulster, Columbia,
      Broome and Tompkins counties NY, Morris, Somerset, Middlesex, Passaic, Essex, Hudson and
      Warren counties NJ, and Buffalo, Rochester, Syracuse, Yonkers, Jersey City, Scranton,
      Providence, New Haven and Stamford
    - Feeds found but not read, each needing a reader: 511NY, New York City's street closures map,
      Sussex County NJ's road closures map.
- Left out (bot screens refuse the worker): Sarasota County, the City of
  Sarasota, Lee and Collier counties, Naples, Venice, North Port, Florida State Parks, SWFWMD,
  the City of Pittsburgh, Allegheny and Westmoreland counties, Prince George's DPW&T, the City of
  Roanoke, Fredericksburg, James City County, Hampton, Albemarle County and Prince William parks.
- Use and credit: as "Montgomery Parks trail status and park pages" above.

### DDOT occupancy permits (TOPS)

- Credit: `Road closures: DDOT (TOPS permits), CC BY 4.0`
- Dataset: "Occupancy Permits (via DDOT TOPS)",
  <https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/TOPS/MapServer/1> (data.gov record
  <https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops>; opendata.dc.gov item
  80216437707b4135963eeb95047caeac). Fields per DDOT's wiki
  (<https://ddotwiki.atlassian.net/wiki/spaces/GIS0107/pages/1875290657/Road+Closures>): Status,
  IssuedDate, ExpirationDate, IsRoadClosed, BikeLaneLength, CurbLaneLength, TravelLane1-4Length.
  Read every hour (DDOT refreshes it nightly); active permits only.
- Use: `IsRoadClosed` closes the block the permit's point is snapped to; `BikeLaneLength` > 0
  without a road closure is a "Bike lane blocked" warning, not a closure. Lane-only travel
  closures are ignored. DDOT's own limits: one point a permit, start and end times unreliable,
  NPS and Park Police closures often missing; the card says "Permit: road closed until Oct 20".
- Use (v0.41.0): a permit that allows closing the road for 30 days or more in all is also a survey
  spot asking "Is this road closed?" while it is in force (`core.survey_spots`); an admin's Fully
  closed closes the road until the permit ends. Since v0.43.0 the answers are "Fully open",
  "Debris, no delays", "Open, with delays" or "Fully closed"; only "Fully closed" counts as a Yes.
- Publisher: District Department of Transportation.
- Licence: CC BY 4.0 (confirmed by the owner, 2026-10-15 20:22 UTC). Not legal advice.

### MPD traffic advisories

- Credit: `MPD traffic advisories`
- Pages: the "TRAFFIC ADVISORY" releases in MPD's newsroom, <https://mpdc.dc.gov/newsroom>, read
  every 15 minutes. Only releases whose title says "Traffic Advisory" are fetched; every other
  release is passed over on its title and never read or kept. Each "X from A to B" under a time
  window becomes a closure on the ways of X between the cross streets; Emergency No Parking lists
  are skipped; a line that will not parse, or a street that cannot be found, is kept as text with
  the link under "Check before you go", never guessed. Such a District-wide notice (MPD's or
  AlertDC's) is shown only on a route with a point inside the District's boundary
  (`core/geodata/dc-boundary.geojson`), not on one wholly in Maryland or Virginia (routing hunt 4,
  C4-3). From v0.43.0 the closure agent (`core.closure_agent`, source `mpd`) also reads the
  advisories it finds through the newsroom's search, <https://mpdc.dc.gov/newsroom?keys=TRAFFIC+ADVISORY>.
- Publisher: Metropolitan Police Department, District of Columbia.
- Terms: public government releases (inferred public; not a licensed dataset). Not legal advice.

### AlertDC

- Credit: `AlertDC (HSEMA)`
- Feed: <https://trainingtrack.hsema.dc.gov/NRss/RssFeed/AlertDCList> (the host name says
  "training" but it carries current alerts; despite the path it is an HTML list, not RSS, as of
  2026-11-01), fetched every minute and read when it changed (2026-11-12). A later "has reopened"
  update ends the alert it follows. Only traffic and road items are read; every other alert type
  (crime first) is dropped before its text is read, and is never stored, logged or shown. The one
  exception (Stephen 2026-11-12) is a road closure whose title also names police activity or a
  crime: only its closed streets are kept, routed around as one area about 1,000 ft around them
  (our default) and shown as "Police activity: streets closed near ...", with none of its other
  words. A closure that names a protest (protest, demonstration, First Amendment, rally, vigil,
  marchers) and no violence word anywhere in it is an ordinary closure instead: its streets are
  avoided as listed, with no wide area (Stephen 2026-11-13: a protest "needs a lot less caution
  than an active shooter"). "Police activity" and barricades alone are not violence here; its
  reopening still ends it, and with no end of its own it drops off after 3 hours, as a police
  closure does.
- Publisher: DC Homeland Security and Emergency Management Agency.
- Terms: public government alerts (inferred public). Not legal advice.

### NPS alerts

- Credit: `NPS alerts`
- API: <https://developer.nps.gov/api/v1/alerts>, parks rocr, nama, gwmp, choh and anac, read every
  30 minutes with the owner's key (`NPS_API_KEY`, on the worker only, sent as `X-Api-Key`; off
  without it). Alerts of category Park Closure, Danger and Caution; no geometry, so each is a
  park-level "Check before you go" notice with its link, never a closure.
- Publisher: U.S. National Park Service.
- Terms: NPS API terms of service (public domain U.S. government data). Not legal advice.

### Planned work: Potential closures (v0.17.0)

Plan's Potential closures layer (off by default; `routemaker.planned_work`), beside DDOT's
permits: never routed around, never in a route's words, a cue or the closure check.

- **DDOT capital projects (ProTrack+)**. Credit: `DDOT capital projects (ProTrack+, CC BY 4.0)`.
  Layer: `maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/ProTrackPlusViews/MapServer/1`, read every 6
  hours. Publisher: District Department of Transportation, via
  [Open Data DC](https://opendata.dc.gov/). Terms: CC BY 4.0 (DC open data). Not legal advice.
- **DC Water active work zones**. Credit: `DC Water active work zones`. Layer:
  `geo.dcwater.com/arcgis/rest/services/Viewer/ActiveWorkZonesPublic/MapServer/0`, read every 6
  hours. Publisher: DC Water. Terms: a public map service with no licence stated (inferred
  public; ask DC Water if it is to be redistributed beyond these flags). Not legal advice.
- **WSSC Water water main construction**. Credit: `WSSC Water water main construction`. Layer:
  `gisportal.wsscwater.com/gis/rest/services/IYN/Water_Construction1/MapServer/0` (the
  [construction map](https://www.wsscwater.com/what-we-do/constructionin-your-neighborhood-map)),
  read every 6 hours; only the project's name, status, dates and line are asked for, never the
  contact names, phones or emails the layer holds. Publisher: WSSC Water. Terms: a public map
  service with no licence stated (inferred public). Not legal advice.

### Maryland Road Closure Reporter (v0.17.0)

- Credit: `Maryland Road Closure Reporter (MDOT SHA)`
- **Maryland Road Closure Reporter (MDOT SHA)**. Layers: `mdgeodata.md.gov/appdata/rest/services/SHA_RoadClosure/RoadClosureActive/MapServer/1`
  and `.../RoadClosurePlanned/MapServer/1` ([Maryland road closures on MD
  iMAP](https://data.imap.maryland.gov/datasets/maryland-road-closures)), read every 15 minutes.
  Where Maryland's counties and towns post closures on their own roads (Montgomery, Howard and
  Baltimore City do not report there). Routed round while in force (`routemaker.md_closures`); only
  the closure's own fields are asked for, never the reporting account. Publisher: MDOT SHA, the
  WZDx feed's publisher. Terms: a public MD iMAP service, "as is", no licence stated (inferred
  public; ask MDOT SHA before redistributing the records themselves). Not legal advice.

### Montgomery County DOT road closures (v0.26.0)

- Credit: `Montgomery County DOT road closures`
- **Montgomery County DOT road closures**. Layer "MC DOT Road Closure":
  `www7.montgomerycountymd.gov/arcgis/rest/services/DOT/Road_Closure_lines/MapServer/0`, read every
  15 minutes (source `moco`). Montgomery County's own closures on its roads (construction, weather
  and flooding, crashes, emergencies, events), which it does not post to the state's Reporter
  above (none of the state's records named Montgomery on 2026-11-12, so the two do not overlap).
  The same fields as the state's Reporter, checked live 2026-11-12, read the same way
  (`md_closures.parse_sha`); never `Creator`. The layer "may contain zero features" when nothing is
  closed, which is a good read. Publisher's stated uses include "routing applications". Terms: a
  public county map service, copyright "Montgomery County DOT", no licence stated on the layer
  (the county's older open-data copy, "State and County Road Closures", 543g-yn3p, is marked
  Public Domain but stopped updating in 2021). Inferred public; we route round it and show each
  closure's own words with a link to the county's DOT, and never redistribute the records. Not
  legal advice.

### Deer-management closures (v0.12.3)

Not a map credit: each notice names its agency and links its page (`routemaker.deer_closures`),
and the ways are OpenStreetMap's (credited above). Shown as "Check before you go" notices on a
route that runs along the closed roads or trails, only at a ride time inside a closure window;
never routed around.

- **Rock Creek Park (NPS).** "Record of Determination for the Temporary Closure of Certain Park
  Roads and Park Areas for the 2025-2026 Implementation of the Rock Creek Park White-tailed Deer
  Management Plan", <https://www.nps.gov/rocr/learn/management/record-of-determination-for-the-temporary-closure-of-certain-park-roads-and-park-areas-for-the-2025-2026-implementation-of-the-rock-creek-park-white-tailed-deer-management-plan.htm>,
  read 2026-10-25: Nov 10, 2025 to Mar 31, 2026; Bingham Drive, Sherrill Drive and three
  car-free stretches of Beach Drive "may also [be] closed to pedestrians, bicyclists and
  non-motorized recreation from 6:45 p.m. to 4 a.m.". No 2026-27 season is shown: the dates
  once assumed the same (the owner, 2026-10-25) were taken out on the owner's word of
  2026-11-04, "For rock creek, that's no longer the case."
  (<https://www.nps.gov/rocr/learn/management/white-tailed-deer-management.htm>, updated
  2026-10-30, gives no 2026-27 closure dates.) Public domain U.S. government information.
- **Montgomery Parks.** "Deer Population Management Schedule & Locations", Fall 2026 to Winter
  2027, <https://montgomeryparks.org/deer-population-management-schedule-locations/>, read
  2026-10-25: Park Police sharpshooting ("Parks and Trails Closed, January 15 - March 31 from
  Sunset - Sunrise, Monday-Friday") and the firearms hunt dates ("Parks are CLOSED for 24 hours
  on each scheduled date"). Public notice. The parks' boundaries, from Montgomery Parks' Park
  Units layer (ArcGIS `ParkUnitsPlus_Py`, item `2c3ae81e2c494d1f8c40f8e7a57c553f`; it states
  no licence), are used only when the file is built, to choose OpenStreetMap's paths inside
  each park; no boundary is stored or shown. Not legal advice.

## Atkinson Hyperlegible (the panel's font; not a map credit)

This is a bundled asset, like maplibre-gl and Noto Sans, not a data source: it has no
`Credit:` line and is not in the map's credits (301 is about data sources;
`tests/test_credits.py` needs every `Credit:` line to be displayed). It is credited in
the shipped `licenses.txt`, which the map's "Software licences" link opens (384:
"credited in licenses.txt").

- What it is: the typeface the panel is set in (OWNER-DECISIONS 312, 384), self-hosted as
  `frontend/src/fonts/atkinson-hyperlegible-regular.woff2` (400) and
  `atkinson-hyperlegible-bold.woff2` (700), served as hashed `/assets/*.woff2` files.
- Publisher: Braille Institute of America, Inc. (copyright 2020), <https://www.brailleinstitute.org/freefont/>
  (read 2026-12-16).
- Licence: SIL Open Font License 1.1, the full text in `frontend/src/fonts/OFL.txt`
  (sha256 `f32d22b3908fcad2c86a74000614ec22e6a7f66ea7e867e616026a27aebdc143`) and, with the
  credit, in the built `licenses.txt` (the `licenceNotices` plugin,
  `frontend/src/licences/notices.mjs`). Font files, sha256:
  regular `d64ba838ef5472bba248620ec4fd8b5aa7cf0db2908e0bb230600caf279ba7bc`, bold
  `140e2bd25a7315c8a062508391426b0d8c3297400c947b8d847be28f73a199f0`.
- Records: docs/DEVELOPMENT.md, "The sidebar (312)", "The font".

## Atkinson Hyperlegible Next (the map's labels; not a map credit)

A bundled asset like Atkinson Hyperlegible above, credited in the shipped `licenses.txt`. Source:
<https://github.com/googlefonts/atkinson-hyperlegible-next>.

- What it is: the face every map label is set in (the owner, 2026-10-20): Regular (400) where the
  layers name Noto Sans Regular, SemiBold (600) for Noto Sans Medium and the street names, Italic
  (400) for Noto Sans Italic, and ExtraBold (800) for the neighbourhood and town names (2026-10-21). MapLibre glyph files for the three Latin ranges, made with
  `scripts/make_map_glyphs.mjs` from the variable fonts (Version 2.001; sha256 upright
  `5a455d1cfa099b601ab70751bb9673e8fe1854dc4500c80e1a220d0d75e31745`, italic
  `ce9cffed32742ad2d9238c561a93220385e5934cdc02b8eb4097a50efa957dc6`) and bundled as
  `frontend/src/fonts/map-glyphs/atkinson-next-<face>-<range>.pbf`, served as hashed
  `/assets/*.pbf` files (`frontend/src/lib/mapGlyphs.ts`). Code points the font lacks in those
  ranges are filled from the base map's matching Noto Sans face (basemaps-assets, the commit
  `scripts/fetch_basemap.sh` pins), and other ranges are the base map's.
- Publisher: The Atkinson Hyperlegible Next Project Authors (copyright 2020-2024),
  https://github.com/googlefonts/atkinson-hyperlegible-next
- Licence: SIL Open Font License 1.1, the full text in `frontend/src/fonts/map-glyphs/OFL.txt`
  (sha256 `aca6a428580965d2297d1b718042dd427c2a9443ece3b0d02d758e161e0c4030`). Glyph files, sha256:
  - regular: 0-255 `6ed278792352ca425ac22636a42b3301b6d276302977f0293541852409f8baca`, 256-511
    `001a52f1b8e70d07f239f88f3c08a630dcb6c481be7f40baa4b35e123656268e`, 8192-8447
    `2b1fca09b8aa06fe3d4ba1cad2941a573b28be16e321413254e456c979e0ab3f`
  - semibold: 0-255 `35d921ecbcf66b3dbd22d8f3b477b0439e1964aad6e02f7d0ba6db04ed35de23`, 256-511
    `a1b1951c109b13efd912668ccfac033d23e1f9e4212cbf61f4c363cddbd6c519`, 8192-8447
    `9c672386bad4edf1bdc08667f7afa9e2e09937cf04a39f148b035323fc10aa2f`
  - extrabold: 0-255 `3af173972a1d28df2b6b87aa5ba9e30b797208366d1a1d78e7d7565f59b8c0a4`, 256-511
    `aeaae045c58058f933ba409cd33eced0ba260c329d1cc4b15fbf877de389f76f`, 8192-8447
    `30d9592456a2007bc1e1bbf3145ce6c2a072a5fbda0db3e11325a386ff627061`
  - italic: 0-255 `59c8fd80148386ba0eb39be4638da48084586872d0b6a81288f5c2cb75fbcf8c`, 256-511
    `c800e0c0e1b4d296ab019a697f40ef3b13d6c2119e8d0db1688cabf5a420deaa`, 8192-8447
    `1ded461996e956998dea030e91d4467aae85637c1f18b727f481903e4bff73f8`
- Records: docs/DEVELOPMENT.md, "The map's label font".

## Helvetica character widths (the PDF cue sheets; not a map credit)

Not a data source and no `Credit:` line: a table of numbers the PDF writer lays text out with.
No font is bundled or embedded; the cue sheets name the PDF standard fonts Helvetica and
Helvetica-Bold, which every PDF reader supplies.

- What it is: the advance widths of WinAnsi codes 32 to 255 in Helvetica and Helvetica-Bold, in
  `frontend/src/lib/pdf.ts` (`HELVETICA`, `HELVETICA_BOLD`), so lines wrap where the reader's
  font will break them.
- Publisher: Adobe Systems, the Core 14 AFM metrics (`Helvetica.afm`, `Helvetica-Bold.afm`):
  "Copyright (c) 1985, 1987, 1989, 1990, 1997 Adobe Systems Incorporated. All Rights Reserved."
  Helvetica is a trademark of Linotype-Hell AG and/or its subsidiaries. Copied 2026-10-16 from the
  same figures as ReportLab 5.0.1 carries them (`reportlab/pdfbase/_fontdata_widths_helvetica*.py`,
  BSD), indexed by its WinAnsi table.
- Licence: Adobe's notice accompanying the Core 14 AFM files reads: "This file and the 14
  PostScript(R) AFM files it accompanies may be used, copied, and distributed for any purpose and
  without charge, with or without modification, provided that all copyright notices are retained;
  that the AFM files are not distributed without this file; that all modifications to this file or
  any of the AFM files are prominently noted in the modified file(s); and that this paragraph is not
  removed or modified." Only width figures derived from the AFM files are reproduced here (two
  arrays of numbers, re-indexed by WinAnsi code), not the AFM files themselves; Adobe's copyright
  line is kept here and in a comment above the arrays in `pdf.ts`.
- Records: docs/DEVELOPMENT.md, "PDF cue sheets".

## Noto Emoji skull and crossbones (the Avoid-rated junction marker; not a map credit)

A bundled asset, like the panel's font, not a data source: no `Credit:` line and not in the
map's credits (301 is about data sources). It is credited where the font is, in the shipped
`licenses.txt`, which the map's "Software licences" link opens.

- What it is: the skull and crossbones (U+2620) the Avoid-rated junction marker draws on a
  ringed disc (FOLLOWUP-ISECT-AVOID, OWNER-DECISIONS 309, 310), inlined into the page from
  `frontend/src/icons/noto-emoji-u2620.svg` (nothing is fetched at run time). The junction
  list, the notice and the description use the Unicode character itself (310); the legend has
  no row for it (the owner, 2026-10-10).
- Publisher: Google (Noto Emoji, <https://github.com/googlefonts/noto-emoji>).
- The one file downloaded, with the owner's approval of 2026-10-10 13:57 UTC: `2D/svg/emoji_u2620.svg`
  at commit `e20cbc2bbec1926686be9f9bee7d1d2cfa1fea0e` (the repository's `main` that day),
  <https://raw.githubusercontent.com/googlefonts/noto-emoji/e20cbc2bbec1926686be9f9bee7d1d2cfa1fea0e/2D/svg/emoji_u2620.svg>,
  retrieved 2026-10-10. The repository now keeps its SVGs under `2D/svg/`; `svg/emoji_u2620.svg`,
  the path first named, answers 404 at that commit. 8,320 bytes, sha256
  `4baff1c033110775d495b6fe6da05a7bdf94452af12f8a9207c00de28364535e`, committed unmodified.
- Inspected before use (downloaded into an empty directory first): an Adobe Illustrator export
  of `<svg>`, `<g>`, `<path>` and `<ellipse>` with inline fills only; no script, no event
  attribute, no link or `href`, no external reference (the only URLs are the SVG and XLink
  namespace names). `frontend/src/lib/avoidJunctions.test.ts` holds the sha256 and these checks.
- Licence: Apache License 2.0. The repository's README says its "Tools and most image
  resources are under the Apache license, version 2.0" and its fonts under the SIL Open Font
  License; the root `LICENSE` file at that commit is the OFL text (for the fonts), and the SVG
  directory's own `2D/svg/LICENSE` is the Apache 2.0 notice ("Copyright 2013 Google, Inc. All
  Rights Reserved. Licensed under the Apache License, Version 2.0 ..."), which governs this file.
  That notice, verbatim, is `frontend/src/icons/NOTICE-noto-emoji.txt`; the full licence text is
  `frontend/src/icons/LICENSE-Apache-2.0.txt` (the standard text, sha256
  `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30`, taken from the build host's
  `/usr/share/common-licenses/Apache-2.0`, not downloaded). Both are added to `licenses.txt` by
  the `licenceNotices` plugin (`frontend/src/licences/notices.mjs`, `BUNDLED_ICONS`).
- Twelve more of the same set, 2026-11-10 (Stephen: "Allow both", "We can use noto"): the icons
  of route notes and stops (warning sign, hole, automobile, construction sign, national park,
  camera, droplet, fork and knife, hot beverage, restroom, wrench, round pushpin), from the same
  commit's `2D/svg/`, committed as `frontend/src/icons/noto-emoji-u<code>.svg` (unmodified, but for the fork and
  knife and the hole, whose private Adobe Illustrator data was removed on 2026-12-23) and shown
  as pictures unless Settings > Display chooses the phone's own emoji. Inspected as the first was;
  sizes and sha256 in `fixtures/icons/README.md`, checked by `frontend/src/lib/stopIcons.test.ts`.
  Same licence and notice.
- Six more, 2026-11-17 (Stephen: "something for interval starts and stops, summits, etc."): stopwatch,
  chequered flag, snow-capped mountain, right arrow curving left, busts in silhouette and high voltage, for interval
  start, interval end, summit, turnaround, regroup and sprint (his "Sprint sounds good too"). Same commit, same checks, same licence; sha256 in `fixtures/icons/README.md`.
- Records: `fixtures/icons/README.md`; docs/DEVELOPMENT.md, "Avoid-rated junctions".

## Junction gap waits (literature, v0.43.0)

- Furth, Obeng-Amoako and others (2026). "Intersections as Barriers to Low-Stress
  Cycling." Manuscript (JTRG-D-26-01066).
  https://bpb-us-e1.wpmucdn.com/sites.northeastern.edu/dist/e/618/files/2026/07/JTRG-D-26-01066.pdf
  Used for: the wait for a gap where the busiest road does not stop, given to the junction
  raters as `gap_wait_s` (`src/routemaker/gap_wait.py`). What we take and what differs:
  [stress/literature.md](stress/literature.md). Shown on the stress page's Sources and in
  Acknowledgements.

## The Mass Ride flow model (literature checked; video check pending: FOLLOWUP-FLOW-CALIBRATION)

- Credit: on the chart's source line, "Riders per minute: estimated from road widths and
  DC Bike Party counts. Widths in DC: DC Open Data, Roadway Block (CC BY
  4.0, adapted). Elsewhere: OpenStreetMap. Level roads: about ±25%. Hill adjustment: not yet
  checked." The chart reads the segment's usable width (`mass_usable_width_m`), which in
  DC is the District Department of Transportation's Roadway Block (above) and elsewhere
  OpenStreetMap's lanes and widths; the DC Bike Party counts are the owner's (PLAN item 173).
- What: `routemaker.flow`, the riders-a-minute figure of the Mass Ride route chart
  (OWNER-DECISIONS 328, 332) and of the capacity map (387 part 1).
- The named corridors' ratings (`fixtures/corridors/`): North Capitol Street (OWNER-DECISIONS
  284, 286, 295, 296), Connecticut Avenue NW R St to Calvert St (408, 409, 411, 413) and
  South Capitol Street, Martin Luther King Jr Ave SE to Mississippi Ave SE, LTS 4 (432:
  "There's no other routes through there"; its axis is DC Open Data's Roadway Block centre
  line, CC BY 4.0) are the owner's own local knowledge, cited by decision in each file; not a
  published source.
- The curated bike lanes (`fixtures/bike_lanes/`): Veirs Mill Road's painted lane (OWNER-DECISIONS
  433, "Yes, it should be marked") is the owner's own local knowledge, cited by decision in the
  file, until it is mapped in OpenStreetMap; not a published source.
- The military areas the rebuild closes to bicycles (`pipeline.restricted_areas`) are
  OpenStreetMap's own `landuse=military` and `military=*` polygons (© OpenStreetMap
  contributors, ODbL), read from the same extract as the ways.
- The closed sites the map shades (`frontend/src/restricted-data/`, built by
  `scripts/build_restricted_sites.py`) are those same OSM areas, plus hand-drawn closed areas in
  `fixtures/restricted-sites/`. The Patuxent Research Refuge's North Tract closed area is drawn
  on OSM geometry, with U.S. Fish and Wildlife Service, Patuxent Research Refuge North Tract map,
  2026-06 (<https://www.fws.gov/sites/default/files/documents/2026-06/north-tract-trail-map_2026_time-change.pdf>)
  as the evidence for its outline; a U.S. federal government work, public domain.
- Basis: the level figure (0.37 riders/m2, a utilisation of 0.7, 1.9 m/s) rests on the
  owner's counts of three DC Bike Party rides (PLAN item 173,
  `reports/owner/cyclist_packing_density.md` (not in the repository)), indicative, good to about ±25% (item
  175). The grade factors (the climb's 12 per unit of grade above 1%, the 150 m
  set-in, the descent's 5 per unit past 4%, the 30% and 60% floors) are not from a
  measurement; the climb factor agrees with Parkin and Rotheram (2010) up to about 6%
  (below), and no source was found for the descent.
- Status: accepted as the working model (OWNER-DECISIONS 394). FOLLOWUP-FLOW-CALIBRATION's
  literature half is done (below, and [FLOW-CALIBRATION.md](FLOW-CALIBRATION.md) for
  each constant, its range and the recommendation); no constant was changed. The
  owner's DC event videos, the other half, are pending.

### The Mass Ride flow model: literature checked

Read for FLOW-CALIBRATION.md (2026-10-10). Bicycle traffic, not mass rides: no rigorous
study of a Critical Mass or Bike Party ride was found. Figures are as published; the
per-foot conversions are on FLOW-CALIBRATION.md.

- Guo, N., Jiang, R., Wong, S. C., Hao, Q.-Y., Xue, S.-Q. and Hu, M.-B. (2021).
  "Bicycle flow dynamics on wide roads: Experiments and simulation." *Transportation
  Research Part C* 125, 103012. https://doi.org/10.1016/j.trc.2021.103012 (preprint read:
  https://arxiv.org/abs/1904.06084). 100 riders on a 10 ft (3 m) wide ring track. "The
  flow rate then becomes almost constant until the density reaches 0.50 bicycles/m²";
  free flow below 0.17/m²; "The density in the jam is around ρ1 =0.8 bicycles/m²";
  the moving ("go") flow inside the stop-and-go waves of its densest run "~0.55
  bicycles/s/m" (the paper gives no single plateau figure); "The maximum speed of a bicycle is around 15
  km/h." Used for: density, pace and the level figure.
- Guo, N., Wong, W., Jiang, R., Wong, S. C., Hao, Q.-Y. and Wu, C.-Y. (2024). "Bicycle
  Flow Dynamics of Cyclist Loading and Unloading Processes at Bottlenecks."
  *Transportation Science* 58(2), 340-354. https://doi.org/10.1287/trsc.2023.0193 (read:
  https://hub.hku.hk/bitstream/10722/342964/1/content.pdf). An exit width of 4.9 ft
  (1.5 m) on a 10 ft (3 m) track, 80 riders; capacity "approximately 1.15 cyclists/s" unloading
  and "approximately 1.3 cyclists/s" loading; critical densities "approximately 0.125"
  and "0.2 cyclists/m2"; congested speed "approximately 0.8 m/s"; "a common desired
  speed of about 3.8 m/s". Used for: compression, density, pace.
- Wierbos, M. J., Knoop, V. L., Hänseler, F. S. and Hoogendoorn, S. P. (2019).
  "Capacity, Capacity Drop, and Relation of Capacity to the Path Width in Bicycle
  Traffic." *Transportation Research Record* 2673(5), 693-702.
  https://doi.org/10.1177/0361198119840347. Delft, 34 riders, bottlenecks 1.6 to 4.9 ft
  (0.50 to 1.50 m). "The reported capacity values show a large range between 2,600 and 8,100 bicycles
  per hour"; "For an additional meter of path width ... the capacity increases by 1.11
  cyc/s"; "the flow rate drops 0.45 cyc/s when the cycling conditions change from free
  flow to congested." Used for: the level figure's range, compression.
- Kaths, H., Roosta, A., Fischer, J., Kathmann, T. and Pušica, A. (2025). "Mapping
  Bicycle Traffic Flow Across the Width of a Bicycle Path to Inform Facility Design."
  *Transportation Research Record*. https://doi.org/10.1177/03611981251353715. Its Table 1
  lists capacities per metre of width: experiments ~4,500 (Navin), ~3,600 (Zhang et al.),
  ~2,000 (Wierbos, 1 m path; Kaths' source for this is Wierbos' 2021 PhD thesis, not
  read), ~1,800 (Guo et al.); field 1,500 (Greibe and Buch), 1,531
  (Hoogendoorn and Daamen). Density "built first on the right-hand side"; "Only very low
  densities occurred on the far left-hand sublane." Used for: the level figure's range
  (Navin, Zhang and Hoogendoorn and Daamen are cited from this table only; their papers
  were not read), utilisation.
- Buch, T. S. and Greibe, P. (2014). *Bredde af cykelstier: Analyse af adfærd og
  kapacitet* (Width of cycle tracks: analysis of behaviour and capacity). Trafitec, for
  the Danish Cykelpuljen.
  https://trafitec.dk/wp-content/uploads/2023/05/183-Bredde-af-cykelstier-Analyse-af-adfaerd-og-kapacitet-Baggrundsrapport.pdf.
  Eight Copenhagen one-way tracks, 5.7 to 9.4 ft (1.73 to 2.85 m). "Kapaciteten for en 2,0 meter bred sti
  (ekskl. kantsten) er ca. 3.000 cykler pr. time" (about 3,000 an hour on a 6.6 ft (2.0 m) track);
  mean speed 13.5 mph (21.7 km/h); second rider abreast with the front wheel 4.3 to 6.1 ft (1.30 to 1.85 m) from the kerb; a third
  abreast "Kun i få tilfælde og kun på de fire bredeste stier" (only in a few cases, and
  only on the four widest tracks). Used for: the level figure, utilisation, pace.
- Seriani, S., Fernández, R. and Hermosilla, E. (2015). "Experimental study for
  estimating capacity of cycle lanes." *Transportation Research Procedia* 8, 192-203.
  https://doi.org/10.1016/j.trpro.2015.06.054. Saturation flow 2,070 bicycles/h on a 3.3 ft (1.0 m)
  and 4,657 on a 6.6 ft (2.0 m) cycle track (Santiago), 4,320 on 3.3 ft (London, Tavistock Square);
  "the saturation flow grows almost linearly with the width." Used for: the level figure.
- Yuan, Y., Goñi-Ros, B., Poppe, M., Daamen, W. and Hoogendoorn, S. P. (2019). "Analysis
  of Bicycle Headway Distribution, Saturation Flow and Capacity at a Signalized
  Intersection using Empirical Trajectory Data." *Transportation Research Record*
  2673(6), 10-21. https://doi.org/10.1177/0361198119839976. Amsterdam, a 6.6 ft (2 m) path:
  saturation flow 4,376 to 4,626 cyc./h. Used for: the level figure, compression at signals.
- Federal Highway Administration (1998). *Capacity Analysis of Pedestrian and Bicycle
  Facilities: Recommended Procedures for the "Bicycles" Chapter of the Highway Capacity
  Manual.* FHWA-RD-98-108.
  https://www.fhwa.dot.gov/publications/research/safety/pedbike/98108/chapter2.cfm and
  chapter3.cfm. "A "lane" for bicycles ... is considered to be approximately 1.0 m (3.3
  ft)"; lanes up to 1.8 m (6 ft) "will operate with two effective lanes"; "a saturation
  flow rate of 2,000 bicycles/h of green be used as an average value"; "The ideal
  saturation flow rate may be as high as 2,600 bicycles/h of green"; path speeds "a mean
  of 18 km/h (11.2 mi/h)". Used for: the level figure, utilisation, pace.
- Parkin, J. and Rotheram, J. (2010). "Design speeds and acceleration characteristics of
  bicycle traffic for use in planning, design and appraisal." *Transport Policy* 17(5),
  335-341. Read: https://uwe-repository.worktribe.com/OutputFile/987474. "on the flat, the
  mean speed of cyclists is 6.01 m/s (21.6 kph)"; "for every additional 1% of uphill
  gradient, the mean speed is reduced by 0.4002 m/s"; downhill "increased by 0.2379 m/s".
  Used for: the climb and descent factors.
- Attalla, S., Robertson, R. and Kodsi, S. (2015). "Cyclist's Choice of Speed, Radius and
  Lateral Acceleration While Negotiating a Curve: A Closed Course Pilot Study." *Accident
  Reconstruction Journal*, 19-21.
  https://jsheld.com/uploads/Cyclists-Choice-of-Speed-Radius-and-Lateral-Acceleration-While-Negotiating-a-Curve.pdf.
  42 riders, each riding alone. Speed in the turns 6.6 mph (10.6 km/h), radius 12.8 ft (3.9 m), lateral acceleration 0.23 g. Used for: pace
  at turns (a small pilot).
- National Association of City Transportation Officials. *Urban Street Design Guide*,
  "Lane Width."
  https://nacto.org/publication/urban-street-design-guide/street-design-elements/lane-width/.
  "Lane widths of 10 feet are appropriate in urban areas"; "Lanes greater than 11 feet
  should not be used"; "Parking lane widths of 7–9 feet are generally recommended." Used
  for: the lane, parking and wide-lane width rules (OWNER-DECISIONS 404, 407).
- National Cooperative Highway Research Program (2014). *Recommended Bicycle Lane Widths
  for Various Roadway Characteristics.* NCHRP Report 766. National Academies Press.
  https://doi.org/10.17226/22350 (read: the report PDF as NACTO hosts it,
  https://nacto.org/wp-content/uploads/Part-III-Section-2-Citation-19_-NCHRP-766-1.pdf).
  Summary, p. 3, design guidance item 5: "the open door zone width of parked vehicles
  extends approximately 11 ft from the curb", "assuming the 95th-percentile parked
  vehicle displacement and an open door width of 45 in". Summary, p. 2, design guidance
  item 3: "In most situations where a bicycle lane is adjacent to on-street parking, the
  suggested width for the parking lane is 8 ft". Used for: the door zone and
  parking width (OWNER-DECISIONS 404 (1), 407 (1) and (2)).

## Transit timetables (GTFS) and bike rules (TRANSIT-ASSIST)

The two transit ride types, Own Bike + 🚆🚌 and Bikeshare + 🚶🚆🚌, plan from each system's
published static GTFS timetable. The times are scheduled, and every plan says "about" and
"scheduled", except a Metro or Metrobus departure WMATA predicts on a plan for now, which says
"live" (WMATA's live data, below). Each plan names its sources under its steps; a station's or stop's card on the
map, and the road info panel's nearby station, name the timetables' credits under their times too (a Metro station's card says "Data: WMATA" with
its live values instead):

- Credit: WMATA GTFS (scheduled times). Shown with a plan that uses Metro or Metrobus.
- Credit: WMATA, wmata.com (typical service). Shown with a plan that uses Metro on its typical
  timetable (below).
- Credit: MDOT MTA GTFS (scheduled times). Shown with a plan that uses MARC, Light RailLink or
  Metro SubwayLink.
- Credit: VRE GTFS (scheduled times). Shown with a plan that uses VRE.
- Credit: each other system's operator GTFS (scheduled times), as systems.json `credit` names it
  (2026-12-18, below).
- Credit: Data: WMATA. Shown with every live value (v0.7.0, below): a Metro station card's next
  trains, an elevator out, a rail incident, and a plan's live lines.
- Credit: "Data: " and the agency, with a stop's live arrivals from its GTFS-realtime (v0.46.0,
  below).

### WMATA live data (v0.7.0; Metrobus and vehicle positions v0.9.0)

- **Data:** WMATA's developer API, <https://developer.wmata.com/>: `Rail.svc/json/jStations`
  (stations, codes and points; read once a day), `StationPrediction.svc/json/GetPrediction/All`
  (next trains), `Incidents.svc/json/Incidents` (rail incidents) and
  `Incidents.svc/json/ElevatorIncidents` (elevators and escalators out). From v0.9.0, for
  Metrobus: `NextBusService.svc/json/jPredictions?StopID=<7-digit stop id>` (a stop's next buses,
  by route and direction, each with its bus), `Bus.svc/json/jStops?Lat=&Lon=&Radius=` (the stops
  near a point, with WMATA's StopID and their routes) and `Bus.svc/json/jBusPositions?RouteID=`
  (a route's buses and their points); and for where Metro's next train is,
  `TrainPositions/TrainPositions?contentType=json` (each train's track circuit, line and
  direction) and `TrainPositions/StandardRoutes?contentType=json` (each line's circuits in order
  along each track, the station named at a station's circuits; read once a day).
- **The bus stop.** The installed timetable keeps no GTFS stop code: a bus stop there is a name and
  a point (`scripts/build_transit_schedule.py`), and carrying WMATA's 7-digit StopID would need
  the schedule file rebuilt. So the boarding stop is found by its point: `jStops` within 120 m,
  the nearest stop within 60 m that the step's route serves (WMATA's variants, "52v1", count as
  the timetable's "52"). Each point's answer is kept a day.
- **Terms:** WMATA Transit Data Terms of Use, <https://developer.wmata.com/license>. A developer
  key is required (`WMATA_API_KEY` on the server, the same key as the static GTFS fetch); it is
  sent only in WMATA's `api_key` header, never in a URL, a log line or a page (a URL whose query
  names a key is refused before it is sent; a log line names the path, never the query). Limits:
  10 calls a second, 50,000 a day. RouteMaker's calls, all only while someone is asking:
  - Metro's reading: at most three calls every 45 s (5,760 a day), shared by every worker.
  - Train positions: at most one call every 20 s (4,320 a day), shared by every worker, and only
    while a rider is waiting at a Metro boarding; the standard routes once a day.
  - Metrobus (next buses, stops, bus positions): every call counted deployment-wide in one row of
    `bikeshare_feed_cache` (key `wmata-budget`), at most 18 a minute (25,920 a day) and 4 a second;
    a call over that is not made, and nothing live is shown for it. A plan asks only for its
    chosen trip's bus steps, at most 4 stops, at once, and waits for them at most 1.5 s. Each
    stop's next buses are kept 40 s and each route's bus positions 20 s in each worker.
  - **Worst case:** about 36,000 calls a day and 9 a second (3 + 2 + 4), under WMATA's 50,000
    and 10, however many riders and workers. A rider waiting at a boarding asks the server
    every 25 s (Ride mode, GET /api/transit/next-vehicle), and stops when they board or leave.
- **Kept:** the latest reading only, one row of `bikeshare_feed_cache` (key `wmata`), replaced
  in place; no history. The train positions likewise (key `wmata-trains`); the call count's
  row holds this minute's and this second's counts only (key `wmata-budget`). Bus answers are
  kept in each worker's memory for under a minute (a stop's place, a day), never stored.
- **Shown:** each live time says "live", each timetable time "scheduled"; with no reading the
  timetable is shown alone. On a plan for now (within 2 minutes, a reading under 3 minutes old),
  a Metro step boards WMATA's next train its line and way that the rider reaches the station in
  time for, and on the chosen trip a Metrobus step its next bus (v0.10.0): the wait is to that
  train or bus and the step says "live"; the time on board stays the timetable's, since WMATA
  predicts arrivals at the boarding station only. A step with no such prediction keeps its
  timetable time. An elevator out where a rider takes their own bike is a warning
  ("Elevator out at X: carry your bike on the stairs."), never an avoidance; it costs the trip 2
  minutes in the ranking only. A Metrobus step adds its route's next buses its way, as a Metro
  step adds its trains: "Live: bus 52 in 4 min, 13 min." (the way: the stop's only one for the
  route, or where it sees both, the one whose compass word, "North to ...", is nearest the
  step's heading). While a rider waits at a Metro or Metrobus boarding in Ride mode, where the next
  one is: "Next Red Line train is at Dupont Circle, 2 stations away." (WMATA gives trains no map
  point: the train is placed by its circuit between the stations, and marked at the station or
  halfway between the two) or "Bus 52 is 0.8 mi away (1.3 km), 3 stops back." (the bus by its
  VehicleID from the next-bus answer; the stops back from the timetable's stop sequence, else the
  distance alone), with a mark on the map named in the same words. Every value: "Data: WMATA".
- Code: `src/core/wmata_live.py`, `src/core/transit_live.py`, `src/core/wmata_bus.py`,
  `src/core/wmata_trains.py`; fixtures shaped as WMATA documents the answers in
  `tests/data/wmata/`.

### Live arrivals on a stop's card: the agencies' GTFS-realtime (v0.46.0)

The owner, 2026-12-20: "When pressing the bus stop, look up the live data". When a station's or
bus stop's card opens, the server reads the TripUpdates feed of each system there that has one
(systems.json `live`; `src/core/live_arrivals.py`, `src/core/gtfs_rt.py`) and the card says the
next arrivals by line and way, "live", with the feed's credit; every other line keeps its
timetable times, "scheduled". Predictions are matched by GTFS stop id: the static GTFS each
system is built from (above) uses the same stop ids as its realtime feed for every feed checked
on 2026-12-20 (PRT, HRT, GRTC, Fairfax Connector, ART, Breeze, WATA, Anne Arundel, MMVTA, FACT,
IndiGO, CamTran, MCAT, MARC: all or nearly all stop ids matched). Each feed is read at most every
30 s for all the api's workers, only while a card is open; nothing about the stop asked for is kept or logged.
Found by the Mobility Database catalog (<https://mobilitydatabase.org>) and Transitland's atlas,
then each URL checked against the agency's own page where it has one.

Credit shown with the live times: "Data: " and the agency's name, as each `live.credit` says
(Fairfax Connector's adds "Visit fairfaxconnector.com for more information", as its static
credit does). Terms, per feed (none sets a fee for our use; none forbids showing arrivals in an
app; where no terms are published, the agency publishes the feed openly for apps):

- **Metrobus (WMATA):** `https://api.wmata.com/gtfs/bus-gtfsrt-tripupdates.pb`, key
  `WMATA_API_KEY` in the `api_key` header. WMATA Transit Data Terms of Use,
  <https://developer.wmata.com/license>. Metro's trains stay on WMATA's own predictions (above).
- **MARC (MDOT MTA):** `https://mdotmta-gtfs-rt.s3.amazonaws.com/MARC%20RT/marc-tu.pb`, no key.
  MDOT MTA developer resources, <https://www.mta.maryland.gov/developer-resources>.
- **MDOT MTA Light RailLink, Metro SubwayLink, LocalLink, Commuter Bus, and RTA Central
  Maryland (Swiftly):** `https://api.goswift.ly/real-time/mta-maryland-light-rail/gtfs-rt-trip-updates`,
  `https://api.goswift.ly/real-time/mta-maryland-metro/gtfs-rt-trip-updates`,
  `https://api.goswift.ly/real-time/mta-maryland/gtfs-rt-trip-updates`,
  `https://api.goswift.ly/real-time/mta-maryland-commuter-bus/gtfs-rt-trip-updates`,
  `https://api.goswift.ly/real-time/rtamaryland/gtfs-rt-trip-updates`; key `SWIFTLY_API_KEY`
  in the `Authorization` header. The terms Swiftly sent the owner with the key (noted 2026-12-29): the
  software is provided "as is" with no warranties, Swiftly is not liable for any damages from its
  use or its data, and it may revoke access at any time. Its approval also
  names its API License Agreement, <https://www.goswift.ly/api-license>, which bars charging for
  the data and, in section 6, asks for end-user terms. Ours are the Acknowledgements page's "Terms
  for Swiftly's live times" (sections 4, 12 and 13, from its September 22, 2025 text), linked
  from each card with these times (systems.json `rider_terms`); during a ride the card says so
  without the link.
- **VRE:** `https://gtfs.vre.org/containercdngtfsupload/TripUpdateFeed`, no key (VRE's own feed
  host, the same as its static GTFS). No published terms.
- **Fairfax Connector:** `https://www.fairfaxcounty.gov/gtfsrt/trips`, no key. Fairfax County.
- **ART (Arlington Transit):** `https://realtime.arlingtontransit.com/gtfsrt/trips`, no key.
  ART's developer tools page,
  <https://www.arlingtontransit.com/riding-art/rider-tools/tools-for-developers/>. Its trip ids
  differ from the static feed's; its stop ids match.
- **Hampton Roads Transit:** `https://gtfs.gohrt.com/gtfs-rt/TripUpdates.pb`, no key (HRT's own
  GTFS host).
- **Pittsburgh Regional Transit:** buses `https://truetime.rideprt.org/gtfsrt-bus/trips`, the T
  `https://truetime.rideprt.org/gtfsrt-train/trips`, no key. PRT's Developer License Agreement,
  linked from <https://rideprt.org/business-resources/web-developer-resources/>. The inclines
  have no feed.
- **Passio-hosted agencies** (their static GTFS is Passio's too): Frederick County TransIT
  `https://passio3.com/frederick/passioTransit/gtfs/realtime/tripUpdates`, Anne Arundel Transit
  `https://passio3.com/AnneC/passioTransit/gtfs/realtime/tripUpdates`, Towson Loop
  `https://passio3.com/towson/passioTransit/gtfs/realtime/tripUpdates`, Charm City Circulator
  `https://passio3.com/charmcity/passioTransit/gtfs/realtime/tripUpdates` (Baltimore's static
  GTFS has Passio's stop ids), Harford Transit LINK
  `https://passio3.com/harford/passioTransit/gtfs/realtime/tripUpdates`, Calvert Transit
  `https://passio3.com/calvertmd/passioTransit/gtfs/realtime/tripUpdates`, HDPT
  `https://passio3.com/harrisonburg/passioTransit/gtfs/realtime/tripUpdates`; no key, no
  published terms.
- **Availtec InfoPoint agencies** (static GTFS from the same InfoPoint host): BCTA
  `https://bcta.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, BTA
  `https://butlerivl.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, NCATA
  `https://ncata.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, Westmoreland
  Transit `https://wcta.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, MMVTA
  `https://mmvta.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, Freedom Transit
  `https://freedom.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, FACT
  `https://fact.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, IndiGO
  `https://indigobus.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, CamTran
  `https://live.camtranbus.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`, MCAT
  `https://realtimemcat.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`; no key, no
  published terms.
- **WATA:** `https://gtfsrt.wata.cadavl.com/ProfilGtfsRt2_0RSProducer-WATA/TripUpdate.pb`, no
  key (the same CAD/AVL vendor as its static GTFS).
- **Collier Area Transit:** `https://gtfsrt.cat.cadavl.com/ProfilGtfsRt2_0RSProducer-CAT/TripUpdate.pb`,
  no key, port 443 (the vendor's current host pattern, as for WATA; the old
  `cat.cadavl.com:4435` and `:4431` no longer resolve, December 2026). Checked 2026-12-22: it answers
  with a current feed whose trip ids all match `gtfs.cat.cadavl.com`'s `GTFS_CAT.zip`, which carries
  the same routes as the Mobility Database's copy of CAT's feed (mdb-2259).
- **Breeze (Sarasota County):** `https://breezerider.tripsparkhost.com/gtfs/Realtime/GTFS_TripUpdates.pb`,
  no key (the same TripSpark host as its static GTFS).

**New York's buses** (v0.56.0; once `new-york-city` is on the map). The MTA's terms, as NJ TRANSIT's, ask
an app to say so when its data may be more than a minute old, so each credit ends "may not be real time".

- **MTA buses (BusTime):** one feed for all six bus systems (five boroughs and MTA Bus), fetched
  once for all; a trip is shown for the system whose GTFS has its route id (to check against each
  system's static GTFS). Key `MTA_BUS_API_KEY`, free from <https://register.developer.obanyc.com/>.
  The MTA documents the key only as an address parameter, so this one feed sends it there
  (`key_param`), over HTTPS; it is still never logged, shown or kept with the address. Terms,
  <https://www.mta.info/developers/terms-and-conditions>: riders are served from our server, never
  the MTA's; no claim that the data is accurate, complete or timely; no logos or maps without a
  license.

**NJ TRANSIT, with the owner's account** (v0.54.0; the account was approved 2026-12-28).

- Two services, rail (the trains and the Atlantic City Line share its one feed) and
  bus, each asked by POST with a daily token (`core.njt_token`; a login to
  `https://raildata.njtransit.com/api/GTFSRT/getToken` or
  `https://pcsdata.njtransit.com/api/GTFSG2/authenticateUser`), then
  `https://raildata.njtransit.com/api/GTFSRT/getTripUpdates` or
  `https://pcsdata.njtransit.com/api/GTFSG2/getTripUpdates`. One free account serves both:
  `NJTRANSIT_USERNAME` and `NJTRANSIT_PASSWORD`, from <https://developer.njtransit.com/registration>.
- Limits: 10 rail logins a day (we send at most 8 to each service in any 24 hours) and commonly 40,000
  data calls a day (each feed every 30 s in six workers is at most 17,280, both 34,560).
- Terms, <https://developer.njtransit.com/terms/>: riders are served from our server, never NJ
  TRANSIT's; not to be relied on for commercial purposes; never implied accurate, complete or
  licensed by NJ TRANSIT.
- Checked on the beta, 2026-12-28 at 2:53 pm: one account logs in to both, and each answers
  `Authenticated` and `UserToken`.
  - **Rail:** 61 trips, 49 KB. Every stop and route id is the timetable's. No light rail is in it, so
    the River LINE's times stay scheduled.
  - **Bus:** 1,458 trips, 4.3 MB in 0.7 s (we stop at 8 MB or 3 s). It goes by the numbers riders see,
    the file's `stop_code` and `route_short_name`, not its ids: 31 of 31 stops and 40 of 40 routes
    sampled. The same numbers are other stops' ids, so systems.json says `public_ids`, the timetable is
    built with them, and one built before that shows no live bus times.
- Its rail route ids are 1 to 17 in the order of the lines' codes, so a line added or left out may
  renumber the rest before a new timetable is saved: a trip whose route id names a line that serves
  neither the card's stop nor half the trip's later stops keeps the timetable's times
  (`core.live_arrivals.ROUTE_FITS`).

No feed found (scheduled times only): Ride On (realtime only through its own app and a
third-party aggregator), DASH (its feed is given out by request:
<https://www.dashbus.com/tracker-data>), CUE, Loudoun County Transit, OmniRide, Annapolis
Transit, Carroll Transit, VanGO, STS, Washington County Transit, Allegany County Transit,
PanTran, FXBGO, WinTran, VRT, PAT, FAB, Mountain Line, LeeTran, the PRT inclines. Found but
not used: GRTC (`http://grtcbustracker.com/gtfsrt/trips`, plain HTTP only) and CAT
Charlottesville (`https://s3.amazonaws.com/etatransit.gtfs/catpublic.etaspot.net/trip_updates.pb`,
a vendor's bucket whose stop ids could not be checked against the city's static GTFS).

**SEPTA** (v0.53.0; shown once `pennsylvania-south-jersey` is on the map), credit "Data: SEPTA":

- **The M, the trolleys and the buses** (GTFS-realtime, no key):
  `https://www3.septa.org/gtfsrt/septa-pa-us/Trip/rtTripUpdates.pb`. Read 2026-12-27 at 3 am: every
  stop id of its 647 buses and 9 trolleys is the timetable's; no M train was running (2026-12-24: 45
  of 45). The L and the B are not in it, so their times are scheduled.
- **Regional Rail** (`live.kind` `septa-rail`, `src/core/live_readers.py`; checked 2026-12-24):
  `https://www3.septa.org/api/Arrivals/index.php?station=NAME&results=N`, no key; the station's
  name is sent to SEPTA. What its answers mean is in `core/live_readers.py`. Terms,
  <https://www3.septa.org/developer/>: a "non-exclusive, limited and revocable right to use,
  reproduce and redistribute the Trip Planning Data", no commercial use of SEPTA's trademarks;
  written for the timetable, with the live answers not named.

**PATH and the subway** (`src/core/live_readers.py`, `live.kind` and `live.urls`). Checked against the real
feeds and timetables on 2026-12-24:

- **PATH** (`kind` `path`): `https://www.panynj.gov/bin/portauthority/ridepath.json`. What PATH's
  own site reads; undocumented, and no terms found for it or the timetable. Used by no system yet: ask first.
  Credit "Data: PATH".
- **New York City Subway and Staten Island Railway (MTA)** (GTFS-realtime, no key): the subway's
  `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs` as `url`, and the same
  address ending `-ace`, `-bdfm`, `-g`, `-jz`, `-l` and `-nqrw` as `urls`; the railway's `-si`. Its
  extension (<https://api.mta.info/nyct-subway.proto.txt>, `is_assigned`) says which trips have a
  train; the others are not shown live, and a line with one before its live times keeps its
  timetable row. Terms, <https://www.mta.info/developers/terms-and-conditions>: serve riders from
  our own server, never imply the times are accurate, complete or timely, no MTA logos, maps or
  symbols without a license, and tell riders when the data is more than a minute old. Both
  say "Data: MTA, may not be real time".

### SEPTA (v0.53.0; shown once `pennsylvania-south-jersey` is on the map)

Six systems from two zips SEPTA posts for apps, <https://www3.septa.org/developer/> (terms above):
`https://www3.septa.org/developer/google_bus.zip` (the L, B and M, the trolleys and the buses) and
`https://www3.septa.org/developer/google_rail.zip` (Regional Rail, all 13 lines, Cynwyd's few
weekday trains included). They run 2026-12-20 to 2027-02-20. Never committed.

- **Bikes**, <https://wwww.septa.org/bikes/> (read 2026-12-27; SEPTA's own address has four w's):
  - The L: none weekdays 6 to 9 am and 3 to 6 pm. The B and M: up to two a car at any time, on the
    M at the back.
  - Regional Rail: none weekdays on trains reaching Center City 6 to 9:30 am or leaving it 4 to
    6:30 pm. Center City is five stations: Penn Medicine, 30th Street, Suburban, Jefferson and
    Temple University. Neither ban holds on six holidays.
  - Buses: the front rack, no motorized bikes.
  - Trolleys: none. The page says so of the subway-surface lines (the T); for the G and D it is
    the timetable's `bikes_allowed` and SEPTA's "Trolleys cannot accommodate bikes",
    <https://wwww.septa.org/news/bike-and-septa-to-work/>.
  - A barred train is offered with the bike parked at the station, flagged, never left out.
- **Colors.** The L, B, M and trolleys: the feed's own. Regional Rail: the feed and SEPTA's 2026 map
  give all 13 lines one slate, so each has its color from SEPTA's own 2019 timetable
  (<https://github.com/septadev/GTFS/releases/tag/v201909080>; Media/Elwyn's is Media/Wawa's now).
- **Stop names** leave out SEPTA's code for the side of the corner ("- MBNS", "- 2 FS").
- **Size** (measured 2026-12-27, cloud machine): the six builds took 21 s of processor time and 182 MB
  at the most (the buses), of 512 MB allowed; 13,354 stops.

### Added 2026-12-27: the rest of today's map, Pennsylvania and South Jersey (v0.53.0)

The owner, 2026-12-27: "Generally, add every transit system and bikeshare with the map." So every
public fixed-route system with a loadable timetable goes in, however few its trips: the "at least
hourly" bar for rail, above, no longer keeps a line out. Still left out: a system that needs a
reservation or packed bikes, one for members only, one whose timetable has ended or is about to with
no newer one posted, and one that needs a login or whose terms are not settled. Each feed was
fetched and built on 2026-12-27; the bike pages were read 2026-12-24. As above, the feeds' terms were not read one by
one; no host's robots.txt bars the addresses added (read 2026-12-27). "Unclear": no rule was found on the
agency's own pages, or they refused the cloud (GoPGC, TTA, New River Transit and GET).

**On today's map** (37):

| System | Feed | Bikes, from |
| --- | --- | --- |
| GLTC (Greater Lynchburg Transit Company) | `https://gtfs.gltc.cadavl.com/GLTC/GTFS/GTFS_GLTC.zip` | Yes: <https://gltconline.com/bikes-on-buses/>. Use the front bike rack. |
| Valley Metro (Greater Roanoke Transit Company) | `https://vmgoapp.com/gtfs` | Yes: <https://www.valleymetro.com/rider-resources>. Use the front bike rack. |
| Blacksburg Transit (Town of Blacksburg) | `https://www.bt4uclassic.org/gtfs/google_transit.zip` | Yes: <https://ridebt.org/bikes-scooters-buses>. Use the front bike rack; no e-bikes. |
| Radford Transit (City of Radford) | `https://passio3.com/radford/passioTransit/gtfs/google_transit.zip` | Yes: <https://radfordtransit.com/how-to-ride/bikes-on-buses/>. Use the front bike rack. |
| BRITE (Central Shenandoah Planning District Commission) | `https://data.trilliumtransit.com/gtfs/brite-va-us/brite-va-us.zip` | Yes: <https://www.britebus.org/safety-rider-tips/>. Use the front bike rack. |
| Suffolk Transit (City of Suffolk) | `https://www.suffolkva.us/DocumentCenter/View/5568/Suffolk-Transit-GTFS` | Yes: <https://www.suffolkva.us/1780/Bike-Rack-Instructions>. Use the front bike rack. |
| Danville Transit (City of Danville) | `https://data.trilliumtransit.com/gtfs/danville-va-us/danville-va-us.zip` | Unclear: <https://www.danvilleva.gov/508/Mass-Transit>. |
| Bristol Virginia Transit (City of Bristol, Virginia) | `https://data.trilliumtransit.com/gtfs/bristol-va-us/bristol-va-us.zip` | Unclear: <https://www.bristolva.gov/196/Transit>. |
| Mountain Lynx (District Three Governmental Cooperative) | `https://data.trilliumtransit.com/gtfs/districtthree-va-us/districtthree-va-us.zip` | Unclear: <https://district-three.org/index.php/public-transit/>. |
| Pulaski Area Transit (New River Valley Senior Services) | `https://data.trilliumtransit.com/gtfs/pulaski-va-us/pulaski-va-us.zip` | Unclear: <https://www.pulaskitransit.org/>. |
| Four County Transit (Appalachian Agency for Senior Citizens) | `https://data.trilliumtransit.com/gtfs/fourcounty-va-us/fourcounty-va-us.zip` | Unclear: <https://www.fourcountytransit.org/>. |
| Graham Transit (Town of Bluefield, Virginia) | `https://data.trilliumtransit.com/gtfs/grahamtransit-va-us/grahamtransit-va-us.zip` | Unclear: <https://www.bluefieldva.org/our_services/transportation.php>. |
| RADAR (Unified Human Services Transportation Systems) | `https://data.trilliumtransit.com/gtfs/radar-va-us/radar-va-us.zip` | Unclear: <https://radartransit.org/>. |
| ACTS (Town of Altavista) | `https://data.trilliumtransit.com/gtfs/altavista-va-us/altavista-va-us.zip` | Unclear: <https://www.altavistava.gov/government/town_departments/transportation/index.php>. |
| Blackstone Area Bus (Town of Blackstone) | `https://data.trilliumtransit.com/gtfs/blackstone-va-us/blackstone-va-us.zip` | Unclear: <https://www.blackstonebus.com/>. |
| GET (Greensville County) | `https://data.trilliumtransit.com/gtfs/get-va-us/get-va-us.zip` | Unclear: <https://www.greensvillecountyva.gov/index.php/departments/transportation>. |
| Bay Transit (Bay Aging) | `https://data.trilliumtransit.com/gtfs/baytransit-va-us/baytransit-va-us.zip` | Unclear: <https://baytransit.org/>. |
| STAR Transit (Accomack-Northampton Transportation District Commission) | `https://data.trilliumtransit.com/gtfs/startransit-va-us/startransit-va-us.zip` | Yes: <https://mystartransit.org/services/>. Outside rack; ask the driver before using it. |
| Tide Light Rail (Hampton Roads Transit) | `https://gtfs.gohrt.com/gtfs/google_transit.zip` | Yes: <https://gohrt.com/2026/04/pedal-to-a-healthier-you-during-hampton-roads-bike-month-in-may/>. Walk your bike on; use the storage racks. |
| KRT (Kanawha Valley Regional Transportation Authority) | `https://gtfs.krt.cadavl.com/KRT/GTFS/GTFS_KRT.zip` | Unclear: <https://rideonkrt.com/>. |
| TTA (Tri-State Transit Authority) | `https://tta-wv.com/tta-gtfs.zip` | Unclear: <https://www.tta-wv.com/>. |
| Easy Rider (Mid-Ohio Valley Transit Authority) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/13612/MOVTA.zip` | Yes: <https://easyriderbus.com/bicycle-guide/>. Use the front bike rack. |
| PVTA (Potomac Valley Transit Authority) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/12017/feed.zip` | Unclear: <https://www.potomacvalleytransit.org/>. |
| New River Transit (New River Transit Authority) | `https://passio3.com/beckley/passioTransit/gtfs/google_transit.zip` | Unclear: <https://newrivertransitauthority.org/>. |
| Bluefield Area Transit (City of Bluefield, West Virginia) | `https://irp.cdn-website.com/5879227c/files/uploaded/GTFS.zip` | Unclear: <https://ridethebatbus.com/>. |
| CENTRA (Central West Virginia Transit Authority) | `https://centrabus.com/centra_google_transit.zip` | Unclear: <https://centrabus.com/>. |
| FMCTA (Fairmont-Marion County Transit Authority) | `https://fmcta.com/gtfs/google_transit.zip` | Unclear: <https://fmcta.com/>. |
| Country Roads Transit (Randolph County Senior Center) | `https://countryroadstransit.com/wp-content/uploads/feedCRT.zip` | Unclear: <https://countryroadstransit.com/>. |
| Here & There Transit (Barbour County Senior Center) | `https://hereandtheretransit.com/GTFS/HereThereGTFS.zip` | Unclear: <https://hereandtheretransit.com/>. |
| Tri River Transit (Tri River Transit Authority) | `https://passio3.com/tririver/passioTransit/gtfs/google_transit.zip` | Unclear: <https://tririver.org/>. |
| Harpers Ferry park shuttle (National Park Service) | `https://passio3.com/harpersferry/passioTransit/gtfs/google_transit.zip` | Yes: <https://www.nps.gov/hafe/planyourvisit/gettingaround.htm>. Limited room for bikes; ask the driver. |
| GoPGC (formerly TheBus; Prince George's County) | `https://gtfs.remix.com/prince_georges_county_md_us.zip` | Unclear: <https://www.princegeorgescountymd.gov/departments-offices/public-works-transportation/metro-and-transportation/prince-georges-countys-gopgc>. |
| Cecil Transit (Cecil County) | `https://passio3.com/cecil/passioTransit/gtfs/google_transit.zip` | Unclear: <https://www.cecilcountymd.gov/>. |
| Shore Transit (Tri-County Council for the Lower Eastern Shore) | `https://myride.shoretransit.org/gtfs/google_transit.zip` | None: <https://shoretransit.org/wp-content/uploads/2026/09/432-eff-982026_PrintView.pdf>. No bikes. |
| Delmarva Community Transit (Delmarva Community Services) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/13663/dcsdct_gtfs.zip` | Unclear: <https://www.mustbus.org/home>. |
| DART First State (Delaware Transit Corporation) | `https://dartfirststate.com/RiderInfo/Routes/gtfs_data/dartfirststate_de_us.zip` | Yes: <https://dartfirststate.com/Programs/Bike/index.shtml>. Use the front bike rack; no e-bikes. |
| TACT (Mid-County Transit Authority (Town and Country Transit)) | `https://tact.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.tactbus.com/faq>. Use the front bike rack. |

**Once `pennsylvania-south-jersey` is served** (14, SEPTA's six above and NJ TRANSIT's four below):

| System | Feed | Bikes, from |
| --- | --- | --- |
| PATCO (Port Authority Transit Corporation (DRPA)) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/13562/PATCO_GTFS.zip` | Yes: <https://www.ridepatco.org/travel/bicycles.html>. Bike area only, turned away when full; no cargo bikes. |
| ChescoBus (TMACC) | `https://www.modeshift.app/api/v1/0045359e-7cae-4a10-b680-cafe365c6554/transport/gtfs/gtfs.zip` | Yes: <https://tmacc.org/wp-content/uploads/2025/05/SCCOOT_Schedule_0425.pdf>. Use the front bike rack. |
| PART (Borough of Pottstown) | `https://part.rideralerts.com/InfoPoint/gtfs-zip.ashx` | Yes: <https://pottstownarearapidtransit.com/downloads/PART_BikeRidePolicy.pdf>. Use the front bike rack; no motorized bikes. |
| BARTA (South Central Transit Authority) | `https://busfinder.bartabus.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.bartabus.com/service-information/bike-rack-information>. Use the front bike rack; no motorized bikes. |
| Red Rose Transit (South Central Transit Authority) | `https://busfinder.redrosetransit.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.redrosetransit.com/service-information/bike-rack-information>. Use the front bike rack. |
| Lebanon Transit (County of Lebanon Transit Authority) | `https://realtime.lebanontransit.org/InfoPoint/GTFS-Zip.ashx` | Yes: <https://lebanontransit.org/resources/faqs/>. Use the front bike rack. |
| rabbittransit (Susquehanna Regional Transportation Authority) | `https://realtime.rabbittransit.org/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.rabbittransit.org/how-to-ride/bikes-strollers/>. Use the front bike rack. |
| rabbittransit Capital Region (Susquehanna Regional Transportation Authority) | `https://cat.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.rabbittransit.org/how-to-ride/bikes-strollers/>. Use the front bike rack. |
| LATS (Lower Anthracite Transit System (Borough of Mount Carmel)) | `https://lats.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://www.loweranthracitetransit.com/>. |
| Amtran (Altoona Metro Transit) | `https://amtran.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://amtran.org/bicycle-policy>. Use the front bike rack. |
| ATA (Area Transportation Authority of North Central PA) | `https://rideata.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://www.rideata.com/>. |
| SVSS (Mercer County Regional Council of Governments) | `https://svss.availtec.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://mcrcog.com/index.php/site/svss>. |
| CATA (Crawford Area Transportation Authority) | `https://catabus.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://www.catabus.org/>. |
| The e (Erie Metropolitan Transit Authority) | `https://emta.availtec.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://ride-the-e.com/programs/bike/>. Use the front bike rack. |

- **Colors.** All from the feeds.
- **Holidays.** Six feeds run service on holidays the agency's own page says it does not (Valley Metro, RADAR,
  Tri River Transit, Radford Transit, LATS and BARTA): `no_service` names them. Good Friday (RADAR), Easter
  (LATS) and Tri River's other days can't be named there. Suffolk Transit, Cecil Transit and ChescoBus also list New Year's Day
  service; no page of theirs that says otherwise was found.
- **Dates that run out.** When read, BARTA's timetable ran to 2027-01-02 and rabbittransit Capital Region's to 2026-12-31; both addresses serve whatever is current. GoPGC's, dated
  2026-11-13, runs to 2027-12-31.
- **KRT's route 99** is the Holly Jolly Brawley Trolley, a holiday special its file still runs in
  January: `skip_routes` leaves it out.
- **Live times** (GTFS-realtime, no key, no published terms). Asked at 3:16 am on 2026-12-27, all answered
  but only New River Transit had a bus running (its 9 stop ids and 2 trip ids are the
  timetable's); the others' stop ids all matched on 2026-12-24. HRT's feed, above, has the Tide too.
  - GLTC: `https://gtfsrt.gltc.cadavl.com/ProfilGtfsRt2_0RSProducer-GLTC/TripUpdate.pb`
  - Valley Metro: `https://vmgoapp.com/gtfs-rt/tripupdates`
  - Radford Transit: `https://passio3.com/radford/passioTransit/gtfs/realtime/tripUpdates`
  - Tide Light Rail: `https://gtfs.gohrt.com/gtfs-rt/TripUpdates.pb`
  - KRT: `https://gtfsrt.krt.cadavl.com/ProfilGtfsRt2_0RSProducer-KRT/TripUpdate.pb`
  - New River Transit: `https://passio3.com/beckley/passioTransit/gtfs/realtime/tripUpdates`
  - Harpers Ferry park shuttle: `https://passio3.com/harpersferry/passioTransit/gtfs/realtime/tripUpdates`
  - Cecil Transit: `https://passio3.com/cecil/passioTransit/gtfs/realtime/tripUpdates`
  - Shore Transit: `https://myride.shoretransit.org/gtfs/GTFS_TripUpdates.pb`
  - TACT: `https://tact.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - PART: `https://part.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - BARTA: `https://busfinder.bartabus.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - Red Rose Transit: `https://busfinder.redrosetransit.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - Lebanon Transit: `https://realtime.lebanontransit.org/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - rabbittransit: `https://realtime.rabbittransit.org/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - rabbittransit Capital Region: `https://cat.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - LATS: `https://lats.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - Amtran: `https://amtran.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - ATA: `https://rideata.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - SVSS: `https://svss.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - CATA: `https://catabus.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - The e: `https://emta.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate` (once its area is on the map)
  - Left off: BRITE and Tri River Transit answered with no trips both days, so their ids are
    unchecked; GoPGC and DART First State need a Swiftly key.
- **NJ TRANSIT, from files saved by hand** (four systems, once `pennsylvania-south-jersey` is served).
  The owner, 2026-12-27, with the developer account still pending: "Can you at least get the schedule
  and stops?" Live times came with the account, in v0.54.0 (above), but not for the River LINE.
  - **Feeds.** `rail_data.zip` (the trains, the Atlantic City Line and the River LINE; the Hudson-Bergen
    and Newark light rail wait for New York's area) and `bus_data.zip`, under
    `https://content.njtransit.com/sites/default/files/developers-resources/`. That host's robots.txt
    disallows everything, so no code fetches from it: the owner saves the files in a browser
    (docs/OPERATIONS.md, "Files saved by hand"). They are never committed.
  - **Terms**, <https://developer.njtransit.com/terms/>, read 2026-12-27. The data feeds are "available for
    public use"; NJ TRANSIT "makes this Data Feed available to App developers who agree to the provisions
    of this access agreement", which authorizes hosting the data on our own server and giving it to
    riders from there. The terms do not say whether the files may be used before an account is approved.
  - **How we meet them.** Riders are served from our server, never NJ TRANSIT's. The credit says
    "Timetable obtained from NJ TRANSIT; may not be real time", the wording asked for data more than a
    minute old; nothing says it is accurate, complete, timely or licensed. No logo is used.
  - **Not settled.** Developers "must use the Data as-is", though an app may use "some but not all": we
    keep part of each file, take the usual run time between stops, and write stop names in
    ordinary capitals, less a "#" at the end. The credit is on a planned trip and beside live times, not on a stop's card that says "scheduled".
  - **Bikes**, <https://www.njtransit.com/bikes>. Trains: none weekdays into Hoboken, New York or Newark 6-10
    am or out of them 4-7 pm, on ten holidays and two holy days' eves, and into New York 9 am-noon and
    out 5-8 pm on weekends on three lines. Atlantic City Line: any train. River LINE: none weekdays
    6-9:30 am or 4-7 pm but on holidays, which the page does not name (we take six). Buses: the front rack or
    luggage bay; no rack into New York City.
- **Left out: the county shuttles NJ TRANSIT hosts** (SJTA, Atlantic County, Gloucester's Commodore,
  BurLINK). They were built and work; their files are on the same host, and wait for the account
  or for the owner to save them too.
- **Left out: Ocean City's Beach Bus.** Its file is under a folder the town's robots.txt disallows, and no
  page was found that publishes the link. Ask the town.
- **Left out, by name and why:** a list of all 528 systems found from Virginia to Maine, with why, is kept with
  the owner's project files. On today's map: HRT's ferry (the app's shared words for a first ferry are not
  written; docs/OPERATIONS.md, "Ferries"); Amtrak, FlixBus, Greyhound and the Virginia Breeze
  (a bike is reserved or packed); Shuttle-UM (its page says some routes need a university ID, and which could not
  be read); Jaunt CONNECT, OVRTA (Wheeling), Queen Anne's County Ride and Mountain Transit Authority
  (Summersville), whose files end between 2026-12-31 and 2027-01-10;
  Chincoteague's Pony Express and the Yorktown Trolley, whose files run their summer and event service every day of
  the year; Weirton Transit and the
  Buckwheat Express, whose files have ended; and WVU's PRT, whose site refuses the cloud.
- **Size** (measured 2026-12-27, a cloud machine, without WMATA's): 88 of the 93 systems of today's map
  fetched and built in 78 s and stored in 2.1 MB; before these it was 51 of 56, 72 s and 1.7 MB. With
  Pennsylvania and South Jersey, 107 of 113 in 79 s (67 s of processor time, 200 MB at the most in one
  process) and 3.2 MB; 66,385 stops.

### Added 2026-12-31: the rest of Pennsylvania, New York, North Jersey and New England (v0.56.0)

The owner, 2026-12-31: "Has bikeshare and transit been built for these new areas? If not, do so." The rules for
what goes in are those of 2026-12-27, above. Each system waits for its `area`. Every feed was fetched and built on
2026-12-31, and each train's and ferry's bike page was read then; "Unclear" as above.

**Northern Pennsylvania** (`northern-pennsylvania`, 11):

| System | Feed | Bikes, from |
| --- | --- | --- |
| LANTA (Lehigh and Northampton Transportation Authority) | `https://realtimelanta.availtec.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://lantabus.com/how-to-ride/>. Use the front bike rack. |
| Carbon Transit (Lehigh and Northampton Transportation Authority) | `https://realtimelanta.availtec.com/InfoPoint/GTFS-Zip.ashx` | No: <https://www.carbontransit.com/>. No bikes. |
| CATA (State College) (Centre Area Transportation Authority) | `https://realtime.catabus.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://catabus.com/about/policies/bike-policy/>. Use the front bike rack. |
| River Valley Transit (River Valley Transit Authority) | `https://my.ridervt.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://ridervt.com/additional-information/bring-your-bike/>. Use the front bike rack; no e-bikes. |
| BeST Transit (Endless Mountains Transportation Authority) | `https://best.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.gobesttransit.com/>. Use the front bike rack; none inside. |
| COLTS (County of Lackawanna Transit System) | `https://coltsivl.availtec.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://coltsbus.com/bike-racks-2/>. Front bike rack; none on routes 11, 44, 71, 72, 80. |
| LCTA (Luzerne County Transportation Authority) | `https://realtimelctabus.availtec.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://lctabus.com/>. |
| Hazleton Public Transit (City of Hazleton) | `https://realtimehpts.availtec.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://www.hazletoncity.org/>. |
| Pocono Pony (Monroe County Transportation Authority) | `https://ponytracker.availtec.com/InfoPoint/GTFS-Zip.ashx` | Yes: <https://www.gomcta.com/fixedRouteAbout.php>. Use the front bike rack. |
| STS (Schuylkill) (Schuylkill Transportation System) | `https://sts.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://www.go-sts.com/>. |
| TAWC (Transit Authority of Warren County) | `https://tawc.rideralerts.com/InfoPoint/GTFS-Zip.ashx` | Unclear: <https://tawcbus.com/>. |

**New York City, Long Island and North Jersey** (`new-york-city`, 44):

| System | Feed | Bikes, from |
| --- | --- | --- |
| New York City Subway (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip` | Yes: <https://www.mta.info/guides/bikes>. Any time, at either end of a car; avoid rush hour. |
| PATH (Port Authority Trans-Hudson (Port Authority of New York and New Jersey)) | `https://www.panynj.gov/content/dam/path/gtfs/PATH_GTFS.zip` | Yes: <https://www.panynj.gov/path/en/rider-info.html>. None weekdays 6:30-9:30 am, 3:30-6:30 pm; never the first car. |
| Staten Island Railway (MTA) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip` | Yes: <https://www.mta.info/guides/bikes>. None weekdays to St George 6-9 am, to Tottenville 4-7 pm. |
| Long Island Rail Road (MTA Long Island Rail Road) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfslirr.zip` | Yes: <https://www.mta.info/guides/bikes/bike-regulations-lirr>. None weekdays to NYC 6-10 am, 3-8 pm from it; holidays, summer. |
| Metro-North Railroad (MTA Metro-North Railroad) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfsmnr.zip` | Yes: <https://www.mta.info/guides/bikes/bike-regulations-mnr>. None weekdays to NYC 6-10 am, from it 4-8 pm; some holidays. |
| Hudson-Bergen Light Rail (NJ TRANSIT) | by hand (below) | Yes: <https://www.njtransit.com/bikes>. None weekdays 6-9:30 am or 4-7 pm, but on holidays. |
| Newark Light Rail (NJ TRANSIT) | by hand (below) | Yes: <https://www.njtransit.com/bikes>. None weekdays 6-9:30 am or 4-7 pm, but on holidays. |
| AirTrain JFK (Port Authority of New York and New Jersey) | `https://s3.amazonaws.com/datatools-511ny/public/AirTrain_JFK.zip` | Yes: <https://www.jfkairport.com/transportation/airtrain>. Any time, 4 bikes a car; no biking on terminal roads. |
| Roosevelt Island Tram (Roosevelt Island Operating Corporation) | `https://data.trilliumtransit.com/gtfs/rooseveltisland-ny-us/rooseveltisland-ny-us.zip` | Yes: <https://www.rioc.ny.gov/community/transportation/tram>. Bikes ride in the cabin. |
| NYC Ferry | `https://nycferry.connexionz.net/rtt/public/utility/gtfs.aspx` | Yes: <https://www.ferry.nyc/about/faq/>. Kept on the bow, about 8 to 10 a boat. |
| Staten Island Ferry (New York City Department of Transportation) | `https://www.nyc.gov/html/dot/downloads/misc/siferry-gtfs.zip` | Yes: <https://siferry.com/faqs-trip-tips/>. Walk it aboard on the lower level. |
| NY Waterway | `https://nywaterway.connexionz.net/rtt/public/resource/gtfs.zip` | Yes: <https://nywaterway.com/CompanyPolicies.aspx>. Free, e-bikes too; no gas mopeds. |
| Seastreak | `https://seastreak.com/api/transit/google_transit.zip` | Yes: <https://seastreak.com/what-to-know/faq/onboard/>. For a fee, stored outside; say so when booking. |
| Haverstraw-Ossining Ferry (NY Waterway for MTA Metro-North) | `https://nywaterway.connexionz.net/rtt/public/resource/gtfs.zip` | Yes: <https://www.mta.info/agency/metro-north-railroad/connecting-services/haverstraw-ossining>. At most 10 bikes a trip; groups should reserve. |
| MTA Bronx buses (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_bx.zip` | No: <https://www.mta.info/guides/bikes>. Folding bikes only. |
| MTA Brooklyn buses (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_b.zip` | No: <https://www.mta.info/guides/bikes>. Folding bikes only, and none on express buses. |
| MTA Manhattan buses (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_m.zip` | Yes: <https://www.mta.info/guides/bikes>. Only the M60-SBS has racks; else folding bikes only. |
| MTA Queens buses (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_q.zip` | Yes: <https://www.mta.info/guides/bikes>. Only the Q44-SBS has racks; else folding bikes only. |
| MTA Staten Island buses (MTA New York City Transit) | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_si.zip` | Yes: <https://www.mta.info/guides/bikes>. Only the S53, S79-SBS and S93 have racks. |
| MTA Bus Company | `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_busco.zip` | Yes: <https://www.mta.info/guides/bikes>. Only the Bx23 and Q50 have racks; else folding bikes only. |
| Roosevelt Island Red Bus (Roosevelt Island Operating Corporation) | `https://data.trilliumtransit.com/gtfs/rooseveltisland-ny-us/rooseveltisland-ny-us.zip` | Unclear: <https://www.rioc.ny.gov/community/transportation/bus>. |
| Downtown Connection (Alliance for Downtown New York) | `https://passio3.com/downtownny/passioTransit/gtfs/google_transit.zip` | Unclear: <https://downtownny.com/about-us/services/downtown-connection-bus/>. |
| NICE Bus (Nassau Inter-County Express) | by hand (below) | Yes: <https://www.nicebus.com/service/start>. Racks only on some n6 and n88X buses; none inside. |
| Suffolk County Transit | `https://tracksctbus.org/gtfs` | Unclear: <https://www.suffolkcountyny.gov/>. |
| HART (Town of Huntington) | `https://s3.amazonaws.com/datatools-511ny/public/HART_Huntington_Area_Rapid_Transit.zip` | Unclear: <https://www.huntingtonny.gov/HART>. |
| Long Beach Bus (City of Long Beach) | `https://s3.amazonaws.com/datatools-511ny/public/City_of_Long_Beach.zip` | Unclear: <https://www.longbeachny.gov/>. |
| Glen Cove Loop Bus (City of Glen Cove) | `https://s3.amazonaws.com/datatools-511ny/public/City_Of_Glen_Cove.zip` | Unclear: <https://glencoveny.gov/>. |
| ShortLine (Coach USA) | `https://api.prod.coachusa.com/gtfs` | No: <https://help.coachusa.com/portal/en/kb/articles/baggage>. No bikes. |
| Rockland Coaches (Coach USA) | `https://api.prod.coachusa.com/gtfs` | No: <https://help.coachusa.com/portal/en/kb/articles/baggage>. No bikes. |
| Orange Westchester Link (Coach USA) | `https://api.prod.coachusa.com/gtfs` | No: <https://help.coachusa.com/portal/en/kb/articles/baggage>. No bikes. |
| Community Coach (Coach USA) | `https://api.prod.coachusa.com/gtfs` | No: <https://help.coachusa.com/portal/en/kb/articles/baggage>. No bikes. |
| Newark Airport Express (Coach USA) | `https://api.prod.coachusa.com/gtfs` | No: <https://help.coachusa.com/portal/en/kb/articles/baggage>. No bikes. |
| Suburban Transit (Coach USA) | `https://api.prod.coachusa.com/gtfs` | Yes: <https://help.coachusa.com/portal/en/kb/articles/baggage>. For a fee: $20, or $10 boxed. |
| Somerset County shuttles (Somerset County Office of Transportation) | `https://passio3.com/somerset/passioTransit/gtfs/google_transit.zip` | Unclear: <https://www.co.somerset.nj.us/government/human-services/transportation>. |
| The HOP (City of Hoboken) | `https://passio3.com/hoboken/passioTransit/gtfs/google_transit.zip` | Unclear: <https://www.hobokennj.gov/resources/hop>. |
| West Orange Jitney (Township of West Orange) | `https://passio3.com/westorange/passioTransit/gtfs/google_transit.zip` | Unclear: <https://www.westorange.org/>. |
| Bee-Line (Westchester County) | `https://s3.amazonaws.com/datatools-511ny/public/Westchester_County_Bee-Line_System.zip` | Yes: <https://transportation.westchestercountyny.gov/images/stories/pdfs/SmartC/bikerackbro07212025eng.pdf>. Use the front bike rack; no e-bikes. |
| TOR (Transport of Rockland (Rockland County)) | `https://s3.amazonaws.com/datatools-511ny/public/TOR_Transport_of_Rockland.zip` | Unclear: <https://www.rocklandcountyny.gov/departments/public-transportation/>. |
| Clarkstown Mini-Trans (Town of Clarkstown) | `https://s3.amazonaws.com/datatools-511ny/public/Clarkstown_Mini_Trans.zip` | Unclear: <https://www.clarkstown.gov/>. |
| Hudson Link (Coach USA Community for NYSDOT) | `https://s3.amazonaws.com/datatools-511ny/public/Hudson_Link.zip` | Yes: <https://www.ridehudsonlink.com/the-bridge-path>. Use the bike rack; folded bikes may ride inside. |
| PART (Putnam) (Putnam County) | `https://s3.amazonaws.com/datatools-511ny/public/PART_Putnam_Area_Rapid_Transit.zip` | Unclear: <https://www.putnamcountyny.gov/>. |
| Leprechaun Lines | `https://s3.amazonaws.com/datatools-511ny/public/Leprechaun_Connection.zip` | Unclear: <https://leprechaunlines.com/white-plains-bus-service/>. |
| Monroe Bus Lines | `https://s3.amazonaws.com/datatools-511ny/public/Monroe_Bus_Lines_-_Kiryas_Yoel.zip` | Unclear: <https://ebstours.com/monroe/>. |
| Monsey Trails (Monsey New Square Trails Corp.) | `https://s3.amazonaws.com/datatools-511ny/public/Monsey_Trails.zip` | Unclear: <https://www.monseytrail.com/>. |

**New England and the lower Hudson** (`new-england`, 83):

| System | Feed | Bikes, from |
| --- | --- | --- |
| MBTA subway | `https://cdn.mbta.com/MBTA_GTFS.zip` | Yes: <https://www.mbta.com/bikes>. None weekdays 7-10 am, 4-7 pm (Blue: in 7-9, out 4-6). |
| MBTA Commuter Rail | `https://cdn.mbta.com/MBTA_GTFS.zip` | Yes: <https://www.mbta.com/bikes>. Weekdays, only trains with the bike symbol; weekends, any. |
| CTrail Hartford Line (Connecticut Department of Transportation) | `https://ctrides.com/hlgtfs.zip` | Yes: <https://hartfordline.com/faqs-news/policies/>. Bike storage area, if there is room; the conductor directs you. |
| CTrail Shore Line East (Connecticut Department of Transportation) | `https://content.amtrak.com/content/gtfs/GTFS.zip` | Yes: <https://shorelineeast.com/rider-resources/policies/>. Stay by your bike and keep the exits clear. |
| MBTA Green Line and Mattapan Trolley | `https://cdn.mbta.com/MBTA_GTFS.zip` | No: <https://www.mbta.com/bikes>. No bikes, except fully folded ones. |
| MBTA ferries | `https://cdn.mbta.com/MBTA_GTFS.zip` | Yes: <https://www.mbta.com/bikes>. Any bike, any time; the captain may limit how many. |
| Block Island Ferry (Interstate Navigation) | `https://data.trilliumtransit.com/gtfs/blockislandferry-ri-us/blockislandferry-ri-us.zip` | Yes: <https://www.blockislandferry.com/schedules-and-fares/>. Buy the bike a ticket. |
| Hy-Line Nantucket ferry (Hy-Line Cruises) | `https://data.trilliumtransit.com/gtfs/hylinecruises-ma-us/hylinecruises-ma-us.zip` | Yes: <https://hylinecruises.com/faqs/>. Buy the bike a ticket. |
| Provincetown fast ferry (Bay State Cruise Company) | `https://data.trilliumtransit.com/gtfs/baystatecruisecompany-ma-us/baystatecruisecompany-ma-us.zip` | Yes: <https://baystatecruisecompany.com/faqs/>. Carried for a fee; include the bike in your reservation. |
| Casco Bay Lines (Casco Bay Island Transit District) | `https://gtfs.remix.com/Casco_Bay_Lines_Portland_ME_USA.zip` | Yes: <https://www.cascobaylines.com/about-us/frequently-asked-questions/>. A bike needs its own ticket: $7. |
| Isle au Haut Mailboat (Isle au Haut Boat Services) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/13053/isleauhaut_me_gtfs.zip` | Yes: <https://www.isleauhaut.com/important-guidelines>. $15 a bike, to Town Landing only; none to Duck Harbor. |
| Lake Champlain Ferries (Lake Champlain Transportation Company) | `https://data.trilliumtransit.com/gtfs/lctferries-vt-us/lctferries-vt-us.zip` | Yes: <https://ferries.com/vt-ny-ferry-routes/grand-isle-vt-to-plattsburgh-ny/rates-restrictions/>. The fare with a bike is $6.75. |
| MBTA bus | `https://cdn.mbta.com/MBTA_GTFS.zip` | Yes: <https://www.mbta.com/bikes/using-bus-bike-racks>. Front rack, but on some electric buses; none inside. |
| MBTA Silver Line | `https://cdn.mbta.com/MBTA_GTFS.zip` | Yes: <https://www.mbta.com/bikes>. Front rack, but on some electric buses; none inside. |
| BAT (Brockton Area Transit Authority) | `https://passio3.com/brockton/passioTransit/gtfs/google_transit.zip` | Unclear: <https://ridebat.com/rider-guidelines/>. |
| BRTA (Berkshire Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/berkshire-ma-us/berkshire-ma-us.zip` | Yes: <https://berkshirerta.gov/plan-your-trip/rules-policies/>. Use the front bike rack. |
| Link413 (BRTA, FRTA and PVTA) | `https://data.trilliumtransit.com/gtfs/berkshire-ma-us/berkshire-ma-us.zip` | Unclear: <https://berkshirerta.gov/link413/>. |
| Cape Ann CATA (Cape Ann Transportation Authority) | `https://data.trilliumtransit.com/gtfs/capeann-ma-us/capeann-ma-us.zip` | Unclear: <https://www.canntran.com/faqs>. |
| CCRTA (Cape Cod Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/capecod-ma-us/capecod-ma-us.zip` | Yes: <https://capecodrta.org/how-to-ride/bikes/>. Use the front bike rack; no motorized bikes. |
| EZRide (Charles River TMA) | `https://passio3.com/charlesriver/passioTransit/gtfs/google_transit.zip` | Yes: <https://charlesrivertma.org/fare-information-and-holidays>. Use the front bike rack. |
| FRTA (Franklin Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/frta-ma-us/frta-ma-us.zip` | Yes: <https://www.frta.org/getting-around/how-to-ride/bicycles-on-buses/>. Use the front bike rack. |
| GATRA (Greater Attleboro Taunton Regional Transit Authority) | `https://gtfs.gatra.cadavl.com/GATRA/GTFS/GTFS_GATRA.zip` | Unclear: <https://www.gatra.org/>. |
| Lexpress (Town of Lexington) | `https://passio3.com/lexpress/passioTransit/gtfs/google_transit.zip` | Yes: <https://www.lexingtonma.gov/389/Rider-Info-FAQs>. Use the front bike rack; none inside. |
| Logan Express (Massport) | `https://feed.actionfigure.ai/massport-ma.zip` | Yes: <https://www.massport.com/logan-airport/getting-to-logan/logan-express/frequently-asked-questions>. Back Bay: if there is room. Others: ask the driver. |
| Logan Airport shuttle (Massport) | `https://feed.actionfigure.ai/massport-ma.zip` | Unclear: <https://www.massport.com/logan-airport/getting-to-logan/on-airport-shuttle>. |
| Longwood M2 shuttle (Longwood Collective) | `https://passio3.com/longwoodcollective/passioTransit/gtfs/google_transit.zip` | Unclear: <https://www.longwoodcollective.org/shuttle-policies>. |
| LRTA (Lowell Regional Transit Authority) | `https://gtfs.lrta.cadavl.com/LRTA/GTFS/GTFS_LRTA.zip` | Unclear: <https://lrta.com/how-to-ride/>. No e-bikes; ask the driver about other bikes. |
| MART (Montachusett Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/montachusett-ma-us/montachusett-ma-us.zip` | Unclear: <https://www.mrta.us/>. |
| VTA (Martha's Vineyard Transit Authority) | `https://data.trilliumtransit.com/gtfs/marthasvineyard-ma-us/marthasvineyard-ma-us.zip` | Unclear: <https://www.vineyardtransit.com/about-us/pages/bike-transport-policy>. |
| MeVa (Merrimack Valley Regional Transit Authority) | `https://meva.syncromatics.com/gtfs` | Yes: <https://mevatransit.com/how-to-ride/>. Use the front bike rack; none inside. |
| MWRTA (MetroWest Regional Transit Authority) | `https://vc.mwrta.com/gtfs/google_transit.zip` | Unclear: <https://www.mwrta.com/about/faq>. |
| The Wave (Nantucket Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/nantucket-ma-us/nantucket-ma-us.zip` | Yes: <https://nrtawave.com/fares/>. Use the front bike rack. |
| Plymouth & Brockton (Plymouth & Brockton Street Railway Co.) | `https://data.trilliumtransit.com/gtfs/plymouthbrockton-ma-us/plymouthbrockton-ma-us.zip` | Unclear: <https://www.p-b.com/>. |
| Blue Apple Bus (Blue Apple Bus Company) | `https://data.trilliumtransit.com/gtfs/blueapplebus-ma-us/blueapplebus-ma-us.zip` | Unclear: <https://blueapplebus.com/>. |
| PVTA (Springfield) (Pioneer Valley Transit Authority) | `https://www.pvta.com/g_trans/google_transit.zip` | Yes: <https://www.pvta.com/rider_resources/bikes_on_buses.php>. Use the front bike rack. |
| RIPTA (Rhode Island Public Transit Authority) | `https://ripta.com/RIPTA-GTFS.zip` | Unclear: <https://www.ripta.com/>. |
| SRTA (Southeastern Regional Transit Authority) | `https://data.trilliumtransit.com/gtfs/srta-ma-us/srta-ma-us.zip` | Yes: <https://www.srtabus.com/bikes/>. Use the bike rack. |
| WRTA (Worcester Regional Transit Authority) | `https://gtfs.wrta.cadavl.com/WRTA/GTFS/GTFS_WRTA.zip` | Yes: <https://therta.com/bikes-on-board/>. Use the front bike rack; no e-bikes. |
| Yankee Line | `https://data.trilliumtransit.com/gtfs/yankeeline-ma-us/yankeeline-ma-us.zip` | Unclear: <https://yankeeline.us/acton-and-concord/>. |
| Greater Bridgeport Transit (Greater Bridgeport Transit Authority) | `https://data.trilliumtransit.com/gtfs/gbt-ct-us/gbt-ct-us.zip` | Yes: <https://gogbt.com/how-to-ride/service-information/>. Front bike rack; bikes up to 37 lb (17 kg). |
| Norwalk Transit (Norwalk Transit District) | `https://mystop.norwalktransit.com/InfoPoint/gtfs-zip.ashx` | Yes: <https://norwalktransit.com/how-to-ride/>. Use the front bike rack. |
| HARTransit (Housatonic Area Regional Transit) | `https://passio3.com/hart/passioTransit/gtfs/google_transit.zip` | Yes: <https://hartransit.com/bikes-board-0>. Front rack; no motorized bikes, none over 50 lb (23 kg). |
| River Valley Transit (Connecticut) (Estuary Transit District) | `https://data.trilliumtransit.com/gtfs/ninetown-connecticut-us/ninetown-connecticut-us.zip` | Yes: <https://rivervalleytransit.com/faqs/>. Use the front bike rack. |
| SEAT (Southeast Area Transit District) | `https://gtfs.remix.com/seat_preston_ct_us.zip` | Yes: <https://www.southeastareatransitdistrict.com/rider-guide/>. Use the front bike rack; no e-bikes. |
| WRTD (Windham Region Transit District) | `https://passio3.com/uconn/passioTransit/gtfs/google_transit.zip` | Yes: <https://wrtd.org/general-information/>. Front rack on local buses; none on routes 991 and 993. |
| UConn shuttles (University of Connecticut) | `https://passio3.com/uconn/passioTransit/gtfs/google_transit.zip` | Unclear: <https://transpo.uconn.edu/bicycling/>. |
| Milford Transit (Milford Transit District) | `https://hosted-gtfs-feeds.s3.amazonaws.com/Milford/gtfs.zip` | Unclear: <https://www.milfordtransit.com/>. |
| Northwestern CT Transit (Northwestern Connecticut Transit District) | `https://hosted-gtfs-feeds.s3.amazonaws.com/NWCTD/gtfs.zip` | Unclear: <https://www.nwcttransit.com/about-localbusroute/>. |
| Northeastern CT Transit (Northeastern Connecticut Transit District) | `https://hosted-gtfs-feeds.s3.amazonaws.com/NECTD/gtfs.zip` | Yes: <https://www.nectd.org/riders/bicycles.php>. Use the front bike rack. |
| Vermont Translines | `https://data.trilliumtransit.com/gtfs/vttranslines-vt-us/vttranslines-vt-us.zip` | Yes: <https://vttranslines.com/faq/>. Luggage bay if there is room after the bags; boxed preferred. |
| Greater Portland Metro (Greater Portland Transit District) | `https://gtfs.gptd.cadavl.com/GPTD/GTFS/GTFS_GPTD.zip` | Yes: <https://www.gpmetro.org/fares-guides/how-to-ride-the-bus/bike-racks-on-buses/>. Use the front bike rack. |
| BSOOB Transit (Biddeford Saco Old Orchard Beach Transit) | `https://gtfs.remix.com/bsoob_transit_biddeford_me_us.zip` | Yes: <https://bsoobtransit.org/rider-info/rider-information/>. Use the front bike rack. |
| Lakes Region Explorer (Regional Transportation Program) | `https://data.trilliumtransit.com/gtfs/rtp-me-us/rtp-me-us.zip` | Unclear: <https://www.rtprides.org/lakes-region-explorer/>. |
| YCCAC Transit (York County Community Action Corporation) | `https://gtfs.remix.com/york_county_community_action_corporation_us.zip` | Yes: <https://yccac.org/transportation/bus-routes-schedules/>. Use the bike rack. |
| citylink (Lewiston-Auburn) (Lewiston-Auburn Transit Committee) | `https://passio3.com/avcog/passioTransit/gtfs/google_transit.zip` | Yes: <https://www.avcog.org/908/Bike-Racks>. Use the front bike rack. |
| Community Connector (Bangor) (City of Bangor) | `https://passio3.com/bangor/passioTransit/gtfs/google_transit.zip` | Yes: <https://bangormaine.gov/266/Guidelines-for-Passengers>. Use the front bike rack. |
| West's Coastal Connection (West's Transportation) | `https://westbusservice.com/west_gtfs.zip` | Yes: <https://westbusservice.com/>. Taken if there is room; $7. |
| Midcoast DASH (Waldo Community Action Partners) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/12036/WCAP_GTFS_ZIP.zip` | Unclear: <https://waldocap.org/public-transportation/>. |
| Manchester MTA (Manchester Transit Authority) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/7841/NHMTAGTFS.zip` | Yes: <https://mtabus.org/wp-content/uploads/2022/03/Transit-Bus-Rider-Guide.pdf>. Use the front bike rack. |
| Nashua CityBus (Nashua Transit System (City of Nashua)) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/11685/Nashua_Transit_System_GTFS.zip` | Yes: <https://www.nashuanh.gov/m/faq?cat=30>. Use the front bike rack. |
| COAST (Cooperative Alliance for Seacoast Transportation) | `https://passio3.com/COAST/passioTransit/gtfs/google_transit.zip` | Yes: <https://coastbus.org/wp-content/uploads/2026/10/coast-policy-10-coasts-customer-code-of-conduct.pdf>. Use the bike rack, if the bus has one. |
| Wildcat Transit (University of New Hampshire) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/11637/google_transit.zip` | Yes: <https://www.unh.edu/transportation/buses-shuttles/fares-information>. Use the outside bike rack. |
| Concord Area Transit (Community Action Program Belknap-Merrimack Counties) | `https://cnhrpc.org/wp-content/uploads/cat-nh-us.zip` | Yes: <https://concordareatransit.com/wp-content/uploads/2026/06/CAT-rider-guide-Mar2026.pdf>. Use the bike rack; call first about a fat-tire or e-bike. |
| City Express (Keene) (Home Healthcare, Hospice & Community Services) | `https://www.swrpc.org/wp-content/uploads/2024/03/HCS_GTFS.zip` | Yes: <https://www.hcsservices.org/wp-content/uploads/2024/01/2024-CE-Brochure-NEW-ROUTE-Jan2024.pdf>. Use the bike rack. |
| Sullivan County Transportation (Southwestern Community Services) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/11917/sct_agency.zip` | Yes: <https://www.scshelps.org/wp-content/uploads/2024/07/SCT-Customer-Code-of-Conduct-Final.pdf>. Use the bike rack, if the bus has one. |
| Tri-County Transit (Tri-County Community Action Program) | `https://tricountytransit.org/GTFS/GTFS.zip` | Unclear: <https://tricountytransit.org/>. |
| Boston Express (Boston Express Bus) | `https://rapid.nationalrtap.org/GTFSFileManagement/UserUploadFiles/11782/GTFS.zip` | Yes: <https://www.bostonexpressbus.com/faqs/>. Luggage bay, if there is room after the bags. |
| Advance Transit | `https://data.trilliumtransit.com/gtfs/advancetransit-vt-us/advancetransit-vt-us.zip` | Yes: <https://advancetransit.com/riding-at/how-to-ride/special-assistance-and-bikes/>. Use the front bike rack; an e-bike rides powered off. |
| Green Mountain Transit (Green Mountain Transit Authority) | `https://data.trilliumtransit.com/gtfs/ccta-vt-us/ccta-vt-us.zip` | Unclear: <https://www.ridegmt.com/>. |
| The Bus (Rutland) (Marble Valley Regional Transit District) | `https://data.trilliumtransit.com/gtfs/thebus-vt-us/thebus-vt-us.zip` | Unclear: <https://thebus.com/>. |
| Tri-Valley Transit | `https://data.trilliumtransit.com/gtfs/trivalleytransit-vt-us/trivalleytransit-vt-us.zip` | Yes: <https://www.trivalleytransit.org/riders-guide/>. Bike rack, or inside if there is room; no e-bikes. |
| RCT (Rural Community Transportation) | `https://data.trilliumtransit.com/gtfs/ruralcommunity-vt-us/ruralcommunity-vt-us.zip` | Yes: <https://www.riderct.org/faqs/>. Use the bike rack; if full, ask the driver. |
| MOOver (Southeast Vermont Transit) | `https://data.trilliumtransit.com/gtfs/sevt-vt-us/sevt-vt-us.zip` | Yes: <https://www.moover.com/moover-bike-racks-ready-for-summer/>. Use the bike rack; none on Wilmington buses in winter. |
| Green Mountain Express (Green Mountain Community Network) | `https://data.trilliumtransit.com/gtfs/greenmtncn-vt-us/greenmtncn-vt-us.zip` | Unclear: <https://greenmountainexpress.com/>. |
| CTfastrak (Connecticut Department of Transportation) | `https://www.cttransit.com/sites/default/files/gtfs/googlect_transit.zip` | Yes: <https://www.cttransit.com/how-ride/bikes-board>. Board at the rear bike-symbol door; strap it in the rack inside. |
| CTtransit (Connecticut Department of Transportation) | `https://www.cttransit.com/sites/default/files/gtfs/googlect_transit.zip` | Yes: <https://www.cttransit.com/how-ride/bikes-board>. Front bike rack; bikes up to 55 lb (25 kg). |
| Dutchess County Public Transit | `https://s3.amazonaws.com/etatransit.gtfs/dutchesscounty.etaspot.net/gtfs.zip` | Yes: <https://www.dutchessny.gov/Departments/Public-Transit/Bikes.htm>. Use the front bike rack; none inside. |
| Newburgh Area Transit (Leprechaun Lines for Orange County) | `https://s3.amazonaws.com/datatools-511ny/public/TransitOrange_-_Newburgh_Area_Transit.zip` | Yes: <https://leprechaunlines.com/newburgh-area-transit-service/>. Use the bike rack. |
| Middletown Area Transit | `https://s3.amazonaws.com/datatools-511ny/public/TransitOrange_-_Middletown_Area_Transit.zip` | Unclear: <https://www.ridetransitorange.com/middletown>. |
| Newburgh-Beacon Bridge Shuttle (Leprechaun Lines for NYSDOT) | `https://s3.amazonaws.com/datatools-511ny/public/Newburgh-Beacon_Bridge_Shuttle.zip` | Unclear: <https://leprechaunlines.com/stewart-newburgh-beacon-shuttle/>. |
| Town of Monroe Express Loop | `https://s3.amazonaws.com/datatools-511ny/public/TransitOrange_-_Town_of_Monroe.zip` | Unclear: <https://monroeny.org/>. |
| Columbia County bus (Columbia County, New York) | `https://s3.amazonaws.com/datatools-511ny/public/Columbia_County_Public_Transit.zip` | Unclear: <https://publictransportation.columbiacountyny.com>. |
| Greene County Transit | `https://s3.amazonaws.com/datatools-511ny/public/Greene_County_Transit.zip` | Unclear: <https://www.greenecountytransit.com/>. |

**Upstate New York** (`upstate-new-york`, 44):

| System | Feed | Bikes, from |
| --- | --- | --- |
| NFTA Metro Rail (Niagara Frontier Transportation Authority) | `https://metro.nfta.com/__googletransit/rail/google_transit.zip` | Yes: <https://metro.nfta.com/getting-around/guides/bikes-metro>. At most 2 bikes a car; no escalators. |
| UCAT (Ulster County Area Transit) | `https://data.peaktransit.com/staticgtfs/72/gtfs.zip` | Yes: <https://ucat.ulstercountyny.gov/how-to-ride/>. Use the front bike rack; none over 55 lb (25 kg). |
| Move Sullivan (Sullivan County) | `https://s3.amazonaws.com/datatools-511ny/public/Sullivan_County.zip` | Unclear: <https://www.sullivanny.gov/Departments/Transportation/MoveSullivan>. |
| CDTA (Capital District Transportation Authority) | `https://www.cdta.org/schedules/google_transit.zip` | Yes: <https://www.cdta.org/bikeable-bus>. Use the front bike rack. |
| Yankee Trails (Yankee Trails for Rensselaer County) | `https://s3.amazonaws.com/datatools-511ny/public/Rensselaer_County_Yankee_Trails.zip` | Unclear: <https://www.yankeetrails.com/>. |
| Mechanicville Public Transit (City of Mechanicville) | `https://s3.amazonaws.com/datatools-511ny/public/City_of_Mechanicville_Public_Transit.zip` | Unclear: <https://www.mechanicvilleny.gov/publictransportationsystem>. |
| SCPT (Schoharie County Public Transportation) | `https://s3.amazonaws.com/datatools-511ny/public/Schoharie_County_Public_Transit.zip` | Unclear: <https://ridescpt.com/>. |
| Gloversville Transit (City of Gloversville) | `https://s3.amazonaws.com/datatools-511ny/public/Gloversville_Transit_System.zip` | Unclear: <https://cityofgloversvilleny.gov/>. |
| Essex County Transit | `https://essexcountytransit.etch.app/api/exports/gtfs` | Unclear: <https://essexcountyny.gov/transportation/>. |
| CCPT (Clinton County) | `https://s3.amazonaws.com/datatools-511ny/public/Clinton_County_Public_Transit.zip` | Unclear: <https://transit.clintoncountyny.gov/>. |
| Franklin County bus | `https://s3.amazonaws.com/datatools-511ny/public/Franklin_County_Public_Transportation.zip` | Unclear: <https://www.franklincountyny.gov/departments/transportation/index.php>. |
| St. Lawrence County bus | `https://passio3.com/stlawrence/passioTransit/gtfs/google_transit.zip` | Yes: <https://slcnypublictransit.com/>. Most buses have a bike rack; ask the driver. |
| CitiBus (City of Watertown) | `https://passio3.com/watertown/passioTransit/gtfs/google_transit.zip` | Yes: <https://www.watertown-ny.gov/media/CitiBus/CitiBus%20Schedule%202026.pdf>. Use the bike rack. |
| JCPT (Jefferson County Public Transit) | `https://feeds.gtfsfoundry.com/feeds/JCPT-NY-045/static.zip` | Unclear: <https://jeffcopublictransit.com/>. |
| LCPT (Lewis County) | `https://s3.amazonaws.com/datatools-511ny/public/Lewis_County.zip` | Unclear: <https://lewiscountyny.gov/departments/public-transportation/>. |
| Centro (Central New York Regional Transportation Authority) | `https://www.centro.org/CentroGTFS/CentroGTFS.zip` | Yes: <https://www.centro.org/faqs>. Use the front bike rack; none inside. |
| Centro Utica, Rome and Cortland (Central New York Regional Transportation Authority) | `https://www.centro.org/CentroGTFS/CentroGTFS.zip` | Unclear: <https://www.centro.org/faqs>. |
| OPT (Oswego County Opportunities) | `https://s3.amazonaws.com/etatransit.gtfs/oswego.etaspot.net/gtfs.zip` | Unclear: <https://www.oco.org/services/transportation/>. |
| Madison Transit System (Madison County) | `https://s3.amazonaws.com/datatools-511ny/public/Madison_Transit_Services.zip` | Yes: <https://www.madisoncounty.ny.gov/370/Transportation>. Use the bike rack. |
| Birnie Bus (Birnie Bus Service) | `https://s3.amazonaws.com/datatools-511ny/public/Birnie_Bus.zip` | Unclear: <https://birniebus.com/>. |
| Otsego Express (Otsego County) | `https://s3.amazonaws.com/datatools-511ny/public/Otsego_Express_Public_Transit.zip` | Unclear: <https://www.otsegocounty.com/departments/otsego_express/index.php>. |
| Oneonta Public Transit (City of Oneonta) | `https://s3.amazonaws.com/datatools-511ny/public/Oneonta_Public_Transportation.zip` | Unclear: <https://www.optrides.com/schedules/>. |
| First Transit (Chenango) (Chenango County) | `https://s3.amazonaws.com/datatools-511ny/public/Chenango_First_Transit.zip` | Yes: <https://chenango-first-transit.webnode.page/rider-information/rider-guide/>. Outside rack only, where the bus has one. |
| BC Transit (Broome County) | `https://broomecounty.connexionz.net/rtt/public/resource/gtfs.zip` | Yes: <https://broomecountyny.gov/transit/bikerack/>. Use the front bike rack; no e-bikes. |
| TCAT (Tompkins Consolidated Area Transit) | `https://s3.amazonaws.com/tcat-gtfs/tcat-ny-us.zip` | Yes: <https://tcatbus.com/ride/bikes-on-buses/>. Use the front bike rack. |
| C TRAN (Chemung County) | `https://passio3.com/chemung/passioTransit/gtfs/google_transit.zip` | Unclear: <https://ridectran.com/>. |
| Schuyler County Transit | `https://s3.amazonaws.com/datatools-511ny/public/Schuyler_County_Transit.zip` | Unclear: <https://www.schuylercountytransit.org/>. |
| CEATS (City of Corning) | `https://s3.amazonaws.com/datatools-511ny/public/Corning_Erwin_Area_Transit_System_CEATS.zip` | Unclear: <https://cityofcorningny.gov/>. |
| Steuben County Transit | `https://s3.amazonaws.com/datatools-511ny/public/Steuben_County_Transit.zip` | Unclear: <https://ridesteuben.com/>. |
| HAT (Hornell Area Transit (City of Hornell)) | `https://s3.amazonaws.com/datatools-511ny/public/Hornell_Area_Transit.zip` | Yes: <https://www.hatrides.com/rider-guide>. Use the bike rack; none inside. |
| RTS (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/google_transit.zip` | Yes: <https://www.myrts.com/Monroe/Enjoy-the-Ride-Guide/Bikes-and-Scooters>. Use the front bike rack. |
| RTS Genesee (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Genesee.zip` | Yes: <https://www.myrts.com/Genesee/Enjoy-the-Ride-Guide/Bike-and-Ride>. Use the front bike rack. |
| RTS Livingston (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Livingston.zip` | Yes: <https://www.myrts.com/Livingston/Enjoy-the-Ride-Guide/Bike-and-Ride>. Use the front bike rack. |
| RTS Ontario (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Ontario.zip` | Yes: <https://www.myrts.com/Ontario/Enjoy-the-Ride-Guide/Bike-and-Ride>. Some buses have a front bike rack; ask the driver. |
| RTS Orleans (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Orleans.zip` | Yes: <https://www.myrts.com/Orleans/Enjoy-the-Ride-Guide/Bike-and-Ride>. Use the front bike rack. |
| RTS Seneca (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Seneca.zip` | Yes: <https://www.myrts.com/Seneca/Enjoy-the-Ride-Guide/Bike-Ride>. Use the front bike rack. |
| RTS Wayne (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Wayne.zip` | Yes: <https://www.myrts.com/Wayne/Enjoy-the-Ride-Guide/Bike-and-Ride>. Use the front bike rack. |
| RTS Wyoming (Rochester-Genesee Regional Transportation Authority) | `https://scheduledata.rgrta.com/Regionals/Wyoming.zip` | Unclear: <https://www.myrts.com/Wyoming/Enjoy-the-Ride-Guide>. |
| NFTA Metro Bus (Niagara Frontier Transportation Authority) | `https://metro.nfta.com/__googletransit/google_transit.zip` | Yes: <https://metro.nfta.com/getting-around/guides/bikes-metro>. Use the front bike rack. |
| Connect Niagara (Niagara County) | `https://s3.amazonaws.com/datatools-511ny/public/Niagara_County.zip` | Unclear: <https://www.niagaracounty.gov/government/county_information/public_transportation_schedule.php>. |
| Seneca Transit System (Seneca Nation of Indians) | `https://passio3.com/senecanation/passioTransit/gtfs/google_transit.zip` | Yes: <https://senecatransit.com/ride-nice-policy/>. Outside rack only; none inside. |
| OATS (City of Olean) | `https://s3.amazonaws.com/datatools-511ny/public/Olean_Area_Transit_System.zip` | Unclear: <https://cityofolean.gov/departments/community-development/olean-area-transit-system>. |
| Access Allegany (Allegany County) | `https://s3.amazonaws.com/datatools-511ny/public/Access_Allegany.zip` | Yes: <https://www.accessallegany.com/fares-passes>. Use the bike rack. |
| CHQ Transit (Chautauqua County) | `https://s3.amazonaws.com/datatools-511ny/public/CARTS_Chautauqua_Area_Regional_Transit_System_-_City_Routes.zip` | Yes: <https://chautauquacountyny.gov/carts/Learn>. Bike racks from May to October only. |

- **Licenses the owner accepted**, 2026-12-31 ("Accept all three"): the MassDOT Developers License Agreement
  (<https://www.mass.gov/doc/developers-license-agreement-11132009/download>; the MBTA and most of Massachusetts, whose
  credits name MassDOT), CTtransit's (<https://www.cttransit.com/about/developers/terms-of-use>; CTtransit, CTfastrak,
  the Hartford Line and Shore Line East) and PVTA's (<https://www.pvta.com/bus_service/real_time_data.php>). The last two
  ask for indemnity; PVTA and MassDOT ask for credit. None of their logos is used.
- **Other terms.** The MTA's are above. CDTA asks to be clearly credited, and it and NFTA bar their trademarks.
  The other feeds' terms were not read one by one.
- **Also accepted by the owner 2026-12-31** ("Accept both"): the Pocono Pony's terms (<https://www.gomcta.com/developerapi.php>) and New York
  State's open data terms (<https://data.ny.gov/download/77gx-ii52/application/pdf>), which ask for indemnity too. The state's may cover
  the timetables fetched from its 511NY copies.
- **NICE Bus is saved by hand.** Its page, <https://www.nicebus.com/opendata>, says a download accepts its terms, and the
  file's address changes (docs/OPERATIONS.md, "Files saved by hand").
- **The two light rails in northern New Jersey** come from NJ TRANSIT's rail file, already saved by hand, with no live times.
- **Bike hours.** LIRR, Metro-North, PATH, Staten Island Railway, the MBTA's Red, Orange and Blue Lines and NJ TRANSIT's two light
  rails bar bikes by hour, most by direction: `bike.bans`. The MBTA's commuter rail marks each train in its feed.
  Left unwritten: limits of a number of bikes a car, and trains barred by name (five of LIRR's in summer). On the
  holidays NJ TRANSIT's page names under its trains, the light rails' ban stays on three it may not apply to.
- **Shore Line East** is cut from Amtrak's zip, the one CTtransit's page links, by route: one weekday train filed under another
  agency's route (9638, 5:02 pm from New Haven) is missing. Amtrak's terms for it were not found.
- **Colors** are the feeds' or the agency's page's, but for the Hartford Line (ours).
- **Dates that run out.** About ten files ended by 2027-01-02, most of them New York State's copies. The addresses serve
  whatever is current, and until then those systems are left out of plans. Seastreak's ended 2026-12-30.
- **The Staten Island Ferry's zip** holds its files in a folder; the build and the fetch read it.
- **RIPTA's** site certificate expired 2026-12-31: its timetable cannot be fetched until it is renewed.
- **Live times** (GTFS-realtime). Each answered on 2026-12-31 or 2026-12-24 and its ids were compared with the timetable. River Valley
  Transit in Connecticut matched half its stops, and some feeds were empty on the holiday evening. BusTime's route ids are
  still to be compared on the server, with the key.
  - LANTA: `https://realtimelanta.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - CATA (State College): `https://realtime.catabus.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - River Valley Transit: `https://my.ridervt.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - BeST Transit: `https://best.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - COLTS: `https://coltsivl.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - LCTA: `https://realtimelctabus.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - Hazleton Public Transit: `https://realtimehpts.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - Pocono Pony: `https://ponytracker.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - STS (Schuylkill): `https://sts.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - TAWC: `https://tawc.rideralerts.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - New York City Subway: `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-ace`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-bdfm`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-g`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-jz`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-nqrw`, `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-l`
  - Staten Island Railway: `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-si`
  - Long Island Rail Road: `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/lirr%2Fgtfs-lirr`
  - Metro-North Railroad: `https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/mnr%2Fgtfs-mnr`
  - NYC Ferry: `https://nycferry.connexionz.net/rtt/public/utility/gtfsrealtime.aspx/tripupdate`
  - NY Waterway: `https://nywaterway.connexionz.net/rtt/public/utility/gtfsrealtime.aspx/tripupdate2`
  - MTA Bronx buses: `https://gtfsrt.prod.obanyc.com/tripUpdates`; key `MTA_BUS_API_KEY`
  - Downtown Connection: `https://passio3.com/downtownny/passioTransit/gtfs/realtime/tripUpdates`
  - Suffolk County Transit: `https://tracksctbus.org/gtfs-rt/tripupdates`
  - Somerset County shuttles: `https://passio3.com/somerset/passioTransit/gtfs/realtime/tripUpdates`
  - West Orange Jitney: `https://passio3.com/westorange/passioTransit/gtfs/realtime/tripUpdates`
  - Bee-Line: `https://westchester.gmv.com/gtfsrtapi/api/tripupdates`
  - MBTA subway: `https://cdn.mbta.com/realtime/TripUpdates.pb`
  - BAT: `https://passio3.com/brockton/passioTransit/gtfs/realtime/tripUpdates`
  - EZRide: `https://passio3.com/charlesriver/passioTransit/gtfs/realtime/tripUpdates`
  - GATRA: `https://gtfsrt.gatra.cadavl.com/ProfilGtfsRt2_0RSProducer-GATRA/TripUpdate.pb`
  - Lexpress: `https://passio3.com/lexpress/passioTransit/gtfs/realtime/tripUpdates`
  - Longwood M2 shuttle: `https://passio3.com/longwoodcollective/passioTransit/gtfs/realtime/tripUpdates`
  - LRTA: `https://gtfsrt.lrta.cadavl.com/ProfilGtfsRt2_0RSProducer-LRTA/TripUpdate.pb`
  - MeVa: `https://meva.syncromatics.com/gtfs-rt/tripupdates`
  - SRTA: `https://bustime.srtabus.com/gtfsrt/trips`
  - WRTA: `https://gtfsrt.wrta.cadavl.com/ProfilGtfsRt2_0RSProducer-WRTA/TripUpdate.pb`
  - Norwalk Transit: `https://mystop.norwalktransit.com/InfoPoint/gtfs-realtime.ashx?type=tripupdate`
  - HARTransit: `https://passio3.com/hart/passioTransit/gtfs/realtime/tripUpdates`
  - River Valley Transit (Connecticut): `https://passio3.com/9town/passioTransit/gtfs/realtime/tripUpdates`
  - WRTD: `https://passio3.com/uconn/passioTransit/gtfs/realtime/tripUpdates`
  - Greater Portland Metro: `https://gtfsrt.gptd.cadavl.com/ProfilGtfsRt2_0RSProducer-GPTD/TripUpdate.pb`
  - citylink (Lewiston-Auburn): `https://passio3.com/avcog/passioTransit/gtfs/realtime/tripUpdates`
  - Community Connector (Bangor): `https://passio3.com/bangor/passioTransit/gtfs/realtime/tripUpdates`
  - COAST: `https://passio3.com/COAST/passioTransit/gtfs/realtime/tripUpdates`
  - CTfastrak: `https://cttprdtmgtfs.ctttrpcloud.com/TMGTFSRealTimeWebService/TripUpdate/TripUpdates.pb`
  - UCAT: `https://data.peaktransit.com/gtfsrt/72/TripUpdate.pb`
  - St. Lawrence County bus: `https://passio3.com/stlawrence/passioTransit/gtfs/realtime/tripUpdates`
  - CitiBus: `https://passio3.com/watertown/passioTransit/gtfs/realtime/tripUpdates`
  - BC Transit: `https://broomecounty.connexionz.net/rtt/public/utility/gtfsrealtime.aspx/tripupdate`
  - TCAT: `https://realtimetcatbus.availtec.com/InfoPoint/GTFS-Realtime.ashx?Type=TripUpdate`
  - C TRAN: `https://passio3.com/chemung/passioTransit/gtfs/realtime/tripUpdates`
  - Seneca Transit System: `https://passio3.com/senecanation/passioTransit/gtfs/realtime/tripUpdates`
- **Left out:** systems that need a reservation or a boxed bike (Trailways of New York, AMC's shuttle), are for members only,
  have no feed or one that has ended (most of Maine's island ferries, Cross Sound, Bridgeport-Port Jefferson), or whose terms were not
  accepted (Western Maine). Academy, Lakeland, Warren County and Skylands Ride are on NJ TRANSIT's file host and wait for
  the owner to save them. Every one, with why, is kept with the owner's project files.

### Metro's typical timetable (until WMATA's rail GTFS is built)

WMATA's GTFS needs a developer key; this is the fallback when no WMATA rail GTFS is built. The owner, 2026-10-12:
"Just use defaults. The wmata website has a typical timetable for rail." and "Rail is so frequent
that it's not a major issue. It's bus where the API helps." Until a schedule with WMATA's rail GTFS
is built, Metro runs on `src/core/transitdata/metro-typical.json`. Once one is built, it replaces
the typical timetable automatically. Metrobus stays out until its GTFS is built, and plans say
nothing about it. The file holds facts and a documented estimate, not WMATA data files, so it is
committed. No WMATA GTFS is committed.

- **Opening hours and trains per hour.** Each line's page on wmata.com, read 2026-10-12:
  <https://www.wmata.com/ridertools/line/red/info>, and `.../orange/info`, `.../blue/info`,
  `.../green/info`, `.../yellow/info` and `.../silver/info`.
  - Hours, every line: Monday to Thursday 5:00 am to 12:00 am; Friday 5:00 am to 2:00 am;
    Saturday 6:00 am to 2:00 am; Sunday 6:00 am to 12:00 am.
  - Bands: weekdays open to 7 am, 7 to 9 am (AM rush), 9 am to 4 pm, 4 to 6 pm (PM rush), 6 to
    9:30 pm, and 9:30 pm to close; Saturday and Sunday open to 9:30 pm, and 9:30 pm to close.
  - Minutes between trains, as published: Red 6, rush 4-5, late night 10 (weekends 6 and 10).
    Orange, Blue and Silver 12, rush 9-10, late night 15 (weekends 12 and 15, except Orange on
    Sunday late night, which its page gives as 10). Green and Yellow 6, weekday late night 7-8
    (weekends 8 all day). "Every 4-5 min" is used as every 4.5 min.
  - A federal holiday uses the Sunday hours and frequency. This is an assumption: WMATA publishes
    each holiday's service separately (wmata.com, "Holiday and event schedules").
- **Branches.** Half of the Silver Line's trains run to New Carrollton and half of the Yellow
  Line's to Greenbelt. These are the same WMATA announcements the map cites in
  `frontend/src/rail-data/metro-line-corrections.json`. The typical timetable alternates each
  line's trains between its two ends.
- **Stations.** The map's 98 Metro stations (`frontend/src/rail-data/`, sources above in that
  folder's README), each with the bike entrance the GTFS build picks. A test holds them equal to
  `scripts/build_transit_schedule.py`'s `metro_stations()`.
- **Run times between stations: an estimate.** wmata.com's line pages give no run times, and the
  station pages give only live arrivals. Each hop is the straight-line distance between the two
  stations' map points at 33 mph (53 km/h), Metro's average speed including stops ("All trains
  have a maximum speed of 75 mph (121 km/h), and average 33 mph (53 km/h), including stops.",
  <https://en.wikipedia.org/wiki/Washington_Metro>, citing WMATA's Metro facts). Each hop is at
  least 90 s, so a short downtown hop still counts its stop, and is rounded to the nearest 10 s.
  Red, Shady Grove to Glenmont, comes to about an hour.
- **What the rider sees.** The wait is half the published interval, or the time to the first or
  the last train. No Metro departure is named or counted down. The step says "every 6 min,
  scheduled", the same word as a timetable's, and the plan's credit line names the source:
  "WMATA, wmata.com (typical service)".

The feeds, and the schedule built from them, stay on the server: the worker fetches them every few days
and keeps the schedule in its database. They are never committed (see the terms below), with one
exception, LeeTran's (next). The tests use a small fixture invented for the purpose
(`tests/data/transit/make_fixture.py`), which holds no agency data. Fetch and build steps:
docs/OPERATIONS.md, "Transit schedule". Systems, rules and sources are listed in one file:
`src/core/transitdata/systems.json`.

### LeeTran's timetable in this repository

`src/core/transitdata/seeds/leetran-gtfs.zip`, because leefl.gov refuses servers (403).

- What: LeeTran's GTFS, version S1000230 (2026-11-19 to 2027-04-21), saved from the county's site
  2026-12-23 and cut by `scripts/trim_gtfs.py` to what the build reads (no tracks, fares or contacts).
- Licence: Florida public records (Florida Constitution article I, section 24; Florida Statutes
  chapter 119, which covers counties), public domain as for the Florida agencies above (the owner,
  2026-11-26). The zip holds no licence or terms of its own, and the Mobility Database, which
  republishes this feed (mdb-324), lists none. The county's own page could not be read from the cloud.
- Credit: "LeeTran GTFS (scheduled times)", with its plans and its stops.
- No other agency's timetable is committed, Florida's others included: their sites answer.

### In use (v0.6.0)

- **WMATA Metrorail and Metrobus.** Feeds:
  `https://api.wmata.com/gtfs/rail-gtfs-static.zip` and `.../bus-gtfs-static.zip`. Both need a
  developer key (<https://developer.wmata.com/signup/>). The key is read from `WMATA_API_KEY` on
  the host only and is never committed or printed.
  - Terms: WMATA Transit Data Terms of Use (<https://developer.wmata.com/license>). The data is used
    in the app under those terms. Redistributing the raw feeds is not assumed, so they are not
    committed (owner question 1 in the design note).
  - Bike rules, Metrorail: <https://www.wmata.com/ride/guides/bikes/bikes-on-rail.html>. Bikes are
    allowed at all hours. Use the elevators (never escalators), board at a car's end doors, at most
    four bikes a car. Metro may restrict bikes during special events or crowding.
  - Blackout dates: July 4 every year, plus dates added by hand in
    `src/core/transitdata/metro-bike-blackouts.json`. The owner: bikes are allowed "at all times
    except" those days, so on them Own Bike + 🚆🚌 takes no bike on Metro and says "Bikes aren't
    allowed on Metro today (July 4)." Bikeshare + 🚶🚆🚌, on foot, still rides Metro.
  - Bike rules, Metrobus: <https://www.wmata.com/ride/guides/bikes/bikes-on-bus.html>. Each bus has
    a front rack for two bikes.
  - What a plan says, once per system it takes a bike on (systems.json `bike.rule`, one short
    line; the owner, 2026-10-12: "We need to streamline over bloat."): Metro "Use the elevators and
    a car's end doors."; Metrobus "Use the front bike rack."; MARC "Ride in the car marked for
    bikes."; Light RailLink and Metro SubwayLink "Use the elevators; ride in the priority seating
    area."; VRE "Board last; bungee it to a car's south-end bench."
- **MDOT MTA: MARC, Light RailLink and Metro SubwayLink.** Feeds:
  `https://feeds.mta.maryland.gov/gtfs/marc`, `.../light-rail` and `.../metro`. No key is needed.
  - Terms: the developer page (<https://www.mta.maryland.gov/developer-resources>) states no
    licence. The site's terms (<https://www.mta.maryland.gov/terms-conditions>, read 2026-10-12) do
    not address redistribution. The feeds are treated as not committable (owner question 1).
  - Bike rules, MARC: <https://www.mta.maryland.gov/MARCbikes>. Full-size bikes are allowed on every
    MARC train on all three lines. Ride in a car marked with the green Bicycle Entrance decal or
    light, one bike each, and bring two bungee cords. If the racks are full, wait for the next
    train.
  - Bike rules, Light RailLink and Metro SubwayLink: <https://www.mta.maryland.gov/bike>. Bikes are
    allowed at most two a vehicle, in the priority seating area. Use the elevators, never the
    escalators. On a train crowded at rush hour, riders wait for the next one: that is advice, not a
    ban.
    - Applied as every trip takes a bike. The owner, 2026-10-12: "In general the rule is that you
      can use it unless it's too crowded to do so. No API knows how many people can fit." There is
      no crowding model and no crowding note ("It's common courtesy.").
    - Every MARC, Light RailLink and Metro SubwayLink station takes a bike. The owner, 2026-10-12:
      "I believe all stations have ways to board with either ramps or elevators. Most people can
      carry bikes up and down stairs in a pinch." GTFS `wheelchair_boarding` is not read. Each
      system's own rule above (which trains or cars, how many bikes) still applies.
- **VRE (Virginia Railway Express): the Fredericksburg and Manassas Lines.** Added 2026-10-12 (the
  owner: "The VRE timetable can be added"). Feed:
  `https://gtfs.vre.org/containercdngtfsupload/google_transit.zip`, as VRE's mobile developer page
  gives it (<https://vre.org/assets/1/6/VRE_Mobile_Developer_2024.pdf>, read 2026-10-12). No key is
  needed.
  - Terms (the same page): the site and its feeds and databases are VRE's property, "for your
    personal, non-commercial use", and "You may not reproduce, redistribute, or frame VRE website
    content without express written permission in advance from VRE." Queries to its data feeds are
    allowed. No attribution is required; the plan credit above is given all the same. The feed and
    the schedule built from it stay on the host and are never committed (owner question 1).
    The owner, 2026-11-04: "This is a free open source project so non-commercial is a nonissue
    for vre" (RouteMaker is free and non-commercial).
  - Bike rules: <https://www.vre.org/about/onboard-policies/> (Baggage/Bicycles, read 2026-10-12).
    "Full-size and collapsible bicycles are allowed on all trains." Tether the bike with a bungee
    cord to the bench seats at a car's south end (the north-end bench is priority seating); bikes
    board and leave last, after everyone else; check with the conductor. Applied as every trip
    takes a bike (`vehicle` all).
  - Every VRE station takes a bike (the owner's rule for commuter rail, as MARC above).
  - The feed's route short names are numbers (2, 4), so a step names a line by its long name
    ("the VRE Manassas Line"; systems.json `route_name` long).

### Added 2026-12-18: the bus agencies and Pittsburgh's rail

The owner, 2026-12-18: rail stations go in "if they allow bikes and have reasonable headways",
and "Do all the busses too for the transit layer". (Later that day unclear bike access on a bus
became open, flagged, and a system barring bikes went in for walking: next section.) "Reasonable"
is our default, not measured: at least hourly through a
weekday midday (10 am to 3 pm), read from each feed. Each system is in systems.json with its feed,
its rule (one short line) and the agency's own page, read 2026-12-18. The feeds' terms were not
read one by one: like the feeds above, they stay on the server and are never committed, and each
plan names its source. No key is needed for any of them.

| System | Feed | Bike rule, from |
| --- | --- | --- |
| LocalLink (MDOT MTA buses) | `https://feeds.mta.maryland.gov/gtfs/local-bus` | <https://www.mta.maryland.gov/bike>: front rack, two bikes |
| Ride On | montgomerycountymd.gov `RideOnGTFS.zip` | <https://montgomerycountymd.gov/DOT-Transit/routesandschedules/brochures/bike_program.html>: a rack on every bus |
| Fairfax Connector | fairfaxcounty.gov `connector_gtfs.zip` | <https://www.fairfaxcounty.gov/connector/riders/bike>: racks on all buses. Its terms ask for "Visit fairfaxconnector.com for more information": in its credit, with its plans and its stops' cards |
| DASH | `https://dashbus.com/google_transit.zip` | <https://www.dashbus.com/bike/>: all buses and King Street Trolleys |
| ART | arlingtontransit.com `google_transit.zip` | <https://www.arlingtontransit.com/rider-info-fares/how-to-ride/>: the bike rack |
| CUE | fairfaxva.gov `cue-gtfs.zip` | <https://www.fairfaxva.gov/cycling>: "allowed on all City CUE Buses" |
| Loudoun County Transit | `https://www.loudoun.gov/loudountransitgtfs` | <https://www.loudoun.gov/localbus>: all local buses. Commuter buses need a bike-on-bus permit (<https://www.loudoun.gov/commuterbus>), so the commuter routes (1xx, 2xx, 4xx, 5xx, 6xx and 8xx, the Frederick and Dale City pilots among them) take no bike (`no_routes`); the local 3xx and two-digit routes keep the rack |
| OmniRide | omniride.com `google_transit.zip` | <https://www.omniride.com/services/general-rider-information/policies/>: Local, East-West and Metro Express buses; none on Express (three-digit routes, with or without letters, and the lot connectors), and route 60 (Manassas Metro Express) sometimes runs without racks, so none there |
| Frederick TransIT | passio3.com `frederick/.../google_transit.zip` (the county's feed host) | <https://frederickcountymd.gov/Faq.aspx?QID=616>: "Yes." |
| RTA Central Maryland | data.trilliumtransit.com `centralmarylandrta-md-us.zip` | <https://www.transitrta.com/bike-to-work-week-2022/>: a rack on all RTA buses |
| GRTC | ridegrtc.com `gtfs.zip` (linked from its home page) | <https://www.ridegrtc.com/rider-guide/how-to-ride/>: the bike rack |
| Charlottesville Area Transit | `https://apps.charlottesville.gov/publicfiles/GTFS.zip` | <https://catchacat.org/getting-around/bike-and-ride/>: all fixed-route buses |
| WATA (Williamsburg) | gtfs.wata.cadavl.com `GTFS_WATA.zip` | <https://gowata.org/162/Bike-Rack-Instructions>: all buses and trolleys |
| HRT buses | `https://gtfs.gohrt.com/gtfs/google_transit.zip`, route type 3 | <https://gohrt.com/customer-service/faqs/>: the front rack. Its stops in the map are in northern Newport News and Williamsburg |
| PRT buses, light rail ("the T") and inclines | portauthority.org `GTFS.zip`, route types 3, 1 and 7 | <https://www.rideprt.org/Services/bikes/>: a rack on every bus; two bikes a light-rail car, on and off only at high-platform stations; Monongahela Incline one bike, upper level; Duquesne Incline two |
| Mountain Line (Morgantown) | site.busride.org `google_transit.zip`, over plain http: the host's https certificate does not name it (checked 2026-12-19) | <https://www.busride.org/bicycles>: all buses on regular routes |
| MCAT (Manatee) | realtimemcat.availtec.com `GTFS-Zip.ashx` | <https://www.mymanatee.org/departments/mcat>: all buses and trolleys |
| LeeTran | leefl.gov `DocumentCenter/View/2084/GTFS-ZIP` (linked from <https://www.leefl.gov/620/General-Transit-Feed-Specification>); a copy is committed (above) | <https://www.leefl.gov/698/Bicycles>: all buses |
| Collier Area Transit | gtfs.cat.cadavl.com `GTFS_CAT.zip` | <https://www.ridecat.com/rider-info/bike-n-ride/>: every bus. Its feed lists service on the six holidays its FAQ says it does not run (<https://www.ridecat.com/about-cat/faqs/>, read 2026-12-23), so none is planned (`no_service`) |

- **The T's stations.** PRT's feed does not say which stations have high platforms. A bike boards
  and leaves only at the stations it names "... STATION" (23 of 51: downtown, the Overbrook and
  South Hills stations), our stand-in, not PRT's list, and at Washington Junction, which PRT names
  among its high platforms
  (<https://www.rideprt.org/about-us/projects-and-programs/high-platform-station-improvement-project/>,
  read 2026-12-27); the street stops are left out
  (`bike.stations_named`). Where one side of a stop is named "KILLARNEY" and the other "KILLARNEY
  STATION", the two are one station, taking a bike. Midday the Red and Silver Lines run about every 20 minutes, the inclines
  every 15.
- **Not added, rail.** Amtrak (<https://www.amtrak.com/bikes>): a bike needs a reservation and a
  fee on each train, and Amtrak's own feed (`https://content.amtrak.com/content/gtfs/GTFS.zip`,
  a January 2027 weekday) has the Floridian (the old Capitol Limited's route) twice a day at
  Cumberland and Harpers Ferry, the Pennsylvanian and Floridian six times a day at Pittsburgh,
  and Charlottesville, Manassas and Fredericksburg below hourly at midday. HRT's ferry: none is
  installed yet, though the planner has a `ferry` mode (docs/OPERATIONS.md, "Ferries"). DC
  Streetcar: service ended March 31, 2026 (DDOT).
### Added 2026-12-18, later: every bus agency, bikes or not

The owner, 2026-12-18: "there's options that don't require bikes, like walk plus transit" (and
parking the bike and riding), "It's very rare to have transit not include bikes", "Try searching
harder", and Hagerstown "prohibits it". So a system that bars bikes is in, for walk + transit and
Bikeshare + 🚶🚆🚌 (`bike.vehicle` none; Own Bike + 🚆🚌 takes it only with the bike parked at the stop; its stop cards say "No
bikes"), and a bus agency whose own pages state no bike rule counts as a rack on every bus,
flagged (`bike.unclear`; its cards say "Bike rule unclear", and a plan with a bike says "Ask the
driver about bikes."). Rail still needed at least hourly midday service, until v0.53.0. Feeds were found
through each agency's site, MDOT MTA's list of Maryland's local systems
(<https://www.mta.maryland.gov/lots>) and the Mobility Database catalog
(`https://files.mobilitydatabase.org/feeds_v2.csv`), which led to the agency's own (or its
vendor's) address; every rule and page below was read 2026-12-18.

| System | Feed | Bike rule, from |
| --- | --- | --- |
| MDOT MTA Commuter Bus | `https://feeds.mta.maryland.gov/gtfs/commuter-bus` | Unclear: <https://www.mta.maryland.gov/bike> names racks on local buses only and no bikes inside |
| Annapolis Transit | the city's ArcGIS item (MDOT MTA's list) | Yes: <https://www.annapolis.gov/2260/About-the-Bike-Annapolis-Initiative> ("Select Annapolis Transit vehicles are equipped with a bike rack"): the feed marks every trip `bikes_allowed` 1, which `trip` reads (the build warns if a `trip` system's feed stops saying) |
| Anne Arundel County buses | `https://passio3.com/AnneC/passioTransit/gtfs/google_transit.zip` | Yes: <https://www.aacounty.org/node/13455> (May 2025): "All county-owned ... buses have bike racks" |
| Towson Loop (Baltimore County) | passio3.com `towson` | Yes: <https://www.baltimorecountymd.gov/county-news/2021/06/23/olszewski-announces-major-updates-for-the-towson-loop-circulator-service>: each bus has a bike rack |
| Charm City Circulator | the city's feed on s3.amazonaws.com (MDOT MTA's list) | Unclear: <https://www.baltimorecity.gov/transportation/charm-city-circulator> says nothing of bikes |
| Harford Transit LINK | passio3.com `harford` | Yes: the county's Ride Guide, <https://www.harfordcountymd.gov/DocumentCenter/View/26384/Ride-Guide---July-2024>: racks on all buses, no e-bikes |
| Carroll Transit | rapid.nationalrtap.org upload 11384 (MDOT MTA's list) | Unclear: <https://carrollcountymd.gov/government/directory/public-works/transit> |
| Charles County VanGO | `https://charlescounty.tripshot.com/v1/gtfs/feed/VanGO` | Unclear: the county's page (refused the cloud) shows only a photo captioned "VanGO Bike Rack" |
| Calvert County | passio3.com `calvertmd` | Unclear: <https://calvertcountymd.gov/1034/Public-Transportation> |
| St. Mary's STS | gis.stmaryscountymd.gov `STS_GTFS_Schedule_11_19_25.zip` | Yes: <https://www.stmaryscountymd.gov/DPW/OurRiders/>: bikes ride in the rear space kept for wheelchairs |
| Washington County Transit (Hagerstown) | rapid.nationalrtap.org upload 11756 | **No**: <https://www.washco-md.net/wp-content/uploads/WCT-Schedule.pdf>: "Bicycles" are "NOT ALLOWED on any WCT vehicle" |
| Allegany County Transit | `https://atcgtfsdownload.itcurves.us/DownloadGtfs` | Unclear: <https://alleganygov.org/315> |
| PanTran (Martinsburg) | rapid.nationalrtap.org upload 11735 | Unclear: <https://eptawv.com/rider-policies> |
| FXBGO (Fredericksburg) | fredericksburgva.gov `FXBGO-GTFS---CY2026` (refused the cloud; from the Mobility Database) | Unclear: racks named only by directories; the city's pages refused the cloud |
| WinTran (Winchester) | data.trilliumtransit.com `wintran-va-us` | Unclear: <https://www.winchesterva.gov/transit> refused the cloud |
| Virginia Regional Transit | data.trilliumtransit.com `vatransit-va-us` | Unclear: <https://vatransit.org/rider-rules/> says nothing of bikes |
| HDPT (Harrisonburg) | passio3.com `harrisonburg` (HDPT's real-time vendor) | Yes: JMU's transit page (HDPT runs JMU's buses), <https://www.jmu.edu/transportation/transit/index.shtml>: racks for two bikes |
| Petersburg Area Transit | data.trilliumtransit.com `petersburg-va-us` | Unclear: <https://petersburgva.gov/Faq.aspx?QID=66> |
| Farmville Area Bus | data.trilliumtransit.com `farmville-va-us` | Unclear: <https://www.farmvilleva.com/> |
| Beaver County (BCTA) | bcta.rideralerts.com `gtfs-zip.ashx` | Unclear: <https://bcta.com/> |
| Butler Transit Authority | butlerivl.availtec.com `gtfs-zip.ashx` | Yes: <https://www.butlertransitauthority.com/Files/Admin/PDFs/Micromobility-Policy.pdf>: a rack on each bus; on commuter buses, the luggage bay |
| New Castle (NCATA) | ncata.rideralerts.com `gtfs-zip.ashx` | Yes: <https://newcastletransit.org/bike-n-bus/>: "All NCATA buses are equipped with bike racks" |
| Westmoreland County Transit | wcta.rideralerts.com `gtfs-zip.ashx` | Unclear: only its 2018 newsletter names racks, on the new buses |
| Mid Mon Valley Transit | mmvta.rideralerts.com `gtfs-zip.ashx` | Unclear: <https://www.mmvta.com/> refused the cloud |
| Freedom Transit (Washington County, PA) | freedom.rideralerts.com `gtfs-zip.ashx` (linked from its site) | Unclear: its riders' guide says nothing of bikes |
| FACT (Fayette County) | fact.rideralerts.com `gtfs-zip.ashx` | Unclear: <https://factbus.com/> |
| IndiGO (Indiana County) | indigobus.availtec.com `gtfs-zip.ashx` | Yes: <https://www.indigobus.com/bike-n-ride>: racks, no bikes inside |
| CamTran (Johnstown) | live.camtranbus.com `gtfs-zip.ashx` | Yes: <https://www.camtranbus.com/services/rider-services/>: racks on all fixed-route buses, no e-bikes |
| Breeze (Sarasota) | `https://breezerider.tripsparkhost.com/gtfs/Static/google_transit.zip` | Yes: Sarasota County's 311 answer, <https://sarasotacountyfl.qscend.com/311/knowledgebase/article/47934>: a rack for two bikes on every bus (the owner's <https://www.scgov.net/government/breeze-transit> refused the cloud) |

The avail/rideralerts feeds mark every trip `bikes_allowed` 0, which GTFS defines as "no
information"; it is not read (only `trip` systems read it).

**E-bikes aboard** (read 2026-12-25). Where the agency's own page bans or limits them, systems.json
has it (`bike.ebike`) and a trip that takes the rider's own e-bike aboard says it. Ride On and St.
Mary's name "motorized bikes", not e-bikes, and are said in those words. Everywhere else nothing is
stated, or e-bikes are allowed (Metrobus, PRT, GRTC, MCAT and CAT say so), and nothing is said.

| System | Said | From |
| --- | --- | --- |
| Light RailLink | E-bikes up to 50 lb (23 kg) only, in the last car. | <https://www.mta.maryland.gov/bike> |
| Metro SubwayLink | E-bikes up to 50 lb (23 kg) only. | <https://www.mta.maryland.gov/bike> |
| LocalLink | E-bikes up to 50 lb (23 kg) only. | <https://www.mta.maryland.gov/bike> |
| MARC | E-bikes up to 50 lb (23 kg) only. | <https://www.mta.maryland.gov/bike>, which names MARC; MARC's own page, <https://www.mta.maryland.gov/MARCbikes>, takes e-bikes on every train and gives no weight |
| Ride On | No motorized bikes. | <https://montgomerycountymd.gov/DOT-Transit/routesandschedules/brochures/bike_program.html> |
| Fairfax Connector | E-bikes up to 50 lb (23 kg) only. | <https://www.fairfaxcounty.gov/connector/new-rider> |
| DASH | E-bikes up to 55 lb (25 kg) only. | <https://www.dashbus.com/bike/> |
| Mountain Line | E-bikes up to 55 lb (25 kg) only. | <https://www.busride.org/bicycles> |
| Harford Transit LINK | No e-bikes. | <https://www.harfordcountymd.gov/DocumentCenter/View/26384/Ride-Guide---July-2024> |
| STS | No motorized bikes. | <https://www.stmaryscountymd.gov/DPW/OurRiders/> |
| BTA | No e-bikes. | <https://www.butlertransitauthority.com/Files/Admin/PDFs/Micromobility-Policy.pdf> |
| IndiGO | No e-bikes. | <https://www.indigobus.com/bike-n-ride> |
| CamTran | No e-bikes. | <https://www.camtranbus.com/services/rider-services/> |
| Blacksburg Transit | No e-bikes. | <https://ridebt.org/bikes-scooters-buses> (read 2026-12-24) |
| DART First State | No e-bikes. | <https://dartfirststate.com/Programs/Bike/pdfs/bikeracks.pdf> (read 2026-12-24) |
| PATCO | E-bikes up to 750 W and 28 mph (45 km/h), UL-listed battery only. | <https://www.ridepatco.org/travel/bicycles.html> (read 2026-12-24) |
| PART | No motorized bikes. | <https://pottstownarearapidtransit.com/downloads/PART_BikeRidePolicy.pdf> (read 2026-12-24) |
| BARTA | No motorized bikes. | <https://www.bartabus.com/service-information/bike-rack-information> (read 2026-12-24) |

- **Not added** (2026-12-18). Demand-response services (Charlotte County, Garrett, Jaunt's, CORTRAN)
  are not timetabled. Miami-Dade's buses do not reach the map. The systems first left out as past
  the map's edge or without a feed (GoPGC, Fairmont, Cecil, Shore Transit, the Tide,
  Roanoke, Blacksburg, Lynchburg) came in v0.53.0 ("Added 2026-12-27", above).

### Limits

- GTFS-Realtime service alerts are not used (WMATA's own live API is, above). The other
  agencies' real-time endpoints cannot be reached from the build environment, and their terms
  have not been checked. Planned closures that an
  agency publishes in its static timetable (`calendar_dates.txt`) are used, but unplanned track
  work is not, except as it shows in WMATA's predicted departures. A plan with a timetable
  departure says "Scheduled service: check for track work and service alerts before you go."

## Street photos (Mapillary, v0.7.0)

- **Data:** Mapillary's Graph API, `GET https://graph.mapillary.com/images` (fields `id`,
  `captured_at`, `compass_angle`, `thumb_1024_url`, `geometry`, `is_pano`, `creator`), asked for
  a box about 200 ft (60 m) across around the point on the road the panel describes.
  <https://www.mapillary.com/developer/api-documentation>.
- **Licence:** the imagery is CC BY-SA 4.0 (<https://www.mapillary.com/terms>).
- Credit: Mapillary (CC BY-SA), linked, with the photo's date and its creator's name where
  Mapillary gives one. Shown under the road panel's photo only.
- **Token:** Mapillary's client access token (`MAPILLARY_ACCESS_TOKEN` on the server; the owner's
  app, no user sign-in), sent only in the `Authorization` header from the server. The server
  fetches the image file from Mapillary's image host (`*.fbcdn.net`) and serves the browser its
  own copy at `/api/street-photo/image/<id>`, so the CSP's `img-src` stays same-origin and the
  browser never contacts Mapillary; a worker that did not show the photo looks its file up
  again at `graph.mapillary.com/<id>`. The panel opens Mapillary's viewer in a new tab; no
  Mapillary script is loaded.
- **Kept:** each answer for an hour in the api's memory; nothing is stored.
- Code: `src/core/street_photo.py`, `frontend/src/lib/streetPhoto.ts`; fixture
  `tests/data/mapillary/`.

## Weather along the route (v0.12.1: NWS alerts, Open-Meteo rain)

Stephen, 2026-10-24: warn of any relevant NWS alert before a ride and during it, linked to the
notice, and say when rain is coming.

- **Alerts:** the National Weather Service's API, `GET https://api.weather.gov/alerts/active?point=lat,lon`
  (<https://www.weather.gov/documentation/services-web-api>): U.S. government open data, "free
  to use for any purpose", no key; the API asks for a User-Agent naming the app. Only the alerts
  that matter on a bike are kept (every Extreme or Severe one, and the heat, wind, fog, ice,
  flood, air-quality advisories and Special Weather Statements; never marine, beach or frost
  ones). Each links to the NWS's page for the place (`forecast.weather.gov/MapClick.php`), its
  hazards at the top.
- **Rain, storms and gales:** Open-Meteo's forecast API, `GET https://api.open-meteo.com/v1/forecast` with
  `minutely_15=precipitation,weather_code,wind_gusts_10m,wind_speed_10m` (<https://open-meteo.com/en/docs>): in North
  America NOAA's HRRR model at 15-minute steps (gusts from NOAA RRFS; the weather code is the hourly one), updated hourly (<https://openmeteo.substack.com/p/sub-hourly-15-minutely-weather-forecasts>).
  Data CC BY 4.0; the free API is for non-commercial apps with no ads or subscriptions, 10,000
  calls a day (<https://open-meteo.com/en/terms>, read 2026-10-24). NOAA's own forecast gives
  rain chances by the hour only, so cannot say "in about 30 minutes".
- Credit: Forecast: Open-Meteo, linked, beside the rain line; the NWS named in each alert's link.
- **Rain in the last day (v0.36.0, Ride weather):** the same hourly call (`past_days=1`) adds
  `et0_fao_evapotranspiration`, the FAO-56 reference evapotranspiration in inches an hour
  (<https://open-meteo.com/en/docs>): how fast open, grassed ground dries. Rain in the 24 hours
  before leaving, less each hour's ET0 (never below none), is the water left: 0.1 in or more left
  = standing water likely; 0.1 in fallen but dried = dirt trails may be soft. Both cut-offs are our
  default, unmeasured; ET0 runs ahead of puddles in shade and behind on dark pavement in sun.
- **Snow and ice (v0.36.0, ice-adjusted routes):** the same hourly call adds `snowfall` (new snow in the hour)
  beside `snow_depth`; rain is `rain` plus `showers`, as `precipitation` counts snow too. With temperature, rain and
  WMO codes 56/57/66/67 (freezing drizzle and rain) they set the ice level (possible / likely / expected) and the ice
  card's reasons (`frontend/src/lib/rideWeather.ts`). New snow under 0.1 in is not said; snow on the ground counts
  from 0.5 in. Our defaults, unmeasured.
- **Checked, not used:** Pirate Weather (minutely precipitation, needs a key:
  <https://pirateweather.readthedocs.io/en/latest/API/>); Google's minute forecast (experimental,
  paid key: <https://developers.google.com/maps/documentation/weather/minute-forecast>); Weatherbit
  minutely (paid: <https://www.weatherbit.io/api/weather-forecast-minutely>).
- **Privacy:** the browser asks this site only (the CSP's `connect-src 'self'` stays). The points
  go in a POST body; the server rounds each to 0.01 degree (about 0.7 mi, 1.1 km) before asking
  either service, so they see this server and a rounded point, never the rider. Answers are kept
  2 minutes in the api's memory by rounded point; nothing is written. Open-Meteo keeps its
  server logs, which can hold the rounded point, for 90 days (its terms).
- Code: `src/core/weather.py`, `frontend/src/lib/weather.ts`.

## Ice on routes (v0.36.0: literature and riders' reports)

- **Why descents and bridges:** FHWA's road weather guidance that bridges freeze before roads (a deck is cooled
  from below), and Niska and Eriksson (2013, VTI), Swedish hospital data on cyclists' injuries by road type: most
  winter cycling injuries are single-bike falls, about 30% of them skids. Cited in `src/routemaker/ice_spots.py`;
  the prices themselves are our defaults, unmeasured.
- **Riders' snow and ice reports (our own data):** reports riders send from Ride
  (`src/core/winter_reports.py`, rules in `src/routemaker/winter_reports.py`): a spot, a day and a level, no account
  or time; shown on the map for a week, deleted after 730 days. No credit; nothing taken from another source.

## DC snow plowing (v0.37.0: DPW plow routes, DDOT snow conditions)

- Credit: Acknowledgements, "DC DPW plow routes and DDOT snow conditions" (<https://snow.dc.gov/>).
- Datasets, all on DC's public map server (<https://maps2.dcgis.dc.gov/dcgis/rest/services>, read
  2026-12-09; `src/core/plowed_streets.py`): DPW's storm events (`DPW/SnowDashboardProduction`
  layer 3) and route completion percentages from the plows' GPS (layer 7); DPW's heavy-plow,
  National Highway System and light-plow routes (`DPW/Hvplowrtes`, `DPW/NHSplowrtes`,
  `DPW/Ltplowrtes`); DDOT's Snow Condition Assessment by block (`DDOT/SnowData` layer 1).
- Use: a street on a plow route at least 95% done, or on a block an inspector saw clear in the last
  24 hours, during a storm and for 48 hours after it, has its steep descents priced as clear on a
  plan for ice; the map's plow layer (`src/routemaker/plowed.py`). The unplowed-street price is
  held off (`UNPLOWED_PRICED`). Read every 10 minutes only when a plan for ice asks; between storms
  only the storm list. The figures are our defaults, unmeasured.
- License: a public map service; no license stated. Nothing is kept beyond the latest copy.

## Known road hazards (v0.10.0: cobblestones, rails in the road)

Read from OpenStreetMap (credited there): `surface=sett`, `cobblestone`,
`cobblestone:flattened` or `unhewn_cobblestone`; `embedded_rails`; and `railway=tram`, an
`embedded=yes` railway or a disused tram line matched onto the road it lies along
(`src/routemaker/hazards.py`, `src/pipeline/hazard_layer.py`). A short reviewed list adds
what OSM may miss (`fixtures/hazards/`), each entry with its source:

- Georgetown's O and P Streets NW, Wisconsin Ave to 35th St, setts and streetcar tracks:
  The Georgetowner, "O and P Streets Project to Mark Completion in a Few Weeks"
  (<https://georgetowner.com/?p=93557>), on DDOT's O and P Streets Rehabilitation Project.
- DC Streetcar's H Street NE and Benning Road NE rails: the line closed on 31 March 2026
  and its rails stay in the street (<https://en.wikipedia.org/wiki/H_Street/Benning_Road_Line>).

Facts only, no data copied. The route network prices a hazard road as LTS 4; its rating is
unchanged, and the map marks it only on a route that rides it.

## The advocacy tools (connector, v0.35.0)

- **U.S. Census Bureau, American Community Survey 5-year estimates** (2020-2024), tables B01003,
  B08301, B25044 and B19013, read from <https://api.census.gov/data/2024/acs/acs5> when the
  connector's `who_lives_along` is called, with the tracts along a line from TIGERweb
  (<https://tigerweb.geo.census.gov/>). Public domain (a U.S. government work). The API needs a
  free key, read from `CENSUS_API_KEY` on the server only. Nothing is kept.
- **Studies** (`mcp/studies.json`, the connector's `studies`): citations and DOI links to
  published papers, each finding paraphrased from its abstract or publisher's record; no text or
  data is copied from them.

## Used inside the project only (no credit)

None of their data is published: no tile, route, fixture or page carries it in bulk
(OWNER-DECISIONS 152, 155, 162), and none is credited as a data source. An owner override row may
cite one, and its road-panel "Why" note may name what the source says for that road as evidence for the owner's
rating, never copying its data verbatim (the owner, 2026-10-31: "Research is fair use, we
aren't sharing their data verbatim, just referencing. Keep them").

- Arlington County's Bike Comfort Index: internal comparison only, held outside the
  repository, while Arlington's terms are pending; cited by the owner's Virginia rows
  (`fixtures/overrides/2026-10-31-owner-virginia-ratings.json`, R2) and by the Arlington
  review rows (`fixtures/overrides/2026-11-03-owner-arlington-bci-review.json`), whose
  road-panel "Why" notes name Arlington's comfort level where ours differs, and by
  `fixtures/overrides/2026-11-12-owner-side-streets-and-arlington-index.json`, whose Why line on
  every matched way ends with the index's level ("agrees" at the same level included) and its
  measured volume where it has one; terms still pending. The owner,
  2026-11-03: citing it is fair use (research, criticism and review); a row's reason
  quotes the index's figures for that way's blocks, and the dataset itself is never copied in.
- Arlington County's Intersection Points
  (<https://arlgis.arlingtonva.us/arcgis/rest/services/Open_Data/od_Intersection_Points/FeatureServer/0>),
  319 signalised intersections (2026-10-19): installable as a signal list
  (`pipeline.agency_signals`) but not read while Arlington's terms are pending (its
  item says only "Please review the Arlington County data disclaimer").
- MDOT's Road Separated Bike Routes web map: check-only (its terms bar trip-planning
  use).

## Default speed limits (state law; facts, no credit)

Where no limit is posted, junction cost reads the state's own law
(`routemaker.stress.statutory_default_mph`). The rating reads DC's figures directly; in
the states' towns it reads figures by road class
(`MD_URBAN_DEFAULT_MPH`, `VA_WV_URBAN_DEFAULT_MPH`, `FL_URBAN_DEFAULT_MPH`,
`PA_URBAN_DEFAULT_MPH`, `NC_URBAN_DEFAULT_MPH`) drawn from these laws:

Each law's page was read 2026-12-16; the northeastern states' and cities' 2026-12-24; the
southeastern states' and Charleston's, and Florida's again (2026 statutes, unchanged), 2027-01-02.

- DC: 20 mph on all streets, 15 in alleys (DDOT, "Speeding laws, fines and safety tips",
  <https://ddot.dc.gov/page/speeding-laws-fines-and-safety-tips>).
- Maryland: Transportation 21-801.1 (MDOT SHA, roads.maryland.gov;
  <https://mgaleg.maryland.gov/mgawebsite/Laws/StatuteText?article=gtr&section=21-801.1&enactments=false>): business district 30;
  residential 30, or 35 divided; elsewhere 50, or 55 divided.
- Virginia: Code of Virginia 46.2-870 to 46.2-878 and 46.2-1300 (VDOT, vdot.virginia.gov;
  <https://law.lis.virginia.gov/vacode/title46.2/chapter8/section46.2-870/>,
  <https://law.lis.virginia.gov/vacode/title46.2/chapter13/section46.2-1300/>):
  25 in business and residence districts, 55 elsewhere, 35 on a road that is not surface
  treated.
- West Virginia: W. Va. Code 17C-6-1(b) (<https://code.wvlegislature.gov/17C-6-1/>, read 2026-10-30):
  25 in a business or residence district, 55 on open country highways; no separate unpaved
  figure.
- Florida: Fla. Stat. 316.183(2) (<https://www.flsenate.gov/Laws/Statutes/2025/316.183>): 30 in a business or
  residence district, 55 elsewhere (`FL_URBAN_DEFAULT_MPH`).
- Pennsylvania (v0.37.0, for the Western Maryland and Pittsburgh area): 75 Pa.C.S.
  3362(a) (<https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=75&div=0&chapter=33&section=62&subsctn=0>): 35 in an urban district, 25 in a residence district on a local road with no route
  number, 55 elsewhere. The 35 and 25 bind only where posted (3362(b)); an unposted town street is
  read at them (the owner, 2026-12-10: "Let's go with the statute speeds";
  `PA_URBAN_DEFAULT_MPH`, `StateLaw.residence_mph`, `src/routemaker/state_law.py`). Sidewalk
  riding (3508, 3511) is in the rater brief's law table.
- New Jersey: N.J.S.A. 39:4-98 (<https://pub.njleg.state.nj.us/statutes/>): 25 in a business or
  residential district, 35 in a suburban one (not held), 50 elsewhere.
- New York: Veh. & Traf. Law 1180(b) (<https://www.nysenate.gov/legislation/laws/VAT/1180>): 55 where no
  other limit is set, in town or out.
- Connecticut: C.G.S. 14-219 (<https://www.cga.ct.gov/2026/sup/chap_248.htm>): 55, in town or out.
- Rhode Island: R.I.G.L. 31-14-2 (<https://webserver.rilegislature.gov/Statutes/TITLE31/31-14/31-14-2.htm>):
  25 in a business or residence district, 50 elsewhere by day (45 at night, not held).
- Massachusetts: M.G.L. c.90 s.17
  (<https://malegislature.gov/Laws/GeneralLaws/PartI/TitleXIV/Chapter90/Section17>): 30 in a thickly settled
  or business district; elsewhere 40, or 50 divided. 25 in the districts of towns that voted it
  (s.17C), held for Boston only.
- Vermont: 23 V.S.A. 1081 (<https://legislature.vermont.gov/statutes/section/23/013/01081>): 50, in
  town or out.
- New Hampshire: RSA 265:60 (<https://gc.nh.gov/rsa/html/XXI/265/265-60.htm>): 30 in a business or urban
  residence district, 55 elsewhere (35 in a rural residence district and on town-maintained roads
  outside the compact part, not held).
- Maine: 29-A M.R.S. 2074 (<https://legislature.maine.gov/statutes/29-A/title29-Asec2074.html>): 25 in a
  business or residential district or built-up portion, 45 elsewhere.
- North Carolina: G.S. 20-141(b)
  (<https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_20/GS_20-141.html>): 35 inside a city or
  town's limits, 55 outside, with no lower figure for a street of homes. RouteMaker reads an unposted
  residential street at 25: our default, not law (`NC_URBAN_DEFAULT_MPH`). Sidewalks: the state bars
  motor vehicles only (G.S. 20-160(b)).
- South Carolina: Code 56-5-1520 (<https://www.scstatehouse.gov/code/t56c005.php>): 30 in an urban
  district, 55 elsewhere, 40 on an unpaved road. A rider may take a stop sign as a yield (56-5-3530,
  2026 Act No. 173, from 2026-05-18). Sidewalks: no state ban on a bicycle (56-5-3835, 56-1-10(28)).
- Georgia: O.C.G.A. 40-6-181: 30 in an urban or residential district, 35 on an unpaved county road, 55
  elsewhere. No vehicle, a bicycle included, may be driven on a sidewalk (40-6-144; 40-1-1), but a town
  may let riders of 12 or younger. Read in an unofficial copy of the code of November 2022
  (<https://unicourt.github.io/cic-code-ga/>); the official one opens in a browser only, so a person
  should confirm both sections there.
- Charleston SC: City Code 19-125, in the police department's pamphlet
  (<https://charleston-sc.gov/DocumentCenter/View/3291>): no riding on sidewalks, but for children of 12
  or younger on wheels of 24 inches or less, a shared path 8 ft or wider, and a sidewalk beside a road
  of 35 mph or more with no bike lane (that last one is not held: an untagged one closes).
- Southeastern city laws not held, for a person to open (they are on code sites we do not read by
  script, or pages that refused us): Atlanta's 25 mph default; sidewalk rules in Columbia, Charlotte,
  Raleigh, Durham, Asheville, Greensboro, Wilmington, Eden (13-29) and Murphy (90.046) NC; Tampa
  (25-185), Orlando (10.15), Miami, Miami Beach, Fort Lauderdale, Jacksonville, Gainesville and Key
  West. St. Petersburg allows riding on any sidewalk.
- New York, Connecticut and Vermont set no town figure. RouteMaker reads an unposted town street
  there by its size, 25, 30 or 35, and 30 for junctions: our default, not law
  (`NO_TOWN_LAW_URBAN_MPH`).
- New York City: 25 on every street unless posted (Veh. & Traf. Law 1642,
  <https://www.nysenate.gov/legislation/laws/VAT/1642>; NYC311,
  <https://portal.311.nyc.gov/article/?kanumber=KA-01368>). Boston: 25 since 2017-01-09 (M.G.L. c.90 s.17C;
  <https://www.boston.gov/departments/transportation/25-boston>). Both are `PLACE_LAW` entries, read inside
  the outlines under "U.S. Census Bureau" above.

## 311 websites (the 311 checklist; facts, no credit)

The 311 checklist (frontend/src/lib/report311Log.ts JURISDICTIONS) names, for each place, the
public website that takes reports of road problems. Each was read on 2026-10-20 from the
jurisdiction's own page that links it:

- DC: 311.dc.gov (ouc.dc.gov/page/311-about). DC's Text to 311 (32311) answered every
  message, even a plain NEW, with only "Welcome to DC311" (a rider's test, 2026-10-20), so the
  app no longer texts it.
- Montgomery County: MC311 (montgomerycountymd.gov/department-transportation/request-road-repairs).
- Prince George's County: PGC311 (princegeorgescountymd.gov, PGC311).
- Baltimore City: Baltimore 311 (baltimorecity.gov/311services).
- Baltimore County: baltimorecountymd.gov/report-problem (streetlights go to BGE).
- Howard County: Tell HoCo (howardcountymd.gov/public-works/pothole-repair).
- Anne Arundel County: aacounty.org's potholes page.
- Frederick County: FCG FixIt (frederickcountymd.gov/8235/FCG-FixIT).
- Carroll County: See Click Report (carrollcountymd.gov/scr; its app takes the report).
- Harford County: You Click We Fix (harfordcountymd.gov/139/Report-a-Concern).
- Charles County: See Click Report (charlescountymd.gov/services/e-services/see-click-report).
- Arlington County: its Online Service Request Tool
  (arlingtonva.us/Government/Topics/Report-Problem/Online-Service-Request-Tool).
- Alexandria: Alex311 (alexandriava.gov/Potholes; Alex311 replaced Call.Click.Connect in 2020).
- City of Fairfax: fairfaxva.gov's Report Road Problems (by phone).
- Falls Church: RequestTracker (fallschurchva.gov/155/Public-Works).
- Manassas: Report a Concern (manassasva.gov/public_works).
- Manassas Park: its Public Works request page.
- Fairfax, Loudoun and Prince William counties: My VDOT (my.vdot.virginia.gov), since VDOT keeps
  their roads (fairfaxcounty.gov/transportation/roads-conditions-maintenance, loudoun.gov/3919).
- Maryland's numbered state roads, and Calvert County, which has no online form: MDOT SHA
  Customer Care (roads.maryland.gov, "Contact Us").

Pennsylvania to Maine (five areas; the first on with v0.53.0, the rest off until built): eight more states and 96 places, the largest
first, and 118 more towns since, each linked in `frontend/src/lib/report311Sites.ts` and read 2026-12-24. NJDOT, MassDOT,
NHDOT, Hartford, Syracuse and Buffalo refuse automated reading (403), so their pages were not opened; they and their
numbers are from a web search of 2026-12: open them by hand before their area goes on. On
2026-12-27, 41 more towns of over 20,000 people in Pennsylvania and South Jersey were added, each
page answering that day; that area's older links were opened again, and all answered but NJDOT's (still
403). Not added, as they refused or bar automated reading: in New Jersey Hamilton (Mercer County),
Monroe (Gloucester County) and Mount Laurel, with Mercer, Atlantic, Cumberland and Salem counties;
in Pennsylvania Lower Merion, Upper Merion, Falls, Radnor, Tredyffrin, Susquehanna, Horsham, Silver
Spring and Springfield (Montgomery County). The
SeeClickFix portals were not opened either: each address is the one the city's own site links.
On 2027-01-01, for the next map, 77 more were added, each page answering that day (21 in New Jersey, 10 in
New York, 23 in Massachusetts, 8 in Connecticut, 5 each in Rhode Island and New Hampshire, 3 in Vermont, 1 in
Maine, and Ferguson Township, Pennsylvania), and the four areas' older links were opened again. NJDOT's,
Hartford's and Syracuse's opened this time, through a web reader. Still for a person to open, as they
refuse automated reading: MassDOT, NHDOT, MaineDOT and Buffalo; and Hoboken's, whose portal page is
gone (404), so its entry is the city's home page until someone finds the new one. Altoona's pothole
form now leads to its Public Works page. Not added, as their sites refused: in New Jersey Newark,
Hamilton (Mercer County), New Brunswick, Montclair and Teaneck; in New York Yonkers, Rochester, Brookhaven,
Binghamton, Greenburgh and East Hampton; in New England Newton, New Bedford, Medford, Brookline,
Arlington, Waltham, New Haven, Stamford, New Britain, West Hartford, Manchester CT, Woonsocket,
Rochester NH, Scarborough and Saco; in Pennsylvania South Whitehall and Upper Macungie.
Everywhere else goes to the state's page.

Which applies to a spot: inside DC from DC's boundary (core/geodata/dc-boundary.geojson); elsewhere
from the county or city the self-hosted Photon names for the spot (OpenStreetMap's administrative
boundaries; core/report_log.py).

North Carolina to Florida (`carolinas`, `georgia`, `florida`; off until built): 3 state road departments and 113
counties and cities, read 2027-01-02. The aim is every county of 250,000 people or more that keeps roads (US Census
Bureau counts), every city of 100,000 or more, and some smaller towns many people ride in. North Carolina's
counties keep no roads, so a place there outside a listed city goes to NCDOT. Florida's state entry now names all
seven FDOT districts. Consolidated governments (Athens-Clarke, Augusta-Richmond, Macon-Bibb, Columbus,
Jacksonville) go by the Census outline, which leaves out the small towns inside them.

Still for a person to open, as they refuse or bar automated reading (their addresses are from a web search or a
link on the place's own site):

- States: GDOT's report page (linked from dot.ga.gov).
- North Carolina: Raleigh, Durham.
- South Carolina: the City of Charleston's request form, and Spartanburg, York and Berkeley counties.
- Florida: Pembroke Pines, Hollywood, Davie, and Brevard, Lake, Leon and Seminole counties.

Atlanta's entry is the city's own page, which links ATL311; ATL311 itself bars automated reading. The SeeClickFix
portals of Davidson, Charleston County, Clayton County and Daytona Beach were not opened: each address is the one
the place's own site links. Not added: Fulton County, Georgia, whose Public Works page has no way to report a road
problem; Huntersville, Greenville and Boone, North Carolina, the City of Spartanburg, South Carolina, and Decatur,
Georgia, whose report pages refused or showed no form. Roads there go to the county or the state.

## WMATA service announcements (facts, no credit)

- Credit: none. Two service changes the Open Data DC Metro layers predate are added
  to a station's lines by hand (`frontend/src/rail-data/metro-line-corrections.json`),
  each with the WMATA announcement it rests on cited in that file and in
  `frontend/src/rail-data/README.md`. What is taken is the fact (which lines stop
  where), not WMATA's text or data, so there is no licence to follow and no credit on
  the map; it is listed here so every source is cited (301).

## Send to Garmin and Send to Wahoo (service APIs; no data taken)

- Credit: on Acknowledgements, as the services the two buttons use: the Garmin Connect
  Developer Program's Courses API and the Wahoo Fitness Cloud API. No data is read from
  either for the map or the routes.
- What it is used for: sending the route shown to the rider's own account, once the rider has
  connected it in Settings. Garmin gets the line as a course (`core.garmin_courses`); Wahoo
  gets a FIT course file (`core.wahoo_routes`). A saved route sent again updates the same
  course or route.
- Terms: each service's developer agreement (Garmin Connect Developer Program, Wahoo API).
- Pages (read 2026-12-16): Garmin's Courses API,
  <https://developer.garmin.com/gc-developer-program/enterprise/courses-api/> (its old
  `gc-developer-program/courses-api/` page is gone); Wahoo's API reference, <https://cloud-api.wahooligan.com/>.
  Partner terms are re-checked before an integration changes (PLAN.md, Working conventions).
- Records: the connections are `core.garmin` and `core.wahoo`. Every route sent to Wahoo is
  remembered on the connection, so deleting the account can take it out of the rider's Wahoo
  app too (the owner, 2026-10-23).

## Links the map offers (no data taken)

- Credit: none; nothing is read from these sites. They are pages the map links to,
  named in text only (trademarks; OWNER-DECISIONS 441), each opened in a new tab with no
  opener or referrer, and only when the rider follows the link (441c).
- **Google Street View** (OWNER-DECISIONS 441): the "Street View" button on the road panel
  and the junction cards is Google's public Maps URL,
  `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=LAT,LON`
  (<https://developers.google.com/maps/documentation/urls/get-started>). No Google code,
  key or request is in the app; the spot is sent to Google only if the rider follows the
  link, which the button's description says, and the road panel's More in view.
- **OpenStreetMap's editor** (OWNER-DECISIONS 441m): the road panel's "Edit in OSM" button
  is `https://www.openstreetmap.org/edit?way=<id>`, the way the panel describes. Editing
  needs the rider's own OpenStreetMap account; the panel says not to copy from Google
  Street View (OpenStreetMap's licence forbids it).
- **WMATA station pages** (441b): `https://www.wmata.com/ridertools/station/<slug>`, the
  slug for each of the 98 Metro stations from the curated table
  `frontend/src/rail-data/wmata-station-slugs.json`, checked once, read only, against
  wmata.com on 2026-10-07 under the owner's permission (441f). WMATA's short station names
  are the pattern ("Rhode Island Av", "Naylor Rd", "U St"); a wrong slug answers 404.
- **MARC Penn Line timetable** (441d, 441e): Maryland Transit Administration,
  <https://www.mta.maryland.gov/schedule/timetable/marc-penn>, checked 2026-10-07 (the
  page lists Perryville to Washington Union Station). Offered at every Penn Line station
  the map draws; only the Penn Line is drawn.
- **MORE trail pages** (OWNER-DECISIONS 454; the owner's defaults of 2026-10-11 for the
  Mountain Bike ride type, docs/MTB-TOPO-PLAN.md, slice 6): the road panel gives a
  mountain-bike trail one link to MORE (Mid-Atlantic Off-Road Enthusiasts): its trail
  system's page, `https://more-mtb.org/products/<slug>`, or MORE's trail guide,
  <https://more-mtb.org/collections/trails>, where the trail's names place it in no system.
  The systems, their slugs and the words they are matched by are in
  `src/routemaker/more_links.py`, from MORE's trail list (pages 1 and 2 of
  <https://more-mtb.org/collections/trails>, read 2026-10-11), limited to systems inside
  the planner's coverage or at its edge; skills parks and pump tracks are left out. Only
  the names and page addresses are kept; no trail data is taken from MORE.
- **Florida trail land managers** (the owner, 2026-12-09, #1562-#1564): in Southwest Florida the
  panel links a mountain-bike trail to its land manager's own page for that trail system instead
  (CREW Land & Water Trust, Lee County Parks, Conservation Collier, Sarasota County Parks, City of
  North Port, Florida State Parks, the Florida Forest Service, the National Park Service, FWC),
  placed by the trail's names, else by the smallest preserve box (OpenStreetMap outlines, read
  2026-12-09) that holds it; `LAND_MANAGERS` in `src/routemaker/more_links.py`. Links only.
- **Virginia trail land managers** (the owner, 2026-12-12: "I don't think MORE tracks mtb trails
  this far south, so let's find a real resource for that"; #1690 and its follow-up): in Virginia
  beyond the home box the panel links a mountain-bike trail to its land manager's own page
  (Virginia State Parks, Albemarle County, the City of Charlottesville, UVA Facilities, James City
  County, Frederick County, the Friends of James River Park, the U.S. Forest Service and
  Massanutten Resort), placed by the trail's names, else by a box around the system's trails on
  the PC's Virginia map (pages and boxes read 2026-12-12; `LAND_MANAGERS["virginia"]` in
  `src/routemaker/more_links.py`). A name another place shares (Belle Isle) or a long trail
  that leaves the manager's land (the Tuscarora) counts only inside its box. Links only.
- **Western Maryland, Pittsburgh and West Virginia trail land managers** (the owner, 2026-12-20:
  "The new areas still point to MORE, which isn't correct"): 118 places, each linked to its
  manager's own page (state parks and forests of Pennsylvania, Maryland and West Virginia,
  Allegheny, Beaver, Washington and Westmoreland counties, Pittsburgh Parks, the PA Game
  Commission, WV DNR, the U.S. Forest Service, the U.S. Fish and Wildlife Service, the National
  Park Service, towns and land trusts), read 2026-12-20. A trail is placed by the
  OpenStreetMap outline of the place that holds it (OSM, read 2026-12-20), the smallest where
  two do; a place's name counts only inside its outline. Unplaced trails get no link.
  `src/core/geodata/land-managers-western-md-pittsburgh.json`, written by
  `scripts/build_land_managers.py`. Links only.
- **More Virginia trail land managers** (the owner, 2026-12-20, as above): 75 more places in
  Virginia beyond the home box (Virginia State Parks, the George Washington National Forest,
  Shenandoah National Park, NPS battlefields, Virginia DWR and Forestry, Richmond, Henrico,
  Chesterfield, Hanover, Albemarle, Charlottesville, Harrisonburg, Williamsburg, Newport News and
  other parks), placed by their OpenStreetMap outlines as above, read 2026-12-20;
  `src/core/geodata/land-managers-virginia.json`. Links only.
- **First land managers for the 2026-12-22 areas** (on since v0.52.0): New River Trail State Park
  (Virginia State Parks, <https://www.dcr.virginia.gov/state-parks/new-river-trail>) for
  `virginia-rest`, New River Gorge (NPS, <https://www.nps.gov/neri/planyourvisit/biking.htm>) for
  `west-virginia`, Tuckahoe State Park (Maryland DNR,
  <https://dnr.maryland.gov/publiclands/Pages/eastern/tuckahoe.aspx>) for `maryland-delaware`,
  each read 2026-12-22 and placed by name; `LAND_MANAGERS` in `src/routemaker/more_links.py`.
  Links only.
- **Pennsylvania to Maine trail land managers** (the first area on with v0.53.0, the rest off until built): 288 entries in five areas (44
  in `pennsylvania-south-jersey`, 35 in `northern-pennsylvania`, 24 in `new-york-city`, 104 in
  `new-england`, 81 in `upstate-new-york`; a place on a border is in both), each linked to its manager's own page (state
  parks and forests, NYS DEC, the National Park Service, counties, towns and land trusts), read
  2026-12-24 and placed by OpenStreetMap outlines read the same day;
  `src/core/geodata/land-managers-<area>.json`, written by `scripts/build_land_managers.py`. Not
  listed, their pages refusing automated reading: Massachusetts DCR's parks, New Jersey's state
  parks, the Allegheny, White Mountain and Green Mountain National Forests, Raystown Lake and New
  York City's parks. Trails there get no link. Links only.
- **North Carolina to Florida trail land managers** (off until built): 105 entries (58 in `carolinas`, 17 in
  `georgia`, 30 in `florida`), each linked to its manager's own page (county tourism's for Gaston County's park and
  a trail club's for Blankets Creek, which it runs), read 2027-01-02. The outlines are OpenStreetMap's, read the same day
  from the public Overpass server at overpass.openstreetmap.fr, except Balm Boyette, the University of West Florida
  and Fire Mountain, which have none and go by their trails' names;
  `src/core/geodata/land-managers-<area>.json`, written by `scripts/build_land_managers.py`. Still for a person to
  open, as these sites refuse or bar automated reading (found by a web search): the Forest Service's biking pages for
  North Carolina, South Carolina, Chattahoochee-Oconee and Florida; Florida State Parks' pages (Jonathan Dickinson,
  Cross Florida Greenway, Alafia River, Oleta River, San Felasco, Wekiwa Springs, Maclay Gardens); and the Florida
  Forest Service's (Withlacoochee, Little Big Econ). Not listed, with no manager's page found on where
  bikes may go: Chicopee Woods, Pyne Road Park, North Cooper Lake Park, Walter B. Williams Park and The Ridge in
  Georgia; The Hulk in Horry County, South Carolina; W. Kerr Scott Reservoir in North Carolina; Amelia Earhart Park,
  Malabar Scrub, Starkey Wilderness Park, Point Washington State Forest and the Escambia, Perdido and Guana river
  wildlife areas in Florida. Trails there get no link. Links only.
