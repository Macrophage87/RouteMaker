/**
 * The Climbs layer's data (lib/climbs.ts): loaded when the layer is turned on, and let go CLIMBS_RELEASE_MS after it is
 * turned off, so a quick off and on shows the climbs at once and a layer left off gives their memory back.
 */
import { useEffect, useRef, useState } from "react";
import { CLIMBS_RELEASE_MS, loadClimbs, type Climb, type ClimbsStatus } from "./climbs.ts";

export function useClimbsData(on: boolean, url: string, load: (url: string) => Promise<Climb[] | null> = loadClimbs): { status: ClimbsStatus; data: Climb[] | null } {
  const [status, setStatus] = useState<ClimbsStatus>("loading");
  const [data, setData] = useState<Climb[] | null>(null);
  const loading = useRef<Promise<Climb[] | null> | null>(null);
  useEffect(() => {
    if (!on) {
      if (!loading.current) return;
      const release = setTimeout(() => {
        loading.current = null;
        setData(null);
      }, CLIMBS_RELEASE_MS);
      return () => clearTimeout(release);
    }
    if (loading.current) return;
    setStatus("loading");
    const current: Promise<Climb[] | null> = load(url).then((got) => {
      if (loading.current !== current) return got;
      if (!got) loading.current = null;
      setData(got);
      setStatus(got === null ? "unavailable" : got.length === 0 ? "empty" : "ready");
      return got;
    });
    loading.current = current;
  }, [on, url, load]);
  return { status, data };
}
