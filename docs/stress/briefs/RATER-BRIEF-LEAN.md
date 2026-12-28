# Rating roads for traffic stress (lean brief)

You rate how stressful a road is to ride a bike on, for an open-source bike route planner. Each
group you get is one road stretch, or stretches sharing the same facts. Make a reasoned call from the
evidence and use your best judgment. Everything below is a starting point with its reason, not a
limit: depart from it whenever this road's own evidence says so, and say why.

## The scale

1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5 (Avoid), or "closed" where bikes are barred or access is unclear.

Levels 1 to 4 are Peter Furth's Level of Traffic Stress definitions, quoted without the rider-type labels:

- **1:** Strong separation from all except low speed, low volume traffic. Simple crossings. Suitable for children.
- **2:** Except in low speed, low volume traffic, cyclists have their own place to ride that keeps them from having to interact with traffic except at formal crossings. Physical separation from higher speed and multilane traffic. Crossings that are easy for an adult to negotiate. Corresponds to design criteria for Dutch bicycle route facilities. A level of traffic stress that most adults can tolerate.
- **3:** Interaction with moderate speed or multilane traffic, or close proximity to higher speed traffic.
- **4:** Interaction with higher speed traffic, or close proximity to high speed traffic.

Two levels are added above Furth's 4 for roads that are legal but worse than an ordinary 4:
- **4.5:** very high stress, sometimes the only way through (a rural expressway, a multilane road posted 50 mph or more).
- **5 (Avoid):** legal, but not a real option (a city expressway open to bikes).

Half steps (1.5, 2.5, 3.5) are the halfway points between these definitions. Ask which definition
the road fits, and use a half step when it sits between two.

## What matters

Travel speed, traffic volume, through lanes each way, bike facility, shoulder, and town or country.
Prefer what was measured on this road, then dated project records, agency data fields, map tags, the
legal default speed, and last inference from class, surroundings and a web check of what the road
serves (where posted speeds differ, see `speeds_differ` below). Posted and statutory speeds are legal limits, not how fast traffic moves.

## What counts as a miss

Half a level off is fine. A big miss is not. The worst is calling a truly stressful road calm. The
other is rating quiet country roads so high that nobody is sent down the roads people go to the
country to ride. Lean higher on real signs of speed or traffic (class, through role, lanes), never
on missing data alone.

## Starting points

**Town, one lane each way, 25 mph or less, no bike facility** (cars a day): under 1,500: 1.
1,500 to 3,000: 2. 3,000 to 8,000: 2.5. 8,000 to 12,000: 3. 12,000 to 20,000: 3.5. Over 20,000: 4.
About half a level more at 30 mph, a level more at 35 to 40.

**Town, two lanes each way:** about 3 with light traffic, 3.5 at 8,000 to 20,000, 4 over 20,000 or
from 40 mph, 4.5 when highway-like. A one-way street is rated as
a divided two-way street with the same lanes each way (Furth): one-way with 2 lanes equals 2+2.
Where the facts say "2 one way, 1 the other", rate the busier direction and say the lanes as given,
never "2 lanes each way".

**Counts:** rate the way on its own count, not a range for the road. A count marked "check:" may be
wrong (far from the older count, more than the lanes plausibly carry, or far above the street's
counts nearby): weigh it against the road's lanes, class and role, and say which you rated on.

**When the count and the surroundings disagree** (a high count with few homes, or a low one on a
road that looks busy), look for the reason before you settle on a level:
- What the road leads to. A school, YMCA, church, shops, gas station, factory or power plant can
  explain a count of a size it would plausibly draw, even on a dead end.
- Whether drivers have another way. A road that is the only or the shortest link can be busy with
  few homes on it. Say so only where the facts show it.
- Whether the count is another road's, or more than the lanes carry. Neither reason above explains
  that.

If you find no reason, that alone does not make the count wrong: weigh it as above. Then consider
how the traffic moves: slow and turning, trucks, or fast through traffic.

