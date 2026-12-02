"""v0.12.6: a broadcast opened on a phone goes straight into Ride mode (or Roam), its closures are the leader's
alone, Broadcast's QR code (hold, right-click or Shift+F10), followers pass the link on, and Android App Links.
Applied to the built page after sharefix, as livemap and sharefix are."""
import common

HOLD = "hold it, right-click it or press Shift+F10"
FIXES = {
    "using": [
        # The ride screen's Broadcast.
        ("""It is not on
Ride the rest, a Roam detour, a ride you opened from someone else's link, or once you have arrived.</li>""",
         f"""Pressing it
again in the same ride sends the same link, and {HOLD} to show that link as a QR code instead (see
<a href="#suggest">ride links</a>). Following a leader's Share ride or Broadcast link, it passes on the link you
opened, so whoever joins follows the same leader. It is not on Ride the rest, a Roam detour, a ride opened from
someone else's link that names no leader (a Share route link, say), or once you have arrived.</li>"""),
        # Roam's Broadcast.
        ("""copies the link instead, and says so, or says it could not.</li>""",
         f"""copies the link instead, and says so, or says it could not. To show the link as a QR code,
{HOLD}. Following someone's Roam broadcast, it passes on their link.</li>"""),
        # Group links: the QR code and passing it on, after Broadcast's own item.
        ("""leaving the page, keeps you the leader of both links.</li>
""",
         f"""leaving the page, keeps you the leader of both links.</li>
<li><strong>By QR code</strong>: {HOLD} (beside Start, on the ride screen or in Roam), and its link shows
as a big QR code, "Scan to follow", for riders nearby to scan with their phone's camera. Held beside Start, it
also has <strong>Start ride</strong>. It is the same link the share sheet sends: each press or hold during a
ride gives the same link.</li>
<li>Riders following a leader's Share ride or Broadcast link can pass it on: their Broadcast, or its QR code, sends the
link they opened, so everyone who joins follows the same leader.</li>
"""),
        # Opening a ride link on a phone starts the ride; closures are the leader's.
        ("""yourself. A link opened in Plan follows the leader too, so someone at home can watch the ride.</li>""",
         """yourself. On a phone, a link with its leader goes straight into Ride mode, or Roam for a Roam broadcast, with the
leader's dot on the map from the start, and says "Following the leader's broadcast. If you hear no
directions, tap the screen once." (a phone may keep the voice quiet until the first tap). It doesn't start over
a ride already going or the question about resuming one. On a computer the link opens so you can watch the
leader, and a link opened in Plan follows the leader too, so someone at home can watch the ride.</li>
<li>Only the leader is asked about closures on the route. Riders following a leader's Share ride or Broadcast link are
not asked, on opening it or on Start ride.</li>"""),
        # Android App Links.
        ("""<li>On first launch it asks for the site's address.</li>""",
         """<li>On first launch it asks for the site's address.</li>
<li>A tapped link to RouteMaker's map, a ride type or a shared route, broadcast links included, opens the app
from the Play Store instead of the browser. The privacy policy, these guides and Featured routes posts still open in
the browser. Android checks this when the app is installed, so it needs the app's store build from after this
update.</li>"""),
    ],
    "accessibility": [
        ("""move. The compass readings are never stored or sent.</li>""",
         """move. The compass readings are never stored or sent.</li>
<li>A screen reader hears each <strong>Broadcast</strong> button with "Hold it, right-click it, or press
Shift+F10 for a QR code to scan instead.", and Shift+F10 is given as its keyboard shortcut. The code opens in a
dialog named "Scan to follow"; the code itself is an image named "QR code for the broadcast link". The dialog has
Close, and Start ride when it was opened beside Start.</li>
<li>On a phone, a leader's Share ride or Broadcast link starts the ride (or Roam) by itself and says "Following the
leader's broadcast. If you hear no directions, tap the screen once.": a phone may keep the voice quiet until
your first tap, so the first tap lets it speak.</li>"""),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V126:
        return html
    for old, new in FIXES.get(name, []):
        assert html.count(old) == 1, (name, old[:60])
        html = html.replace(old, new)
    return html
