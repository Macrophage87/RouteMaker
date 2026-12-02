"""Page changes for 0.15.0 (#620), applied after v140fix."""
import common

FIXES = {
    # #636: Mass Ride chooses its route by road capacity for the ride size.
    "mass-ride": [
        ("""riders chart. It does not change the route<sup class="cite">""",
         """riders chart. Moving it plans the route again, as it now helps choose the route (below)<sup class="cite">""", 1),
        ("""<p class="note">Today the riders-per-minute figures describe a route. They do not yet choose it.
Planned, and not built: a time charge for crossing busy roads, sized to the group; flagging and
penalizing roads too narrow for the chosen ride size; a charge for changing between wide and narrow
roads; and a capacity drop for sharp turns and poor pavement.</p>""",
         """<p>The riders-per-minute figures now help choose the route, for the ride size you set. A road
needs a fifth of the riders a minute (the riders chart's dashed line, a 5-minute hold). Where it
carries less, it costs extra time, up to three times its riding time, and an Avoid road always costs
the most, so the same road is free for 100 riders and costly for 1,500. Stepping down to a narrower
road, or back up, costs time too, more for a bigger group, as it tends to scatter the group. Small
changes, under 15%, do not count. RouteMaker weighs each of the router's routes this way and keeps
the one that leaves DC least, then the cheapest; the router's own route stays unless another saves more than 5
seconds. Busier roads are not held
against a Mass Ride's choice, as a corked ride is judged by what a road carries.</p>
<p>The router offers other routes only between two points up to 15.5 mi [25 km] apart, or 31 mi [50 km]
when the Hills slider seeks climbs. With stops or
via points, or a longer ride, the route is the router's own, and the app only reports what the ride
size needs and where the route falls short.</p>
<p class="note">Planned, and not built: a time charge for crossing busy roads, sized to the group; a
capacity drop for signal waits, sharp turns and poor pavement; Avoid marks for Mass Ride alone; and
flagging narrow roads on the map.</p>""", 1),
    ],
    # #691: live ride sharing from the app is end-to-end encrypted.
    "using": [
        ("""<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes. A""",
         """<li>Share ride, Share live (Roam's too), Group Ride and Mass Ride links shared from the app are end-to-end
encrypted. The link carries a secret after the #, which browsers never send to a server. Each phone
locks its dot, its alerts and the leader's path with a key made from that secret (AES-256-GCM), so the
server passes on sealed text it cannot read, and it refuses a position that is not sealed. Every ride link
carries a secret, a Featured route post's Group or Mass Ride link and a link an AI assistant planned included;
the server keeps the secret for those two, so it can read those rides. A link without a secret, such as an
old one, gets a new one when opened, so it starts a ride of its own. The full method is on the <a href="/about/architecture.html#apps">architecture page</a>.</li>
<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes. A""", 1),
    ],
    "how-it-works": [
        ("""problem to your 311 checklist in Reports, under the website that takes it. More: <a""",
         """problem to your 311 checklist in Reports, under the website that takes it. Sharing a ride live
from the app (Share ride, Share live, Group Ride and Mass Ride) is end-to-end encrypted, and the server keeps what
it passes on for 2 minutes. More: <a""", 1),
    ],
    "architecture": [
        ("""<li><strong>Privacy:</strong> signed-out plans are never stored; sign-in is through Discord and keeps no
Discord token.</li>""",
         """<li><strong>Privacy:</strong> signed-out plans are never stored; sign-in is through Discord and keeps no
Discord token. Live ride sharing from the app is end-to-end encrypted: phones seal their dots, alerts
and the leader's path with AES-256-GCM, using a key derived by HKDF-SHA-256 from a secret in the link
after the #, each value padded to a fixed size so its length says little, and the server holds only
sealed text, for 2 minutes.</li>""", 1),
    ],
    "assistants": [
        ("""For an alleycat or errands it can keep the start and finish and ride the checkpoints between in the quickest order.</td></tr>""",
         """For an alleycat or errands it can keep the start and finish and ride the checkpoints between in the quickest order. On Mass Ride it takes the ride size, and its answer says what that size needs, the narrowest point, the narrow stretches by street and the corkers, so an assistant can move a via point onto a wider street and plan again.</td></tr>""", 1),
    ],
}


