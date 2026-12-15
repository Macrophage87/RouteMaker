/**
 * A Network and advocacy post's ranked places (core/network_posts.py `_card`; the owner chose "map plus ranked
 * cards", 2026-12-15). The server draws each place as a closed <details> with its words, which works without script.
 * Here each becomes a button: a tap or Enter opens the place in a panel, a sheet over the page's lower part on a
 * phone and beside the map on a desk (network_posts STYLE .place-panel), with Previous and Next through the ranking.
 * ✕, Esc and the phone's Back close it, and focus goes back to the card. The map (networkPage.ts) zooms to the
 * place through `onSelect`, and a tap on the map opens one through `select`.
 *
 * Kept apart from the map so it can be tested without WebGL (placeCards.test.ts).
 */

export interface PlaceCards {
  /** Opens a place by its anchor (a tap on the map); one not in the list is ignored. */
  select(id: string): void;
}

interface Place {
  id: string;
  card: HTMLButtonElement;
  /** The card's words (the place's body), moved into the panel while it is open. */
  body: HTMLElement;
  /** Where the body waits while the place is closed. */
  home: HTMLElement;
  name: string;
  facts: HTMLElement[];
  marker: string;
}

/** What the history entry of an opened place holds: `pushed` when opening it added the entry, so Back closes it. */
interface Opened {
  place: string;
  pushed: boolean;
}

function opened(state: unknown): Opened | null {
  const s = state as Partial<Opened> | null;
  return s && typeof s.place === "string" ? { place: s.place, pushed: s.pushed === true } : null;
}

