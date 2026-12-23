"""The diagrams of how-it-works.html, each a <figure> as the page shows it."""

OVERVIEW = """<figure id="fig-overview" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 840 330" role="img" aria-labelledby="fig-overview-t fig-overview-d" focusable="false" style="min-width:600px">
<title id="fig-overview-t">From map data to your route</title>
<desc id="fig-overview-d">Map data from OpenStreetMap, street facts such as speeds, lanes and traffic counts, and riders&#x27; input go to AI raters, who set each road&#x27;s level; a second rater checks big changes. Each map update carries every road&#x27;s level, LTS 1 to 4, 4.5 or Avoid, into the stress map and the route finder (Valhalla). The route finder and live closures give your route in Go, Plan or a ride. Agency stress ratings are shown beside ours but never used.</desc>
<defs><marker id="ah-overview" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="20" width="160" height="54" rx="6"/>
<text class="tb" x="90.0" y="43.5" text-anchor="middle">Map data</text>
<text class="ts" style="font-size:13px" x="90.0" y="59.5" text-anchor="middle">OpenStreetMap</text>
<rect class="bx" x="10" y="86" width="160" height="54" rx="6"/>
<text class="tb" x="90.0" y="109.5" text-anchor="middle">Street facts</text>
<text class="ts" style="font-size:13px" x="90.0" y="125.5" text-anchor="middle">speeds, counts, lanes</text>
<rect class="bx" x="10" y="152" width="160" height="54" rx="6"/>
<text class="tb" x="90.0" y="175.5" text-anchor="middle">Riders&#x27; input</text>
<text class="ts" style="font-size:13px" x="90.0" y="191.5" text-anchor="middle">suggestions, surveys</text>
<path class="ar" d="M172,47 L218,95" marker-end="url(#ah-overview)"/>
<path class="ar" d="M172,113 L218,95" marker-end="url(#ah-overview)"/>
<path class="ar" d="M172,179 L218,95" marker-end="url(#ah-overview)"/>
<rect class="bx" x="220" y="50" width="180" height="90" rx="6"/>
<text class="tb" x="310.0" y="83.5" text-anchor="middle">AI raters</text>
<text class="ts" style="font-size:13px" x="310.0" y="99.5" text-anchor="middle">set each road&#x27;s level;</text>
<text class="ts" style="font-size:13px" x="310.0" y="115.5" text-anchor="middle">a second rater checks</text>
<path class="ar" d="M310,142 L310,188" marker-end="url(#ah-overview)"/>
<rect class="bxa" x="220" y="190" width="180" height="74" rx="6"/>
<text class="tb" x="310.0" y="215.5" text-anchor="middle">Map update</text>
<text class="ts" style="font-size:13px" x="310.0" y="231.5" text-anchor="middle">every road: LTS 1 to 4,</text>
<text class="ts" style="font-size:13px" x="310.0" y="247.5" text-anchor="middle">4.5 or Avoid</text>
<rect class="bx" x="450" y="40" width="170" height="58" rx="6"/>
<text class="tb" x="535.0" y="65.5" text-anchor="middle">Stress map</text>
<text class="ts" style="font-size:13px" x="535.0" y="81.5" text-anchor="middle">colors and dashes</text>
<rect class="bx" x="450" y="144" width="170" height="58" rx="6"/>
<text class="tb" x="535.0" y="169.5" text-anchor="middle">Route finder</text>
<text class="ts" style="font-size:13px" x="535.0" y="185.5" text-anchor="middle">Valhalla</text>
<rect class="bx" x="450" y="248" width="170" height="58" rx="6"/>
<text class="tb" x="535.0" y="273.5" text-anchor="middle">Live closures</text>
<text class="ts" style="font-size:13px" x="535.0" y="289.5" text-anchor="middle">work zones, alerts</text>
<path class="ar" d="M402,212 L448,72" marker-end="url(#ah-overview)"/>
<path class="ar" d="M402,232 L448,172" marker-end="url(#ah-overview)"/>
<rect class="bxa" x="670" y="144" width="160" height="58" rx="6"/>
<text class="tb" x="750.0" y="169.5" text-anchor="middle">Your route</text>
<text class="ts" style="font-size:13px" x="750.0" y="185.5" text-anchor="middle">Go, Plan, Ride</text>
<path class="ar" d="M622,173 L668,173" marker-end="url(#ah-overview)"/>
<path class="ar" d="M622,277 L645,277 L645,190 L668,190" marker-end="url(#ah-overview)"/>
<rect class="bx" x="10" y="240" width="160" height="58" rx="6"/>
<text class="tb" x="90.0" y="265.5" text-anchor="middle">Agency ratings</text>
<text class="ts" style="font-size:13px" x="90.0" y="281.5" text-anchor="middle">MoCo, DDOT, MDOT SHA</text>
<path class="ard" d="M172,269 L190,269 L190,316 L436,316 L436,84 L448,84" marker-end="url(#ah-overview)"/>
<text class="ts" style="font-size:13px" x="312" y="310" text-anchor="middle">shown beside ours, never used</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 680" role="img" aria-labelledby="fig-overview-n-t fig-overview-n-d" focusable="false">
<title id="fig-overview-n-t">From map data to your route</title>
<desc id="fig-overview-n-d">Map data from OpenStreetMap, street facts such as speeds, lanes and traffic counts, and riders&#x27; input go to AI raters, who set each road&#x27;s level; a second rater checks big changes. Each map update carries every road&#x27;s level, LTS 1 to 4, 4.5 or Avoid, into the stress map and the route finder (Valhalla). The route finder and live closures give your route in Go, Plan or a ride. Agency stress ratings are shown beside ours but never used.</desc>
<defs><marker id="ah-overview-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="42" y="8" width="268" height="50" rx="6"/>
<text class="tb" x="176.0" y="28.5" text-anchor="middle">Map data</text>
<text class="ts" x="176.0" y="48.5" text-anchor="middle">OpenStreetMap</text>
<path class="ar" d="M42,33 L24,33"/>
<rect class="bx" x="42" y="66" width="268" height="50" rx="6"/>
<text class="tb" x="176.0" y="86.5" text-anchor="middle">Street facts</text>
<text class="ts" x="176.0" y="106.5" text-anchor="middle">speeds, counts, lanes</text>
<path class="ar" d="M42,91 L24,91"/>
<rect class="bx" x="42" y="124" width="268" height="50" rx="6"/>
<text class="tb" x="176.0" y="144.5" text-anchor="middle">Riders&#x27; input</text>
<text class="ts" x="176.0" y="164.5" text-anchor="middle">suggestions, surveys</text>
<path class="ar" d="M42,149 L24,149"/>
<path class="ar" d="M24,33 L24,180" marker-end="url(#ah-overview-n)"/>
<rect class="bx" x="10" y="184" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="206.5" text-anchor="middle">AI raters</text>
<text class="ts" x="160.0" y="226.5" text-anchor="middle">set each road&#x27;s level;</text>
<text class="ts" x="160.0" y="246.5" text-anchor="middle">a second rater checks</text>
<path class="ar" d="M160,260 L160,280" marker-end="url(#ah-overview-n)"/>
<rect class="bxa" x="10" y="284" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="306.5" text-anchor="middle">Map update</text>
<text class="ts" x="160.0" y="326.5" text-anchor="middle">every road: LTS 1 to 4,</text>
<text class="ts" x="160.0" y="346.5" text-anchor="middle">4.5 or Avoid</text>
<path class="ar" d="M82,360 L82,380" marker-end="url(#ah-overview-n)"/>
<path class="ar" d="M237,360 L237,380" marker-end="url(#ah-overview-n)"/>
<rect class="bx" x="10" y="384" width="145" height="54" rx="6"/>
<text class="tb" x="82.5" y="406.5" text-anchor="middle">Stress map</text>
<text class="ts" x="82.5" y="426.5" text-anchor="middle">colors, dashes</text>
<rect class="bx" x="165" y="384" width="145" height="54" rx="6"/>
<text class="tb" x="237.5" y="406.5" text-anchor="middle">Route finder</text>
<text class="ts" x="237.5" y="426.5" text-anchor="middle">Valhalla</text>
<rect class="bx" x="10" y="462" width="145" height="54" rx="6"/>
<text class="tb" x="82.5" y="484.5" text-anchor="middle">Live closures</text>
<text class="ts" x="82.5" y="504.5" text-anchor="middle">work zones</text>
<path class="ar" d="M237,440 L237,540" marker-end="url(#ah-overview-n)"/>
<path class="ar" d="M82,518 L82,540" marker-end="url(#ah-overview-n)"/>
<rect class="bxa" x="10" y="544" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="566.5" text-anchor="middle">Your route</text>
<text class="ts" x="160.0" y="586.5" text-anchor="middle">Go, Plan, Ride</text>
<rect class="bx" x="10" y="618" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="640.5" text-anchor="middle">Agency ratings</text>
<text class="ts" x="160.0" y="660.5" text-anchor="middle">shown beside ours, never used</text>
</svg>
</div>
<figcaption>The whole system in one picture. The <a href="/about/architecture.html">architecture page</a> has the detail.</figcaption>
</figure>"""

