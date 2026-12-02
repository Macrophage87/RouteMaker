"""Page changes for v0.15.2, applied after upcoming (v0.15.1)."""
import common

FIXES = {
    "using": [
        # See everyone (#752).
        ("""<strong>Locate</strong> (Where am I?),
<strong>Text</strong>""", """<strong>Everyone</strong> (first, while other riders' dots are on the map),
<strong>Locate</strong> (Where am I?), <strong>Text</strong>""", 1),
        ("""<strong>Large text</strong> makes the next turn as big as it fits.</li>""",
         """<strong>Large text</strong> makes the next turn as big as it fits.</li>
<li><strong>Everyone</strong>, a two-people button above Locate, shows on a ride or in Roam whenever other
riders' dots (Share live, Group Ride or Mass Ride) are on the map. A tap fits you and every dot on the map, and keeps
doing so as they move; the button is shown pressed while the view is on. Tap it again, or Where am I?, to follow you
again. Moving the map by hand, or Detour's Show on map, ends it too (30 seconds left alone then brings the map back
to you). While the view is on, being left alone keeps it, and Where am I? is not marked as the map having stopped
following you. It ends by itself when the last dot goes or the ride ends. A screen reader hears it as See everyone
on the ride.</li>""", 1),
        # Favorites' order (#751).
        ("""Work (or Set Work), then your other saved places in the order you added them, and one tap rides to one.""",
         """Work (or Set Work), then your other saved places in the order you set, and one tap rides to one.""", 1),
        ("""<strong>Edit</strong> has Change Home and
Remove, so More leaves out Change home.""",
         """<strong>Edit</strong> has Change Home and
Remove, so More leaves out Change home, and <strong>Move up</strong> and <strong>Move down</strong> for each place
after Work (Home and Work stay first); the new order is kept with your account.""", 1),
        # Primary Go method (#751).
        ("""<strong>Default ride type</strong>. Kept with your account""",
         """<strong>Primary Go method</strong>, the ride type Go opens in (Bikeshare or Bikeshare + transit among them);
Go's ride chips start with it, after the ride type in use if you picked another. Kept with your account""", 1),
    ],
    "accessibility": [
        ("(Locate, Text, Share live, Detour, 311, More)",
         "(Locate, Text, Share live, Detour, 311, More, and Everyone above Locate while other riders' dots are on the "
         "map, shown pressed while its view is on)", 1),
    ],
}


# Shared rides and Resume (#763): on with common.RESUME_JOIN.
RESUME = [
        ("""It doesn't start over
a ride already going or the question about resuming one.""",
         """It doesn't start over
a ride already going; a kept ride's question about resuming is skipped and the link joins.""", 1),
        ("""forgets it; Escape only puts the question off until the app next opens.""",
         """forgets it; Escape only puts the question off until the app next opens. A resumed ride rejoins the shared ride it
was on, followed or led, so dots and alerts carry on; a leader leads again only while the link and its key are the
same. Opening the app from a leader's link skips the question and joins that ride.""", 1),
]


def apply(name, html):
    if not common.V152:
        return html
    fixes = FIXES.get(name, []) + (RESUME if name == "using" and common.RESUME_JOIN else [])
    for old, new, n in fixes:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
