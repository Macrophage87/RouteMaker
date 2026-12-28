import { useEffect, useRef, useState } from "react";
import { Once, later } from "./app/later.tsx";
import { SettingRow } from "./SettingRow.tsx";
import { askPersist } from "./lib/offlineRouteStore.ts";
import { sizeText } from "./lib/offlineRoutes.ts";
import { t } from "./lib/i18n.ts";
import { readRideMaps } from "./lib/ridePool.ts";
import { browserEnv, locate } from "./lib/geolocation.ts";
import { lastFix } from "./lib/seenFixes.ts";
import {
  PACK_HELP,
  PACK_LABEL,
  PACK_MANAGE,
  PACK_NONE_KEPT,
  PACK_RIDES_AUTO,
  PACK_RIDES_ON_WIFI,
  browserConnection,
  packListOnce,
  findLost,
  isPhone,
  keepCurrent,
  keepNear,
  keptBytes,
  keptPacks,
  onDownloads,
  onPhoneText,
  packUpdateWay,
  setRideMaps,
  tellsWifi,
  type PackList,
} from "./lib/regionPack.ts";

// The popout is loaded on first use (app/later.tsx), so it stays out of the first load's size budget.
const RegionPackDialog = later(() =>
  import("./RegionPackDialog.tsx").then((m) => m.RegionPackDialog),
);

/**
 * Settings > Riding's fallback maps (lib/regionPack.ts): one line that says what is on this phone, and Manage, which
 * opens the popout (Stephen, 2026-11-15: "Radio buttons don't make sense here. We should instead have a popout where you
 * can download one or all, and delete one or all from your phone to save space. It should tell you what's on it"). A
 * kept area whose map has since been rebuilt is downloaded again while Settings is open on Wi-Fi, and in the
 * background when due (lib/regionPack.ts watchPackUpdates); the one kept stays until the new one is in.
 */
export function RegionPackSetting({ idBase }: { idBase: string }) {
  const [kept, setKept] = useState(() => keptPacks());
  const [list, setList] = useState<PackList | null | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const [auto, setAuto] = useState(() => readRideMaps().auto);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    const stop = onDownloads(() => {
      if (live.current) setKept(keptPacks());
    });
    void packListOnce(fetch, true).then((found) => {
      if (!live.current) return;
      setList(found);
      // The map was rebuilt since an area was kept: the new one, in its place, quietly on Wi-Fi (also done
      // in the background when due, lib/regionPack.ts watchPackUpdates); on mobile data, Manage's Update.
      if (found && packUpdateWay(browserConnection(), isPhone()) === "auto") void findLost().then(() => keepCurrent(found));
    });
    return () => {
      live.current = false;
      stop();
    };
    // Once per opening of Settings.
  }, []);

  const turn = () => {
    const next = !auto;
    setAuto(next);
    if (next) void askPersist();
    void setRideMaps({ ...readRideMaps(), auto: next }).then(async () => {
      if (!next) return;
      const found = lastFix() ? null : await locate(browserEnv());
      await keepNear(found?.ok ? found.fix.point : lastFix(), true);
    });
  };

  const summary = kept.length
    ? onPhoneText(sizeText(keptBytes(kept)))
    : PACK_NONE_KEPT;
  return (
    <>
      <SettingRow
        infoId={`${idBase}-info`}
        about={PACK_LABEL}
        info={PACK_HELP}
        className="region-pack-row"
      >
        <span className="region-pack-line">
          <span className="setting-label" id={`${idBase}-label`}>
            {PACK_LABEL}
          </span>
          <span className="hint region-pack-summary" id={`${idBase}-summary`}>
            {summary}
          </span>
        </span>
        <button
          type="button"
          className="secondary"
          aria-haspopup="dialog"
          aria-describedby={`${idBase}-label ${idBase}-summary`}
          onClick={() => setOpen(true)}
        >
          {PACK_MANAGE}
        </button>
      </SettingRow>
      {/* Not with an earlier server's whole packs, nor on a phone that never says it is on Wi-Fi: nothing could come by itself. */}
      {(!list || list.squares) && tellsWifi() && (
        <SettingRow infoId={`${idBase}-auto-info`} about={PACK_RIDES_AUTO} info={PACK_RIDES_ON_WIFI}>
          <button type="button" role="switch" className="switch" aria-checked={auto} aria-labelledby={`${idBase}-auto`} aria-describedby={`${idBase}-auto-info`} onClick={turn}>
            <span id={`${idBase}-auto`} className="switch-label">
              {PACK_RIDES_AUTO}
            </span>
            <span className="switch-state" aria-hidden="true">
              {auto ? t("On") : t("Off")}
            </span>
          </button>
        </SettingRow>
      )}
      <Once when={open}>
        <RegionPackDialog
          open={open}
          onClose={() => setOpen(false)}
          list={list}
          kept={kept}
          onKept={() => setKept(keptPacks())}
        />
      </Once>
    </>
  );
}
