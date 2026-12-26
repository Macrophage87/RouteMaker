/** The link on the test site that leads back to the live one (SiteSwitch.tsx). Not translated, as below. */
export const LIVE_SITE_LINK = "Back to live site";

/**
 * The live site's address, on the test site only: `<meta name="routemaker-live-site" content="https://...">`, which
 * box-test.sh writes beside the line below from the address kept on the box, never from a link. An origin alone, else null.
 */
export function liveSiteAddress(page: Document | undefined = globalThis.document): string | null {
  if (testMapText(page) === null) return null;
  const at = page?.querySelector('meta[name="routemaker-live-site"]')?.getAttribute("content") ?? "";
  return SITE_ORIGIN.test(at) ? at : null;
}

/** A site's address with nothing after its name. */
export const SITE_ORIGIN = /^https:\/\/[a-z0-9-]+(\.[a-z0-9-]+)+(:\d{1,5})?$/;

const ZONE = "America/New_York";

/**
 * The test box's line (docs/OPERATIONS.md, "The test box"): scripts/cloud/box-test.sh serves a private copy of the
 * site on a map that is not released, and says so in the served page's head:
 *
 *   <meta name="routemaker-test-map" content="<build>;<when it powers off, in Unix seconds>">
 *
 * No build has that line and no other script writes it, so everywhere else this is null and nothing changes. Not
 * translated: only the owner sees it. Dates and times are the region's own (New York).
 */
export function testMapText(page: Document | undefined = globalThis.document): string | null {
  const content = page?.querySelector('meta[name="routemaker-test-map"]')?.getAttribute("content");
  const match = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z(?:-\d+)?;(\d{9,11})$/.exec(content ?? "");
  if (!match) return null;
  const at = (when: Date, parts: Intl.DateTimeFormatOptions) => when.toLocaleString("en-US", { timeZone: ZONE, ...parts });
  const [, y, mo, d, h, mi, s] = match;
  const map = at(new Date(Date.UTC(+y!, +mo! - 1, +d!, +h!, +mi!, +s!)), { month: "short", day: "numeric" });
  const off = at(new Date(Number(match[7]) * 1000), { hour: "numeric", minute: "2-digit" });
  return `Test map ${map}, off by ${off}`;
}
