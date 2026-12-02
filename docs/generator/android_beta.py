"""Join the Android beta: the three steps a tester takes, short enough to read on a phone.

The owner, 2026-10-31: "make a page that will include a webpage guide to joining the beta. I have a
google group that they can join, which will then add themselves to it and then download the app."
Not in the docs menu: it is a page we send testers a link to (Discord, the signup form's reply).
Built from v0.16.3 (build.py), so older releases' pages stay byte-identical.
"""
import re
from html import escape
from common import page, RELEASE

# The testers' Google Group: joining it is what puts a tester on the closed test's list.
GROUP_URL = "https://groups.google.com/g/routemaker-testing"
# Play's own pages for the app (app id com.routemakerdc.app): the closed test's opt-in, and the listing.
OPTIN_URL = "https://play.google.com/apps/testing/com.routemakerdc.app"
STORE_URL = "https://play.google.com/store/apps/details?id=com.routemakerdc.app"
DISCORD_URL = "https://discord.gg/Qwz6BEt6gc"
EMAIL = "stephen@routemakerdc.com"


def a(href: str, text: str) -> str:
    return f'<a href="{escape(href)}">{text}</a>'


# v0.27.0: an iPhone tester who got this link is sent to the iPhone page (there is no iPhone app yet).
IPHONE = '<p>On an iPhone? There is no iPhone app yet: see <a href="/about/welcome.html#iphone">testing on iPhone</a>.</p>\n' if RELEASE >= (0, 27, 0) else ""

body = f"""
<p class="lead">RouteMaker is a free, open source route planning and navigation tool for a wide variety of
cycling applications. The Android app is in testing on Google Play, and you can join in three steps.</p>

{IPHONE}<p>Do these on your phone, or anywhere you are signed in to the same Google account as your phone's
Play Store.</p>

<ol class="steps">
<li><strong>Join the testers group.</strong> Open {a(GROUP_URL, "the RouteMaker testers group")}, sign in
to Google if it asks, and tap <strong>Join group</strong>.</li>
<li><strong>Opt in on Google Play.</strong> Open {a(OPTIN_URL, "the RouteMaker testing page")} and tap
<strong>Become a tester</strong>.</li>
<li><strong>Install the app.</strong> On your phone, open {a(STORE_URL, "RouteMaker on Google Play")} and
tap <strong>Install</strong>. If Play says the app isn't available yet, wait a few minutes and try again.</li>
</ol>

<p class="short"><strong>Please stay in for at least 14 days.</strong> Google lets us release the app to
everyone only after 12 testers have stayed opted in for 14 days in a row, so keep the app installed and
stay in the group until then.</p>

<h2 id="problems">Found a problem?</h2>
<p>Tell us on {a(DISCORD_URL, "Discord")} or email {a("mailto:" + EMAIL, EMAIL)}. What you tapped and
what you expected helps most.</p>

<h2 id="leave">Leaving the test</h2>
<p>Open {a(OPTIN_URL, "the testing page")}, tap <strong>Leave the program</strong>, then uninstall the
app.</p>
"""

STEPS_CSS = """<style>
  ol.steps { padding-left: 1.5rem; }
  ol.steps li { margin: 0 0 0.75rem; padding-left: 0.25rem; }
</style>
"""

html = page(
    "android-beta", "Join the Android beta",
    "How to join RouteMaker's Android test on Google Play: join the testers group, opt in, install.",
    body,
).replace("</head>", STEPS_CSS + "</head>", 1)
# No docs menu: on a phone it fills the first screen before step 1 ("nobody reads walls", the
# simplicity rule); the page links back to the map and the overview instead.
html = re.sub(r'\s*<nav class="docs".*?</nav>', "", html, count=1, flags=re.S)