# Repo-audit fix waves merged into release/v0.15.0 (2026-10-29).
_MORE = {
    "acknowledgements": [
        ("""<tr><th scope="row"><a href="https://hsema.dc.gov/">DC HSEMA (AlertDC)</a></th><td>Emergency road closures</td><td>Public notices</td></tr>""",
         """<tr><th scope="row"><a href="https://hsema.dc.gov/">DC HSEMA (AlertDC)</a></th><td>Emergency road closures</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://montgomeryparks.org/deer-population-management-schedule-locations/">Montgomery Parks deer management</a></th><td>Park closures on deer management days</td><td>Public notices</td></tr>""", 1),
        ("""<tr><th scope="row"><a href="https://github.com/komoot/photon">Photon</a></th><td>Place search</td><td>Apache 2.0</td></tr>""",
         """<tr><th scope="row"><a href="https://github.com/komoot/photon">Photon</a></th><td>Place search</td><td>Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://memcached.org/">memcached</a></th><td>The shared route-answer cache on the beta server</td><td>BSD-3-Clause</td></tr>""", 1),
    ],
    "routing": [
        ("""<li><strong>Turns</strong>: each change of street costs time, 5 seconds on Default and 30 on Group Ride.</li>""",
         """<li><strong>Turns</strong>: each change of street costs time, 5 seconds on most ride types and 30 on Group Ride, Mass Ride and Fast.</li>""", 1),
        ("""numbered roads, bike routes and named trails through the course stay open.</p>""",
         """numbered roads, bike routes and named trails through the course stay open.</p>
<p>Some roads are open to bikes only at certain times, such as a highway open to bikes on weekend days.
From the next map rebuild, a route uses such a road only inside its window, at the ride time you chose
(When: Now, a weekday or the weekend). A window tied to dawn or dusk is read as a fixed time that falls inside
it on every day of the year. A grant whose time the router cannot read, such as "when wet", stays closed, as
does one that applies only on public holidays.</p>""", 1),
        ("""A tap never changes the route: only Route here or Add as
stop does.""",
         """A tap never changes the route: only Ride here or Add as
stop does.""", 1),
    ],
    "architecture": [
        ("""an answer is cached for 10 minutes""", """an answer is cached for 2 minutes""", 4),
        ("""<p>A plan's answer is kept for up to 10 minutes (not for Bikeshare or transit, whose answers are live), so asking""",
         """<p>A plan's answer is kept for up to 2 minutes, as a "From my location" start is a live location (not at all
for Bikeshare or transit, whose answers are live), so asking""", 1),
        ("""<li><strong>Sharing.</strong> A shared route stores the exact line under a random link, kept for a year
after it was last opened.""",
         """<li><strong>Sharing.</strong> A shared route stores the exact line under a random link, kept for a year
after it was last opened, unless a signed-in sharer picks Permanently or a date; a signed-out link always
gets the year.""", 1),
    ],
    "using": [
        ("""<li><strong>A tap on the map</strong> opens a card for that spot: <strong>Route here</strong> at the top, which
plans a route there in place of any destination before it, then the spot's address,""",
         """<li><strong>A tap on the map</strong> opens a card for that spot, marked by a big red pin: <strong>Ride here</strong> at the top, which
plans a route there in place of any destination before it, then the spot's address (the nearest house number
within 130 ft [40 m], else the street),""", 1),
        ("""the totals, red for a Severe or Extreme one. <strong>Details</strong> has the rest, with the sources behind
<strong>Data sources</strong>.</li>""",
         """the totals, red for a Severe or Extreme one. <strong>Details</strong> has the rest, with the sources behind
<strong>Data sources</strong>. The time, distance and stress bar come first, before any Bikeshare stations; Go's
Bikeshare fold and its routes list start closed (the routes chip opens it), so the half sheet fits one phone screen.
Clear says "Route cleared".</li>""", 1),
        ("""Grocery lists the grocery stores nearest the route's start.""",
         """Grocery lists the grocery stores nearest the route's start, small grocers and greengrocers
included, and the search box understands "grocery near me" and Spanish, such as "supermercado".""", 1),
        ("""Each row in Eat and in the
Water, Restroom and Metro lists has <strong>Show on map</strong>; on a phone it closes the popup and keeps the
lettered pins, which stay until another sheet opens.</li>""",
         """Each row in Eat and in the
Water, Restroom and Metro lists has <strong>Show on map</strong>; on a phone it closes the popup and keeps the
lettered pins, which stay until another sheet opens. In Eat, Water, Repair and Places to see, each row's first
button is a filled <strong>Ride here</strong>, then <strong>Show on map</strong>, which opens the place's card.</li>""", 1),
        ("""it keeps every stop still ahead but treats via
points as guides: one less than half a mile [800 m] ahead is dropped, so you are never sent back to touch
it. If the next point ahead""",
         """it keeps every stop and every via point still ahead; a via point you
rode past beside the line counts as passed, so you are never sent back to touch it. If the next point ahead""", 1),
        ("""<li><strong>Keep shared link</strong>: 1 year after last opened, Permanently, or Until a date. Shared
links are listed in Save &amp; load, where you can turn one off.</li>""",
         """<li><strong>Keep shared link</strong>: 1 year after last opened, Permanently, or Until a date;
Permanently and Until a date need you to be signed in. Shared links are listed in Save &amp; load, where you
can turn one off. The site makes up to 500 signed-out links a day in all, and an account keeps up to 500
working links: turn some off to share more.</li>""", 1),
    ],
    "accessibility": [
        ("""reader still hears the whole sentence, including "about".</li>""",
         """reader still hears the whole sentence, including "about". The card's instruction never shrinks below
20 px, and the line under it and the weak-GPS turn list are at least 20 px. Steep grades, trail mile markers,
mountain-bike trail names and climb numbers grow with the street names (by 20/15) during a ride.</li>""", 1),
    ],
}
for _k, _v in _MORE.items():
    FIXES.setdefault(_k, []).extend(_v)


