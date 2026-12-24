"""Each state's speed law, in one place: what the classifier and the junction model read an
unposted way at, and which state a point on a shared boundary goes to.

A new state is one `StateLaw` entry here, its extract in the map area that holds it
(`pipeline.source.AREA_STATES`, `GEOFABRIK_REGION`), and its data adapters
(`routemaker.agency_roads.ADAPTERS`); no rating rule names a state.
Every figure is the state's own statute, cited on its entry. The classifier's urban table
(`urban_default_mph`) is the one place a state may read a class below its statute, and only
where its own agency imputes the lower figure (MDOT's LTS method, OWNER-DECISIONS 112).

Read by `routemaker.stress` (`statutory_default_mph`, the unposted reading in `_classify`, the
quiet-residential rule) and `pipeline.states` (boundary rank; a placed state with no entry is
logged).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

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

    `stop_as_yield`: the law lets a rider take a stop sign as a yield sign, at least where the
    road crossed has two lanes or fewer (`core.routing.stop_as_yield`).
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
    stop_as_yield: bool = False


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
# The quiet-residential rule is on in the District only: the 2026-11-01 card kept the
# District's uncounted residential streets at 1, and the 2026-11-09 card kept Maryland's
# and Virginia's uncounted urban streets at 2 (reports/methodology-audit, rating history:
# "Not resolved across states"). Maryland's and Florida's statutes (30 in town) are outside
# the rule's band; Virginia's and West Virginia's (25) are inside it, so turning it on there
# is the owner's call, one field each. Pennsylvania's town figure (35) keeps it off there too,
# though its residential streets read at the residence district's 25: also the owner's call.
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
    )
}

# A state with no entry here (Ohio, Kentucky, Tennessee, North Carolina, New Jersey: neighbors
# whose relations reach the merge only in part) is read at the classifier's generic tables: 30
# mph in town for a class it does not know. That figure ranks it on a boundary (`boundary_rank`).
UNKNOWN_STATE_URBAN_MPH = 30.0


# What a zone value (`maxspeed=US:urban`) is read at where its state has no entry: the
# figures this project read these values at before they were read as law (`tags`).
GENERIC_ZONE_MPH = {"urban": 25.0, "residential": 25.0, "rural": 55.0}
# The zone kinds read as outside a business or residence district.
RURAL_ZONES = frozenset({"rural"})


def law(state: str | None) -> StateLaw | None:
    """The state's law, or None where there is no entry."""
    return STATE_LAW.get(state or "")


def boundary_rank(state: str) -> tuple[float, bool, str]:
    """Sort key for a point on a shared boundary: the state with the higher town default
    first (this project's rule for an ambiguous input, the higher-stress reading), a state
    with a law entry before one without at the same figure, then by code. The District's
    20 ranks last; a state with no entry ranks at the generic tables' 30, before it."""
    entry = law(state)
    mph = entry.statutory_urban_mph[0] if entry else UNKNOWN_STATE_URBAN_MPH
    return (-mph, entry is None, state)
