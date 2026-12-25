import { createElement as h, type ReactElement } from "react";
import { sentences } from "./sentences.ts";

/** A note as short lines, one sentence each (P8), or one line where it is one sentence. `id`: what a description points at. */
export function Bullets({ text, id, className }: { text: string; id?: string; className?: string }): ReactElement {
  const lines = sentences(text);
  if (lines.length < 2) return h("p", { id, className }, text);
  return h("ul", { id, className: className ? `${className} info-bullets` : "info-bullets" }, lines.map((line) => h("li", { key: line }, line)));
}