# #686 and #710: the phone's language opens the app, drafts included; dates and clocks follow the app's language.
_LANG = {
    "using": [
        ("""Japanese, Korean, Mandarin, Pashto, Portuguese, Russian, Thai, Tigrinya, Turkish and Vietnamese. Kept on this device.""",
         """Japanese, Korean, Mandarin, Pashto, Portuguese, Russian, Thai, Tigrinya, Turkish and Vietnamese. Kept on this device.
With Phone default, a phone set to any of them opens Go and Ride in that language, drafts included; a language you
choose here wins. Dates and times, such as when a route was saved, follow the app's language.""", 1),
        ("""the clock time you should get there, in the usual clock for your phone's
language and region (6:42 AM or 18:42):""",
         """the clock time you should get there, in the app's language, with your phone's own 12- or 24-hour
clock when the phone is set to that language (6:42 AM or 18:42):""", 1),
        ("""(in your device's 12- or 24-hour clock)""",
         """(in the app's language, with your device's 12- or 24-hour clock when the device is set to that language)""", 1),
    ],
    "accessibility": [
        ("""Choosing a different language reloads the page. Phone default unless you choose.</td>""",
         """Choosing a different language reloads the page. Phone default unless you choose: a phone set to any of the
21 opens Go and Ride in it, drafts included.</td>""", 1),
    ],
}
for _k, _v in _LANG.items():
    FIXES.setdefault(_k, []).extend(_v)


# #712, #713: Mass Ride is sealed too; the full method, as Stephen asked ("nothing is secret except the key").
FIXES["architecture"].append((
    """keeps the map there.</li>""",
    """keeps the map there.</li>
<li><strong>Live ride sharing.</strong> Share ride, Share live, Group Ride and Mass Ride links from the app are
end-to-end encrypted: the server passes on sealed dots, alerts and the leader's path and, except where it keeps the
key (below), cannot read them. Nothing
about the method is secret; only the key is.
<details class="more"><summary>How the encryption works (technical details)</summary>
<div class="more-body">
<ul>
<li><strong>The key</strong> is 16 random bytes from the browser's cryptographic random source
(<code>crypto.getRandomValues</code>), or from the server's (Python's <code>secrets</code> module) for a ride
post's link, written as 22 base64url characters in the link's fragment as <code>k=</code>. An older link's 32-byte,
43-character key still works. Every ride link carries one. A browser never sends the fragment, the part after #,
to any server.</li>
<li><strong>Derivation.</strong> HKDF with SHA-256 (salt "routemaker ride seal v1") derives two things from the key:
with info "ride id", 256 bits written as 64 hex digits, the name the server knows the live ride by; with info
"ride key", a 256-bit AES-GCM key that the browser keeps non-extractable (Web Crypto). The ride id cannot be turned
back into the key.</li>
<li><strong>Sealing.</strong> Each dot, alert and leader path is written as JSON and padded with spaces to a whole
number of 128 bytes (a dot), 512 bytes (an alert) or 4,096 bytes (a path), so its size gives away neither a role, an
alert's kind nor the length of its words. It is then encrypted with AES-256-GCM under a fresh random 12-byte nonce,
with its kind and the ride id bound in as associated data, so a dot cannot pass as an alert, nor one ride's data as
another's. What is sent is the nonce, the ciphertext and GCM's 128-bit tag, in base64url.</li>
<li><strong>Positions.</strong> Each phone sends its position as its GPS measures it, to 6 decimal places of a
degree (about 4 in [0.1 m]), sealed, and an alert's spot the same way; a leader's route and ridden path go to 5
decimal places (about 3 ft [1 m]), at most 600 points each. A phone sends nothing outside the map's area, and
merges matching alerts as it reads them. The server refuses a position or alert that is not sealed.</li>
<li><strong>Who is who.</strong> Each phone posts under its own random code for the ride (16 random bytes). A
leader's link also carries <code>lead=</code>, the first 16 bytes of the SHA-256 of the leader's code as 22
base64url characters (the phone sends the server the same 16 bytes as 32 hex digits), so riders can tell which dot
is the leader's; only the leader's phone, which holds the code, can post as that dot.</li>
<li><strong>What the server still sees:</strong> the ride id, each phone's random code, when and how often phones
send and ask, the padded sizes, each dot's age and which one is the leader's, and the internet address a request
comes from, as for any page. It cannot read a dot, an alert or the leader's live path, except on a ride whose key
it made or was given and keeps: a ride post's Group or Mass Ride link, and a ride link an AI assistant app planned or
opened (kept with that app's draft). A Share ride or Share live link is also a shared route, so its planned line is kept on
the server like any shared link.</li>
<li><strong>Backups.</strong> Nightly database backups are encrypted with age to the owner's X25519 public key. The
private key is kept on the owner's computer, not on the server, so the server can write a backup but never read
one.</li>
<li>The ride encryption is <code>frontend/src/lib/rideSeal.ts</code> in the open source repository, for anyone to
check.</li>
</ul>
</div></details></li>""", 1))


