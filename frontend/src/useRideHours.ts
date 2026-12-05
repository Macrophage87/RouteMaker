import { useEffect, useRef, useState } from "react";
import type { HoursReport, LinePoint, ShorePoint, TideReport } from "./lib/rideWeather.ts";
import { TICK_MS, onSharedTick } from "./lib/sharedTick.ts";

/** How often the hours are asked again while the same route shows (the server keeps them 2 minutes). */
const EVERY_MS = 10 * 60_000;

/**
 * The ride weather sheet's hours (lib/rideWeather.ts) for the points `sample` gives, asked when `key` changes and every
 * 10 minutes while it stays, on the page's shared ticks (lib/sharedTick.ts), as useWeather is. `failed` once an ask
 * for the current key could not be answered and none has been. `shore`, the line's denser samples for the tide check.
 */
export function useRideHours(key: string | null, sample: () => LinePoint[], shore: () => ShorePoint[] = () => []): { hours: HoursReport | null; failed: boolean } {
  const [state, setState] = useState<{ key: string; hours: HoursReport | null; failed: boolean } | null>(null);
  const sampleRef = useRef(sample);
  sampleRef.current = sample;
  const shoreRef = useRef(shore);
  shoreRef.current = shore;
  useEffect(() => {
    if (key === null) return;
    let live = true;
    let ranAt = 0;
    const run = () => {
      const points = sampleRef.current();
      if (points.length === 0) return;
      ranAt = Date.now();
      void fetchHours(window.location.origin, points, fetch, 15_000, shoreRef.current()).then((hours) => {
        if (!live) return;
        setState((s) => (hours ? { key, hours, failed: false } : s?.key === key && s.hours ? s : { key, hours: null, failed: true }));
      });
    };
    run();
    const stop = onSharedTick(() => {
      if (Date.now() - ranAt >= EVERY_MS - TICK_MS / 2) run();
    });
    return () => {
      live = false;
      stop();
    };
  }, [key]);
  return state && state.key === key ? { hours: state.hours, failed: state.failed } : { hours: null, failed: false };
}

/** The hours for the points; null where they could not be asked or answered. */
export async function fetchHours(origin: string, points: readonly LinePoint[], post: typeof fetch = fetch, timeoutMs = 15_000, shore: readonly ShorePoint[] = []): Promise<HoursReport | null> {
  if (points.length === 0) return null;
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), timeoutMs);
  try {
    const response = await post(`${origin}/api/weather/hours`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      signal: stop.signal,
      body: JSON.stringify({ points: points.map((p) => [p.lon, p.lat]), shore: shore.length > 0 ? shore.map((p) => [p.lon, p.lat]) : undefined }),
    });
    if (!response.ok) return null;
    const body = (await response.json()) as Partial<HoursReport> & { tide?: { at?: number } | null };
    if (!Array.isArray(body.cells) || !Array.isArray(body.at)) return null;
    return { cells: body.cells, at: body.at, checked: typeof body.checked === "number" ? body.checked : Date.now() / 1000, unchecked: Array.isArray(body.unchecked) ? body.unchecked : [], tide: body.tide && shore[body.tide.at ?? -1] ? ({ ...body.tide, alongM: shore[body.tide.at!].alongM } as TideReport) : null };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

