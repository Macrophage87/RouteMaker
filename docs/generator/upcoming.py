"""Page changes for the release after 0.15.0, applied after nextfix."""
import common
from common import arrow, box, figure, text

FID = "ride-seal"


def _steps(x, y, lh, steps):
    """Numbered steps down a column: a bold heading, then its lines."""
    out = []
    for head, lines in steps:
        out.append(text(x, y, head, "tb"))
        for i, line in enumerate(lines, 1):
            out.append(text(x, y + i * lh, line, "ts"))
        y += (len(lines) + 1) * lh + lh * 0.75
    return "\n".join(out)


_PHONE = [
    ("1  Make a key", ["16 random bytes, in the link", "after # (the server makes it", "for ride posts, assistant links)"]),
    ("2  Derive two values (HKDF)", ["Ride id: the name the server", "knows the ride by", "AES-256 key: stays on phones,", "unless the server made it"]),
    ("3  Seal each position", ["Pad up to a multiple of its", "size, encrypt (AES-GCM, fresh", "nonce), bind in ride id and kind"]),
    ("4  Pause when it matters", ["After an hour in one spot,", "or at your saved Home"]),
]
_SERVER = [
    ("Holds for 2 minutes", ["Ride id and sealed text only"]),
    ("Can see", ["Ride id, each phone's random", "code, timing, padded size,", "which dot is the leader's"]),
    ("Cannot see", ["The key, positions, alerts,", "the leader's live path"]),
    ("Refuses", ["Any position or alert that", "is not encrypted"]),
]
_RIDERS = [
    ("5  Read the link's key", ["Same key, same ride id,", "same AES key"]),
    ("6  Fetch sealed dots", ["by ride id"]),
    ("7  Open and check", ["Fails if the text was changed,", "or came from another ride or kind"]),
    ("8  Draw the dots", ["GPS-accurate, with merged", "alerts, on the map"]),
]

_WIDE = "\n".join([
    f'<path class="ard" d="M125,86 C125,50 160,30 200,30"/>',
    f'<path class="ard" d="M560,30 C600,30 635,50 635,84" marker-end="url(#ah-{FID})"/>',
    box(200, 8, 360, 46, ["Ride link …#k=22-character key", "Sent by text or chat. Browsers never send the part after #."], cls="bxa"),
    box(10, 88, 230, 346, [], cls="bxa"), text(125, 110, "Your phone", "tb", "middle"),
    box(265, 88, 230, 346, [], cls="bx"), text(380, 110, "RouteMaker server", "tb", "middle"),
    box(520, 88, 230, 346, [], cls="bxa"), text(635, 110, "Riders' phones", "tb", "middle"),
    _steps(22, 138, 16, _PHONE),
    _steps(277, 138, 16, _SERVER),
    _steps(532, 138, 16, _RIDERS),
    arrow(FID, 241, 330, 263, 330),
    arrow(FID, 496, 330, 518, 330),
    box(10, 448, 740, 72, [], cls="bx"),
    text(26, 472, "Padded to multiples of", "tb"),
    text(26, 490, "dot 128 B · alert 512 B · path 4,096 B,", "ts"),
    text(26, 506, "so size gives away no role or alert kind", "ts"),
    text(390, 472, "Who can read a ride", "tb"),
    text(390, 490, "Anyone holding the whole link. A ride post's link, and", "ts"),
    text(390, 506, "one an AI assistant made, keep their key on the server.", "ts"),
])

_N = common.NARROW_LH
_NARROW = "\n".join([
    box(8, 8, 304, 64, ["Ride link …#k=22-character key", "Browsers never send the part after #."], cls="bxa", lh=_N),
    box(8, 88, 304, 412, [], cls="bxa"), text(160, 114, "Your phone", "tb", "middle"),
    _steps(22, 142, _N, _PHONE),
    arrow(FID + "-n", 160, 504, 160, 528),
    box(8, 532, 304, 332, [], cls="bx"), text(160, 558, "RouteMaker server", "tb", "middle"),
    _steps(22, 586, _N, _SERVER),
    arrow(FID + "-n", 160, 868, 160, 892),
    box(8, 896, 304, 312, [], cls="bxa"), text(160, 922, "Riders' phones", "tb", "middle"),
    _steps(22, 950, _N, _RIDERS),
    box(8, 1224, 304, 196, [], cls="bx"),
    text(22, 1250, "Padded to multiples of", "tb"),
    text(22, 1270, "dot 128 B · alert 512 B ·", "ts"),
    text(22, 1290, "path 4,096 B, so size gives", "ts"),
    text(22, 1310, "away no role or alert kind", "ts"),
    text(22, 1342, "Who can read a ride", "tb"),
    text(22, 1362, "Anyone with the whole link. Ride", "ts"),
    text(22, 1382, "posts and assistant links keep", "ts"),
    text(22, 1402, "their key on the server.", "ts"),
])