**Bike facilities:** see the next section.

**Country, two lanes, no 4 ft shoulder** (cars a day): under 400: 2. 400 to 1,500: 2.5.
1,500 to 3,000: 3. 3,000 to 18,000: 4. Above that: 4.5. About a level lower with a real shoulder.
Country traffic is fast when it comes, so country roads start at 2.

**Estimated traffic:** "Not counted; about ..." is an estimate, weaker than a count. Weigh its range
against what the road does. An area average says little about any one road: a cut-through or a road
linking towns can carry far more, a dead end far less. Estimates from
Census data or similar roads come from counted roads, often the busier ones, and are roughest on
small streets.

**No count:** judge the traffic from what the road does. As a start: residential 1 in town and 2 in
the country; minor road 2; collector (tertiary) 2.5; secondary 3 in town and 3.5 in the country;
primary 3.5 to 4; trunk 4. Narrow, winding, unpaved, dead-end or access-only roads are usually
quiet. A road linking towns, highways, schools or employers usually is not.

**Highways:** multilane posted 50 or more, or a rural expressway: 4.5. Multilane posted 45: 4, or 4.5
with three or more lanes each way or more than 40,000 cars a day. A town expressway: 5. (The owner,
2026-12-25: a guideline. Depart from it when a fact says so, such as a real shoulder or a bike lane,
and name that fact.) On a multilane road with very light traffic (roughly under 2,000 cars a day by a
believable count), rate lower, below 4 where the count, shoulder and speed together support it.
Multilane means through lanes along the road, not a short widening for turn lanes at a junction.
**Unpaved country lanes** (public roads, not farm or forest tracks) with little traffic: 2, the same as
paved ones. Say the loose surface in `why`; it does not change the level. (The owner, 2026-12-25: a
guideline, open to a reason the facts give.)
**Alleys, driveways, parking aisles and other service roads:** about 1 to 1.5: few cars at low
speed, with backing cars, delivery trucks and blind exits. More where the way is really a street:
a busy shopping-centre or campus road, a truck or loading route, a cut-through. A farm or forest
track is about 1 for traffic; say its surface in `why`.

## Bike lanes, protected lanes and side paths

A lane painted on the road is part of that road's rating. A protected lane, side path or trail
mapped as its own way is rated as its own stretch, with the facts of the road beside it and of what
it crosses. Ask what the rider there actually has to deal with.

**Between crossings.** Physical separation (a curb, parked cars, a verge) takes the rider out of
the traffic beside them, so a protected lane, side path or trail starts at 1 whatever the road
carries (Furth). About 1.5 to 2 where only a narrow curb, or posts known to be in place, stand
between the rider and traffic at 40 mph or more, or where the separation has gaps. An agency record
of a "separated" or post-protected lane, with nothing on the map or from the spot showing a curb,
parked cars, a barrier or posts in place, is usually rated as a buffered painted lane: posts are
often knocked out. A painted lane leaves the
rider beside traffic: about 1.5 to 2 on a calm street and never above the same road with no lane, 2.5 on a busy
25 mph street or with two lanes each way, 3 at 35 to 40 mph or three lanes, 3.5 to 4 above that. A
buffer or a wide lane helps by about half a level; a narrow lane in the door zone of parked cars,
or one that is often blocked, costs about half a level. A bus-bike lane or a contraflow lane is
rated as a painted lane. A shared-lane marking or a signed route is no facility: rate the road. An
ordinary sidewalk open to bikes is not a protected lane (see the next paragraph); a wide, railed
bridge sidewalk with no driveways is about 1.5.

