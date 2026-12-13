/**
 * A ride stop's pin on the ride's map, as a button (MapView.tsx): held, it opens the stop's card (Stephen 2026-12-13:
 * "Long pressing on the stop within the map should allow you to see that and if not next, set it to next."). A plain
 * tap opens nothing, so a stray press while riding changes nothing; it is not a tap on the map either (it never was).
 * It says how instead (`tapped`, the 2026-12-13 review: a tap with no answer reads as a broken pin).
 * The hold is the map's own long press (lib/roadInfo.ts LongPress: LONG_PRESS_MS, called off by a drift past its slop,
 * a lift or a second finger), for a finger, a pen or a mouse alike. A keyboard and a screen reader, which cannot hold,
 * open it with Enter or Space, or the screen reader's own press: a click with no press of a finger, pen or mouse just
 * before it (2026-12-13 review: TalkBack and VoiceOver may send one with detail 1, not 0, so detail alone would leave
 * the card out of their reach). A screen reader's double-tap and hold passes a hold through, too. The hint "Press and
 * hold, or double-tap and hold, for stop options" is its title, read as its description.
 */
import { LongPress } from "./lib/roadInfo.ts";
import { t } from "./lib/i18n.ts";

/** The pin's hint, under its name. */
export const STOP_PIN_HINT = t("Press and hold, or double-tap and hold, for stop options");

/** A click this soon after a press is lifted (or cancelled) is that press's own: a tap or a mouse click, not a screen reader's. */
export const PRESS_CLICK_MS = 1000;

/**
 * The pin: `text` shown (the stop's number), `name` its name for a screen reader; `open` called on a hold, Enter or
 * Space; `tapped` on a tap or a mouse click that was not a hold (Ride shows STOP_PIN_HINT). `schedule` and `cancel` are
 * the timers (a test's own).
 */
export function rideStopPin(
  text: string,
  name: string,
  open: (pin: HTMLButtonElement) => void,
  schedule?: (run: () => void, ms: number) => ReturnType<typeof setTimeout>,
  cancel?: (timer: ReturnType<typeof setTimeout>) => void,
  tapped?: () => void,
): HTMLButtonElement {
  const pin = document.createElement("button");
  pin.type = "button";
  pin.className = "pin pin-via";
  pin.textContent = text;
  pin.setAttribute("aria-label", name);
  pin.title = STOP_PIN_HINT;
  // Whether the press under way opened the card by its hold: the click after it is not a tap.
  let held = false;
  const hold = new LongPress(() => {
    held = true;
    open(pin);
  }, schedule, cancel);
  let pointer: number | null = null;
  // A press of a finger, pen or mouse under way, or when the last was lifted: the click after it is its own.
  let pressing = false;
  let liftedAt = -Infinity;
  const lift = () => {
    if (!pressing) return;
    pressing = false;
    liftedAt = performance.now();
  };
  pin.addEventListener("pointerdown", (event) => {
    pressing = true;
    held = false;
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
    lift();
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
    // A screen reader's press (no finger, pen or mouse press behind it, whatever its detail) opens it; a tap or a mouse
    // click does not.
    const own = pressing || performance.now() - liftedAt < PRESS_CLICK_MS;
    pressing = false;
    liftedAt = -Infinity;
    const wasHeld = held;
    held = false;
    if (event.detail === 0 || !own) open(pin);
    else if (!wasHeld) tapped?.();
  });
  pin.addEventListener("dblclick", (event) => event.stopPropagation());
  return pin;
}
