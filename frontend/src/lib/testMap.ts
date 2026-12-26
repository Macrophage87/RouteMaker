/**
 * The test box's line (docs/OPERATIONS.md, "The test box"): scripts/cloud/box-test.sh serves a private copy of the
 * site on a map that is not released, and says so in the served page's head:
 *
 *   <meta name="routemaker-test-map" content="<build>;<when it powers off, in Unix seconds>">
 *
 * No build has that line and no other script writes it, so everywhere else this is null and nothing changes. Not
 * translated: only the owner sees it.
 */
export function testMapText(page: Document | undefined = globalThis.document): string | null {
  const content = page?.querySelector('meta[name="routemaker-test-map"]')?.getAttribute("content");
  const match = /^(\d{8}T\d{6}Z(?:-\d+)?);(\d{9,11})$/.exec(content ?? "");
  if (!match) return null;
  const off = new Date(Number(match[2]) * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return `TEST MAP ${match[1]}, off at ${off}`;
}
