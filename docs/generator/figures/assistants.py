"""The diagrams of assistants.html, each a <figure> as the page shows it."""

GLANCE_ASSISTANTS = """<figure id="fig-glance-assistants" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 136" role="img" aria-labelledby="fig-glance-assistants-t fig-glance-assistants-d" focusable="false" style="min-width:547px">
<title id="fig-glance-assistants-t">AI assistants at a glance</title>
<desc id="fig-glance-assistants-d">You ask for a route in your own words. Your assistant plans it with RouteMaker&#x27;s own planner and gives you a draft with a link that opens it in the app. Ask for changes as often as you like, and each is a new draft. When you say save, the route goes to My routes.</desc>
<defs><marker id="ah-glance-assistants" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="20" width="170" height="56" rx="6"/>
<text class="tb" x="95.0" y="44.5" text-anchor="middle">You ask</text>
<text class="ts" x="95.0" y="60.5" text-anchor="middle">in your own words</text>
<path class="ar" d="M182,48 L198,48" marker-end="url(#ah-glance-assistants)"/>
<rect class="bx" x="200" y="20" width="170" height="56" rx="6"/>
<text class="tb" x="285.0" y="44.5" text-anchor="middle">Your assistant</text>
<text class="ts" x="285.0" y="60.5" text-anchor="middle">plans with RouteMaker</text>
<path class="ar" d="M372,48 L388,48" marker-end="url(#ah-glance-assistants)"/>
<rect class="bx" x="390" y="20" width="170" height="56" rx="6"/>
<text class="tb" x="475.0" y="44.5" text-anchor="middle">A draft</text>
<text class="ts" x="475.0" y="60.5" text-anchor="middle">with a link to the app</text>
<path class="ar" d="M562,48 L578,48" marker-end="url(#ah-glance-assistants)"/>
<rect class="bxa" x="580" y="20" width="170" height="56" rx="6"/>
<text class="tb" x="665.0" y="44.5" text-anchor="middle">You say save</text>
<text class="ts" x="665.0" y="60.5" text-anchor="middle">it goes to My routes</text>
<path class="ard" d="M475,78 C475,112 285,112 285,80" marker-end="url(#ah-glance-assistants)"/>
<text class="ts" x="380" y="124" text-anchor="middle">Ask for changes as often as you like: each is a new draft.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 354" role="img" aria-labelledby="fig-glance-assistants-n-t fig-glance-assistants-n-d" focusable="false">
<title id="fig-glance-assistants-n-t">AI assistants at a glance</title>
<desc id="fig-glance-assistants-n-d">You ask for a route in your own words. Your assistant plans it with RouteMaker&#x27;s own planner and gives you a draft with a link that opens it in the app. Ask for changes as often as you like, and each is a new draft. When you say save, the route goes to My routes.</desc>
<defs><marker id="ah-glance-assistants-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="260" height="54" rx="6"/>
<text class="tb" x="140.0" y="30.5" text-anchor="middle">You ask</text>
<text class="ts" x="140.0" y="50.5" text-anchor="middle">in your own words</text>
<path class="ar" d="M140.0,64 L140.0,84" marker-end="url(#ah-glance-assistants-n)"/>
<rect class="bx" x="10" y="86" width="260" height="54" rx="6"/>
<text class="tb" x="140.0" y="108.5" text-anchor="middle">Your assistant</text>
<text class="ts" x="140.0" y="128.5" text-anchor="middle">plans with RouteMaker</text>
<path class="ar" d="M140.0,142 L140.0,162" marker-end="url(#ah-glance-assistants-n)"/>
<rect class="bx" x="10" y="164" width="260" height="54" rx="6"/>
<text class="tb" x="140.0" y="186.5" text-anchor="middle">A draft</text>
<text class="ts" x="140.0" y="206.5" text-anchor="middle">with a link to the app</text>
<path class="ar" d="M140.0,220 L140.0,240" marker-end="url(#ah-glance-assistants-n)"/>
<rect class="bxa" x="10" y="242" width="260" height="54" rx="6"/>
<text class="tb" x="140.0" y="264.5" text-anchor="middle">You say save</text>
<text class="ts" x="140.0" y="284.5" text-anchor="middle">it goes to My routes</text>
<path class="ard" d="M272,191 C312,191 312,113 274,113" marker-end="url(#ah-glance-assistants-n)"/>
<text class="ts" x="160.0" y="322" text-anchor="middle">Ask for changes as often as you like:</text>
<text class="ts" x="160.0" y="342" text-anchor="middle">each is a new draft.</text>
</svg>
</div>
<figcaption>Plan, look, change, save: nothing is kept until you say so.</figcaption>
</figure>"""

