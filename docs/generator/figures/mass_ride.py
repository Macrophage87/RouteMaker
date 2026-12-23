"""The diagrams of mass-ride.html, each a <figure> as the page shows it."""

GLANCE_MASS = """<figure id="fig-glance-mass" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 150" role="img" aria-labelledby="fig-glance-mass-t fig-glance-mass-d" focusable="false" style="min-width:547px">
<title id="fig-glance-mass-t">Mass Ride at a glance</title>
<desc id="fig-glance-mass-d">Mass Ride plans in four steps: the size of your group; how many riders each road can carry per minute, about 100 for each lane; how long each crossing must be held and how many corkers it needs; and from those, the route that keeps the group flowing. It does not plan by traffic stress, because a mass ride takes the lane.</desc>
<defs><marker id="ah-glance-mass" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="30" width="170" height="74" rx="6"/>
<text class="tb" x="95.0" y="63.5" text-anchor="middle">Your group</text>
<text class="ts" x="95.0" y="79.5" text-anchor="middle">how many riders</text>
<path class="ar" d="M182,67 L198,67" marker-end="url(#ah-glance-mass)"/>
<rect class="bx" x="200" y="30" width="170" height="74" rx="6"/>
<text class="tb" x="285.0" y="55.5" text-anchor="middle">Each road</text>
<text class="ts" x="285.0" y="71.5" text-anchor="middle">riders per minute,</text>
<text class="ts" x="285.0" y="87.5" text-anchor="middle">about 100 a lane</text>
<path class="ar" d="M372,67 L388,67" marker-end="url(#ah-glance-mass)"/>
<rect class="bx" x="390" y="30" width="170" height="74" rx="6"/>
<text class="tb" x="475.0" y="55.5" text-anchor="middle">Each crossing</text>
<text class="ts" x="475.0" y="71.5" text-anchor="middle">how long to hold it,</text>
<text class="ts" x="475.0" y="87.5" text-anchor="middle">corkers needed</text>
<path class="ar" d="M562,67 L578,67" marker-end="url(#ah-glance-mass)"/>
<rect class="bxa" x="580" y="30" width="170" height="74" rx="6"/>
<text class="tb" x="665.0" y="55.5" text-anchor="middle">The route</text>
<text class="ts" x="665.0" y="71.5" text-anchor="middle">that keeps the</text>
<text class="ts" x="665.0" y="87.5" text-anchor="middle">group flowing</text>
<text class="ts" x="380" y="134" text-anchor="middle">Not traffic stress: a mass ride takes the lane, so width and crossings decide it.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 440" role="img" aria-labelledby="fig-glance-mass-n-t fig-glance-mass-n-d" focusable="false">
<title id="fig-glance-mass-n-t">Mass Ride at a glance</title>
<desc id="fig-glance-mass-n-d">Mass Ride plans in four steps: the size of your group; how many riders each road can carry per minute, about 100 for each lane; how long each crossing must be held and how many corkers it needs; and from those, the route that keeps the group flowing. It does not plan by traffic stress, because a mass ride takes the lane.</desc>
<defs><marker id="ah-glance-mass-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="30.5" text-anchor="middle">Your group</text>
<text class="ts" x="160.0" y="50.5" text-anchor="middle">how many riders</text>
<path class="ar" d="M160.0,64 L160.0,84" marker-end="url(#ah-glance-mass-n)"/>
<rect class="bx" x="10" y="88" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="110.5" text-anchor="middle">Each road</text>
<text class="ts" x="160.0" y="130.5" text-anchor="middle">riders per minute,</text>
<text class="ts" x="160.0" y="150.5" text-anchor="middle">about 100 a lane</text>
<path class="ar" d="M160.0,164 L160.0,184" marker-end="url(#ah-glance-mass-n)"/>
<rect class="bx" x="10" y="188" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="210.5" text-anchor="middle">Each crossing</text>
<text class="ts" x="160.0" y="230.5" text-anchor="middle">how long to hold it,</text>
<text class="ts" x="160.0" y="250.5" text-anchor="middle">corkers needed</text>
<path class="ar" d="M160.0,264 L160.0,284" marker-end="url(#ah-glance-mass-n)"/>
<rect class="bxa" x="10" y="288" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="310.5" text-anchor="middle">The route</text>
<text class="ts" x="160.0" y="330.5" text-anchor="middle">that keeps the</text>
<text class="ts" x="160.0" y="350.5" text-anchor="middle">group flowing</text>
<text class="ts" x="160.0" y="388" text-anchor="middle">Not traffic stress: a mass ride takes</text>
<text class="ts" x="160.0" y="408" text-anchor="middle">the lane, so width and crossings</text>
<text class="ts" x="160.0" y="428" text-anchor="middle">decide it.</text>
</svg>
</div>
<figcaption>A queueing problem, not a traffic-stress problem.</figcaption>
</figure>"""

