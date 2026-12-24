// The app's line icons, on a 24 by 24 grid. Most were redrawn on 2026-12-24 (Stephen: "Put a team on making better icons.
// The new ones are great, the old ones look like they weren't drawn with effort") to stand beside the ride types' drawn
// bikes (rideTypeArt.tsx). Drawing a new one: an outline 2 thick, details no thinner than 1.6, gaps of 1.8 or more, so it
// holds at 16 px; a soft tint (fill-opacity .18) inside a body, which is decoration only, as a low vision rider may not
// see it; ink across most of the grid. Look at it at 16 and 20 px, blurred too, beside the ones it could pass for.
// Each is drawn with currentColor and hidden from assistive technology (Icon.tsx), so every control that
// shows one also shows its words.

export const ICON_PATHS = {
  "search": "<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"M16.5 16.5 21 21\"/>",
  "home": "<path d='M4.5 9.8V19a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V9.8L12 3.5z' fill='currentColor' fill-opacity='.18' stroke='none'/><path d='M2 11.8 12 3l10 8.8M4.8 9.8V19a2 2 0 0 0 2 2h10.4a2 2 0 0 0 2-2V9.8'/><path d='M9.4 21v-4.4a2.6 2.6 0 0 1 5.2 0V21'/>",
  "food": "<path d='M7 21.5V13M3.5 3v5.5a3.5 3.5 0 0 0 7 0V3M7 3v6'/><path d='M17 21.5v-7h3V3c-3.5.8-5 4.5-5 8.5 0 1.7.6 3 2 3' fill='currentColor' fill-opacity='.18'/>",
  "water": "<path d='M12 2.5S5 10 5 14.7a7 7 0 0 0 14 0C19 10 12 2.5 12 2.5z' fill='currentColor' fill-opacity='.18'/><path d='M8.7 14.7a3.3 3.3 0 0 0 3.3 3.3' stroke-width='1.8'/>",
  "warn": "<path d='M10.3 4 2.5 17.8A2 2 0 0 0 4.2 20.8h15.6a2 2 0 0 0 1.7-3L13.7 4a2 2 0 0 0-3.4 0z' fill='currentColor' fill-opacity='.18'/><path d='M12 9v4.5'/><circle cx='12' cy='17' r='1.3' fill='currentColor' stroke='none'/>",
  "play": "<path d=\"M7 4.5 19.5 12 7 19.5z\" fill=\"currentColor\"/>",
  "bike": "<g stroke-width='1.8'><circle cx='5.5' cy='16' r='4'/><circle cx='18.5' cy='16' r='4'/><path d='M5.5 16 9 9.2h6.7L11.4 16H5.5M11.4 16 8.2 6.8M15 6.2 18.5 16'/><path d='M6.4 6.4h3.4M15 6.2h2.8'/></g>",
  "mtb": "<g stroke-width='1.7'><circle cx='6.2' cy='14.6' r='3.7' stroke-width='2.4'/><circle cx='17.6' cy='9.8' r='3.7' stroke-width='2.4'/><path d='M6.2 14.6 7 7.6l6-2.4-1.6 7.2L6 5.4M12.4 3.4l5.2 6.4M4.6 5.8l2.8-1.2M11 4l3-1.2'/></g><path d='M3 21.8 22 13.8'/>",
  "layers": "<path d='M12 2.5 21.5 8 12 13.5 2.5 8z' fill='currentColor' fill-opacity='.18'/><path d='M2.5 15l9.5 5.5 9.5-5.5'/>",
  "info": "<circle cx='12' cy='12' r='9.2'/><path d='M10.5 11.2H12v5.3M10.2 16.8h3.6'/><circle cx='12' cy='7.4' r='1.3' fill='currentColor' stroke='none'/>",
  "locate": "<circle cx='12' cy='12' r='6.5'/><circle cx='12' cy='12' r='2.2' fill='currentColor' stroke='none'/><path d='M12 2v3.5M12 18.5V22M2 12h3.5M18.5 12H22'/>",
  "x": "<path d=\"M6 6l12 12M18 6 6 18\"/>",
  "chev": "<path d=\"M9 6l6 6-6 6\"/>",
  "down": "<path d=\"M6 9l6 6 6-6\"/>",
  "up": "<path d=\"M6 15l6-6 6 6\"/>",
  "plus": "<path d=\"M12 5v14M5 12h14\"/>",
  // Work, the second of the Favorites popout's rows (lib/favoritePlaces.ts): a briefcase.
  "work": "<rect x='2' y='7' width='20' height='14' rx='2.5' fill='currentColor' fill-opacity='.18'/><path d='M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'/><path d='M2 12.2c6 2.6 14 2.6 20 0M12 13v3.2' stroke-width='1.8'/>",
  "routes": "<circle cx='4.8' cy='5' r='2.5'/><path d='M4.8 7.5V15a5 5 0 0 0 5 5h3.4a3.8 3.8 0 0 0 3.8-3.8'/><path d='M17 14.5c-3-3.2-4.7-5-4.7-7.6a4.7 4.7 0 0 1 9.4 0c0 2.6-1.7 4.4-4.7 7.6z' fill='currentColor' fill-opacity='.18'/><path d='M17 6.9h.01'/>",
  "download": "<path d=\"M12 3v12M7 10l5 5 5-5M4 20h16\"/>",
  // Share (the owner, 2026-12-14: "Why not use the share icon"): three joined dots, the share mark riders know.
  "share": "<circle cx=\"18\" cy=\"5\" r=\"3\"/><circle cx=\"6\" cy=\"12\" r=\"3\"/><circle cx=\"18\" cy=\"19\" r=\"3\"/><path d=\"M8.6 10.5l6.8-4M8.6 13.5l6.8 4\"/>",
  "link": "<path d='M10 7.2l2.6-2.6a4.8 4.8 0 0 1 6.8 6.8L16.8 14M14 16.8l-2.6 2.6a4.8 4.8 0 0 1-6.8-6.8L7.2 10M9 15l6-6'/>",
  "mic": "<rect x='8' y='2.5' width='8' height='11.5' rx='4' fill='currentColor' fill-opacity='.18'/><path d='M4.5 10.5a7.5 7.5 0 0 0 15 0M12 18v3.5M8.5 21.5h7'/>",
  "broadcast": "<path d='M12 21.5c-3.4-3.8-5.2-6.7-5.2-9.6a5.2 5.2 0 0 1 10.4 0c0 2.9-1.8 5.8-5.2 9.6z' fill='currentColor' fill-opacity='.18'/><circle cx='12' cy='11.8' r='1.4' fill='currentColor' stroke='none'/><path d='M4.8 4.5a10.4 10.4 0 0 0-1.4 12M19.2 4.5a10.4 10.4 0 0 1 1.4 12'/>",
  "more": "<circle cx=\"5\" cy=\"12\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"12\" cy=\"12\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"19\" cy=\"12\" r=\"1.4\" fill=\"currentColor\"/>",
  "sun": "<circle cx='12' cy='12' r='4.6' fill='currentColor' fill-opacity='.18'/><path d='M12 2v1.6M12 20.4V22M2 12h1.6M20.4 12H22M4.9 4.9l1.2 1.2M17.9 17.9l1.2 1.2M4.9 19.1l1.2-1.2M17.9 6.1l1.2-1.2'/>",
  "mountain": "<path d='M2 20 8.4 4.9a1 1 0 0 1 1.8 0l4.3 9 2-3a1 1 0 0 1 1.7 0L22 20z' fill='currentColor' fill-opacity='.18'/><path d='M5.7 11.5l2.3 2 2.3-2.3 2.7.8' stroke-width='1.8'/>",
  "train": "<rect x='5' y='2.5' width='14' height='15' rx='3.5' fill='currentColor' fill-opacity='.18'/><path d='M5 10.8h14M12 2.5v8.3' stroke-width='1.8'/><path d='M8.8 14.2h.01M15.2 14.2h.01M8 17.8 5.5 22M16 17.8l2.5 4.2M7 20h10'/>",
  "ferry": "<path d=\"M3 14h18l-3 6H6zM6 14V8h12v6M10 8V4h4v4\"/>",
  "topo": "<path d='M2 14.5C1.5 9 6 9 8.5 6s6-3.5 9.5-.5 4.5 8.5 2 11.5-6 .5-9 1.5-8.5 1.5-9-4z'/><path d='M6.5 14.2c0-2.7 3-2.7 5-4.7s4.5-1.5 5.5.7-.2 4.3-3 4.3-7.5 2-7.5-.3z'/>",
  "barrier": "<rect x='2' y='6.5' width='20' height='7.5' rx='1.5'/><path d='M8 6.5h3.6L8 14H4.4zM15.2 6.5h3.6L15.2 14h-3.6z' fill='currentColor' stroke='none'/><path d='M6 14v7M18 14v7M4 21h4M16 21h4M6 3v.5M18 3v.5'/>",
  "road": "<path d='M8.5 3 2.5 21M15.5 3l6 18M12 3v2.5M12 10v3.5M12 18v3'/>",
  "lane": "<g stroke-width='1.8'><circle cx='5.8' cy='11.6' r='3.8'/><circle cx='18.2' cy='11.6' r='3.8'/><path d='M5.8 11.6 9 5.2h6.4L11.4 11.6 8.2 3M14.7 2.6 18.2 11.6M6.6 2.8h3M14.7 2.6h2.6'/></g><path d='M2 20.5h4.5M9.8 20.5h4.4M17.5 20.5H22' stroke-width='2.4'/>",
  "save": "<path d='M5 3h11.5L21 7.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z' fill='currentColor' fill-opacity='.18'/><path d='M8 3v4.8h7V3M7 21v-7.5h10V21'/>",
  "flag": "<path d='M5 21.5V3.5c4.5-2 8.5 2 14.5 0v10c-6 2-10-2-14.5 0' fill='currentColor' fill-opacity='.18'/>",
  "file": "<path d='M6.5 2.5H14l5.5 5.5v11.5a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2z' fill='currentColor' fill-opacity='.18'/><path d='M13.5 2.8V8.5h5.7'/><path d='M8.5 13h7M8.5 17h4.5' stroke-width='1.8'/>",
  "walk": "<circle cx='13' cy='3.6' r='2.3' fill='currentColor' stroke='none'/><path d='M12.6 9 11.6 14' stroke-width='3.6'/><path d='M11.6 14l3.2 3.2 1 4.8M11.2 14.5 10 18.2 6.6 21.8M13 8.8l2.7 3 3.3.9M12 8.6 8.6 10.4 7.6 14'/>",
  "user": "<circle cx='12' cy='7.2' r='4.4' fill='currentColor' fill-opacity='.18'/><path d='M3.5 21a8.5 6.2 0 0 1 17 0z' fill='currentColor' fill-opacity='.18'/>",
  "users": "<circle cx='9' cy='7.8' r='3.8' fill='currentColor' fill-opacity='.18'/><path d='M2.5 20.5a6.5 5.6 0 0 1 13 0z' fill='currentColor' fill-opacity='.18'/><path d='M15.7 4.2a3.8 3.8 0 0 1 0 7.2M18 15.2c2.2.8 3.5 2.7 3.5 5.3h-2.2'/>",
  "clock": "<circle cx='12' cy='12' r='9.2'/><path d='M12 6.8V12l3.6 2.3'/>",
  "swap": "<path d=\"M7 4v16M3 8l4-4 4 4M17 20V4M13 16l4 4 4-4\"/>",
  "loop": "<path d='M8.5 19.3A8 8 0 1 1 20 12.5M23 9.8l-3 3.2-3.2-2.8'/><circle cx='8.5' cy='19.3' r='2.6' fill='currentColor' stroke='none'/>",
  "edit": "<path d='M3 21l1.3-5.3L16 4a2.4 2.4 0 0 1 3.4 0l.6.6a2.4 2.4 0 0 1 0 3.4L8.3 19.7z' fill='currentColor' fill-opacity='.18'/><path d='M13.3 6.7l4 4'/><path d='M3 21l.7-2.9 2.2 2.2z' fill='currentColor'/>",
  "shield": "<path d='M12 2.3c2.6 1.9 5.4 2.8 8.5 2.9v6.3c0 4.8-3.3 8.4-8.5 10.3-5.2-1.9-8.5-5.5-8.5-10.3V5.2c3.1-.1 5.9-1 8.5-2.9z' fill='currentColor' fill-opacity='.18'/><path d='M8.3 12l2.7 2.7 4.8-5'/>",
  "list": "<path d=\"M9 6h12M9 12h12M9 18h12\"/><circle cx=\"4.5\" cy=\"6\" r=\"1\" fill=\"currentColor\"/><circle cx=\"4.5\" cy=\"12\" r=\"1\" fill=\"currentColor\"/><circle cx=\"4.5\" cy=\"18\" r=\"1\" fill=\"currentColor\"/>",
  "junction": "<path d='M8 2.5h8V6a2 2 0 0 0 2 2h3.5v8H18a2 2 0 0 0-2 2v3.5H8V18a2 2 0 0 0-2-2H2.5V8H6a2 2 0 0 0 2-2z' fill='currentColor' fill-opacity='.18' stroke='none'/><path d='M8 2.5V6a2 2 0 0 1-2 2H2.5M16 2.5V6a2 2 0 0 0 2 2h3.5M8 21.5V18a2 2 0 0 0-2-2H2.5M16 21.5V18a2 2 0 0 1 2-2h3.5'/><path d='M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3' stroke-width='1.8'/>",
  "chart": "<path d='M3 3v16.5A1.5 1.5 0 0 0 4.5 21H21'/><path d='M7 15.5l4.5-7 3.5 4L20.5 5'/>",
  "star": "<path d='M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5-5.9-3.2-5.9 3.2 1.2-6.5L2.5 9.4l6.6-.9z' fill='currentColor' fill-opacity='.18'/>",
  "stop": "<path d='M12 22s8-7 8-12.2a8 8 0 0 0-16 0C4 15 12 22 12 22z' fill='currentColor' fill-opacity='.18'/><circle cx='12' cy='9.8' r='2.8'/>",
  "detour": "<path d='M5 22v-3.5a3 3 0 0 1 3-3h6.5a3 3 0 0 0 3-3V3M13.5 6.5l4-4 4 4M3 5.5l5 5M8 5.5l-5 5'/>",
  "pin": "<path d='M12 22s8-7 8-12.2a8 8 0 0 0-16 0C4 15 12 22 12 22z' fill='currentColor' fill-opacity='.18'/><circle cx='12' cy='9.8' r='2.8'/>",
  "check": "<path d=\"M5 12l5 5 9-10\"/>",
  "wc": "<g fill=\"currentColor\" stroke=\"none\"><circle cx=\"6.6\" cy=\"3.6\" r=\"2.2\"/><path d=\"M4.4 6.4h4.4L10.2 7.8v6.3H8.9V21.4H7V14.1H6.2V21.4H4.3V14.1H3V7.8z\"/><circle cx=\"17.2\" cy=\"3.6\" r=\"2.2\"/><path d=\"M15.7 6.4h3L21.6 15.5H19.3V21.4H17.6V15.5H16.8V21.4H15.1V15.5H12.8z\"/></g>",
  "gear": "<path d='M10.3 3h3.4l.5 2.5 1.7 1 2.4-.8 1.7 2.9-1.9 1.7v2l1.9 1.7-1.7 2.9-2.4-.8-1.7 1-.5 2.5h-3.4l-.5-2.5-1.7-1-2.4.8L4 14l1.9-1.7v-2L4 8.6l1.7-2.9 2.4.8 1.7-1z' fill='currentColor' fill-opacity='.18'/><circle cx='12' cy='11.3' r='2.8'/>",
  "textsize": "<path d='M2 19.5 7.8 4.5 13.6 19.5M4 14.5h7.6'/><path d='M15.2 19.5 18.8 10.5l3.6 9M16.5 16.7h4.6'/>",
  "tree": "<path d='M12 2.5 6.5 9.5H9L4.5 17h15L15 9.5h2.5z' fill='currentColor' fill-opacity='.18'/><path d='M12 17v4.5' stroke-width='3'/>",
  // A street lamp, for the ride's report of one that is out (it was a star).
  "lamp": "<path d='M6 21.5V7a4 4 0 0 1 4-4h3.5M3 21.5h6'/><path d='M10.5 8.5c0-6 9.5-6 9.5 0z' fill='currentColor' fill-opacity='.18'/><path d='M12.5 12.5l-1 3M18 12.5l1 3'/>",
  "hills-down": "<path d='M2 20.5 8.5 8l4.6 7 2-1.8 6.9 7.3z' fill='currentColor'/><path d='M18.5 2.5v7.6M15.4 7.2l3.1 3.1 3.1-3.1'/>",
  "traffic-down": "<path d='M3.6 11.5 5 7.4A2 2 0 0 1 6.9 6h4.2A2 2 0 0 1 13 7.4l1.4 4.1M2.8 11.5h12.4V18H2.8zM4.4 18v2M13.6 18v2'/><path d='M5.8 14.8h.6M11.6 14.8h.6'/><path d='M20 5v12M17.2 14.4l2.8 2.8 2.8-2.8'/>",
  "bikeshare": "<g stroke-width='1.7'><circle cx='4.4' cy='17' r='3.4'/><circle cx='14' cy='17' r='3.4'/><path d='M4.4 17 7 11h5L8.6 17 6.4 9M11.4 8.4 14 17M5 8.8h2.8M11.4 8.4h2.2'/></g><path d='M17.4 3.5h5v6h-5z' fill='currentColor' stroke-width='1.6'/><path d='M19.9 9v12M18.4 21.2h3.4' stroke-width='2.4'/>",
  // v0.7.0: farm stands and markets (an apple), repair stands (a wrench), bike shops (a shop front), sights
  // (a camera); "More" is the mockup's own.
  "apple": "<path d='M12 8.6C9.5 7 6.3 7 4.6 9 2.5 11.5 3.5 16 5.6 19c1.7 2.5 3.7 3.2 6.4 2 2.7 1.2 4.7.5 6.4-2 2.1-3 3.1-7.5 1-10-1.7-2-4.9-2-7.4-.4z' fill='currentColor' fill-opacity='.18'/><path d='M12 8.6c0-1.6-.4-2.9-1.5-4.1'/><path d='M13.7 5.2c.2-2 1.6-3 3.8-3 0 2-1.4 3.2-3.8 3z' fill='currentColor' stroke-width='1.6'/>",
  "rack": "<path d='M2 20.5h3V11a4.5 4.5 0 0 1 9 0v9.5h3M10.6 5.6A4.5 4.5 0 0 1 19 8v8.5h3'/>",
  "wrench": "<path d='M17.3 3.2 13.1 7.3 16.7 10.9 20.8 6.7A6 6 0 0 1 13.2 14.5L8.6 19.1A2.6 2.6 0 0 1 4.9 15.4L9.5 10.8A6 6 0 0 1 17.3 3.2z' fill='currentColor' fill-opacity='.18'/>",
  // Detour's Campsite: a tent, its door open, as the Campsites layer's (lib/campsites.ts).
  "tent": "<path d='M12 5 3 20h18z' fill='currentColor' fill-opacity='.18' stroke='none'/><path d='M12 5 3 20h18L12 5l-1-1.8M12 5l1-1.8M12 11.5 8.8 20M12 11.5l3.2 8.5'/>",
  "shop": "<path d='M4.6 3h14.8L22 8.8a3.3 3.3 0 0 1-6.7 0 3.3 3.3 0 0 1-6.6 0 3.3 3.3 0 0 1-6.7 0z' fill='currentColor' fill-opacity='.18'/><path d='M4 14.5V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4.5M9.6 21v-4.5h4.8V21'/>",
  "draw": "<path d='M7.5 14.8l.8-3.8L16.6 2.7l3 3L11.3 14z' fill='currentColor' fill-opacity='.18'/><path d='M2.5 20.2c3-3.4 5.5-3 7.5-.8s5.5 2.6 7.5.2 2.8-2.4 4-2.2'/>",
  "undo": "<path d=\"M9 14 4 9l5-5\"/><path d=\"M4 9h10.5a5.5 5.5 0 0 1 0 11H11\"/>",
  "redo": "<path d=\"m15 14 5-5-5-5\"/><path d=\"M20 9H9.5a5.5 5.5 0 0 0 0 11H13\"/>",
  // Load route's Archive (the owner, 2026-11-07): a box with its lid.
  "archive": "<path d='M4 9v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z' fill='currentColor' fill-opacity='.18'/><rect x='2.2' y='3.5' width='19.6' height='5.5' rx='1.5'/><path d='M9.5 13.2h5'/>",
  "trash": "<path d='M5 7l1 12.2A2 2 0 0 0 8 21h8a2 2 0 0 0 2-1.8L19 7z' fill='currentColor' fill-opacity='.18'/><path d='M3 7h18M8.8 6.5V5a2 2 0 0 1 2-2h2.4a2 2 0 0 1 2 2v1.5'/><path d='M10 11.2l.3 5.6M14 11.2l-.3 5.6' stroke-width='1.8'/>",
  "grip": "<circle cx=\"9\" cy=\"6\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"15\" cy=\"6\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"9\" cy=\"12\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"15\" cy=\"12\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"9\" cy=\"18\" r=\"1.4\" fill=\"currentColor\"/><circle cx=\"15\" cy=\"18\" r=\"1.4\" fill=\"currentColor\"/>",
  "camera": "<path d='M5 7h2.6l1.5-2.5h5.8L16.4 7H19a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2z' fill='currentColor' fill-opacity='.18'/><circle cx='12' cy='13.2' r='3.6'/><path d='M17.8 10h.01'/>",
  "elevator-out": "<path d='M18 3H6a2 2 0 0 0-2 2v12M6.5 21H18a2 2 0 0 0 2-2V7M3 22 21 2'/><path d='M7 11.5 9.7 6.8 12.2 11.5zM11.9 14.3h5.2l-2.6 4z' fill='currentColor' stroke-width='.8'/>",
  // A rain cloud (weather along the route, Stephen 2026-10-24).
  "rain": "<path d='M7 14.5a4.6 4.6 0 0 1-.6-9.1 6.2 6.2 0 0 1 11.9 1.3A4 4 0 0 1 18 14.5z' fill='currentColor' fill-opacity='.18'/><path d='M8 18l-1.3 3.5M12.7 18l-1.3 3.5M17.4 18l-1.3 3.5'/>",
  // The ride's graphs of the road ahead (lib/aheadGraph.ts, 2026-11-03): a base line under each, its own kind of chart above.
  "graph-stress": "<path d='M2.5 21h19M4 13.5h2.6V16H4zM10.7 9h2.6v7h-2.6zM17.4 4H20v12h-2.6z' fill='currentColor'/>",
  "graph-elevation": "<path d='M2.5 21h19M3 15.5l5.5-8 4 4.5L16 6l5 8.5'/>",
  "graph-flow": "<path d='M2.5 21h19'/><path d='M3 17V9.5c3 0 3.5 3.5 6 3.5s3-9 6.3-9S18 9 21 9.5V17z' fill='currentColor' />",
  "graph-corkers": "<path d='M2.5 21.5h19'/><circle cx='8' cy='4.6' r='2.4' fill='currentColor' stroke='none'/><path d='M8 9.4V15M8 15l-2.4 6M8 15l2.4 6M8 10l8 .4M8 10l-3.4 3.4' stroke-width='2.4'/><path d='M16.4 13V9.5'/><path d='M14.9 2.6h3l2.2 2.2v3L17.9 10h-3l-2.2-2.2v-3z' fill='currentColor' stroke='none'/>",
  // The ride weather sheet (Stephen 2026-12-03): a cloud and sun (Ride's Weather bubble), a thermometer, wind, ice.
  "weather": "<path d='M10 21a4.3 4.3 0 0 1-.4-8.5 5.3 5.3 0 0 1 10 1.2A3.7 3.7 0 0 1 18.8 21z' fill='currentColor' fill-opacity='.18'/><path d='M5.6 12.3A4.3 4.3 0 1 1 12.8 7.6M8.7 1.5v.8M2.7 3.9l.6.6M1.5 9.5h.6M14.7 3.9l-.6.6'/>",
  "thermo": "<path d='M9 13.6V5a3 3 0 0 1 6 0v8.6a4.6 4.6 0 1 1-6 0z'/><circle cx='12' cy='17.2' r='2.5' fill='currentColor' stroke='none'/><path d='M12 16V9.5'/><path d='M18.5 5h2.5M18.5 9.5h2.5'/>",
  "wind": "<path d='M2 8.5h10.5A3.2 3.2 0 1 0 9.3 5.3M2 13h16.5a3.5 3.5 0 1 1-3.5 3.5M2 17.5h8'/>",
  "ice": "<path d='M12 2.2 12 21.8M3.5 7.1 20.5 16.9M3.5 16.9 20.5 7.1'/><path d='M9.1 3.6 12 6.1 14.9 3.6M3.3 10.3 6.9 9.1 6.2 5.3M6.2 18.7 6.9 15 3.3 13.7M14.9 20.4 12 17.9 9.1 20.4M20.7 13.7 17.1 15 17.8 18.7M17.8 5.3 17.1 9.1 20.7 10.3' stroke-width='1.6'/>",
} as const;

export type IconName = keyof typeof ICON_PATHS;