MCP_PATHS = """<figure id="fig-mcp-paths" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 196" role="img" aria-labelledby="fig-mcp-paths-t fig-mcp-paths-d" focusable="false" style="min-width:547px">
<title id="fig-mcp-paths-t">Two ways to connect an assistant</title>
<desc id="fig-mcp-paths-d">Claude on the web or the Claude phone apps connects to the site&#x27;s own /mcp address, after you sign in to RouteMaker and allow it. Claude Desktop, Claude Code or another assistant app can instead run RouteMaker&#x27;s server on your own computer, which plans routes and writes GPX files but cannot save to My routes. Both reach RouteMaker&#x27;s route request, the same one the app makes, so a route has the same planner and the same ratings.</desc>
<defs><marker id="ah-mcp-paths" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="20" width="170" height="56" rx="6"/>
<text class="tb" x="95.0" y="44.5" text-anchor="middle">Claude on the web</text>
<text class="ts" x="95.0" y="60.5" text-anchor="middle">or the phone apps</text>
<rect class="bxa" x="10" y="120" width="170" height="56" rx="6"/>
<text class="tb" x="95.0" y="144.5" text-anchor="middle">Claude Desktop, Claude</text>
<text class="ts" x="95.0" y="160.5" text-anchor="middle">Code or another app</text>
<rect class="bx" x="240" y="20" width="200" height="56" rx="6"/>
<text class="tb" x="340.0" y="44.5" text-anchor="middle">The site&#x27;s /mcp</text>
<text class="ts" x="340.0" y="60.5" text-anchor="middle">signed in, with your Allow</text>
<rect class="bx" x="240" y="120" width="200" height="56" rx="6"/>
<text class="tb" x="340.0" y="144.5" text-anchor="middle">The server on your</text>
<text class="ts" x="340.0" y="160.5" text-anchor="middle">computer, plans and GPX</text>
<path class="ar" d="M182,48 L238,48" marker-end="url(#ah-mcp-paths)"/>
<path class="ar" d="M182,148 L238,148" marker-end="url(#ah-mcp-paths)"/>
<rect class="bxa" x="500" y="60" width="250" height="76" rx="6"/>
<text class="tb" x="625.0" y="86.5" text-anchor="middle">RouteMaker&#x27;s route request</text>
<text class="ts" x="625.0" y="102.5" text-anchor="middle">the same one the app makes</text>
<text class="ts" x="625.0" y="118.5" text-anchor="middle">same planner, same ratings</text>
<path class="ar" d="M442,48 L498,86" marker-end="url(#ah-mcp-paths)"/>
<path class="ar" d="M442,148 L498,112" marker-end="url(#ah-mcp-paths)"/>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 332" role="img" aria-labelledby="fig-mcp-paths-n-t fig-mcp-paths-n-d" focusable="false">
<title id="fig-mcp-paths-n-t">Two ways to connect an assistant</title>
<desc id="fig-mcp-paths-n-d">Claude on the web or the Claude phone apps connects to the site&#x27;s own /mcp address, after you sign in to RouteMaker and allow it. Claude Desktop, Claude Code or another assistant app can instead run RouteMaker&#x27;s server on your own computer, which plans routes and writes GPX files but cannot save to My routes. Both reach RouteMaker&#x27;s route request, the same one the app makes, so a route has the same planner and the same ratings.</desc>
<defs><marker id="ah-mcp-paths-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="145" height="80" rx="6"/>
<text class="tb" x="82.5" y="33" text-anchor="middle">Claude on the</text>
<text class="tb" x="82.5" y="53" text-anchor="middle">web</text>
<text class="ts" x="82.5" y="73" text-anchor="middle">or the phone apps</text>
<path class="ar" d="M82.5,90 L82.5,113" marker-end="url(#ah-mcp-paths-n)"/>
<rect class="bx" x="10" y="116" width="145" height="100" rx="6"/>
<text class="tb" x="82.5" y="151" text-anchor="middle">The site&#x27;s /mcp</text>
<text class="ts" x="82.5" y="171" text-anchor="middle">signed in, with</text>
<text class="ts" x="82.5" y="191" text-anchor="middle">your Allow</text>
<path class="ar" d="M82.5,218 L82.5,241" marker-end="url(#ah-mcp-paths-n)"/>
<rect class="bxa" x="165" y="8" width="145" height="80" rx="6"/>
<text class="tb" x="237.5" y="33" text-anchor="middle">Claude Desktop,</text>
<text class="tb" x="237.5" y="53" text-anchor="middle">Claude Code or</text>
<text class="tb" x="237.5" y="73" text-anchor="middle">another app</text>
<path class="ar" d="M237.5,90 L237.5,113" marker-end="url(#ah-mcp-paths-n)"/>
<rect class="bx" x="165" y="116" width="145" height="100" rx="6"/>
<text class="tb" x="237.5" y="141" text-anchor="middle">The server on</text>
<text class="tb" x="237.5" y="161" text-anchor="middle">your computer</text>
<text class="ts" x="237.5" y="181" text-anchor="middle">plans and writes</text>
<text class="ts" x="237.5" y="201" text-anchor="middle">GPX</text>
<path class="ar" d="M237.5,218 L237.5,241" marker-end="url(#ah-mcp-paths-n)"/>
<rect class="bxa" x="10" y="244" width="300" height="80" rx="6"/>
<text class="tb" x="160.0" y="269" text-anchor="middle">RouteMaker&#x27;s route request</text>
<text class="ts" x="160.0" y="289" text-anchor="middle">the same one the app makes</text>
<text class="ts" x="160.0" y="309" text-anchor="middle">same planner, same ratings</text>
</svg>
</div>
<figcaption>Either way, the assistant plans through the app's own route request.</figcaption>
</figure>"""