# Ship v0.15.0's consistency review of #631.
FIXES["using"] += [
    ("""Share ride or Share live link), or 12 hours after the start.</li>""",
     """Share ride or Share live link), or 12 hours after the start. Meetups and regroups stay on show: your dot
is held back only after more than an hour within 330 ft [100 m] of one spot, or while you are within 490 ft
[150 m] of your saved Home, and is sent again as soon as you move on.</li>""", 1),
    ("""saved routes with your account. <strong>Delete account</strong> says""",
     """saved routes with your account. <strong>Sign out</strong> ends this session, and <strong>Sign out
everywhere</strong> ends every session of your account, this one too, and disconnects your AI assistant apps,
after asking once. <strong>Delete account</strong> says""", 1),
    ("""Broadcast""", """Share live""", 0),
]
FIXES["architecture"] += [("""Broadcast""", """Share live""", 0)]
FIXES["how-it-works"] += [("""Broadcast""", """Share live""", 0)]
FIXES["routing"] += [
    ("""does one that applies only on public holidays.</p>""",
     """does one that applies only on public holidays.</p>
<p>A stop or the end can be on a road not open to the public: private, military, restricted, permit-only or of
unknown access. Where a leg ends on such a road, the route says so with the moved points: "This end point
is not typically open to the public, make sure you're authorized to go here."</p>""", 1),
]


# Mass Ride stays in DC (3bfb84a2, #718); Stephen 2026-10-29: carrying capacity is the headline number, and DC is
# the only dataset with lane width.
_DC_ONLY = """Mass Ride works inside DC only. Carrying capacity is built from each lane's width, and DC's Roadway
Block data is the only dataset here with measured lane widths, so a Mass Ride's start, stops and end must be in
the District. For a point outside it, RouteMaker offers one tap to switch to <strong>Group Ride</strong> with trails
off, with the same points. The laws for a ride that takes the roadway also differ from one jurisdiction to the
next. A re-plan during a ride is never refused, so a ride that drifts over the line can still route back."""
FIXES["mass-ride"] += [
    ("""in DC by riders per minute, group length,""", """in DC by carrying capacity (riders per minute), group length,""", 1),
    ("""<li>The headline figure is <strong>riders per minute</strong>: about 100 for each 11 ft [3.35 m]
lane.</li>""",
     """<li>The headline figure is a road's <strong>carrying capacity</strong>: how many riders it carries each
minute, about 100 for each 11 ft [3.35 m] lane.</li>""", 1),
    ("""<li>The figures in this version are for the District of Columbia only.</li>""",
     """<li>Inside DC only: DC's Roadway Block is the only dataset with measured lane widths.</li>""", 1),
    ("""<p>The figures in this version are for the District of Columbia only. Outside DC the route still
plans, but the route list says "Outside DC: no figures yet". For a short summary""",
     "<p>" + _DC_ONLY + """</p>
<p>A route between points in DC is chosen to leave the District as little as it can; where it still crosses the
line, the route list says "Outside DC: no figures yet". For a short summary""", 1),
]
FIXES["ride-types"] = FIXES.get("ride-types", []) + [
    ("""2,000 riders<sup class="cite"><a href="#ref-8" aria-label="source 8">[8]</a></sup>, along with notes on federal land and reviewed hazard reports.""",
     """2,000 riders<sup class="cite"><a href="#ref-8" aria-label="source 8">[8]</a></sup>, along with notes on federal land and reviewed hazard reports.
It works inside DC only, as DC is the only place with measured lane widths to work out that capacity from;
for a point outside DC, the app offers Group Ride with trails off.""", 1),
]


# #722: the server's DC 311 send is not working; riders report each problem themselves.
FIXES["using"] += [
    ("""logs it where you are, with no note to type. Where RouteMaker can send DC reports itself, a DC
problem is sent at once and goes straight to Archived. In Plan,""",
     """logs it where you are, with no note to type. In Plan,""", 1),
]


def apply(name, html):
    if not common.V150:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
