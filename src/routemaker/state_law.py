"""Each state's speed law, in one place: what the classifier and the junction model read an
unposted way at, and which state a point on a shared boundary goes to. A city whose law sets
its own default speed, or bars riding on its sidewalks, has a `PLACE_LAW` entry, read in its
state's place inside its outline.

A new state is one `StateLaw` entry here, its extract in the map area that holds it
(`pipeline.source.AREA_STATES`, `GEOFABRIK_REGION`), and its data adapters
(`routemaker.agency_roads.ADAPTERS`); no rating rule names a state.
Every figure is the state's own statute, cited on its entry, but the town figure of a state
whose law sets none (`NO_TOWN_LAW_URBAN_MPH`), which is our default. The classifier's urban table
(`urban_default_mph`) is the one place a state may read a class below its statute, and only
where its own agency imputes the lower figure (MDOT's LTS method, OWNER-DECISIONS 112).

Read by `routemaker.stress` (`statutory_default_mph`, the unposted reading in `_classify`, the
quiet-residential rule) and `pipeline.states` (boundary rank; a placed state with no entry is
logged).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

# The District's statutory default (OWNER-DECISIONS 108: "the default speed
# limit in DC on all streets and highways is 20 mph, or 15 mph in alleys";
# DDOT, "Speeding laws, fines and safety tips",
# https://ddot.dc.gov/page/speeding-laws-fines-and-safety-tips). Inside the
# District a way with no posted limit is read at these, whatever its class.
DC_DEFAULT_MPH = 20.0
DC_ALLEY_MPH = 15.0

# Maryland's and Virginia's, in their urban areas (OWNER-DECISIONS 112: "Use MD
# and VA defaults there"): 25 mph on residential streets, 30 on minor through
# roads, 35 on major roads - MDOT's own imputation for local roads and
# collectors (MDOT LTS methodology), as the literature review proposed. Other
# classes, and every class outside the urban areas, keep the classifier's own tables
# (`stress.DEFAULT_MAXSPEED_MPH_URBAN` and `_RURAL`): the rural figures are the states'
# statutory ones, which the rural references depend on, and the owner's answer was about
# the urban roads in question.
MD_URBAN_DEFAULT_MPH = {
    "residential": 25.0,
    "unclassified": 30.0,
    "tertiary": 30.0,
    "tertiary_link": 30.0,
    "secondary": 35.0,
    "secondary_link": 35.0,
    "primary": 35.0,
    "primary_link": 35.0,
}
# Virginia's and West Virginia's urban minor roads at their law's 25 (Code of
# Virginia 46.2-870, W. Va. Code 17C-6-1: 25 in a business or residence district),
# where Maryland keeps MDOT's 30, which is its own law's business-district figure
# (the owner, 2026-10-31: the same rules everywhere, the state's own law where it
# differs). An agency's posted figure, where the map has one, outranks both.
VA_WV_URBAN_DEFAULT_MPH = {
    **MD_URBAN_DEFAULT_MPH,
    "unclassified": 25.0,
    "tertiary": 25.0,
    "tertiary_link": 25.0,
}
# Florida's urban minor roads at its law's 30 (Fla. Stat. 316.183(2): 30 in a business
# or residence district; 316.189: 30 inside a municipality; a county or city may post 20
# or 25 on a local street after a study, which the posted figure then says). Residential
# streets too, where Maryland's table has 25: Florida's law sets no lower default.
FL_URBAN_DEFAULT_MPH = {
    **MD_URBAN_DEFAULT_MPH,
    "residential": 30.0,
    "unclassified": 30.0,
    "tertiary": 30.0,
    "tertiary_link": 30.0,
}

# Delaware's (21 Del. C. 4169(a), https://delcode.delaware.gov/title21/c041/sc08/index.html): 25
# in a business district; in a residence district "20 or 25 ... at the discretion of the agency
# owning the roadway", read at 25 (the higher-stress reading: the 20 holds only where the owner
# posts it); 50 on a 2-lane road and 55 on a 4-lane or divided road elsewhere. The entry reads
# undivided at 50 and divided at 55: an undivided 4-lane road outside town, 55 by the statute,
# reads at 50, as no field here counts lanes (the owner's call whether to add one; 2026-12-22).
# Town classes as Virginia's and West Virginia's: the same 25.

# Pennsylvania's (75 Pa.C.S. 3362(a)): 35 in an urban district, 25 in a residence district on a
# highway that is not a numbered traffic route and that PennDOT classes as local, 55 elsewhere.
# Section 3362(b) makes the 35 and the 25 effective only where posted, so the letter of the law
# leaves an unposted town street at 55; read so, every unposted street in Pittsburgh would rate
# as an open-country road. These are read instead as the figures the law sets for posting a
# town street (the owner, 2026-12-10: "Let's go with the statute speeds"): local
# streets with no route number (OSM's residential and unclassified) at the residence
# district's 25 (`StateLaw.residence_mph`), every other town class at the urban district's
# 35. A posted figure, OSM's (PennDOT's once its adapter is built), outranks both.
PA_URBAN_DEFAULT_MPH = {
    **MD_URBAN_DEFAULT_MPH,
    "unclassified": 25.0,
    "tertiary": 35.0,
    "tertiary_link": 35.0,
}
# North Carolina's (G.S. 20-141(b)): 35 inside a city or town's limits, 55 outside, and no lower
# figure for a street of homes, so each town posts its own. By the letter every unposted street of
# homes would read at 35. OUR DEFAULT, NOT LAW, for those alone (OSM's residential): 25, as in
# Maryland's table, the owner's to change. Every other class reads the law's 35. The law's line is
# the town limit; this reads the Census urban area, as in every state.
NC_URBAN_DEFAULT_MPH = {
    **dict.fromkeys(MD_URBAN_DEFAULT_MPH, 35.0),
    "residential": 25.0,
}
# OUR DEFAULT, NOT LAW, for a town street in New York, Connecticut and Vermont (the
# coordinator's call, 2026-12-24, not the owner's). Their law sets one figure for every road
# with no other limit, in town or out (55, 55 and 50), and leaves lower ones to each city, town
# and village, which nearly always sets one: read by the letter, every unposted village street
# would rate as an open-country road. So town streets read Maryland's table by street size (25
# residential, 30 minor, 35 major), and the one figure a law entry needs (the junction model's,
# and the boundary rank's) is 30, that table's middle. A posted figure outranks both.
NO_TOWN_LAW_URBAN_MPH = (30.0, 30.0)
# The classes read as a residence district's local street where a state's law sets a figure
# of its own there (`StateLaw.residence_mph`), unless the way carries a route number.
RESIDENCE_HIGHWAYS = frozenset({"residential", "unclassified", "living_street"})


@dataclass(frozen=True)
class StateLaw:
    """One state's law for a way with no posted limit.

    `statutory_urban_mph` and `statutory_other_mph` are (undivided, divided): inside a
    business or residence district (read as inside an urban area) and elsewhere; divided
    is a carriageway of a divided road (`routemaker.divided`). `statutory_unpaved_mph` is
    a lower figure the law sets on a road that is not surface treated. `everywhere_mph`
    is a default the law sets on every road whatever its class or setting, which the
    classifier reads too (the District's 20), with `alley_mph` on an alley.

    `residence_mph` is a lower figure the law sets in a residence district on a local street
    with no route number (`RESIDENCE_HIGHWAYS`; Pennsylvania's 25, 75 Pa.C.S. 3362(a)(1.2)),
    which the town figure does not cover.

    `quiet_residential`: the state's uncounted residential streets are read on Furth's
    unlaned row (`stress.QUIET_RESIDENTIAL_RULE`). It takes effect only where the
    statute's town figure is within that row's band, so an entry cannot turn it on where
    the law sets a higher default (`stress.quiet_residential_applies`).

    `no_riding_business_sidewalks`: the law bars riding a bicycle on a sidewalk in a business
    district, so the rebuild closes those sidewalks (`pipeline.business_districts`, which
    measures a district as Pennsylvania's 75 Pa.C.S. 102 defines it).

    `no_riding_sidewalks`: the law bars an adult from riding on any sidewalk, so the rebuild
    closes them all (`pipeline.business_districts.banned`).

    `stop_as_yield`: the law lets a rider take a stop sign as a yield sign, at least where the
    road crossed has two lanes or fewer (`core.routing.stop_as_yield`).

    `place_in` is set on a city's entry only (`PLACE_LAW`): the state it lies in.
    """

    code: str
    name: str
    statutory_urban_mph: tuple[float, float]
    statutory_other_mph: tuple[float, float]
    source: str
    statutory_unpaved_mph: float | None = None
    everywhere_mph: float | None = None
    alley_mph: float | None = None
    residence_mph: float | None = None
    urban_default_mph: Mapping[str, float] = field(default_factory=dict)
    quiet_residential: bool = False
    no_riding_business_sidewalks: bool = False
    no_riding_sidewalks: bool = False
    stop_as_yield: bool = False
    place_in: str | None = None


# Maryland, Transportation 21-801.1 (MDOT SHA,
# https://roads.maryland.gov/mdotsha/pages/Index.aspx?PageId=295): business
# district 30; residential undivided 30, divided 35; other undivided 50, divided
# 55. Virginia, Code of Virginia 46.2-870 to 46.2-878 and 46.2-1300 (VDOT,
# https://www.vdot.virginia.gov/about/our-system/highways/speed-limits/): 25 in
# business and residence districts, 55 elsewhere, 35 on a highway that is not
# surface treated. West Virginia, W. Va. Code 17C-6-1(b): 25 in a business or residence
# district, 55 on open country highways, with no separate figure for an unpaved road: the
# same figures as Virginia, so West Virginia is read as Virginia is, in the classifier's
# urban table too (the owner, 2026-10-31: the rules are to be the same everywhere unless
# the law or the road differs). Florida, Fla. Stat. 316.183(2)
# (https://flsenate.gov/Laws/Statutes/2025/316.183): 30 in a business or residence
# district, 55 at all other locations, divided or not. Pennsylvania, 75 Pa.C.S. 3362(a): 35 in an
# urban district, 25 in a residence district on a local road, 55 elsewhere (see
# PA_URBAN_DEFAULT_MPH for the posting rule and how an unposted town street is read).
#
# The northeastern states (read 2026-12-24, on each legislature's own site; docs/SOURCES.md has
# the pages), each at (undivided, divided). What an entry does not hold:
# - New Jersey: a third tier, 35 in a suburban business or residence district (homes or shops on
#   over 660 ft of a quarter mile of road). Its town figure is read there; the town table's 35 on
#   secondary and primary roads is the closest this comes.
# - Rhode Island: 45 at night outside a district.
# - Massachusetts: 25 in the districts of the towns that voted it (M.G.L. c.90 s.17C), but for
#   Boston (`PLACE_LAW`).
# - Vermont: 35 to 50 on a town's gravel roads where the town votes it, which is no default.
# - New Hampshire: 35 in a rural residence district and on a town-maintained (class V) road
#   outside a town's compact part. OSM does not say who maintains a road, so the junction model
#   reads such a road at 55, as it does Virginia's and West Virginia's.
#
# The southeastern states (read 2027-01-02; docs/SOURCES.md has the pages). What an entry does
# not hold:
# - North Carolina: the sidewalk bans its towns set; the state's own bars motor vehicles only
#   (G.S. 20-160(b)).
# - South Carolina: sidewalks are each city's to rule on. The state's ban on driving there
#   (56-5-3835) leaves out a device moved by human power (56-1-10(28)).
# - Georgia: "no person shall drive any vehicle upon a sidewalk" (O.C.G.A. 40-6-144) has no
#   exception for a bicycle, but for a rider of 12 or younger where a town allows it.
# - Florida: the same figures hold statewide (read again in the 2026 statutes), a rider may use a
#   sidewalk (316.2065(9)), and a town may bar it (316.2065(10)).
# Outside town the classifier reads its own rural tables whatever the state's figure, so none of
# these raises a gravel or quiet country road (the owner, 2026-10-13: "We shouldn't overrate
# sparsely used rural roads").
#
# The quiet-residential rule is on in the District only: the 2026-11-01 card kept the
# District's uncounted residential streets at 1, and the 2026-11-09 card kept Maryland's
# and Virginia's uncounted urban streets at 2 (reports/methodology-audit, rating history:
# "Not resolved across states"). Maryland's and Florida's statutes (30 in town) are outside
# the rule's band; Virginia's and West Virginia's (25) are inside it, so turning it on there
# is the owner's call, one field each. Pennsylvania's town figure (35) keeps it off there too,
# though its residential streets read at the residence district's 25: also the owner's call. It
# is off in the northeastern states and cities too, until he says otherwise.
STATE_LAW: dict[str, StateLaw] = {
    law.code: law
    for law in (
        StateLaw(
            "DC",
            "District of Columbia",
            statutory_urban_mph=(DC_DEFAULT_MPH, DC_DEFAULT_MPH),
            statutory_other_mph=(DC_DEFAULT_MPH, DC_DEFAULT_MPH),
            everywhere_mph=DC_DEFAULT_MPH,
            alley_mph=DC_ALLEY_MPH,
            quiet_residential=True,
            source="DDOT, https://ddot.dc.gov/page/speeding-laws-fines-and-safety-tips",
            stop_as_yield=True,  # D.C. Law 24-214
        ),
        StateLaw(
            "MD",
            "Maryland",
            statutory_urban_mph=(30.0, 35.0),
            statutory_other_mph=(50.0, 55.0),
            urban_default_mph=MD_URBAN_DEFAULT_MPH,
            source="Md. Code, Transportation 21-801.1",
        ),
        StateLaw(
            "VA",
            "Virginia",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(55.0, 55.0),
            statutory_unpaved_mph=35.0,
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="Code of Virginia 46.2-870 to 46.2-878, 46.2-1300",
        ),
        StateLaw(
            "WV",
            "West Virginia",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="W. Va. Code 17C-6-1(b)",
        ),
        StateLaw(
            "FL",
            "Florida",
            statutory_urban_mph=(30.0, 30.0),
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=FL_URBAN_DEFAULT_MPH,
            source="Fla. Stat. 316.183(2), 316.189",
        ),
        StateLaw(
            "PA",
            "Pennsylvania",
            statutory_urban_mph=(35.0, 35.0),
            statutory_other_mph=(55.0, 55.0),
            residence_mph=25.0,
            urban_default_mph=PA_URBAN_DEFAULT_MPH,
            source="75 Pa.C.S. 3362(a)",
            no_riding_business_sidewalks=True,  # 75 Pa.C.S. 3508(b)
        ),
        StateLaw(
            "DE",
            "Delaware",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(50.0, 55.0),
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="21 Del. C. 4169(a)",
            stop_as_yield=True,  # 21 Del. C. 4196A(c)
        ),
        StateLaw(
            "NJ",
            "New Jersey",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(50.0, 50.0),
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="N.J.S.A. 39:4-98",
        ),
        StateLaw(
            "NY",
            "New York",
            statutory_urban_mph=NO_TOWN_LAW_URBAN_MPH,  # our default, not law
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=MD_URBAN_DEFAULT_MPH,  # our default, not law
            source="N.Y. Veh. & Traf. Law 1180(b) (55 everywhere; no town figure)",
        ),
        StateLaw(
            "CT",
            "Connecticut",
            statutory_urban_mph=NO_TOWN_LAW_URBAN_MPH,  # our default, not law
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=MD_URBAN_DEFAULT_MPH,  # our default, not law
            source="C.G.S. 14-219(a) (55 everywhere; no town figure)",
        ),
        StateLaw(
            "RI",
            "Rhode Island",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(50.0, 50.0),
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="R.I.G.L. 31-14-2",
        ),
        StateLaw(
            "MA",
            "Massachusetts",
            statutory_urban_mph=(30.0, 30.0),
            statutory_other_mph=(40.0, 50.0),
            urban_default_mph=FL_URBAN_DEFAULT_MPH,
            source="M.G.L. c.90 s.17",
        ),
        StateLaw(
            "VT",
            "Vermont",
            statutory_urban_mph=NO_TOWN_LAW_URBAN_MPH,  # our default, not law
            statutory_other_mph=(50.0, 50.0),
            urban_default_mph=MD_URBAN_DEFAULT_MPH,  # our default, not law
            source="23 V.S.A. 1081 (50 everywhere; no town figure)",
        ),
        StateLaw(
            "NH",
            "New Hampshire",
            statutory_urban_mph=(30.0, 30.0),
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=FL_URBAN_DEFAULT_MPH,
            source="N.H. RSA 265:60",
            # Our reading of RSA 265:26-a (no vehicle on a sidewalk) and 265:143 (a rider has a
            # driver's duties); neither names bicycles on sidewalks (docs/SOURCES.md).
            no_riding_sidewalks=True,
        ),
        StateLaw(
            "ME",
            "Maine",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(45.0, 45.0),
            urban_default_mph=VA_WV_URBAN_DEFAULT_MPH,
            source="29-A M.R.S. 2074",
        ),
        StateLaw(
            "NC",
            "North Carolina",
            statutory_urban_mph=(35.0, 35.0),
            statutory_other_mph=(55.0, 55.0),
            urban_default_mph=NC_URBAN_DEFAULT_MPH,  # residential: our default, not law
            source="N.C. G.S. 20-141(b)",
        ),
        StateLaw(
            "SC",
            "South Carolina",
            statutory_urban_mph=(30.0, 30.0),
            statutory_other_mph=(55.0, 55.0),
            statutory_unpaved_mph=40.0,
            urban_default_mph=FL_URBAN_DEFAULT_MPH,
            source="S.C. Code 56-5-1520",
            stop_as_yield=True,  # S.C. Code 56-5-3530 (2026 Act No. 173), from 2026-05-18
        ),
        StateLaw(
            "GA",
            "Georgia",
            statutory_urban_mph=(30.0, 30.0),
            statutory_other_mph=(55.0, 55.0),
            statutory_unpaved_mph=35.0,
            urban_default_mph=FL_URBAN_DEFAULT_MPH,
            source="O.C.G.A. 40-6-181",
            no_riding_sidewalks=True,  # O.C.G.A. 40-6-144
        ),
    )
}

# Cities whose law sets a default speed or a sidewalk ban of their own, by a code that starts with
# the state's: read in place of the state's inside the city's outline (`pipeline.states.way_places`;
# `core/geodata/place-outlines.geojson`, US Census places). The law's figures, not a rating
# choice. New York City: 25 on every street where nothing else is posted; a driveway,
# alley or track keeps the generic table's lower figure, as in every state. Boston: 25 since
# 2017-01-09 on any way in a thickly settled or business district that is not a state highway; OSM
# does not say which are, so a trunk road keeps the generic table's figure. Philadelphia
# and Baltimore: the state's speeds. Both, and New York City, bar riding on sidewalks (the owner
# chose to follow Baltimore's ban, 2026-12-24). Charleston: the state's speeds and the city's own
# sidewalk ban, which leaves out a sidewalk beside a road of 35 mph or more with no bike lane; no
# field here holds that, so an untagged one closes too. A sidewalk tagged open to bikes stays open.
# A new city is an entry here and its outline in that file.
PLACE_LAW: dict[str, StateLaw] = {
    law.code: law
    for law in (
        StateLaw(
            "NY-NYC",
            "New York City",
            place_in="NY",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(25.0, 25.0),
            urban_default_mph=dict.fromkeys((*MD_URBAN_DEFAULT_MPH, "trunk", "trunk_link"), 25.0),
            source="N.Y. Veh. & Traf. Law 1642; "
            "https://portal.311.nyc.gov/article/?kanumber=KA-01368",
            no_riding_sidewalks=True,  # 34 RCNY 4-07(c)(3); NYC Admin. Code 19-176
        ),
        StateLaw(
            "MA-BOS",
            "Boston",
            place_in="MA",
            statutory_urban_mph=(25.0, 25.0),
            statutory_other_mph=(40.0, 50.0),
            urban_default_mph=dict.fromkeys(MD_URBAN_DEFAULT_MPH, 25.0),
            source="M.G.L. c.90 s.17C; https://www.boston.gov/departments/transportation/25-boston",
        ),
        replace(
            STATE_LAW["PA"],
            code="PA-PHL",
            name="Philadelphia",
            place_in="PA",
            no_riding_sidewalks=True,  # Phila. Code 12-808
        ),
        replace(
            STATE_LAW["MD"],
            code="MD-BAL",
            name="Baltimore",
            place_in="MD",
            no_riding_sidewalks=True,  # Baltimore City Code, Art. 31, 18-8
        ),
        replace(
            STATE_LAW["SC"],
            code="SC-CHS",
            name="Charleston",
            place_in="SC",
            no_riding_sidewalks=True,  # Charleston City Code 19-125
        ),
    )
}

# Every state's postal code and the District's, for reading a road number ("NJ 29") wherever it
# is met (`pipeline.restricted_areas.PUBLIC_REF`, `hpms`, `core.ratings_set`), speed law or not.
US_STATE_CODES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)

# A state with no entry here (Ohio, Kentucky, Tennessee, Alabama: neighbors
# whose relations reach the merge only in part) is read at the classifier's generic tables: 30
# mph in town for a class it does not know. That figure ranks it on a boundary (`boundary_rank`).
UNKNOWN_STATE_URBAN_MPH = 30.0


# What a zone value (`maxspeed=US:urban`) is read at where its state has no entry: the
# figures this project read these values at before they were read as law (`tags`).
GENERIC_ZONE_MPH = {"urban": 25.0, "residential": 25.0, "rural": 55.0}
# The zone kinds read as outside a business or residence district.
RURAL_ZONES = frozenset({"rural"})


def law(state: str | None) -> StateLaw | None:
    """The state's law, or a city's (`PLACE_LAW`), or None where there is no entry."""
    return STATE_LAW.get(state or "") or PLACE_LAW.get(state or "")


def boundary_rank(state: str) -> tuple[float, bool, str]:
    """Sort key for a point on a shared boundary: the state with the higher town default
    first (this project's rule for an ambiguous input, the higher-stress reading), a state
    with a law entry before one without at the same figure, then by code. The District's
    20 ranks last; a state with no entry ranks at the generic tables' 30, before it."""
    entry = law(state)
    mph = entry.statutory_urban_mph[0] if entry else UNKNOWN_STATE_URBAN_MPH
    return (-mph, entry is None, state)
