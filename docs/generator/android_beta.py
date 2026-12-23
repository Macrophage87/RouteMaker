"""Join the Android beta: the three steps a tester takes, short enough to read on a phone.

The owner, 2026-10-31: "make a page that will include a webpage guide to joining the beta. I have a
google group that they can join, which will then add themselves to it and then download the app."
Not in the docs menu: it is a page we send testers a link to (Discord); it is the beta signup itself.
"""

import re

from common import Refs, page
from figures import android_beta as fig

REFS = Refs([
    "gplay_testing",
])
c = REFS.c


INTRO = f"""
<p class="lead">RouteMaker is a free, open source app that plans calm bike routes and talks you through them.
The Android app is in testing on Google Play, and you can join in three steps.</p>

<p>On an iPhone? There is no iPhone app yet: see <a href="/about/welcome.html#iphone">testing on iPhone</a>.</p>
<p>Do these on your phone, or anywhere you are signed in to the same Google account as your phone's
Play Store.</p>

<ol class="steps">
<li><strong>Join the testers group.</strong> Open <a href="https://groups.google.com/g/routemaker-testing">the RouteMaker testers group</a>, sign in
to Google if it asks, and tap <strong>Join group</strong>.</li>
<li><strong>Opt in on Google Play.</strong> Open <a href="https://play.google.com/apps/testing/com.routemakerdc.app">the RouteMaker testing page</a> and tap
<strong>Become a tester</strong>.</li>
<li><strong>Install the app.</strong> On your phone, open <a href="https://play.google.com/store/apps/details?id=com.routemakerdc.app">RouteMaker on Google Play</a> and
tap <strong>Install</strong>. If Play says the app isn't available yet, wait a few minutes and try again.</li>
</ol>
{fig.BETA_STEPS}
<p class="short"><strong>Please stay in for at least 14 days.</strong> Google lets a new personal developer account
release an app to everyone only after at least 12 testers have stayed opted in for 14 days in a row
{c("gplay_testing")}, so keep the app installed and stay in the
group until then.</p>

"""

PROBLEMS = """<h2 id="problems">Found a problem?</h2>
<p>Tell us on <a href="https://discord.gg/Qwz6BEt6gc">Discord</a> or email <a href="mailto:stephen@routemakerdc.com">stephen@routemakerdc.com</a>. What you tapped and
what you expected helps most.</p>

"""

LEAVE = """<h2 id="leave">Leaving the test</h2>
<p>Open <a href="https://play.google.com/apps/testing/com.routemakerdc.app">the testing page</a>, tap <strong>Leave the program</strong>, then uninstall the
app.</p>

"""

SOURCES = f"""<h2 id="sources">Sources</h2>
<ol class="refs">
{REFS.html()}
</ol>
"""

STEPS_CSS = """<style>
  ol.steps { padding-left: 1.5rem; }
  ol.steps li { margin: 0 0 0.75rem; padding-left: 0.25rem; }
</style>
"""

html = page(
    "android-beta",
    "Join the Android beta",
    "How to join RouteMaker's Android test on Google Play: join the testers group, opt in, install.",
    "".join([
        INTRO,
        PROBLEMS,
        LEAVE,
        SOURCES,
    ]),
).replace("</head>", STEPS_CSS + "</head>", 1)
# No docs menu, so the first screen on a phone is the page's own top lines.
html = re.sub(r'\s*<nav class="docs".*?</nav>', "", html, count=1, flags=re.S)
