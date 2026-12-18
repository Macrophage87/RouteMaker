"""The National Park Service units in the areas RouteMaker covers or is building, whose alerts
the closure agent reads (`core.closure_agent`, v0.44.0).

The owner, 2026-12-18: "Add all the areas we cover now. There's quite a lot more in the next map
build." Made on 2026-12-18 from the NPS Data API's parks
(`/api/v1/parks?stateCode=DC,MD,VA,WV,PA,FL`, 113 units): kept, each unit whose centre is in an
area's boxes (`config.settings.KNOWN_COVERAGE_AREAS`, config/areas/*.json), each that runs
through one from outside (the Appalachian, Potomac Heritage and North Country trails, the C&O
Canal, Everglades by Shark Valley, De Soto by Sarasota) and every Virginia unit (the whole state
is the joined area's next step). Left out: units that are a single building (a house, a
theatre), routes drawn only on the map (the national historic trails other than these, the
Chesapeake Bay office) and those in no area (Philadelphia, Gettysburg, southern West Virginia,
the rest of Florida). Codes, names and areas only: nothing personal.
"""

from __future__ import annotations

from dataclasses import dataclass

DC_BALTIMORE = "dc-baltimore"
VIRGINIA = "virginia"
WESTERN_MD_PITTSBURGH = "western-md-pittsburgh"
SOUTHWEST_FLORIDA = "southwest-florida"


@dataclass(frozen=True)
class NpsUnit:
    code: str  # the NPS park code ("rocr")
    name: str
    area: str  # the RouteMaker area it is in or runs through
    place: str  # where its places are, for the map search ("Virginia")

    @property
    def page(self) -> str:
        """The park's home page, which shows its alerts: the link a rider is given."""
        return f"https://www.nps.gov/{self.code}/index.htm"


