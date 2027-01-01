"""The National Park Service units in the areas RouteMaker covers or is building, whose alerts
the closure agent reads (`core.closure_agent`, v0.44.0).

The owner, 2026-12-18: "Add all the areas we cover now. There's quite a lot more in the next map
build." Made on 2026-12-18 from the NPS Data API's parks
(`/api/v1/parks?stateCode=DC,MD,VA,WV,PA,FL`, 113 units): kept, each unit whose centre is in an
area's boxes (`config.settings.KNOWN_COVERAGE_AREAS`, config/areas/*.json), each that runs
through one from outside (the Appalachian, Potomac Heritage and North Country trails, the C&O
Canal, Everglades by Shark Valley, De Soto by Sarasota) and every Virginia unit. Left out: units
that are a single building (a house, a theatre), routes drawn only on the map (the national
historic trails other than these, the Chesapeake Bay office) and those in no area (then Philadelphia
and Gettysburg; the rest of Florida).

The owner, 2026-12-22, the next build: "the rest of Virginia", all of West Virginia and "All of
the delmarva peninsula" (areas `virginia-rest`, `west-virginia`, `maryland-delaware`): their
units added, and the Virginia units outside the `virginia` area's boxes moved to `virginia-rest`,
read once it is served. Captain John Smith Chesapeake and Overmountain Victory, national historic
trails drawn only on the map, are left out as the others are.

Pennsylvania and South Jersey (area `pennsylvania-south-jersey`, 2026-12-27): its units added, and
the Allegheny Portage Railroad's moved to it, from western Maryland and Pittsburgh, whose boxes
stop short of it. Left out by the same rule: Philadelphia's single buildings (Edgar Allan Poe,
Gloria Dei, Thaddeus Kosciuszko) and the national historic trails (Washington-Rochambeau, Captain
John Smith).

The next map (2027-01-01; areas `northern-pennsylvania`, `new-york-city`, `new-england` and
`upstate-new-york`): the units on the NPS's page of each state (www.nps.gov/state/ny and so on),
each code opened that day. Left out by the same rule: single buildings and house museums (New
York City's, Adams, Longfellow, Springfield Armory, Van Buren, Cole, Tubman, Women's Rights,
Edison, Sagamore Hill and the like), Liberty and Ellis Islands, Saint Croix Island and Roosevelt
Campobello (Canada), and the Washington-Rochambeau trail. A unit in two areas' boxes is read with
the one that goes on first.
"""

from __future__ import annotations

from dataclasses import dataclass

DC_BALTIMORE = "dc-baltimore"
VIRGINIA = "virginia"
WESTERN_MD_PITTSBURGH = "western-md-pittsburgh"
SOUTHWEST_FLORIDA = "southwest-florida"
VIRGINIA_REST = "virginia-rest"
WEST_VIRGINIA = "west-virginia"
MARYLAND_DELAWARE = "maryland-delaware"
PENNSYLVANIA_SOUTH_JERSEY = "pennsylvania-south-jersey"
NORTHERN_PENNSYLVANIA = "northern-pennsylvania"
NEW_YORK_CITY = "new-york-city"
NEW_ENGLAND = "new-england"
UPSTATE_NEW_YORK = "upstate-new-york"


@dataclass(frozen=True)
class NpsUnit:
    code: str  # the NPS park code ("rocr")
    name: str
    area: str  # the RouteMaker area it is in or runs through
    place: str  # where its places are, for the map search: one place ("Virginia"), never two

    @property
    def page(self) -> str:
        """The park's home page, which shows its alerts: the link a rider is given."""
        return f"https://www.nps.gov/{self.code}/index.htm"


