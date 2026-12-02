"""v0.12.4 (#516): Broadcast shows everywhere. With no share sheet (some computer browsers, the Android app until
its next update) it copies the link instead; a new Android app build opens Android's own share sheet, so Share route
and Share ride show there too. Applied to the built page, as livemap is."""
import common

COPIED = "&quot;Broadcast link copied. Paste it to your riders: they follow you once they open it.&quot;"
FIXES = {
    "using": [
        ("""ride with, while your app is open (see <a href="#suggest">ride links</a>).</li>""",
         """ride with, while your app is open (see <a href="#suggest">ride links</a>). With no share sheet it
copies the link instead, and says so, or says it could not.</li>"""),
        ("""<li><strong>Broadcast</strong>, where your device has a share sheet, sends a <strong>Share ride</strong> link, as
Broadcast beside Start does,""",
         """<li><strong>Broadcast</strong> sends a <strong>Share ride</strong> link, as Broadcast beside Start does
(with no share sheet it copies the link and says so, or says it could not),"""),
        ("""ride</strong>: everyone rides this exact route, never re-routed, and each can choose to show where
they are (see <a href="#suggest">ride links</a>).</li>""",
         """ride</strong>: everyone rides this exact route, never re-routed, and each can choose to show where
they are (see <a href="#suggest">ride links</a>). Share route and Share ride show where your device has a
share sheet, as on phones, and in the Android app from its next update; Copy link is always there.</li>"""),
        ("""<li><strong>Broadcast</strong>, a small button beside Start ride in Plan and Go where your browser can
share, opens your phone's share sheet with a link to the route. Once you send it, your ride starts and
you are its leader.""",
         f"""<li><strong>Broadcast</strong>, a small button beside Start ride in Plan and Go, opens your phone's
share sheet with a link to the route. Once you send it, your ride starts and you are its leader. Where
there is no share sheet (some computer browsers, such as Firefox, and the Android app until its next update), it copies the link and starts the
ride, and the ride screen says {COPIED}"""),
        ("If the route isn't ready or the share fails, it says so",
         "If the route isn't ready or the share or copy fails, it says so"),
        ("""<li>RouteMaker links shared to the app open in it.</li>""",
         """<li>RouteMaker links shared to the app open in it. From the app's next update, Broadcast, Share route and
Share ride open Android's own share sheet. Android doesn't tell the app when you back out of that sheet, so
backing out still counts as sent: Broadcast starts the broadcast, and Share ride makes you its leader.</li>"""),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.BCAST_ANY:
        return html
    for old, new in FIXES.get(name, []):
        assert html.count(old) == 1, (name, old[:60])
        html = html.replace(old, new)
    return html
