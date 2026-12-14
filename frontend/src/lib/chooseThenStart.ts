/**
 * Go's option Starts ("Start more direct route", app/RoutePanel.tsx NeighbourStarts; the owner, 2026-12-14): one press
 * chooses a row of the route choice, as a press on its line on the map does, and starts the ride on it. The choice is
 * rendered at once (flushSync), and Start ride is then the new render's own, so it starts the route just chosen, all
 * inside the press (the ride's voice is unlocked in a press: App.tsx startRideNoted).
 */
import { useRef } from "react";
import { flushSync } from "react-dom";

export function useChooseThenStart(choose: (index: number) => void, start: () => void): (index: number) => void {
  const latest = useRef(start);
  latest.current = start;
  return (index) => {
    flushSync(() => choose(index));
    latest.current();
  };
}