UNITS = (
    # Washington, DC to Baltimore (with the home box's Virginia, Shenandoah and Harpers Ferry).
    NpsUnit("rocr", "Rock Creek Park", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("nama", "National Mall and Memorial Parks", DC_BALTIMORE, "Washington, DC"),
    NpsUnit("gwmp", "George Washington Memorial Parkway", DC_BALTIMORE, "Virginia"),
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
        "Maryland",  # its towpath stretch, the C&O's
    ),
    NpsUnit("appa", "Appalachian National Scenic Trail", DC_BALTIMORE, "Virginia"),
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
    NpsUnit("apco", "Appomattox Court House National Historical Park", VIRGINIA_REST, "Virginia"),
    NpsUnit("bowa", "Booker T. Washington National Monument", VIRGINIA_REST, "Virginia"),
    NpsUnit("colo", "Colonial National Historical Park", VIRGINIA, "Virginia"),
    NpsUnit("fomr", "Fort Monroe National Monument", VIRGINIA_REST, "Virginia"),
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
    NpsUnit("blri", "Blue Ridge Parkway", VIRGINIA_REST, "Virginia"),
    NpsUnit("cuga", "Cumberland Gap National Historical Park", VIRGINIA_REST, "Virginia"),
    # The rest of Virginia, West Virginia and the Delmarva (2026-12-22): read once served.
    # Assateague's Virginia end (Chincoteague) is read with Maryland's: one area a unit.
    NpsUnit("asis", "Assateague Island National Seashore", MARYLAND_DELAWARE, "Maryland"),
    NpsUnit("frst", "First State National Historical Park", MARYLAND_DELAWARE, "Delaware"),
    NpsUnit("neri", "New River Gorge National Park and Preserve", WEST_VIRGINIA, "West Virginia"),
    NpsUnit("gari", "Gauley River National Recreation Area", WEST_VIRGINIA, "West Virginia"),
    NpsUnit("blue", "Bluestone National Scenic River", WEST_VIRGINIA, "West Virginia"),
    # Western Maryland and Pittsburgh, with the GAP corridor's Somerset County.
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
    # Pennsylvania and South Jersey (2026-12-27): read once served.
    NpsUnit(
        "alpo",
        "Allegheny Portage Railroad National Historic Site",
        PENNSYLVANIA_SOUTH_JERSEY,
        "Pennsylvania",
    ),
    NpsUnit(
        "vafo", "Valley Forge National Historical Park", PENNSYLVANIA_SOUTH_JERSEY, "Pennsylvania"
    ),
    NpsUnit(
        "inde",
        "Independence National Historical Park",
        PENNSYLVANIA_SOUTH_JERSEY,
        "Philadelphia, Pennsylvania",
    ),
    NpsUnit("gett", "Gettysburg National Military Park", PENNSYLVANIA_SOUTH_JERSEY, "Pennsylvania"),
    NpsUnit("eise", "Eisenhower National Historic Site", PENNSYLVANIA_SOUTH_JERSEY, "Pennsylvania"),
    NpsUnit(
        "hofu", "Hopewell Furnace National Historic Site", PENNSYLVANIA_SOUTH_JERSEY, "Pennsylvania"
    ),
    NpsUnit(
        "lode",
        "Lower Delaware National Wild and Scenic River",
        PENNSYLVANIA_SOUTH_JERSEY,
        "Pennsylvania",
    ),
    NpsUnit("greg", "Great Egg Harbor River", PENNSYLVANIA_SOUTH_JERSEY, "New Jersey"),
    NpsUnit(
        "pine", "New Jersey Pinelands National Reserve", PENNSYLVANIA_SOUTH_JERSEY, "New Jersey"
    ),
    # Northern Pennsylvania (2027-01-01): read once served.
    NpsUnit("stea", "Steamtown National Historic Site", NORTHERN_PENNSYLVANIA, "Pennsylvania"),
    NpsUnit(
        "dewa", "Delaware Water Gap National Recreation Area", NORTHERN_PENNSYLVANIA, "Pennsylvania"
    ),
    NpsUnit(
        "upde",
        "Upper Delaware Scenic and Recreational River",
        NORTHERN_PENNSYLVANIA,
        "Pennsylvania",
    ),
    # New York City, Long Island and North Jersey (2027-01-01): read once served.
    NpsUnit("gate", "Gateway National Recreation Area", NEW_YORK_CITY, "New York"),
    NpsUnit("fiis", "Fire Island National Seashore", NEW_YORK_CITY, "New York"),
    NpsUnit("gois", "Governors Island National Monument", NEW_YORK_CITY, "New York"),
    NpsUnit("morr", "Morristown National Historical Park", NEW_YORK_CITY, "New Jersey"),
    NpsUnit("pagr", "Paterson Great Falls National Historical Park", NEW_YORK_CITY, "New Jersey"),
    # New England and the lower Hudson (2027-01-01): read once served.
    NpsUnit("acad", "Acadia National Park", NEW_ENGLAND, "Maine"),
    NpsUnit("kaww", "Katahdin Woods and Waters National Monument", NEW_ENGLAND, "Maine"),
    NpsUnit("caco", "Cape Cod National Seashore", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("boha", "Boston Harbor Islands National Recreation Area", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("bost", "Boston National Historical Park", NEW_ENGLAND, "Boston, Massachusetts"),
    NpsUnit("lowe", "Lowell National Historical Park", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("mima", "Minute Man National Historical Park", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("nebe", "New Bedford Whaling National Historical Park", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("sama", "Salem Maritime National Historical Park", NEW_ENGLAND, "Massachusetts"),
    NpsUnit("sair", "Saugus Iron Works National Historic Site", NEW_ENGLAND, "Massachusetts"),
    NpsUnit(
        "blrv", "Blackstone River Valley National Historical Park", NEW_ENGLAND, "Rhode Island"
    ),
    NpsUnit("rowi", "Roger Williams National Memorial", NEW_ENGLAND, "Rhode Island"),
    NpsUnit("colt", "Coltsville National Historical Park", NEW_ENGLAND, "Connecticut"),
    NpsUnit("neen", "New England National Scenic Trail", NEW_ENGLAND, "Connecticut"),
    NpsUnit("wefa", "Weir Farm National Historical Park", NEW_ENGLAND, "Connecticut"),
    NpsUnit("mabi", "Marsh-Billings-Rockefeller National Historical Park", NEW_ENGLAND, "Vermont"),
    NpsUnit("saga", "Saint-Gaudens National Historical Park", NEW_ENGLAND, "New Hampshire"),
    NpsUnit(
        "hofr", "Home of Franklin D. Roosevelt National Historic Site", NEW_ENGLAND, "New York"
    ),
    NpsUnit("elro", "Eleanor Roosevelt National Historic Site", NEW_ENGLAND, "New York"),
    NpsUnit("vama", "Vanderbilt Mansion National Historic Site", NEW_ENGLAND, "New York"),
    # Upstate New York (2027-01-01): read once served.
    NpsUnit("fost", "Fort Stanwix National Monument", UPSTATE_NEW_YORK, "New York"),
    NpsUnit("sara", "Saratoga National Battlefield Park", UPSTATE_NEW_YORK, "New York"),
    # Southwest Florida, Sarasota to Naples and Shark Valley.
    NpsUnit("bicy", "Big Cypress National Preserve", SOUTHWEST_FLORIDA, "Florida"),
    NpsUnit("ever", "Everglades National Park", SOUTHWEST_FLORIDA, "Florida"),
    NpsUnit("deso", "De Soto National Memorial", SOUTHWEST_FLORIDA, "Florida"),
)
BY_CODE = {u.code: u for u in UNITS}

__all__ = ["BY_CODE", "UNITS", "NpsUnit"]
