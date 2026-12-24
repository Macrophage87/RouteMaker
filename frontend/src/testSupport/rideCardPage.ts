/** What rideCard.test.tsx and rideCardChanges.test.tsx share: Plan on a phone, and the parts of its ride card. */
import { plannedRoute, type Answer, type Page } from "./openApp.ts";
import { click } from "./render.ts";

export const TWO = "#p=-77.05000,38.90000;-77.04000,38.91000&sn=1:Bethesda&preset=default&v=2";
export const THREE = "#p=-77.05000,38.90000;-77.04000,38.91000;-77.03000,38.90500&preset=default&v=2";
export const LOOP = `${TWO}&loop=1`;

export const setWidth = (width: number) => (window as any).happyDOM.setViewport({ width, height: 844 });

export const site = (extra: Record<string, unknown> = {}): Answer => (path, body: any) =>
  path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points, extra) : null;
export const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
export const row = (page: Page) => page.container.querySelector<HTMLElement>("#ride-card-points");
export const body = (page: Page) => page.container.querySelector<HTMLElement>("#points-body")!;
export const drawn = (page: Page) => page.until(() => page.container.querySelector<HTMLElement>(".plan-map-bar .plan-bar-start"));
export const update = (page: Page) => page.until(() => page.container.querySelector<HTMLElement>(".plan-map-bar .plan-bar-route:not(.plan-bar-start)"));
export const after = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