UNITS = (
    # Washington, DC to Baltimore (with the home box's Virginia, Shenandoah and Harpers Ferry).
    NpsUnit("rocr", "Rock Creek Park", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("nama", "National Mall and Memorial Parks", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("gwmp", "George Washington Memorial Parkway", DC_BALTIMORE, "Virginia and Maryland"),
    NpsUnit("choh", "Chesapeake & Ohio Canal National Historical Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("anac", "Anacostia Park", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("cahi", "Capitol Hill Parks", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("coga", "Constitution Gardens", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("dsds", "Desert Shield and Desert Storm Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("ddem", "Dwight D. Eisenhower Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("fodu", "Fort Dupont Park", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("frde", "Franklin Delano Roosevelt Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("keaq", "Kenilworth Park & Aquatic Gardens", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("kowa", "Korean War Veterans Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("lyba", "LBJ Memorial Grove on the Potomac", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("linc", "Lincoln Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("mlkm", "Martin Luther King, Jr. Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("nace", "National Capital Parks-East", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("paav", "Pennsylvania Avenue", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("whho", "The White House and President's Park", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("this", "Theodore Roosevelt Island", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("thje", "Thomas Jefferson Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("vive", "Vietnam Veterans Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("wamo", "Washington Monument", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("wwim", "World War I Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("wwii", "World War II Memorial", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("cwdw", "Civil War Defenses of Washington", DC_BALTIMORE, "Washington, DC"),
    NpsUnit(
        "pohe",
        "Potomac Heritage National Scenic Trail",
        DC_BALTIMORE,
        "Virginia and Maryland",
    ),
    NpsUnit("appa", "Appalachian National Scenic Trail", DC_BALTIMORE, "Virginia and Maryland"),
    NpsUnit("anti", "Antietam National Battlefield", DC_BALTIMORE, "Maryland"),
    NpsUnit("bawa", "Baltimore-Washington Parkway", DC_BALTIMORE, "Maryland"),
    NpsUnit("cato", "Catoctin Mountain Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("fofo", "Fort Foote Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("fomc", "Fort McHenry National Monument and Historic Shrine", DC_BALTIMORE, "Maryland"),
    NpsUnit("fowa", "Fort Washington Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("glec", "Glen Echo Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("gree", "Greenbelt Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("haha", "Harmony Hall", DC_BALTIMORE, "Maryland"),
    NpsUnit(
        "hatu",
        "Harriet Tubman Underground Railroad National Historical Park",
        DC_BALTIMORE,
        "Maryland",
    ),
    NpsUnit("mono", "Monocacy National Battlefield", DC_BALTIMORE, "Maryland"),
    NpsUnit("oxhi", "Oxon Cove Park & Oxon Hill Farm", DC_BALTIMORE, "Maryland"),
    NpsUnit("pisc", "Piscataway Park", DC_BALTIMORE, "Maryland"),
    NpsUnit("hafe", "Harpers Ferry National Historical Park", DC_BALTIMORE, "West Virginia"),
    NpsUnit("grfa", "Great Falls Park", DC_BALTIMORE, "Virginia"),
    NpsUnit("wotr", "Wolf Trap National Park for the Performing Arts", DC_BALTIMORE, "Virginia"),
    NpsUnit("mana", "Manassas National Battlefield Park", DC_BALTIMORE, "Virginia"),
    NpsUnit("prwi", "Prince William Forest Park", DC_BALTIMORE, "Virginia"),
    NpsUnit(
        "frsp",
        "Fredericksburg & Spotsylvania National Military Park",
        DC_BALTIMORE,
        "Virginia",
    ),
    # Virginia beyond the home box: the whole state, ahead of the next map builds.
    NpsUnit("cebe", "Cedar Creek & Belle Grove National Historical Park", VIRGINIA, "Virginia"),
    NpsUnit("shen", "Shenandoah National Park", VIRGINIA, "Virginia"),
    NpsUnit("apco", "Appomattox Court House National Historical Park", VIRGINIA, "Virginia"),
    NpsUnit("bowa", "Booker T. Washington National Monument", VIRGINIA, "Virginia"),
    NpsUnit("colo", "Colonial National Historical Park", VIRGINIA, "Virginia"),
    NpsUnit("fomr", "Fort Monroe National Monument", VIRGINIA, "Virginia"),
    NpsUnit("gewa", "George Washington Birthplace National Monument", VIRGINIA, "Virginia"),
    NpsUnit("grsp", "Green Springs", VIRGINIA, "Virginia"),
    NpsUnit(
        "jame",
        "Historic Jamestowne Part of Colonial National Historical Park",
        VIRGINIA,
        "Virginia",
    ),
    NpsUnit("pete", "Petersburg National Battlefield", VIRGINIA, "Virginia"),
    NpsUnit("rich", "Richmond National Battlefield Park", VIRGINIA, "Virginia"),
    NpsUnit(
        "york",
        "Yorktown Battlefield Part of Colonial National Historical Park",
        VIRGINIA,
        "Virginia",
    ),
    NpsUnit("blri", "Blue Ridge Parkway", VIRGINIA, "Virginia"),
    NpsUnit("cuga", "Cumberland Gap National Historical Park", VIRGINIA, "Virginia"),
    # Western Maryland and Pittsburgh, with the GAP corridor's Somerset County.
    NpsUnit(
        "alpo",
        "Allegheny Portage Railroad National Historic Site",
        WESTERN_MD_PITTSBURGH,
        "Pennsylvania",
    ),
    NpsUnit("flni", "Flight 93 National Memorial", WESTERN_MD_PITTSBURGH, "Pennsylvania"),
    NpsUnit("fone", "Fort Necessity National Battlefield", WESTERN_MD_PITTSBURGH, "Pennsylvania"),
    NpsUnit(
        "frhi",
        "Friendship Hill National Historic Site",
        WESTERN_MD_PITTSBURGH,
        "Pennsylvania",
    ),
    NpsUnit("jofl", "Johnstown Flood National Memorial", WESTERN_MD_PITTSBURGH, "Pennsylvania"),
    NpsUnit("noco", "North Country National Scenic Trail", WESTERN_MD_PITTSBURGH, "Pennsylvania"),
    # Southwest Florida, Sarasota to Naples and Shark Valley.
    NpsUnit("bicy", "Big Cypress National Preserve", SOUTHWEST_FLORIDA, "Florida"),
    NpsUnit("ever", "Everglades National Park", SOUTHWEST_FLORIDA, "Florida"),
    NpsUnit("deso", "De Soto National Memorial", SOUTHWEST_FLORIDA, "Florida"),
)
BY_CODE = {u.code: u for u in UNITS}

__all__ = ["BY_CODE", "UNITS", "NpsUnit"]
