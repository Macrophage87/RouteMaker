/**
 * A ride stop's pin on the ride's map, as a button (MapView.tsx): held, it opens the stop's card (Stephen 2026-12-13:
 * "Long pressing on the stop within the map should allow you to see that and if not next, set it to next."). A plain
 * tap opens nothing, so a stray press while riding changes nothing; it is not a tap on the map either (it never was).
 * The hold is the map's own long press (lib/roadInfo.ts LongPress: LONG_PRESS_MS, called off by a drift past its slop,
 * a lift or a second finger), for a finger, a pen or a mouse alike. A keyboard and a screen reader, which cannot hold,
 * open it with Enter or Space, or the screen reader's own press (a click with no pointer behind it, detail 0); the
 * hint "Press and hold for stop options" is its title, read as its description.
 */
import { LongPress } from "./lib/roadInfo.ts";
import { t } from "./lib/i18n.ts";

/** The pin's hint, under its name. */
export const STOP_PIN_HINT = t("Press and hold for stop options");

/**
 * The pin: `text` shown (the stop's number), `name` its name for a screen reader; `open` called on a hold, Enter or
 * Space. `schedule` and `cancel` are the timers (a test's own).
 */
export function rideStopPin(
  text: string,
  name: string,
  open: (pin: HTMLButtonElement) => void,
  schedule?: (run: () => void, ms: number) => ReturnType<typeof setTimeout>,
  cancel?: (timer: ReturnType<typeof setTimeout>) => void,
): HTMLButtonElement {
  const pin = document.createElement("button");
  pin.type = "button";
  pin.className = "pin pin-via";
  pin.textContent = text;
  pin.setAttribute("aria-label", name);
  pin.title = STOP_PIN_HINT;
  const hold = new LongPress(() => open(pin), schedule, cancel);
  let pointer: number | null = null;
  pin.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.button !== 0) {
      hold.cancel();
      return;
    }
    pointer = event.pointerId;
    hold.press(event.clientX, event.clientY);
  });
  pin.addEventListener("pointermove", (event) => {
    if (event.pointerId === pointer) hold.move(event.clientX, event.clientY);
  });
  const off = () => {
    pointer = null;
    hold.cancel();
  };
  pin.addEventListener("pointerup", off);
  pin.addEventListener("pointercancel", off);
  pin.addEventListener("pointerleave", off);
  // A phone's long press asks for the browser's menu too: the card is this pin's.
  pin.addEventListener("contextmenu", (event) => event.preventDefault());
  pin.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    open(pin);
  });
  pin.addEventListener("click", (event) => {
    // A click on a marker is not a click on the map.
    event.stopPropagation();
    // A screen reader's press (no pointer, detail 0) opens it; a tap or a mouse click does not.
    if (event.detail === 0) open(pin);
  });
  pin.addEventListener("dblclick", (event) => event.stopPropagation());
  return pin;
}
