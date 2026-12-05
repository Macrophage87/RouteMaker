"""v0.35.1 (patch): the Ride weather sheet nearly full screen, with a summary, a temperature chart,
expandable lesser issues, tides by tidal water and rain in the last day (the owner, 2026-12-05,
#1534, #1535 and the patch's own change)."""

import common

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
    ],
    "architecture": [
        ("""logs no point and writes
nothing.</li>""",
         """logs no point and writes
nothing. For Ride weather it also gets the line every 0.25 mi [400 m]; the server asks api.tidesandcurrents.noaa.gov
(NOAA CO-OPS) for the nearest station's tides by station id only, keeps the station list a day and each station's tides
6 hours, and leaves tides out if NOAA takes over 3 seconds.</li>""", 1),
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
forecast (temperature, rain, wind, drying) for the ride weather sheet</td>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 35, 1):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