MCP_DRAFTS = """<figure id="fig-mcp-drafts" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 134" role="img" aria-labelledby="fig-mcp-drafts-t fig-mcp-drafts-d" focusable="false" style="min-width:547px">
<title id="fig-mcp-drafts-t">How a route goes from a request to My routes</title>
<desc id="fig-mcp-drafts-d">You ask for a route in your own words. The assistant plans a first draft, with a link that opens it in the app. You look at it and ask for changes, and the assistant plans a second draft, keeping the first to go back to. When it is right, you say save, and the draft goes to My routes or a GPX file. You can also change the route in the app yourself and paste its address back, which makes a draft too.</desc>
<defs><marker id="ah-mcp-drafts" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="30" width="136" height="56" rx="6"/>
<text class="tb" x="78.0" y="54.5" text-anchor="middle">You ask</text>
<text class="ts" x="78.0" y="70.5" text-anchor="middle">in your own words</text>
<path class="ar" d="M148,58 L158,58" marker-end="url(#ah-mcp-drafts)"/>
<rect class="bx" x="160" y="30" width="136" height="56" rx="6"/>
<text class="tb" x="228.0" y="54.5" text-anchor="middle">Draft 1</text>
<text class="ts" x="228.0" y="70.5" text-anchor="middle">with a link to open it</text>
<path class="ar" d="M298,58 L308,58" marker-end="url(#ah-mcp-drafts)"/>
<rect class="bx" x="310" y="30" width="136" height="56" rx="6"/>
<text class="tb" x="378.0" y="54.5" text-anchor="middle">You look</text>
<text class="ts" x="378.0" y="70.5" text-anchor="middle">in the app</text>
<path class="ar" d="M448,58 L458,58" marker-end="url(#ah-mcp-drafts)"/>
<rect class="bx" x="460" y="30" width="136" height="56" rx="6"/>
<text class="tb" x="528.0" y="54.5" text-anchor="middle">Draft 2</text>
<text class="ts" x="528.0" y="70.5" text-anchor="middle">revised; draft 1 kept</text>
<path class="ar" d="M598,58 L608,58" marker-end="url(#ah-mcp-drafts)"/>
<rect class="bxa" x="610" y="30" width="136" height="56" rx="6"/>
<text class="tb" x="678.0" y="54.5" text-anchor="middle">You say save</text>
<text class="ts" x="678.0" y="70.5" text-anchor="middle">My routes or GPX</text>
<text class="ts" x="380" y="118" text-anchor="middle">Or change the route in the app yourself and paste its address back: that becomes a draft too.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 492" role="img" aria-labelledby="fig-mcp-drafts-n-t fig-mcp-drafts-n-d" focusable="false">
<title id="fig-mcp-drafts-n-t">How a route goes from a request to My routes</title>
<desc id="fig-mcp-drafts-n-d">You ask for a route in your own words. The assistant plans a first draft, with a link that opens it in the app. You look at it and ask for changes, and the assistant plans a second draft, keeping the first to go back to. When it is right, you say save, and the draft goes to My routes or a GPX file. You can also change the route in the app yourself and paste its address back, which makes a draft too.</desc>
<defs><marker id="ah-mcp-drafts-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="33" text-anchor="middle">You ask</text>
<text class="ts" x="160.0" y="53" text-anchor="middle">in your own words</text>
<path class="ar" d="M160.0,70 L160.0,89" marker-end="url(#ah-mcp-drafts-n)"/>
<rect class="bx" x="10" y="92" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="117" text-anchor="middle">Draft 1</text>
<text class="ts" x="160.0" y="137" text-anchor="middle">with a link to open it</text>
<path class="ar" d="M160.0,154 L160.0,173" marker-end="url(#ah-mcp-drafts-n)"/>
<rect class="bx" x="10" y="176" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="201" text-anchor="middle">You look</text>
<text class="ts" x="160.0" y="221" text-anchor="middle">in the app</text>
<path class="ar" d="M160.0,238 L160.0,257" marker-end="url(#ah-mcp-drafts-n)"/>
<rect class="bx" x="10" y="260" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="285" text-anchor="middle">Draft 2</text>
<text class="ts" x="160.0" y="305" text-anchor="middle">revised; draft 1 kept</text>
<path class="ar" d="M160.0,322 L160.0,341" marker-end="url(#ah-mcp-drafts-n)"/>
<rect class="bxa" x="10" y="344" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="369" text-anchor="middle">You say save</text>
<text class="ts" x="160.0" y="389" text-anchor="middle">My routes or GPX</text><text class="ts" x="10" y="432" text-anchor="start">Or change the route in the app yourself</text>
<text class="ts" x="10" y="452" text-anchor="start">and paste its address back: that becomes a</text>
<text class="ts" x="10" y="472" text-anchor="start">draft too.</text>
</svg>
</div>
<figcaption>Nothing is saved until you say so.</figcaption>
</figure>"""

