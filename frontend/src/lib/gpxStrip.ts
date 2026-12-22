/**
 * An opened GPX file as RouteMaker keeps it: the file's own text, less what a recorded ride adds to it. Applied once,
 * as the file is opened (gpxImport.ts readGpx), so the saved route, its shared link and its download all start from
 * this text.
 *
 * Taken out, wherever they are: every <time> (the file's and each point's), <extensions> (heart rate, cadence, power,
 * temperature and other device data), the fix details a GPS unit writes on each point (<speed>, <course>, <sat>,
 * <fix>, <hdop>, <vdop>, <pdop>, <ageofdgpsdata>, <dgpsid>, <magvar>, <geoidheight>), <author> and <email> (who made
 * the file), <link> (often the ride's page on another site), and any element from another namespace. Kept as they
 * are: everything else, byte for byte, so the track, route and waypoint positions, their <ele>, names, types and
 * comments, which are what the planner reads (gpx.ts parseGpx), come out the same.
 *
 * Runs on text that parseGpx has already accepted (well formed, no DOCTYPE), so it scans tags without checking them
 * again.
 */
import { GPX_NS_10, GPX_NS_11 } from "./gpx.ts";

/** GPX elements taken out with all they hold. */
export const STRIPPED = new Set([
  "time",
  "extensions",
  "speed",
  "course",
  "sat",
  "fix",
  "hdop",
  "vdop",
  "pdop",
  "ageofdgpsdata",
  "dgpsid",
  "magvar",
  "geoidheight",
  "author",
  "email",
  "link",
]);

const XMLNS = /\s(xmlns(?::([\w.-]+))?)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;

/** The `>` that ends a tag starting at `from`, past any quoted value. */
function tagEnd(text: string, from: number): number {
  let quote = "";
  for (let i = from; i < text.length; i += 1) {
    const c = text[i];
    if (quote) {
      if (c === quote) quote = "";
    } else if (c === '"' || c === "'") quote = c;
    else if (c === ">") return i;
  }
  return -1;
}

/** Where the whitespace before `at` starts, when only whitespace since the last tag: so a dropped line goes whole. */
function leadingSpace(text: string, at: number): number {
  let i = at;
  while (i > 0 && /\s/.test(text[i - 1])) i -= 1;
  return i > 0 && text[i - 1] === ">" ? i : at;
}

export function stripGpx(text: string): string {
  const scopes: Map<string, string>[] = [];
  const out: string[] = [];
  let copied = 0;
  // While inside a dropped element: where it starts and how deep it goes.
  let dropFrom = -1;
  let dropDepth = 0;
  let i = 0;
  while (i < text.length) {
    const lt = text.indexOf("<", i);
    if (lt < 0) break;
    if (text.startsWith("<!--", lt)) {
      i = text.indexOf("-->", lt + 4);
      if (i < 0) break;
      i += 3;
      continue;
    }
    if (text.startsWith("<![CDATA[", lt)) {
      i = text.indexOf("]]>", lt + 9);
      if (i < 0) break;
      i += 3;
      continue;
    }
    if (text.startsWith("<?", lt)) {
      i = text.indexOf("?>", lt + 2);
      if (i < 0) break;
      i += 2;
      continue;
    }
    const gt = tagEnd(text, lt + 1);
    if (gt < 0) break;
    const body = text.slice(lt + 1, gt);
    i = gt + 1;
    if (body[0] === "/") {
      scopes.pop();
      if (dropFrom >= 0 && --dropDepth === 0) {
        const from = leadingSpace(text, dropFrom);
        out.push(text.slice(copied, from));
        copied = i;
        dropFrom = -1;
      }
      continue;
    }
    const selfClosing = body.endsWith("/");
    if (dropFrom >= 0) {
      if (!selfClosing) {
        dropDepth += 1;
        scopes.push(scopes[scopes.length - 1]);
      }
      continue;
    }
    const scope = new Map(scopes[scopes.length - 1] ?? []);
    XMLNS.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = XMLNS.exec(` ${body}`)) !== null) scope.set(m[2] ?? "", m[3] ?? m[4] ?? "");
    const qname = body.match(/^[^\s/]+/)?.[0] ?? "";
    const colon = qname.indexOf(":");
    const ns = scope.get(colon < 0 ? "" : qname.slice(0, colon));
    const local = colon < 0 ? qname : qname.slice(colon + 1);
    const gpx = ns === GPX_NS_11 || ns === GPX_NS_10;
    const root = scopes.length === 0;
    if (!root && (!gpx || STRIPPED.has(local))) {
      if (selfClosing) {
        out.push(text.slice(copied, leadingSpace(text, lt)));
        copied = i;
      } else {
        dropFrom = lt;
        dropDepth = 1;
        scopes.push(scope);
      }
      continue;
    }
    if (!selfClosing) scopes.push(scope);
  }
  out.push(text.slice(copied));
  return out.join("");
}
