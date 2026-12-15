/**
 * A pin on a locked route (Go, an opened link; MapView.tsx). A press of it says the route is locked (`onLocked`;
 * intuitiveness review, 2026-11-21); a stop's pin there instead opens the stop's read-only card (`open`; Stephen
 * 2026-12-13: "press the stop and get more details"), from a tap, a click, Enter or Space, as a button named `name`.
 * A pan of the map begun on the pin ends with the browser's click on it: one that moved past PIN_TAP_SLOP_PX between
 * its press and that click opens nothing (PR #1710 review).
 */

/** A press that moved further than this (px) is a pan of the map, not a press of the pin; MapLibre's own drag threshold is 3 px. */
export const PIN_TAP_SLOP_PX = 5;

export function lockStopPin(element: HTMLElement, onLocked: () => void, card: { name: string; open: () => void } | null): void {
  element.classList.add("pin-locked");
  let down: { x: number; y: number } | null = null;
  element.addEventListener("pointerdown", (event) => void (down = { x: event.clientX, y: event.clientY }));
  element.addEventListener("click", (event) => {
    const moved = down !== null && Math.hypot(event.clientX - down.x, event.clientY - down.y) > PIN_TAP_SLOP_PX;
    down = null;
    if (moved) return;
    if (card) card.open();
    else onLocked();
  });
  if (!card) return;
  element.setAttribute("role", "button");
  element.tabIndex = 0;
  element.setAttribute("aria-label", card.name);
  element.title = card.name;
  element.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    card.open();
  });
}