RATING_FLOW = """<figure id="fig-rating-flow" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 704 176" role="img" aria-labelledby="fig-rating-flow-t fig-rating-flow-d" focusable="false" style="min-width:506px">
<title id="fig-rating-flow-t">How a road gets its level</title>
<desc id="fig-rating-flow-d">An AI rater reads all the data held for a road and sets its level, starting from the published LTS tables. A big change from the tables goes to a second, skeptical rater. The level carries a Why line. Agency ratings are shown beside it but never used.</desc>
<defs><marker id="ah-rating-flow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="30" width="150" height="70" rx="6"/>
<text class="tb" x="85.0" y="53.5" text-anchor="middle">All our data</text>
<text class="ts" x="85.0" y="69.5" text-anchor="middle">map, counts, speeds,</text>
<text class="ts" x="85.0" y="85.5" text-anchor="middle">riders&#x27; input</text>
<path class="ar" d="M162,65 L196,65" marker-end="url(#ah-rating-flow)"/>
<rect class="bx" x="198" y="30" width="150" height="70" rx="6"/>
<text class="tb" x="273.0" y="53.5" text-anchor="middle">AI rater</text>
<text class="ts" x="273.0" y="69.5" text-anchor="middle">starts from the</text>
<text class="ts" x="273.0" y="85.5" text-anchor="middle">LTS tables</text>
<path class="ar" d="M350,65 L384,65" marker-end="url(#ah-rating-flow)"/><text class="ts" x="367" y="24" text-anchor="middle">big change</text>
<rect class="bx" x="386" y="30" width="150" height="70" rx="6"/>
<text class="tb" x="461.0" y="53.5" text-anchor="middle">Second rater</text>
<text class="ts" x="461.0" y="69.5" text-anchor="middle">checks it,</text>
<text class="ts" x="461.0" y="85.5" text-anchor="middle">skeptically</text>
<path class="ar" d="M538,65 L572,65" marker-end="url(#ah-rating-flow)"/>
<rect class="bxa" x="574" y="30" width="120" height="70" rx="6"/>
<text class="tb" x="634.0" y="61.5" text-anchor="middle">The level</text>
<text class="ts" x="634.0" y="77.5" text-anchor="middle">with a Why line</text>
<rect class="bx" x="386" y="120" width="308" height="46" rx="6"/>
<text class="tb" x="540.0" y="147.5" text-anchor="middle">Agency ratings: shown beside it, never used</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 380" role="img" aria-labelledby="fig-rating-flow-n-t fig-rating-flow-n-d" focusable="false">
<title id="fig-rating-flow-n-t">How a road gets its level</title>
<desc id="fig-rating-flow-n-d">An AI rater reads all the data held for a road and sets its level, starting from the published LTS tables. A big change from the tables goes to a second, skeptical rater. The level carries a Why line. Agency ratings are shown beside it but never used.</desc>
<defs><marker id="ah-rating-flow-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="30.5" text-anchor="middle">All our data</text>
<text class="ts" x="160.0" y="50.5" text-anchor="middle">map, counts, speeds, riders</text>
<path class="ar" d="M160,64 L160,84" marker-end="url(#ah-rating-flow-n)"/>
<rect class="bx" x="10" y="88" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="110.5" text-anchor="middle">AI rater</text>
<text class="ts" x="160.0" y="130.5" text-anchor="middle">starts from the LTS tables</text>
<path class="ar" d="M160,144 L160,164" marker-end="url(#ah-rating-flow-n)"/>
<text class="ts" x="170" y="158" text-anchor="start">big change</text>
<rect class="bx" x="10" y="168" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="190.5" text-anchor="middle">Second rater</text>
<text class="ts" x="160.0" y="210.5" text-anchor="middle">checks it, skeptically</text>
<path class="ar" d="M160,224 L160,244" marker-end="url(#ah-rating-flow-n)"/>
<rect class="bxa" x="10" y="248" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="270.5" text-anchor="middle">The level</text>
<text class="ts" x="160.0" y="290.5" text-anchor="middle">with a Why line</text>
<rect class="bx" x="10" y="318" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="340.5" text-anchor="middle">Agency ratings</text>
<text class="ts" x="160.0" y="360.5" text-anchor="middle">shown beside it, never used</text>
</svg>
</div>
<figcaption>The raters and the second check are Claude, an AI model made by Anthropic.</figcaption>
</figure>"""

