/** The connector's route view (mcp/route_view.html), run as its page: what it asks of the assistant app around it. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { Window } from "happy-dom";

const PAGE = readFileSync(new URL("../../mcp/route_view.html", import.meta.url), "utf8");
type Message = { id: number; method: string; params: Record<string, unknown> };

/** Press Save to My routes in an app that answers each `ui/message` with `answer`: what it was sent, and what the rider reads. */
async function save(answer: (content: unknown) => object) {
  const window = new Window({ url: "http://localhost/", settings: { enableJavaScriptEvaluation: true, suppressInsecureJavaScriptEnvironmentWarning: true } });
  const sent: unknown[] = [];
  // The page is its own parent here, as its own script sees it: what it posts arrives as the app would get it.
  const app = window.eval("window.parent") as { postMessage: (msg: Message) => void };
  const say = (data: object) => window.dispatchEvent(new window.MessageEvent("message", { data: { jsonrpc: "2.0", ...data }, source: app as never }));
  app.postMessage = (msg) => {
    if (msg.method !== "ui/message") return;
    sent.push(structuredClone(msg.params.content));
    queueMicrotask(() => say({ id: msg.id, ...answer(msg.params.content) }));
  };
  window.document.write(PAGE);
  say({ method: "ui/notifications/tool-result", params: { _meta: { "routemaker/route-view": { line: "_ibE_seK_seK_seK", draft_id: "d1", miles: 1 } } } });
  const button = [...window.document.querySelectorAll("button")].find((b) => b.textContent === "Save to My routes");
  assert.ok(button);
  button.click();
  await new Promise((done) => setTimeout(done, 20));
  const status = window.document.querySelector(".status")?.textContent;
  await window.happyDOM.close();
  return { sent, status };
}

const BLOCK = { type: "text", text: "Save this route to My routes." };

test("Save to My routes sends its words as a list of blocks, as the MCP Apps package takes them", async () => {
  assert.deepEqual(await save(() => ({ result: {} })), { sent: [[BLOCK]], status: "" });
});

test("an app that takes one block, as the specification's text has it, is sent one", async () => {
  const { sent, status } = await save((content) => (Array.isArray(content) ? { error: { code: -32000, message: "Invalid message format" } } : { result: {} }));
  assert.deepEqual(sent, [[BLOCK], BLOCK]);
  assert.equal(status, "");
});

test("a rider who says no is not asked again", async () => {
  const { sent, status } = await save(() => ({ error: { code: -32000, message: "Message sending denied" } }));
  assert.equal(sent.length, 1);
  assert.equal(status, "Ask in the chat to save it.");
});