MASSMAP = """<figure id="fig-massmap" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 880 300" role="img" aria-labelledby="fig-massmap-t fig-massmap-d" focusable="false" style="min-width:600px">
<title id="fig-massmap-t">What the Mass Ride map looks like</title>
<desc id="fig-massmap-d">A sketch of a street grid on the Mass Ride map. Each road is drawn in its riders-per-minute band: a wide purple solid line for 200 and up (wide open), a green solid line for 120 to 200 (good), an orange long-dashed line for 60 to 120 (tight) and a thin red short-dashed line for under 60 (bottleneck). One stretch rated Avoid is a dark dash-dot line on a red casing with the word AVOID and no figure. A reviewed hazard is a near-black dash-dot rail beside a road. A corner of federal land is shaded. A key beside the sketch repeats each look.</desc>
<defs><marker id="ah-massmap" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="0" y="0" width="520" height="300" fill="#efece6" stroke="#1c1917" stroke-width="0.8"/>
<rect x="330" y="190" width="190" height="110" fill="#d9ead3"/>
<text class="tk" x="370" y="290" text-anchor="middle" style="font-weight:400;font-size:11px">Federal land</text>
<line x1="60" y1="0" x2="60" y2="300" stroke="#ffffff" stroke-width="6"/>
<line x1="170" y1="0" x2="170" y2="300" stroke="#ffffff" stroke-width="6"/>
<line x1="280" y1="0" x2="280" y2="300" stroke="#ffffff" stroke-width="6"/>
<line x1="410" y1="0" x2="410" y2="300" stroke="#ffffff" stroke-width="6"/>
<line x1="0" y1="60" x2="520" y2="60" stroke="#ffffff" stroke-width="6"/>
<line x1="0" y1="150" x2="520" y2="150" stroke="#ffffff" stroke-width="6"/>
<line x1="0" y1="240" x2="520" y2="240" stroke="#ffffff" stroke-width="6"/>
<line x1="0" y1="150" x2="520" y2="150" stroke="#ffffff" stroke-width="10.5"/><line x1="0" y1="150" x2="520" y2="150" stroke="#6a3d9a" stroke-width="8.5"/>
<line x1="170" y1="0" x2="170" y2="300" stroke="#1c1917" stroke-width="9"/><line x1="170" y1="0" x2="170" y2="300" stroke="#1a9850" stroke-width="7"/>
<line x1="280" y1="0" x2="280" y2="150" stroke="#1c1917" stroke-width="7.5"/><line x1="280" y1="0" x2="280" y2="150" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="0" y1="60" x2="170" y2="60" stroke="#1c1917" stroke-width="7.5"/><line x1="0" y1="60" x2="170" y2="60" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="280" y1="60" x2="520" y2="60" stroke="#1c1917" stroke-width="6"/><line x1="280" y1="60" x2="520" y2="60" stroke="#d7191c" stroke-width="4" stroke-dasharray="6 4"/>
<line x1="60" y1="150" x2="60" y2="300" stroke="#1c1917" stroke-width="9"/><line x1="60" y1="150" x2="60" y2="300" stroke="#1a9850" stroke-width="7"/>
<line x1="410" y1="150" x2="410" y2="300" stroke="#1c1917" stroke-width="7.5"/><line x1="410" y1="150" x2="410" y2="300" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="170" y1="240" x2="410" y2="240" stroke="#ee3b2c" stroke-width="9"/><line x1="170" y1="240" x2="410" y2="240" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/><text x="290" y="231" text-anchor="middle" style="font:700 12px system-ui,sans-serif" fill="#14040a" stroke="#ffffff" stroke-width="3" paint-order="stroke">AVOID</text>
<line x1="300" y1="140" x2="400" y2="140" stroke="#ffffff" stroke-width="5"/><line x1="300" y1="140" x2="400" y2="140" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>
<text x="350" y="130" text-anchor="middle" style="font:600 11px system-ui,sans-serif" fill="#111" stroke="#fff" stroke-width="3" paint-order="stroke">hazard rail</text>
<line x1="550" y1="26" x2="610" y2="26" stroke="#1c1917" stroke-width="6"/><line x1="550" y1="26" x2="610" y2="26" stroke="#d7191c" stroke-width="4" stroke-dasharray="6 4"/>
<text class="t" x="620" y="30" text-anchor="start">Under 60: bottleneck</text>
<line x1="550" y1="66" x2="610" y2="66" stroke="#1c1917" stroke-width="7.5"/><line x1="550" y1="66" x2="610" y2="66" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<text class="t" x="620" y="70" text-anchor="start">60 to 120: tight</text>
<line x1="550" y1="106" x2="610" y2="106" stroke="#1c1917" stroke-width="9"/><line x1="550" y1="106" x2="610" y2="106" stroke="#1a9850" stroke-width="7"/>
<text class="t" x="620" y="110" text-anchor="start">120 to 200: good</text>
<line x1="550" y1="146" x2="610" y2="146" stroke="#ffffff" stroke-width="10.5"/><line x1="550" y1="146" x2="610" y2="146" stroke="#6a3d9a" stroke-width="8.5"/>
<text class="t" x="620" y="150" text-anchor="start">200 and up: wide open</text>
<line x1="550" y1="186" x2="610" y2="186" stroke="#ee3b2c" stroke-width="9"/><line x1="550" y1="186" x2="610" y2="186" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>
<text class="t" x="620" y="190" text-anchor="start">Avoid: no figure, the word AVOID</text>
<line x1="550" y1="226" x2="610" y2="226" stroke="#ffffff" stroke-width="5"/><line x1="550" y1="226" x2="610" y2="226" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>
<text class="t" x="620" y="230" text-anchor="start">Reviewed hazard, beside the road</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 480" role="img" aria-labelledby="fig-massmap-n-t fig-massmap-n-d" focusable="false">
<title id="fig-massmap-n-t">What the Mass Ride map looks like</title>
<desc id="fig-massmap-n-d">A sketch of a street grid on the Mass Ride map. Each road is drawn in its riders-per-minute band: a wide purple solid line for 200 and up (wide open), a green solid line for 120 to 200 (good), an orange long-dashed line for 60 to 120 (tight) and a thin red short-dashed line for under 60 (bottleneck). One stretch rated Avoid is a dark dash-dot line on a red casing with the word AVOID and no figure. A reviewed hazard is a near-black dash-dot rail beside a road. A corner of federal land is shaded. A key beside the sketch repeats each look.</desc>
<defs><marker id="ah-massmap-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="10" y="10" width="300" height="220" fill="#efece6" stroke="#1c1917" stroke-width="0.8"/>
<rect x="200.4" y="149.3" width="109.6" height="80.7" fill="#d9ead3"/>
<text class="tk" x="280.3" y="204.0" text-anchor="middle" style="font-weight:400;font-size:12px">Federal</text>
<text class="tk" x="280.3" y="220.0" text-anchor="middle" style="font-weight:400;font-size:12px">land</text>
<line x1="44.6" y1="10" x2="44.6" y2="230" stroke="#ffffff" stroke-width="5"/>
<line x1="108.1" y1="10" x2="108.1" y2="230" stroke="#ffffff" stroke-width="5"/>
<line x1="171.5" y1="10" x2="171.5" y2="230" stroke="#ffffff" stroke-width="5"/>
<line x1="246.5" y1="10" x2="246.5" y2="230" stroke="#ffffff" stroke-width="5"/>
<line x1="10" y1="54.0" x2="310" y2="54.0" stroke="#ffffff" stroke-width="5"/>
<line x1="10" y1="120.0" x2="310" y2="120.0" stroke="#ffffff" stroke-width="5"/>
<line x1="10" y1="186.0" x2="310" y2="186.0" stroke="#ffffff" stroke-width="5"/>
<line x1="10.0" y1="120.0" x2="310.0" y2="120.0" stroke="#ffffff" stroke-width="10.5"/><line x1="10.0" y1="120.0" x2="310.0" y2="120.0" stroke="#6a3d9a" stroke-width="8.5"/>
<line x1="108.1" y1="10.0" x2="108.1" y2="230.0" stroke="#1c1917" stroke-width="9"/><line x1="108.1" y1="10.0" x2="108.1" y2="230.0" stroke="#1a9850" stroke-width="7"/>
<line x1="171.5" y1="10.0" x2="171.5" y2="120.0" stroke="#1c1917" stroke-width="7.5"/><line x1="171.5" y1="10.0" x2="171.5" y2="120.0" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="10.0" y1="54.0" x2="108.1" y2="54.0" stroke="#1c1917" stroke-width="7.5"/><line x1="10.0" y1="54.0" x2="108.1" y2="54.0" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="171.5" y1="54.0" x2="310.0" y2="54.0" stroke="#1c1917" stroke-width="6"/><line x1="171.5" y1="54.0" x2="310.0" y2="54.0" stroke="#d7191c" stroke-width="4" stroke-dasharray="6 4"/>
<line x1="44.6" y1="120.0" x2="44.6" y2="230.0" stroke="#1c1917" stroke-width="9"/><line x1="44.6" y1="120.0" x2="44.6" y2="230.0" stroke="#1a9850" stroke-width="7"/>
<line x1="246.5" y1="120.0" x2="246.5" y2="230.0" stroke="#1c1917" stroke-width="7.5"/><line x1="246.5" y1="120.0" x2="246.5" y2="230.0" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<line x1="108.1" y1="186.0" x2="246.5" y2="186.0" stroke="#ee3b2c" stroke-width="9"/><line x1="108.1" y1="186.0" x2="246.5" y2="186.0" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/><text x="177.3" y="176.0" text-anchor="middle" style="font:700 13px system-ui,sans-serif" fill="#14040a" stroke="#ffffff" stroke-width="3" paint-order="stroke">AVOID</text>
<line x1="183.1" y1="107.0" x2="240.8" y2="107.0" stroke="#ffffff" stroke-width="5"/><line x1="183.1" y1="107.0" x2="240.8" y2="107.0" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>
<text x="217.9" y="98.0" text-anchor="middle" style="font:600 12px system-ui,sans-serif" fill="#111" stroke="#fff" stroke-width="3" paint-order="stroke">hazard rail</text>
<line x1="10" y1="260" x2="66" y2="260" stroke="#1c1917" stroke-width="6"/><line x1="10" y1="260" x2="66" y2="260" stroke="#d7191c" stroke-width="4" stroke-dasharray="6 4"/>
<text class="t" x="78" y="265" text-anchor="start">Under 60: bottleneck</text>
<line x1="10" y1="294" x2="66" y2="294" stroke="#1c1917" stroke-width="7.5"/><line x1="10" y1="294" x2="66" y2="294" stroke="#f28e2b" stroke-width="5.5" stroke-dasharray="14 4"/>
<text class="t" x="78" y="299" text-anchor="start">60 to 120: tight</text>
<line x1="10" y1="328" x2="66" y2="328" stroke="#1c1917" stroke-width="9"/><line x1="10" y1="328" x2="66" y2="328" stroke="#1a9850" stroke-width="7"/>
<text class="t" x="78" y="333" text-anchor="start">120 to 200: good</text>
<line x1="10" y1="362" x2="66" y2="362" stroke="#ffffff" stroke-width="10.5"/><line x1="10" y1="362" x2="66" y2="362" stroke="#6a3d9a" stroke-width="8.5"/>
<text class="t" x="78" y="367" text-anchor="start">200 and up: wide open</text>
<line x1="10" y1="396" x2="66" y2="396" stroke="#ee3b2c" stroke-width="9"/><line x1="10" y1="396" x2="66" y2="396" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>
<text class="t" x="78" y="401" text-anchor="start">Avoid: no figure,</text>
<text class="t" x="78" y="421" text-anchor="start">the word AVOID</text>
<line x1="10" y1="446" x2="66" y2="446" stroke="#ffffff" stroke-width="5"/><line x1="10" y1="446" x2="66" y2="446" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>
<text class="t" x="78" y="451" text-anchor="start">Reviewed hazard,</text>
<text class="t" x="78" y="471" text-anchor="start">beside the road</text>
</svg>
</div>
<figcaption>A sketch, not a real place. Wider and solid means more riders a minute; color is never the only cue.</figcaption>
</figure>"""

