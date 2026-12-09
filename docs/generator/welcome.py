"""Welcome, new tester: one screen on a phone, then the step for your own device.

From the "Get ready for a dozen testers" backlog item (2026-11-12, area 13 item 2): the page a new tester is
sent, the inverted pyramid.
Not in the docs menu, like android-beta. The pages allow no script, so it cannot pick a block by device:
each block (Android, iPhone, computer, everyone) is a closed fold to open (the owner, 2026-11-13: "Have each
expandable"), under the line that a browser always works ("Some people just don't like to download things").
The reports e-mail stays off this page: its domain is the beta's, which stays out of the public repo.
Built only when named (build.py), from v0.26.0, so older releases' pages stay byte-identical.
"""
import re
from html import escape
from common import page, RELEASE, SWFL_OPEN
from android_beta import GROUP_URL, OPTIN_URL, STORE_URL, DISCORD_URL


# v0.27.0 (the owner, 2026-11-13, "add those all in"): on iPhone, Start ride is for rides up to 30 miles, and the
# answer for a longer ride or a pocketed phone is the cues taken along; an app comes after Android.
IPHONE_LONG = ("<p>Start ride is for rides up to 30 miles (48 km) on iPhone. For a longer ride, or with the phone in a "
               "pocket, take the cues along: in Plan, set <strong>File type</strong> to <strong>Cue sheet image</strong> "
               "for pictures to use as your lock screen, or download a GPX for a bike computer. An iPhone app is planned "
               "after the Android app.</p>\n") if RELEASE >= (0, 27, 0) else ""


def a(href: str, text: str) -> str:
    return f'<a href="{escape(href)}">{text}</a>'


body = f"""
<p class="lead"><strong>RouteMaker plans calm bike routes from DC to Baltimore{" and in Southwest Florida" if SWFL_OPEN else ""}, and talks you through
them.</strong> Free, open source, still in testing.</p>

<p><strong>No download needed:</strong> RouteMaker works in a browser, on a phone or a computer. The Android
app keeps voice cues going with the screen locked.</p>

<p class="jump">Open the one for your device, then Everyone:</p>

<details class="more" id="android"><summary>Android</summary>
<div class="more-body">
<ol class="steps">
<li>Join {a(GROUP_URL, "the testers group")} (tap <strong>Join group</strong>).</li>
<li>Opt in on {a(OPTIN_URL, "the testing page")} (tap <strong>Become a tester</strong>).</li>
<li>Install {a(STORE_URL, "RouteMaker from Google Play")}, open it, and press <strong>Go</strong>.</li>
</ol>
<p>Or skip the app and just {a("/", "use the browser")}.</p>
<p>At your first ride the app may say your phone can stop it. Press
<strong>Set battery to Unrestricted</strong> and choose Unrestricted on the page it opens, or cues can go quiet
mid-ride. More: {a("/about/android-beta.html", "Join the Android beta")}.</p>
</div></details>

<details class="more" id="iphone"><summary>iPhone</summary>
<div class="more-body">
<ol class="steps">
<li>There is no iPhone app yet, so open this site in Safari, not inside another app.</li>
<li>Tap Share, then <strong>Add to Home Screen</strong>, and open RouteMaker from there.</li>
<li>Allow location while using the app.</li>
</ol>
<p>Go, Plan and the ride's voice cues work. Cues stop when the screen locks, so RouteMaker asks to keep the
screen on during a ride and tells you if it can't (then set Auto-Lock to Never).</p>
{IPHONE_LONG}</div></details>

<details class="more" id="computer"><summary>Computer</summary>
<div class="more-body">
<p>{a("/", "Open the map")} in any browser to plan routes, or download one for a bike computer.</p>
</div></details>

<details class="more" id="everyone"><summary>Everyone</summary>
<div class="more-body">
<ul>
<li><strong>Something went wrong?</strong> Settings, About, <strong>Send feedback</strong>. No account
needed. Or tell us on {a(DISCORD_URL, "Discord")}.</li>
<li><strong>What's new:</strong> the changelog channel on {a(DISCORD_URL, "Discord")}.</li>
<li><strong>When something is down,</strong> a short line at the top of Go and Plan says so, such as
"Updating. Back in a few minutes." No line means it is working, unless you are offline.</li>
<li><strong>Screen readers and other access needs:</strong> {a("/about/accessibility.html", "Accessibility")}.</li>
</ul>
</div></details>
"""

STEPS_CSS = """<style>
  ol.steps { padding-left: 1.5rem; }
  ol.steps li { margin: 0 0 0.5rem; padding-left: 0.25rem; }
  p.jump { font-weight: 600; margin-bottom: 0.25rem; }
</style>
"""

html = page(
    "welcome", "Welcome, tester",
    "Start testing RouteMaker: the steps for Android, iPhone or a computer, and how to tell us what went wrong.",
    body,
).replace("</head>", STEPS_CSS + "</head>", 1)
# No docs menu, so the top line and the jump list are the first screen on a phone (as android-beta).
html = re.sub(r'\s*<nav class="docs".*?</nav>', "", html, count=1, flags=re.S)