GAPS = """<figure id="fig-gaps" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 220" role="img" aria-labelledby="fig-gaps-t fig-gaps-d" focusable="false" style="min-width:547px">
<title id="fig-gaps-t">What gaps_near looks for</title>
<desc id="fig-gaps-d">Two islands of calm streets, rated LTS 1 or 2, sit on either side of a busy road rated LTS 3 or 4. The gap between them is a crossing that is hard to make, or a busy stretch of up to about a third of a mile. Each gap is ranked by the calm miles of the smaller island it would join, per mile of fix.</desc>
<defs><marker id="ah-gaps" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<path class="ln" d="M20,50 L200,50"/>
<path class="ln" d="M50,40 L50,120"/>
<path class="ln" d="M20,80 L200,80"/>
<path class="ln" d="M110,40 L110,120"/>
<path class="ln" d="M20,110 L200,110"/>
<path class="ln" d="M170,40 L170,120"/>
<text class="tb" x="110" y="148" text-anchor="middle">Calm island A</text>
<text class="ts" x="110" y="164" text-anchor="middle">streets at LTS 1 or 2</text>
<path class="ln" d="M560,50 L740,50"/>
<path class="ln" d="M590,40 L590,120"/>
<path class="ln" d="M560,80 L740,80"/>
<path class="ln" d="M650,40 L650,120"/>
<path class="ln" d="M560,110 L740,110"/>
<path class="ln" d="M710,40 L710,120"/>
<text class="tb" x="650" y="148" text-anchor="middle">Calm island B</text>
<text class="ts" x="650" y="164" text-anchor="middle">streets at LTS 1 or 2</text>
<text class="tb" x="380" y="14" text-anchor="middle">The gap: a hard crossing, or a busy stretch up to about 1/3 mi</text>
<path class="ard" d="M380,28 L380,150"/>
<path class="ln" d="M200,80 L560,80" style="stroke-width:5"/>
<text class="ts" x="380" y="168" text-anchor="middle">Busy road, LTS 3 or 4</text>
<text class="ts" x="380" y="200" text-anchor="middle">Rank = calm miles of the smaller island joined, per mile of fix</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 470" role="img" aria-labelledby="fig-gaps-n-t fig-gaps-n-d" focusable="false">
<title id="fig-gaps-n-t">What gaps_near looks for</title>
<desc id="fig-gaps-n-d">Two islands of calm streets, rated LTS 1 or 2, sit on either side of a busy road rated LTS 3 or 4. The gap between them is a crossing that is hard to make, or a busy stretch of up to about a third of a mile. Each gap is ranked by the calm miles of the smaller island it would join, per mile of fix.</desc>
<defs><marker id="ah-gaps-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<path class="ln" d="M40,30 L220,30"/>
<path class="ln" d="M70,20 L70,100"/>
<path class="ln" d="M40,60 L220,60"/>
<path class="ln" d="M130,20 L130,100"/>
<path class="ln" d="M40,90 L220,90"/>
<path class="ln" d="M190,20 L190,100"/>
<text class="tb" x="130" y="128" text-anchor="middle">Calm island A</text>
<text class="ts" x="130" y="144" text-anchor="middle">streets at LTS 1 or 2</text>
<path class="ard" d="M10,190 L310,190"/>
<text class="ts" x="10" y="212" text-anchor="start">Busy road, LTS 3 or 4</text>
<path class="ln" d="M190,152 L190,290" style="stroke-width:5"/>
<text class="tb" x="200" y="172" text-anchor="start">The gap</text>
<path class="ln" d="M40,290 L220,290"/>
<path class="ln" d="M70,280 L70,360"/>
<path class="ln" d="M40,320 L220,320"/>
<path class="ln" d="M130,280 L130,360"/>
<path class="ln" d="M40,350 L220,350"/>
<path class="ln" d="M190,280 L190,360"/>
<text class="tb" x="130" y="388" text-anchor="middle">Calm island B</text>
<text class="ts" x="130" y="404" text-anchor="middle">streets at LTS 1 or 2</text>
<text class="ts" x="160" y="440" text-anchor="middle">Rank = calm miles joined</text>
<text class="ts" x="160" y="460" text-anchor="middle">per mile of fix</text>
</svg>
</div>
<figcaption>A gap splits calm streets into islands; fixing it joins them.</figcaption>
</figure>"""