CHARTS = """<figure id="fig-charts" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 880 400" role="img" aria-labelledby="fig-charts-t fig-charts-d" focusable="false" style="min-width:600px">
<title id="fig-charts-t">The three route charts of a planned Mass Ride</title>
<desc id="fig-charts-d">Three charts stacked on one shared distance axis, 0 to 10 miles. First, riders per minute: bars filled in the band colors, with dotted guides at 60, 120 and 200, a dashed line for what the ride size needs, and an arrow at the narrowest point, 48 a minute. Second, corker load: a stepped line of how many corkers are holding junctions at once, with a tick at each junction that needs corkers, and a hatched stretch labeled NOT CHECKED where junctions were not checked. Third, elevation: the height line, with steep grades marked in amber. A dashed vertical marker crosses all three at the same mile.</desc>
<defs><marker id="ah-charts" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="34" text-anchor="start">1. Riders</text>
<text class="tb" x="10" y="50" text-anchor="start">per minute</text>
<line x1="140" y1="112.3" x2="860" y2="112.3" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="134" y="116.3076923076923" text-anchor="end">60</text>
<line x1="140" y1="84.6" x2="860" y2="84.6" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="134" y="88.61538461538461" text-anchor="end">120</text>
<line x1="140" y1="47.7" x2="860" y2="47.7" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="134" y="51.69230769230769" text-anchor="end">200</text>
<rect x="140.0" y="43.1" width="108.0" height="96.9" fill="#6a3d9a" opacity="0.85"/>
<rect x="248.0" y="66.2" width="108.0" height="73.8" fill="#1a9850" opacity="0.85"/>
<rect x="356.0" y="94.3" width="86.4" height="45.7" fill="#f28e2b" opacity="0.85"/>
<rect x="442.4" y="117.8" width="43.2" height="22.2" fill="#d7191c" opacity="0.85"/>
<rect x="485.6" y="70.8" width="122.4" height="69.2" fill="#1a9850" opacity="0.85"/>
<rect x="608.0" y="33.8" width="108.0" height="106.2" fill="#6a3d9a" opacity="0.85"/>
<rect x="716.0" y="89.2" width="144.0" height="50.8" fill="#f28e2b" opacity="0.85"/>
<line x1="140" y1="103.1" x2="860" y2="103.1" class="ln2"/>
<text class="ts" x="856" y="98.07692307692308" text-anchor="end">what the ride size needs</text>
<path class="ar" d="M464.0,28 L464.0,113.8" marker-end="url(#ah-charts)"/>
<text class="ts" x="470.0" y="34" text-anchor="start">narrowest point, 48</text>
<line class="axis" x1="140" y1="140" x2="860" y2="140"/>
<text class="tb" x="10" y="184" text-anchor="start">2. Corker</text>
<text class="tb" x="10" y="200" text-anchor="start">load</text>
<path class="ln" d="M140.0,250.0 L140.0,230.0 L212.0,230.0 L212.0,210.0 L320.0,210.0 L320.0,190.0 L428.0,190.0 L428.0,220.0 L536.0,220.0 L536.0,200.0 L608.0,200.0"/>
<line x1="168.8" y1="250" x2="168.8" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="226.4" y1="250" x2="226.4" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="284.0" y1="250" x2="284.0" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="341.6" y1="250" x2="341.6" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="399.2" y1="250" x2="399.2" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="456.8" y1="250" x2="456.8" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="507.2" y1="250" x2="507.2" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="564.8" y1="250" x2="564.8" y2="242" stroke="var(--fg)" stroke-width="1.5"/>
<defs><pattern id="hatch-charts" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--muted)" stroke-width="2"/></pattern></defs>
<rect x="608.0" y="170" width="252.0" height="80" fill="url(#hatch-charts)" stroke="var(--muted)"/>
<text class="tb" x="734.0" y="215.0" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">NOT CHECKED</text>
<text class="ts" x="134" y="254.0" text-anchor="end">0</text>
<text class="ts" x="134" y="214.0" text-anchor="end">4</text>
<text class="ts" x="134" y="174.0" text-anchor="end">8</text>
<line class="axis" x1="140" y1="250" x2="860" y2="250"/>
<text class="tb" x="10" y="294" text-anchor="start">3. Elevation</text>
<path class="ln" d="M140.0,348.6 L212.0,342.9 L284.0,345.7 L356.0,331.4 L399.2,314.3 L464.0,305.7 L536.0,320.0 L608.0,325.7 L672.8,297.1 L716.0,291.4 L788.0,314.3 L860.0,320.0"/>
<path d="M356.0,331.4 L399.2,314.3" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>
<path d="M608.0,325.7 L672.8,297.1" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>
<text class="ts" x="644.0" y="285.14285714285717" text-anchor="middle">steep grades in amber</text>
<line class="axis" x1="140" y1="360" x2="860" y2="360"/>
<text class="ts" x="140.0" y="376" text-anchor="middle">0 mi</text>
<text class="ts" x="284.0" y="376" text-anchor="middle">2 mi</text>
<text class="ts" x="428.0" y="376" text-anchor="middle">4 mi</text>
<text class="ts" x="572.0" y="376" text-anchor="middle">6 mi</text>
<text class="ts" x="716.0" y="376" text-anchor="middle">8 mi</text>
<text class="ts" x="860.0" y="376" text-anchor="middle">10 mi</text>
<line x1="464.0" y1="20" x2="464.0" y2="360" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>
<text class="ts" x="468.0" y="392" text-anchor="start">one marker, on all three charts and the map</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 572" role="img" aria-labelledby="fig-charts-n-t fig-charts-n-d" focusable="false">
<title id="fig-charts-n-t">The three route charts of a planned Mass Ride</title>
<desc id="fig-charts-n-d">Three charts stacked on one shared distance axis, 0 to 10 miles. First, riders per minute: bars filled in the band colors, with dotted guides at 60, 120 and 200, a dashed line for what the ride size needs, and an arrow at the narrowest point, 48 a minute. Second, corker load: a stepped line of how many corkers are holding junctions at once, with a tick at each junction that needs corkers, and a hatched stretch labeled NOT CHECKED where junctions were not checked. Third, elevation: the height line, with steep grades marked in amber. A dashed vertical marker crosses all three at the same mile.</desc>
<defs><marker id="ah-charts-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="18" text-anchor="start">1. Riders per minute</text>
<line x1="44" y1="145.4" x2="306" y2="145.4" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="38" y="150.3846153846154" text-anchor="end">60</text>
<line x1="44" y1="110.8" x2="306" y2="110.8" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="38" y="115.76923076923077" text-anchor="end">120</text>
<line x1="44" y1="64.6" x2="306" y2="64.6" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>
<text class="ts" x="38" y="69.61538461538461" text-anchor="end">200</text>
<rect x="44.0" y="58.8" width="39.3" height="121.2" fill="#6a3d9a" opacity="0.85"/>
<rect x="83.3" y="87.7" width="39.3" height="92.3" fill="#1a9850" opacity="0.85"/>
<rect x="122.6" y="122.9" width="31.4" height="57.1" fill="#f28e2b" opacity="0.85"/>
<rect x="154.0" y="152.3" width="15.7" height="27.7" fill="#d7191c" opacity="0.85"/>
<rect x="169.8" y="93.5" width="44.5" height="86.5" fill="#1a9850" opacity="0.85"/>
<rect x="214.3" y="47.3" width="39.3" height="132.7" fill="#6a3d9a" opacity="0.85"/>
<rect x="253.6" y="116.5" width="52.4" height="63.5" fill="#f28e2b" opacity="0.85"/>
<line x1="44" y1="133.8" x2="306" y2="133.8" class="ln2"/>
<line x1="44" y1="195" x2="72" y2="195" class="ln2"/>
<text class="ts" x="80" y="200" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">what the ride size needs</text>
<path class="ar" d="M161.9,34 L161.9,148.3" marker-end="url(#ah-charts-n)"/>
<text class="ts" x="167.9" y="44" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">narrowest point, 48</text>
<line class="axis" x1="44" y1="180" x2="306" y2="180"/>
<text class="tb" x="10" y="226" text-anchor="start">2. Corker load</text>
<path class="ln" d="M44.0,348.0 L44.0,320.5 L70.2,320.5 L70.2,293.0 L109.5,293.0 L109.5,265.5 L148.8,265.5 L148.8,306.8 L188.1,306.8 L188.1,279.2 L214.3,279.2"/>
<line x1="54.5" y1="348" x2="54.5" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="75.4" y1="348" x2="75.4" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="96.4" y1="348" x2="96.4" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="117.4" y1="348" x2="117.4" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="138.3" y1="348" x2="138.3" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="159.3" y1="348" x2="159.3" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="177.6" y1="348" x2="177.6" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<line x1="198.6" y1="348" x2="198.6" y2="339" stroke="var(--fg)" stroke-width="1.5"/>
<defs><pattern id="hatch-charts-n" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--muted)" stroke-width="2"/></pattern></defs>
<rect x="214.3" y="238" width="91.7" height="110" fill="url(#hatch-charts-n)" stroke="var(--muted)"/>
<text class="tb" x="260.1" y="289.0" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">NOT</text>
<text class="tb" x="260.1" y="309.0" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">CHECKED</text>
<text class="ts" x="38" y="353.0" text-anchor="end">0</text>
<text class="ts" x="38" y="298.0" text-anchor="end">4</text>
<text class="ts" x="38" y="243.0" text-anchor="end">8</text>
<line class="axis" x1="44" y1="348" x2="306" y2="348"/>
<text class="tb" x="10" y="376" text-anchor="start">3. Elevation</text>
<path class="ln" d="M44.0,482.3 L70.2,474.4 L96.4,478.4 L122.6,458.7 L138.3,435.1 L161.9,423.4 L188.1,443.0 L214.3,450.9 L237.9,411.6 L253.6,403.7 L279.8,435.1 L306.0,443.0"/>
<path d="M122.6,458.7 L138.3,435.1" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>
<path d="M214.3,450.9 L237.9,411.6" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>
<text class="ts" x="304" y="397.6" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">steep grades in amber</text>
<line class="axis" x1="44" y1="498" x2="306" y2="498"/>
<text class="ts" x="44.0" y="518" text-anchor="middle">0 mi</text>
<text class="ts" x="175.0" y="518" text-anchor="middle">5 mi</text>
<text class="ts" x="306.0" y="518" text-anchor="end">10 mi</text>
<line x1="161.9" y1="30" x2="161.9" y2="180" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>
<line x1="161.9" y1="238" x2="161.9" y2="348" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>
<line x1="161.9" y1="402" x2="161.9" y2="498" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>
<text class="ts" x="160" y="544" text-anchor="middle">one marker, on all three charts</text>
<text class="ts" x="160" y="563" text-anchor="middle">and the map</text>
</svg>
</div>
<figcaption>An example route, not a real ride. Moving along one chart moves the others and the marker on the map.</figcaption>
</figure>"""
