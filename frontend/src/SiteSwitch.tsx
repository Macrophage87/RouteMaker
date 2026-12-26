/**
 * The way between the live site and the test site (docs/OPERATIONS.md, "The test box"), in Settings, Account: for an
 * instance admin on the live site, "Open test site" while one is running (lib/testSite.ts); on the test site, where
 * nobody signs in, "Back to live site" (lib/testMap.ts). Nothing for anyone else. In the Android app a link to another
 * site opens in the phone's browser (Capacitor's own rule) and the app stays where it was.
 */
import { useEffect, useState } from "react";
import { fetchMe } from "./lib/stressEditor.ts";
import { LIVE_SITE_LINK, liveSiteAddress, testMapText } from "./lib/testMap.ts";
import { TEST_SITE_LINK, findTestSite } from "./lib/testSite.ts";

export function SiteSwitch({ shown, find = findTestSite }: { shown: boolean; find?: typeof findTestSite }) {
  const [testSite, setTestSite] = useState<string | null>(null);
  const onTestSite = testMapText() !== null;
  // Asked each time the tab is opened, so the link goes once the test site is off.
  useEffect(() => {
    if (!shown || onTestSite) return;
    let stop: (() => void) | null = null;
    let open = true;
    void fetchMe(window.location.origin).then((me) => {
      if (open && me.can_change_lts) stop = find(setTestSite);
    });
    return () => {
      open = false;
      stop?.();
      setTestSite(null);
    };
  }, [shown, onTestSite, find]);

  const address = onTestSite ? liveSiteAddress() : testSite;
  if (!address) return null;
  return (
    <p className="site-switch">
      {/* The plan is in the page's address after the #: read at the press, so the other site opens the same route. */}
      <a href={`${address}/`} onClick={(event) => (event.currentTarget.href = `${address}/${window.location.hash}`)}>
        {onTestSite ? LIVE_SITE_LINK : TEST_SITE_LINK}
      </a>
    </p>
  );
}
