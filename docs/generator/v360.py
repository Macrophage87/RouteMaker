"""v0.36.0: winter (routes adjusted for ice and snow, riders' snow and ice reports, #1541-#1555),
refuge-island crosswalks (#1537) and the jog over a road's own crosswalk (#1539); and the Ride
weather sheet folded in from 0.35.1, which never shipped: nearly full screen, with a summary, a
temperature chart, expandable lesser issues, tides by tidal water and rain in the last day (the
owner, 2026-12-05, #1534, #1535)."""

import common

_ISLANDS = common.next_map(
    "0.36.0",
    "From the next map update, a traffic island between the two halves of a crosswalk is ridden as the crosswalk is,\n"
    "and a trail crossing through an island counts as one crossing, so a side path can reach a trail across a split\n"
    "crossing (Powder Mill Road at Ammendale Road).",
    "A traffic island between the two halves of a crosswalk is ridden as the crosswalk is, and a trail crossing\n"
    "through an island counts as one crossing, so a side path can reach a trail across a split crossing (Powder Mill\n"
    "Road at Ammendale Road).",
)

FIXES = {
    "using": [
        ("""The line opens
<strong>Ride weather</strong>: <strong>Leaving</strong> (Now, or any half hour in the next day), the most urgent issue and
what it does to a rider, its figure hour by hour over the ride with the hours past its mark highlighted, when it eases
("Dry until 4:00 PM"), the rest folded under "2 more", the sources, and <strong>Share image</strong>, a picture of the
sheet with no place on it but the route's own name, if it has one, and miles along the route.""",
         """The line opens
<strong>Ride weather</strong>, which nearly fills the screen: <strong>Leaving</strong> (Now, or any half hour in the next
day); the most urgent issue and what it does to a rider; for heat, cold, wind, rain or a thunderstorm, its figure hour by
hour with the hours past its mark highlighted; when it eases ("Dry until 4:00 PM"); every other issue, each a line that
opens to one sentence on what it does; a <strong>Summary</strong> of temperature, wind chill at riding speed (at 50 °F
[10 °C] or colder), heat as WBGT (on a day reaching 70 °F [21 °C]), rain, rain in the last day, wind and, by tidal water,
the tide; <strong>Temperature by the hour</strong>, a chart from the hour you leave to the hour after you finish, with wind
chill and WBGT lines and the marks they come near; the sources; and <strong>Share image</strong>, a picture of the sheet
and its summary with no place on it but the route's own name, if it has one, and miles along the route.""", 1),
        ("""for which alerts are shown.</p>""",
         """for which alerts are shown.</p>
<p id="winter"><strong>Snow and ice.</strong> On a day with possible ice or snow, the route steers round steep
descents, bridges and riders' reports, and a card before Start says so: <strong>Route adjusted for possible ice or
snow</strong>, how strongly (very light to strong) and up to three reasons, such as "0.4 in of snow fell in the last 24
hours". <strong>Full</strong>, <strong>Reduced</strong> (half as strong) or <strong>Off</strong> plans again. In Ride,
a <strong>snowflake</strong> at the map's top left opens <strong>Report snow or ice</strong>: five levels, from "Some
snow or ice, easy to ride around" to "Impassable", and, near an earlier report, "No snow or ice now", which clears it.
Reports from the last week show on the map as numbered snowflakes, larger and darker the worse they are; a press says
the level and its age. Details: <a href="/about/routing.html#ice">Ice and snow</a>.</p>""", 1),
        ("""on this device. Until GPS knows""",
         """on this device. On a day with possible ice or snow, a <strong>snowflake</strong> there reports snow or ice
(<a href="#winter">Snow and ice</a>). Until GPS knows""", 1),
    ],
    "routing": [
        ("""where the NWS does not answer, the heat line says it is not available rather than guessing.""",
         """where the NWS does not answer, the heat line says it is not available rather than guessing.
Open-Meteo's hours also carry each hour's drying (its reference evapotranspiration, how fast open ground dries): rain in
the 24 hours before you leave, less each hour's drying, is the water left. With 0.1 in [2.5 mm] or more left, the sheet
says standing water is likely (spray, fenders, soft dirt trails); with 0.1 in [2.5 mm] or more fallen but dried off, that
dirt trails may still be soft, since paved roads dry first. Both amounts are our own default, not measured.
The page also sends the line every 0.25 mi [400 m] (at most 300 points), rounded to about 36 ft [11 m]. The server finds
the nearest NOAA tide station within about 1 mi [1.5 km] and asks NOAA for that station's highs and lows by its id only,
so NOAA never learns the route; it keeps them 6 hours in memory. A high tide within 90 minutes of when you pass the
station is the last issue, such as "High tide 3:40 PM, near mile 4.2 (6.8 km)".""", 1),
        ("""minutes in memory, nothing logged or written.</li>""",
         """minutes in memory, nothing logged or written.</li>
<li id="ice"><strong>Ice and snow.</strong> When the ride's weather says ice or snow is possible, likely or expected,
or riders reported snow or ice on the route today or yesterday, the route is planned for ice: steep descents (past 5%)
and bridges of 100 ft [30 m] or more cost more. Possible is near freezing after rain, melt or frost (half the cost);
likely is 32 °F [0 °C] or colder after them, or snow on the ground; expected is freezing rain or an NWS ice or winter
storm alert (double). A rider's report on the route costs from 30 seconds (level 1) to an hour (level 5), halving each
day, and leaves the map after a week; one report alone adds at most 2 minutes until a second within about 160 ft
[50 m] and a day agrees. A spot reported on earlier days in the last two winters costs 30 seconds more for each day it was reported, up to four days, halved or doubled as descents are. Every
figure here is our default, not measured. Climb search and Mass Ride are not adjusted; they show the warning
only.</li>""", 1),
        ("""A crosswalk onto a path is still said as the crossing.""",
         """A crosswalk onto a path is still said as the crossing, except a left off a road onto its own crosswalk to a
path running on along the far side, which is said as its two turns (left, then right).""", 1),
    ],
    "architecture": [
        ("""logs no point and writes
nothing.</li>""",
         """logs no point and writes
nothing. For Ride weather it also gets the line every 0.25 mi [400 m]; the server asks api.tidesandcurrents.noaa.gov
(NOAA CO-OPS) for the nearest station's tides by station id only, keeps the station list a day and each station's tides
6 hours, and leaves tides out if NOAA takes over 3 seconds.</li>""", 1),
        ("""6 hours, and leaves tides out if NOAA takes over 3 seconds.</li>""",
         """6 hours, and leaves tides out if NOAA takes over 3 seconds.</li>
<li><strong>Snow and ice reports.</strong> A report from Ride (POST /api/winter-reports) is a row of spot (to 5
decimal places, about 3 ft), day and level, with no account, address or time; 30 an hour per address. The map reads
the last week's reports by box, spots to 4 places (about 36 ft); the nightly backup task deletes reports older than
730 days.</li>""", 1),
    ],
    "acknowledgements": [
        ("""<td>Low tide
times, kept in the app for beach paths, which are off the map for now</td>""",
         """<td>Low tide
times, kept in the app for beach paths, which are off the map for now; and high and low tides near a route, in the ride
weather sheet</td>""", 1),
        ("""<td>Weather alerts along a route, each linked to the NWS page for the place</td>""",
         """<td>Weather alerts along a route, each linked to the NWS page for the place, and the forecast heat (WBGT) and
chance of thunder</td>""", 1),
        ("""<td>Rain, thunderstorm and wind forecast along a route, in 15-minute steps from NOAA's models</td>""",
         """<td>Rain, thunderstorm and wind forecast along a route, in 15-minute steps from NOAA's models, and the hourly
forecast (temperature, rain, snow, wind, drying) for the ride weather sheet</td>""", 1),
    ],
    "ride-types": [
        ("""<p>Paces are speeds on smooth, flat roads""",
         """<p>On a day with possible ice or snow, every bike ride type, share bikes, a trip's bike legs, runs and walks
are adjusted for ice (<a href="/about/routing.html#ice">Ice and snow</a>); climb search and Mass Ride are not.</p>
<p>Paces are speeds on smooth, flat roads""", 1),
    ],
    "how-it-works": [
        ("""<a href="/about/routing.html#example">a worked example</a>.</p>""",
         """<a href="/about/routing.html#example">a worked example</a>. On icy days, descents, bridges and riders' snow
and ice reports cost more (<a href="/about/routing.html#ice">Ice and snow</a>).</p>""", 1),
    ],
    "accessibility": [
        ("""<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>""",
         """<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>
<li>On a day with possible ice or snow, the ice card before Start is read as text: whether the route is adjusted, how
strongly, and why, including whether riders reported snow or ice on the route. The snowflake's report menu is a list
of buttons. Not yet: the map's snow and ice report badges cannot be reached with a screen reader.</li>""", 1),
    ],
    "stress": [
        ("""crosswalk at its corner.""", f"""crosswalk at its corner. {_ISLANDS}""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 36, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