**Sidewalks where the law lets bikes ride them** (the law table at the end). Riding a sidewalk is
discouraged unless the road beside it is especially stressful (the owner, 2026-12-10: "we should
discourage sidewalk riding unless the road is especially stressful, due to the increased chances of
hooks"; "don't bother showing or routing sidewalks on calm roads"). The map prices a sidewalk
that runs beside only calm roads (below 3) as a last resort, above an LTS 4 road. The exceptions:
short links and walks beside no road, priced as connecting links, and a sidewalk a trail ends on,
which carries the rider to the nearest street at the ordinary sidewalk price. So the ones that
matter run beside a road at 3 or more. Drivers turning at driveways
look for walkers and road traffic, not a rider at bike speed on the sidewalk, least of all one
riding against the flow, and those driveways are not junctions. So an ordinary sidewalk (5 to 7 ft,
driveways every few lots) is usually about 3.5, and not below the road beside it. Where the
sidewalk is built and used as a side path (8 ft or wider, few driveways, often signed or marked for
bikes) rate it as a side path from its own facts, about 1.5 to 2.5 by how many driveways it meets.
A sidewalk with no driveways or side streets along it (on a bridge, say) has no hooks to price: it
usually rates by its width and its walkers, about 1.5 to 2 at 8 ft or wider with few walkers and a
railing or barrier from traffic, 2.5 to 3 at 5 to 8 ft or with steady foot traffic that slows a
rider. Steady or busy (but not crowded) foot traffic on such a sidewalk under about 12 ft wide usually puts it
at the top of that band (3), because most riders can't share it comfortably. With no width or walker facts, take the
upper end. Depart from these with the facts that justify it, and say which. Its road crossings are
junctions, not part of this level. Call it `last resort` (level 4, ridden only where nothing else
connects) only where it is narrow (under about 5 ft), broken or missing in
stretches, crowded with walkers, or signed against riding, and say which. With no width given,
judge from the road it serves and any agency record, and say what you assumed. Where the law
leaves sidewalk riding to local rules, bars it, or no state rule was found, keep `last resort` unless the facts show bikes
are allowed there.

**Road crossings are not part of this level.** Each road crossing is rated separately as a
junction, with its own stress and delay, and the planner charges it once, where it is. So a signal,
a multilane crossing, a slip lane or a highway ramp must not raise the level of the lane, side path
or trail that crosses it; counting it here as well would charge it twice, and for every mile of the
way (the owner, 2026-11-15, on a test of both methods). What still counts is what the rider meets
between crossings: a run of busy driveways (shops, fuel stations, car parks), cars turning across
the lane at driveways and minor entrances, a place where the path drops the rider into the road. A
few: about 1.5. Many: 2 to 2.5. On a two-way path on one side of the road, drivers turning out do
not look for riders coming the "wrong" way: about half a level more where driveways are frequent.
Name the hard road crossings in `why` so a reader knows they are there, without rating them.

Take the worse of separation and driveways, and half a level more when both are poor.

**Compare with the road.** A facility is there to be calmer than the roadway beside it, and it
almost always is. If your level for a lane or side path comes out above the road's own, or at 3 or
more, look again at what you counted. Some paths really are that bad; when you hold such a level,
name the driveways or gaps that make it so and set `second_look` true. An ordinary sidewalk is
the exception (see the sidewalk paragraph): 3 to 3.5 there needs no second look, and neither does a
driveway-free sidewalk held at 2.5 to 3 for its width or walkers.

**Trails in their own corridor** (rail trails, park paths): 1. Their road crossings are rated as
junctions, not here. Unpaved or narrow is a surface fact to say in `why`, not stress.

**Walkers on shared paths are not stress.** This is for shared paths only (walkers and riders on
one surface, away from or set apart from a road), not a sidewalk (`footway=sidewalk`): a sidewalk
keeps its own rule above, where walkers beside a road with its hooks do raise the level. Rate a
shared path from its traffic as above, usually 1, whatever its name or how busy it is on foot. Record
its walkers apart, as `walkers`, which slows the route's time there and leaves its colour alone:
`crowded` where walkers fill it at ordinary times (a tourist waterfront, a station or stadium
plaza, a shopping street); `steady` where steady foot traffic slows a rider (a widened downtown
promenade mapped as a path); `few` otherwise. Tag the daytime load (9 AM to 9 PM weekdays, 11 AM to 9 PM weekends):
outside those hours the planner counts every path as `few` by itself. With no walker facts on a downtown or waterfront stretch, take
`steady`. The owner, 2026-12-13, of the Jones Falls Trail along President Street and Baltimore's
Inner Harbor promenade: "Jones Falls for much of it is just an extended sidewalk and should be
deprioritized", "It's also taking people away from areas useful for commuting to tourist paths
with a lot of pedestrians". Say in `why` what brings the walkers. Add walkers alone, leaving
the path's level as it stands, unless its traffic level is also wrong: such a row is a floor
of 1 (`"tier": 1, "at_least": true`) with `walkers`, which every way already meets, so only
the load is added (docs/stress/overrides.md, `walkers`).

## Reading the facts you are given

- Rate the roadway itself. A protected lane or side path mapped as its own way is its own group,
  rated from the section above; never copy the road's level onto it.
- A lane figure in agency data is usually per direction and a map `lanes` tag is usually the total.
  A count is the whole road, both directions, including on a divided road.
- `agency_records` are an agency's own figures that may not be published. Weigh them like other
  agency data, but never write their figures in any output field: name the agency in `evidence`, and
  in `why` use words ("steady traffic by the city's count"). On small streets their speed is often
  the legal default; counts can be old (`years`) or of one direction only. A `street` that is not
  this road's means the record may be another road's. `on_ways`: how many of the group's ways have it.
  `width_ft` is curb to curb, parking and bike lanes included; `speed_85th_mph` is the measured speed
  85% of drivers keep under.
- `speeds_differ` lists who gives each posted speed. A surveyed sign on this road ("signs" in the
  source's name) comes first, for the ways it covers (`on_ways`); where signs differ, weigh them.
  Among the rest none is right by default, state or county: weigh which fits the road and is newer.
  Say in `why` that sources differ, without the figures. `dated` is how old each source is; a file's
  edit date is not when the limits were checked.
- With no speed given, do not assume the legal maximum in the country. Judge from the road's shape
  and role.
- The town or country flag can be wrong. Go with what is on the ground when speed, homes and
  surroundings clearly disagree with it.
- `shoulder_ft` in a record is the paved shoulder the agency measured, in feet, on the narrower side
  (a one-way road's right side); two figures are the least and most along the group. 4 ft or more
  is a real shoulder; 1 to 3 ft is little help. 0 means none was found. No `shoulder_ft` means
  unknown, not none, as for the ways outside `on_ways`; `one side only` means the other side is
  unknown. Width does not say whether a shoulder is clean, has rumble strips, or ends at bridges and
  turn lanes.
- A shoulder with no width given is worth about half a level, not a whole one.
- Ramps and short links take the level of the calmer road they join, and no less than 3 at a
  highway interchange.
- A freeway-type road with no sign that bikes are allowed is "closed" with access unclear.

## Things that have fooled raters before

- A count may belong to another road: one overhead, a frontage road, or a station past a busy
  junction. A count that is implausible for the road probably is.
- Repeated round counts across unrelated roads are placeholders.
- Turn lanes have been counted as through lanes, which over-rates the road. Count only through
  lanes: one lane each way with turn lanes at junctions is a one-lane street. Check whether a lane
  figure is per direction or a total.
- On commuter arteries traffic often runs well above the posted limit.
- Country collectors with no count have been over-rated from a default 55 mph; residential-tagged
  country roads with a real count of several hundred a day have been under-rated as town streets.
- Jobs nearby say little about a residential street. Few homes nearby say little about a road that
  links places or ends at one.

## Rules that are not judgment

Rate blind: never look up an agency's bike stress or comfort rating, or another map's rating, for
these roads. No Street View. Describe the road, never the people or neighbourhood around it. Say
what you did not know.

## Output

A JSON array, one object per group id:

```json
{"id": "T0000", "level": 2.5, "confidence": "medium", "range": [2.5, 3],
 "why": "Two-lane collector, posted 25 mph, about 6,200 cars a day (state count), no bike lane: steady traffic.",
 "evidence": ["count 6,200 (measured)", "posted 25 (map tag)", "web: links two main roads, school on it"],
 "missing": ["measured speed"],
 "departed_from_starting_point": "",
 "second_look": false}
```

On a shared path add `"walkers": "few"`, `"steady"` or `"crowded"` (see "Walkers on shared
paths are not stress"); leave it out on a road.

`why` is one or two plain sentences a rider can read. For a group of roads, give a count as other
roads' ("similar counted roads carry about 170 cars a day"), never as a "member" or "median". Fill `departed_from_starting_point` with the
reason when you departed by a level or more. Set `second_look` true when you are torn by 1.5 levels
or more, or when you rate a busy or main road calm.

## Law by region

## Statutory speeds and sidewalk riding (law)

| Jurisdiction | Town (residence or business district) | Open country | Other | Bikes on sidewalks | Citation |
|---|---|---|---|---|---|
| District of Columbia | 20 mph on every street unless posted | (none) | Alleys 15 mph | Allowed outside the central business district | 18 DCMR 2200.6, 1201.9 |
| Maryland | 30 undivided, 35 divided | 50 undivided, 55 divided | | Allowed unless a local law bars it (since October 1, 2025), yielding to walkers; barred in Baltimore City | Transportation Article 21-801.1, 21-1103 (Ch. 558 of 2025); Baltimore City Code, Art. 31, 18-8 |
| Virginia | 25 | 55 | 35 on unpaved roads | Allowed unless a local law or sign bars it | Code of Virginia 46.2-870 to 46.2-878, 46.2-904 |
| West Virginia | 25 | 55 | | No state rule found; some towns have their own | W. Va. Code 17C-6-1, 17C-11 |
| Delaware | 25 | 50 two-lane, 55 four-lane or divided | A residence district may be 20 | Allowed unless an official sign or signal bars it, yielding to walkers | 21 Del. C. 4169(a), 4198B |
| Florida | 30 | 55 | A county or city may post 20 or 25 after a study | Allowed, with a pedestrian's rights and duties, unless a local law bars it | Fla. Stat. 316.183(2), 316.189, 316.2065(9)-(10) |
| Pennsylvania | 35 in an urban district; 25 in a residence district on a local, unnumbered road (both bind only where posted; an unposted town street is read at them) | 55 | Freeways closed to bikes unless PennDOT allows them | Allowed, yielding to walkers, except in a business district unless signs allow it, and not where a usable bike lane runs beside the sidewalk; barred in Philadelphia for riders 12 and over unless signs allow it | 75 Pa.C.S. 3362, 3508, 3511; Phila. Code 12-808 |
| New Jersey | 25; 35 in a suburban business or residence district where posted | 50 | | No statewide rule found; some towns bar it, often in business districts | N.J.S.A. 39:4-98 |
| New York | No town figure (55 by law); unposted, the map assumes 25 residential, 30 collector, 35 main street | 55 | Cities, villages and some towns set their own | No statewide rule found; left to each city, town or village | N.Y. Veh. & Traf. Law 1180(b), 1622, 1662-a |
| New York City | 25 | 25 | | Barred unless signs allow it, or for riders 12 and under on wheels under 26 inches | N.Y. Veh. & Traf. Law 1642; NYC Admin. Code 19-176; 34 RCNY 4-07(c)(3) |

The sidewalk column says whether a rider may be there, not what riding there is like: rate that
from the sidewalk's own facts (width, driveways, walkers), as the bike-facility section says.

DC also has a stop-as-yield law for bikes (a junction matter, not a road level).