# The numbers fig-calm-miles draws, held to the code by tests/test_about_figures_match_code.py.
# Default's LTS 4 calm miles a mile, low and high, and an LTS 4 crossing from a stop sign, calm miles.
CALM_MILES_DRAWN = {"default_lts4": (13, 16), "stop_lts4": 0.76}

CALM_MILES = """<figure id="fig-calm-miles" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 640 180" role="img" aria-labelledby="fig-calm-miles-t fig-calm-miles-d" focusable="false" style="min-width:460px">
<title id="fig-calm-miles-t">Calm miles: how a route adds up its cost</title>
<desc id="fig-calm-miles-d">A mile of quiet street costs 1 calm mile. On the Default ride type a mile of busy LTS 4 road costs about 13 to 16 calm miles, as if it were that much longer. Crossing an LTS 4 road from a stop sign adds about 0.76 calm mile. The route with the fewest calm miles wins.</desc>
<defs><marker id="ah-calm-miles" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="20" y="20" width="300" height="36" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="170.0" y="42.5" text-anchor="middle">Quiet street: 1 mi</text>
<path class="ar" d="M326,38 L372,38" marker-end="url(#ah-calm-miles)"/>
<text class="t" x="380" y="43" text-anchor="start">costs 1 calm mile</text>
<rect x="20" y="74" width="300" height="36" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="170.0" y="96.5" text-anchor="middle">Busy LTS 4 road: 1 mi</text>
<path class="ar" d="M326,92 L372,92" marker-end="url(#ah-calm-miles)"/>
<text class="t" x="380" y="97" text-anchor="start">costs about 13 to 16 calm miles</text>
<rect class="bx" x="20" y="128" width="300" height="36" rx="6"/>
<text class="tb" x="170.0" y="150.5" text-anchor="middle">Crossing an LTS 4 road at a stop sign</text>
<path class="ar" d="M326,146 L372,146" marker-end="url(#ah-calm-miles)"/>
<text class="t" x="380" y="151" text-anchor="start">adds about 0.76 calm mile</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 260" role="img" aria-labelledby="fig-calm-miles-n-t fig-calm-miles-n-d" focusable="false">
<title id="fig-calm-miles-n-t">Calm miles: how a route adds up its cost</title>
<desc id="fig-calm-miles-n-d">A mile of quiet street costs 1 calm mile. On the Default ride type a mile of busy LTS 4 road costs about 13 to 16 calm miles, as if it were that much longer. Crossing an LTS 4 road from a stop sign adds about 0.76 calm mile. The route with the fewest calm miles wins.</desc>
<defs><marker id="ah-calm-miles-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="10" y="10" width="300" height="40" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="160.0" y="34.5" text-anchor="middle">Quiet street: 1 mi</text>
<text class="t" x="10" y="76" text-anchor="start">costs 1 calm mile</text>
<rect x="10" y="94" width="300" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="160.0" y="118.5" text-anchor="middle">Busy LTS 4 road: 1 mi</text>
<text class="t" x="10" y="160" text-anchor="start">costs about 13 to 16 calm miles</text>
<rect class="bx" x="10" y="178" width="300" height="40" rx="6"/>
<text class="tb" x="160.0" y="203.5" text-anchor="middle">Crossing an LTS 4 road at a stop sign</text>
<text class="t" x="10" y="244" text-anchor="start">adds about 0.76 calm mile</text>
</svg>
</div>
<figcaption>The Default ride type. Other ride types weigh busy roads more or less.</figcaption>
</figure>"""