MCP_LOOP = """<figure id="fig-mcp-loop" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 140" role="img" aria-labelledby="fig-mcp-loop-t fig-mcp-loop-d" focusable="false" style="min-width:547px">
<title id="fig-mcp-loop-t">How a Metro loop is built</title>
<desc id="fig-mcp-loop-d">The Metro loop tool places a ring of points at or just past Metro stations around DC, plans the loop on the ride type asked for, rescales the ring once if the loop is more than 12% off the target length (our default), and repairs it by adding the nearest station where it strays past the Metro limit. It makes up to 4 plans by default, 6 at most (our defaults), and the best loop found becomes the draft.</desc>
<defs><marker id="ah-mcp-loop" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="24" width="170" height="72" rx="6"/>
<text class="tb" x="95.0" y="48.5" text-anchor="middle">Ring of points</text>
<text class="ts" x="95.0" y="64.5" text-anchor="middle">at or just past Metro</text>
<text class="ts" x="95.0" y="80.5" text-anchor="middle">stations, round DC</text>
<path class="ar" d="M182,60 L198,60" marker-end="url(#ah-mcp-loop)"/>
<rect class="bx" x="200" y="24" width="170" height="72" rx="6"/>
<text class="tb" x="285.0" y="48.5" text-anchor="middle">Plan the loop</text>
<text class="ts" x="285.0" y="64.5" text-anchor="middle">on the ride type</text>
<text class="ts" x="285.0" y="80.5" text-anchor="middle">you asked for</text>
<path class="ar" d="M372,60 L388,60" marker-end="url(#ah-mcp-loop)"/>
<rect class="bx" x="390" y="24" width="170" height="72" rx="6"/>
<text class="tb" x="475.0" y="48.5" text-anchor="middle">Rescale once</text>
<text class="ts" x="475.0" y="64.5" text-anchor="middle">if it is more than</text>
<text class="ts" x="475.0" y="80.5" text-anchor="middle">12% off the target</text>
<path class="ar" d="M562,60 L578,60" marker-end="url(#ah-mcp-loop)"/>
<rect class="bx" x="580" y="24" width="170" height="72" rx="6"/>
<text class="tb" x="665.0" y="48.5" text-anchor="middle">Repair</text>
<text class="ts" x="665.0" y="64.5" text-anchor="middle">add the nearest station</text>
<text class="ts" x="665.0" y="80.5" text-anchor="middle">where it strays</text>
<text class="ts" x="380" y="126" text-anchor="middle">Up to 4 plans by default (6 at most); the best loop found is the draft.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 388" role="img" aria-labelledby="fig-mcp-loop-n-t fig-mcp-loop-n-d" focusable="false">
<title id="fig-mcp-loop-n-t">How a Metro loop is built</title>
<desc id="fig-mcp-loop-n-d">The Metro loop tool places a ring of points at or just past Metro stations around DC, plans the loop on the ride type asked for, rescales the ring once if the loop is more than 12% off the target length (our default), and repairs it by adding the nearest station where it strays past the Metro limit. It makes up to 4 plans by default, 6 at most (our defaults), and the best loop found becomes the draft.</desc>
<defs><marker id="ah-mcp-loop-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="33" text-anchor="middle">Ring of points</text>
<text class="ts" x="160.0" y="53" text-anchor="middle">at or just past Metro stations, round DC</text>
<path class="ar" d="M160.0,70 L160.0,89" marker-end="url(#ah-mcp-loop-n)"/>
<rect class="bx" x="10" y="92" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="117" text-anchor="middle">Plan the loop</text>
<text class="ts" x="160.0" y="137" text-anchor="middle">on the ride type you asked for</text>
<path class="ar" d="M160.0,154 L160.0,173" marker-end="url(#ah-mcp-loop-n)"/>
<rect class="bx" x="10" y="176" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="201" text-anchor="middle">Rescale once</text>
<text class="ts" x="160.0" y="221" text-anchor="middle">if it is more than 12% off the target</text>
<path class="ar" d="M160.0,238 L160.0,257" marker-end="url(#ah-mcp-loop-n)"/>
<rect class="bx" x="10" y="260" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="285" text-anchor="middle">Repair</text>
<text class="ts" x="160.0" y="305" text-anchor="middle">add the nearest station where it strays</text><text class="ts" x="10" y="348" text-anchor="start">Up to 4 plans by default (6 at most); the</text>
<text class="ts" x="10" y="368" text-anchor="start">best loop found is the draft.</text>
</svg>
</div>
<figcaption>A loop of about the length you ask for that stays near Metro.</figcaption>
</figure>"""