export function enhancePlaces(doc: Document = document, onSelect: (id: string | null) => void = () => {}): PlaceCards | null {
  const list = doc.querySelector<HTMLElement>(".place-list");
  const layout = doc.querySelector<HTMLElement>(".network-layout");
  if (!list || !layout) return null;
  const win = doc.defaultView ?? window;
  const places: Place[] = [];
  for (const item of list.querySelectorAll<HTMLLIElement>(":scope > li.place")) {
    const details = item.querySelector<HTMLDetailsElement>(":scope > details");
    const summary = details?.querySelector<HTMLElement>(":scope > summary");
    const body = details?.querySelector<HTMLElement>(":scope > .place-body");
    if (!details || !summary || !body) continue;
    const card = doc.createElement("button");
    card.type = "button";
    card.className = "place-btn";
    card.setAttribute("aria-expanded", "false");
    card.setAttribute("aria-controls", "place-panel");
    card.append(...summary.childNodes);
    const home = doc.createElement("div");
    home.hidden = true;
    home.append(body);
    details.replaceWith(card, home);
    places.push({
      id: item.id,
      card,
      body,
      home,
      name: card.querySelector(".place-title")?.textContent ?? item.id,
      facts: [...card.querySelectorAll<HTMLElement>(".facts, .trips")],
      marker: card.querySelector(".mark")?.textContent ?? "",
    });
  }
  if (places.length === 0) return null;

  const panel = doc.createElement("section");
  panel.id = "place-panel";
  panel.className = "place-panel";
  // A labelled region, not a dialog: the page beside it stays in reach, as on a desk, where it sits in the list's place.
  panel.setAttribute("role", "region");
  panel.setAttribute("aria-labelledby", "place-panel-h");
  panel.hidden = true;
  panel.innerHTML =
    '<div class="panel-head"><span class="mark"></span><h2 id="place-panel-h" tabindex="-1"></h2>' +
    '<button type="button" class="panel-close" aria-label="Close">✕</button></div>' +
    '<div class="panel-facts"></div><div class="place-panel-body"></div>' +
    // The arrows are decoration: a screen reader says "Previous" and "Next", not "single left-pointing angle quotation mark".
    '<div class="panel-nav"><button type="button" data-step="-1"><span aria-hidden="true">‹</span> Previous</button><span></span>' +
    '<button type="button" data-step="1">Next <span aria-hidden="true">›</span></button></div>';
  const live = doc.createElement("p");
  live.className = "visually-hidden";
  live.setAttribute("aria-live", "polite");
  layout.append(panel, live);
  const mark = panel.querySelector<HTMLElement>(".mark")!;
  const heading = panel.querySelector<HTMLElement>("h2")!;
  const facts = panel.querySelector<HTMLElement>(".panel-facts")!;
  const bodyHost = panel.querySelector<HTMLElement>(".place-panel-body")!;
  const count = panel.querySelector<HTMLElement>(".panel-nav > span")!;
  const [previous, next] = [...panel.querySelectorAll<HTMLButtonElement>(".panel-nav button")];

  let current = -1;
  /** Set while the Back that closing asked for is on its way: its popstate is ours, and nothing opens meanwhile. */
  let leaving = false;

  const show = (index: number, focus: "heading" | "keep") => {
    const place = places[index];
    if (current >= 0) {
      const was = places[current];
      was.card.setAttribute("aria-expanded", "false");
      was.home.append(was.body);
    }
    current = index;
    place.card.setAttribute("aria-expanded", "true");
    mark.textContent = place.marker;
    mark.hidden = !place.marker;
    heading.textContent = place.name;
    facts.replaceChildren(...place.facts.map((fact) => fact.cloneNode(true)));
    bodyHost.replaceChildren(place.body);
    count.textContent = `${index + 1} of ${places.length}`;
    previous.disabled = index === 0;
    next.disabled = index === places.length - 1;
    panel.hidden = false;
    panel.scrollTop = 0;
    layout.classList.add("open");
    onSelect(place.id);
    // A button that just became disabled cannot keep focus: the heading takes it, and is read. Focus kept on
    // Previous or Next reads nothing new, so the live region names the place instead (once, not twice).
    const active = doc.activeElement as HTMLButtonElement | null;
    const moved = focus === "heading" || !active || active.disabled || !panel.contains(active);
    live.textContent = moved ? "" : `${place.name}, ${index + 1} of ${places.length}`;
    if (moved) heading.focus({ preventScroll: true });
  };

  const hide = (returnFocus: boolean) => {
    if (current < 0) return;
    const place = places[current];
    place.card.setAttribute("aria-expanded", "false");
    place.home.append(place.body);
    current = -1;
    panel.hidden = true;
    layout.classList.remove("open");
    live.textContent = "";
    onSelect(null);
    if (returnFocus) place.card.focus();
  };

  const linkedTo = () => {
    try {
      return decodeURIComponent(win.location.hash.slice(1));
    } catch {
      return ""; // A malformed address opens nothing.
    }
  };
  const openFold = (id: string) => {
    const fold = id ? doc.getElementById(id) : null;
    if (fold instanceof win.HTMLDetailsElement) fold.open = true;
  };

  const address = (id: string | null) => `${win.location.pathname}${win.location.search}${id ? `#${id}` : ""}`;

  /** Opens a place as a rider's choice: the first adds a history entry, so the phone's Back closes it again. */
  const choose = (index: number, focus: "heading" | "keep") => {
    if (leaving) return;
    const state = opened(win.history.state);
    const entry: Opened = { place: places[index].id, pushed: state ? state.pushed : true };
    if (state) win.history.replaceState(entry, "", address(entry.place));
    else win.history.pushState(entry, "", address(entry.place));
    show(index, focus);
  };

  /** Closes at once; the entry opening it added is taken back, so a second Esc or ✕ cannot step off the page. */
  const close = () => {
    if (current < 0 || leaving) return;
    const state = opened(win.history.state);
    hide(true);
    if (state?.pushed) {
      leaving = true;
      win.history.back();
    } else win.history.replaceState(null, "", address(null));
  };

  places.forEach((place, index) => place.card.addEventListener("click", () => (current === index ? close() : choose(index, "heading"))));
  for (const button of [previous, next]) {
    button.addEventListener("click", () => {
      const to = current + Number(button.dataset.step);
      if (to >= 0 && to < places.length) choose(to, "keep");
    });
  }
  panel.querySelector<HTMLButtonElement>(".panel-close")!.addEventListener("click", close);
  doc.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && current >= 0 && layout.isConnected) {
      event.preventDefault();
      close();
    }
  });
  /** A new address typed or followed in the page (#a-place) has no state: it opens what it names, and its entry is
   * the one Back takes away. Whether it named a place. */
  const follow = (): number => {
    const named = linkedTo();
    const index = places.findIndex((p) => p.id === named);
    if (index >= 0) win.history.replaceState({ place: named, pushed: true } satisfies Opened, "", address(named));
    else openFold(named);
    return index;
  };
  win.addEventListener("popstate", (event) => {
    if (!layout.isConnected) return;
    if (leaving) {
      leaving = false;
      return;
    }
    const state = opened(event.state);
    const index = state ? places.findIndex((p) => p.id === state.place) : follow();
    if (index >= 0) show(index, "heading");
    else hide(true);
  });
  // Some browsers say a new #address only by hashchange; one the popstate above took has its state by now.
  win.addEventListener("hashchange", () => {
    if (!layout.isConnected || leaving || win.history.state) return;
    const index = follow();
    if (index >= 0) show(index, "heading");
  });

  const hash = linkedTo();
  const linked = places.findIndex((p) => p.id === hash);
  if (linked >= 0) {
    win.history.replaceState({ place: hash, pushed: false } satisfies Opened, "", address(hash));
    show(linked, "keep");
  } else openFold(hash);

  return {
    select: (id) => {
      const index = places.findIndex((p) => p.id === id);
      if (index >= 0 && index !== current) choose(index, "heading");
    },
  };
}