FIG = figure(
    FID,
    "How live ride sharing is encrypted",
    "Your phone, the RouteMaker server and riders' phones, in that order. The ride link carries a key after the #, "
    "which goes from your phone to riders by text or chat and is never sent to a server. Your phone: 1, makes a key "
    "of 16 random bytes (128 bits), except that the server makes the key for a ride post's link and for one an AI "
    "assistant made; 2, derives from it, with HKDF, a ride id that the server knows the ride by and an AES-256 key "
    "that stays on phones unless the server made the key; 3, pads each position up to a whole multiple of its fixed "
    "size and encrypts it with AES-GCM and a fresh nonce, binding in the ride id and kind; 4, pauses after an hour in "
    "one spot or at your saved Home. The server holds the "
    "ride id and sealed text for 2 minutes. It can see the ride id, each phone's random code, timing, the padded size "
    "and which dot is the leader's. It cannot see the key, positions, alerts or the leader's live path, and it refuses "
    "any position or alert that is not encrypted. Riders' phones: 5, read the same key from the link, giving the same "
    "ride id and AES key; 6, fetch the sealed dots by ride id; 7, open and check them, which fails if the text was "
    "changed or came from another ride or kind; 8, draw the dots, GPS-accurate, with merged alerts. Each is padded up "
    "to a whole multiple of its size: a dot 128 bytes, an alert 512, a path 4,096. Anyone holding the whole link can "
    "read a ride; a ride post's link, and one an AI assistant made, keep their key on the server.",
    760, 528, _WIDE,
    "Phones seal every dot, alert and path before it leaves; the server passes on sealed text it cannot read.",
    narrow=(1428, _NARROW),
)

FIXES = {
    "using": [
        ("""<li>In Send alert, Other, on the website where your browser supports it (it does not work in the Android app),
<strong>Speak</strong> fills the box from what you say; check it, then tap Send. It needs a connection: your browser's maker (such as Google for Chrome or
Apple for Safari) turns the recording into text.</li>""",
         """<li><strong>Speak</strong>, the wide button at the top of Send alert, opens a box and listens in one press;
what you say fills the box, and Send sends it (pressed while it still listens, Send waits for your last words). The
box is not focused while it listens, so no keyboard covers your words. The quick alerts stay listed below, two to a
row and filled in Send alert's yellow, below a line that sets them off from Send and Cancel, so you can pick one
instead, which closes the box and drops the words. Closing the panel stops listening. The
panel's buttons are 56 px tall with 18 px text, and Speak and Send alert are 64 px. Speak shows on the website where
your browser supports it, and in the Android app, which uses the phone's own speech input (Google's on most phones)
and listens once; an app version from before this one shows no Speak. It needs a connection: your browser's maker
(such as Google for Chrome or Apple for Safari), or the phone's speech input in the app, turns the recording into
text.</li>""", 1),
        ("""<li>On a phone, once a leader's link has started your ride, one big sheet offers the shared route:
<strong>Download GPX</strong>, <strong>Send to Garmin</strong> or <strong>Send to Wahoo</strong> where that
account is connected, and <strong>Just ride</strong>. It is shown once for each ride you join, never to the
leader. What it sends is not checked for closures: those are the leader's to weigh.</li>""",
         """<li>On a phone, once a leader's link has started your ride, one screen offers the shared route and asks
whether to <strong>show me as a dot</strong> (below). The route's name, distance and time come first, with
<strong>Download GPX</strong>, and <strong>Send to Garmin</strong> or <strong>Send to Wahoo</strong> where that
account is connected; the question sits under them, and Yes or No closes the whole screen (Close, Escape or a tap
outside count as No). The first route button has the focus, not Close. If you have already answered the question for
this ride, the route comes alone, with <strong>Just ride</strong> to close it. It is shown once for each ride you
join, never to the leader. What it sends is not checked for closures: those are the leader's to weigh.</li>""", 1),
        ("a Detour search, Send alert's Other, its microphone)",
         "a Detour search, Send alert while its box holds words or Speak listens)", 1),
    ],
    "architecture": [
        ("""<details class="more"><summary>How the encryption works (technical details)</summary>
<div class="more-body">
""",
         """<details class="more"><summary>How the encryption works (technical details)</summary>
<div class="more-body">
""" + FIG + "\n", 1),
    ],
}


def apply(name, html):
    if not common.VNEXT:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
