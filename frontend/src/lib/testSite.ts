/**
 * The test site (docs/OPERATIONS.md, "The test box"), for an instance admin on the live site: its address while it is
 * running and this device can reach it over Tailscale, else nothing.
 *
 * The page's own CSP lets it ask this site only. GET /api/test-site (core.test_site), which answers an instance admin
 * alone, is a small page that names the address and whose own CSP allows a request to it, so it is opened in a hidden
 * frame and the question is asked with that frame's `fetch`. The answer cannot be read (no-cors), and need not be: over
 * HTTPS at that name, any answer is the test box's. A box that is off gives none.
 */
import { SITE_ORIGIN } from "./testMap.ts";

/** Not translated: only an instance admin sees it. */
export const TEST_SITE_LINK = "Open test site";

/** Calls `found` with the test site's address if it answers. Returns the way to stop asking. */
export function findTestSite(found: (address: string) => void, page: Document = document): () => void {
  const frame = page.createElement("iframe");
  let asking = true;
  const stop = () => {
    asking = false;
    frame.remove();
  };
  frame.hidden = true;
  frame.addEventListener("load", () => {
    void (async () => {
      try {
        const address = frame.contentDocument?.querySelector("p")?.textContent ?? "";
        const ask = (frame.contentWindow as (Window & typeof globalThis) | null)?.fetch;
        if (!asking || !ask || !SITE_ORIGIN.test(address)) return;
        await ask(`${address}/healthz`, { mode: "no-cors", cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer" });
        if (asking) found(address);
      } catch {
        // Off, or not reachable from here: nothing to offer.
      }
    })();
  });
  frame.src = "/api/test-site";
  page.body.append(frame);
  return stop;
}
