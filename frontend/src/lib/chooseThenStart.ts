/**
 * Go's option Starts ("More direct ▶", app/RoutePanel.tsx NeighbourStarts; the owner, 2026-12-14): one press chooses a
 * row of the route choice, as a press on its line on the map does, and starts the ride on it. The choice is rendered at
 * once (flushSync), and Start ride is then the new render's own, so it starts the route just chosen, all inside the
 * press (the ride's voice is unlocked in a press: App.tsx startRideNoted).
 *
 * `pending`: whether a start is already under way (its closure check, the ride opening, or a question it asked: the
 * closure, the computer or the same-ride one). A press then does nothing at all, the choice included, so the route a
 * pending start goes on is never changed under it (the 2026-12-14 review, B1).
 */
import { useRef } from "react";
import { flushSync } from "react-dom";

export function useChooseThenStart(choose: (index: number) => void, start: () => void, pending: () => boolean = () => false): (index: number) => void {
  const latest = useRef({ start, pending });
  latest.current = { start, pending };
  return (index) => {
    if (latest.current.pending()) return;
    flushSync(() => choose(index));
    latest.current.start();
  };
}