MCP_REACH = """<figure id="fig-mcp-reach" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 276" role="img" aria-labelledby="fig-mcp-reach-t fig-mcp-reach-d" focusable="false" style="min-width:547px">
<title id="fig-mcp-reach-t">What an assistant can and cannot do</title>
<desc id="fig-mcp-reach-d">An assistant connected to RouteMaker can search places and Metro stations, plan and revise routes on any ride type, open a RouteMaker link you paste, read your saved routes on the web when you ask, save, tag or archive routes in My routes when you ask (on your own computer it writes a GPX file instead), and give a route as GPX. It cannot rename a route, delete one of its own accord, sign in to the site as you, change your account or settings, or see anything about other riders.</desc>
<defs><marker id="ah-mcp-reach" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="185" y="20" text-anchor="middle">Can</text>
<text class="tb" x="575" y="20" text-anchor="middle">Cannot</text>
<rect class="bxa" x="10" y="32" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="52.5" text-anchor="middle">Search places and Metro stations</text>
<rect class="bxa" x="10" y="72" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="92.5" text-anchor="middle">Plan and revise routes, any ride type</text>
<rect class="bxa" x="10" y="112" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="132.5" text-anchor="middle">Open a RouteMaker link you paste</text>
<rect class="bxa" x="10" y="152" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="172.5" text-anchor="middle">Read My routes on the web, when you ask</text>
<rect class="bxa" x="10" y="192" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="212.5" text-anchor="middle">Save, tag or archive routes, when you ask</text>
<rect class="bxa" x="10" y="232" width="350" height="32" rx="6"/>
<text class="ts" x="185.0" y="252.5" text-anchor="middle">Give a route as GPX</text>
<rect class="bx" x="400" y="32" width="350" height="32" rx="6"/>
<text class="ts" x="575.0" y="52.5" text-anchor="middle">Rename a route, or delete one on its own</text>
<rect class="bx" x="400" y="72" width="350" height="32" rx="6"/>
<text class="ts" x="575.0" y="92.5" text-anchor="middle">Sign in to the site as you</text>
<rect class="bx" x="400" y="112" width="350" height="32" rx="6"/>
<text class="ts" x="575.0" y="132.5" text-anchor="middle">Change your account or settings</text>
<rect class="bx" x="400" y="152" width="350" height="32" rx="6"/>
<text class="ts" x="575.0" y="172.5" text-anchor="middle">See anything about other riders</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 534" role="img" aria-labelledby="fig-mcp-reach-n-t fig-mcp-reach-n-d" focusable="false">
<title id="fig-mcp-reach-n-t">What an assistant can and cannot do</title>
<desc id="fig-mcp-reach-n-d">An assistant connected to RouteMaker can search places and Metro stations, plan and revise routes on any ride type, open a RouteMaker link you paste, read your saved routes on the web when you ask, save, tag or archive routes in My routes when you ask (on your own computer it writes a GPX file instead), and give a route as GPX. It cannot rename a route, delete one of its own accord, sign in to the site as you, change your account or settings, or see anything about other riders.</desc>
<defs><marker id="ah-mcp-reach-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="26" text-anchor="start">Can</text>
<rect class="bxa" x="10" y="38" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="63.5" text-anchor="middle">Search places and Metro stations</text>
<rect class="bxa" x="10" y="84" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="109.5" text-anchor="middle">Plan and revise routes, any ride type</text>
<rect class="bxa" x="10" y="130" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="155.5" text-anchor="middle">Open a RouteMaker link you paste</text>
<rect class="bxa" x="10" y="176" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="201.5" text-anchor="middle">Read My routes on the web, when you ask</text>
<rect class="bxa" x="10" y="222" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="247.5" text-anchor="middle">Save, tag or archive routes, when you ask</text>
<rect class="bxa" x="10" y="268" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="293.5" text-anchor="middle">Give a route as GPX</text>
<text class="tb" x="10" y="336" text-anchor="start">Cannot</text>
<rect class="bx" x="10" y="346" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="371.5" text-anchor="middle">Rename a route, or delete one on its own</text>
<rect class="bx" x="10" y="392" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="417.5" text-anchor="middle">Sign in to the site as you</text>
<rect class="bx" x="10" y="438" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="463.5" text-anchor="middle">Change your account or settings</text>
<rect class="bx" x="10" y="484" width="300" height="40" rx="6"/>
<text class="ts" x="160.0" y="509.5" text-anchor="middle">See anything about other riders</text>
</svg>
</div>
<figcaption>For riders, the connection can add to My routes, read it, and tag or archive routes in it, but never rename or delete one of its own accord.</figcaption>
</figure>"""
