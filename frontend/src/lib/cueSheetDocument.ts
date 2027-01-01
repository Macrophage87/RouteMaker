/**
 * A cue sheet's PDF (cueSheetPdf.ts has the rows, the words and the file's name), drawn with the small tagged writer
 * in pdf.ts. Loaded only when a rider makes a sheet (GpxPanel), so the writer stays out of the first load (size budget).
 */
import type { RouteResponse } from "./api.ts";
import { abbreviateStreet } from "./course.ts";
import { cueRows, cueSheetTitle, rowDistance, sheetCredit, sheetWarnings, summaryLine, type CueRow, type CueSheetKind } from "./cueSheetPdf.ts";
import { formatMileMarkerUnits, markerFigure } from "./format.ts";
import { CREATOR } from "./gpx.ts";
import { exportName } from "./gpxText.ts";
import { language, locale, tEs } from "./i18n.ts";
import { wayWords } from "./navigate.ts";
import { TaggedPdf, textWidth, wrapText, type PdfFont, type StructElement } from "./pdf.ts";
import { metricFirst } from "./units.ts";
import { BLAZE_LABEL } from "../stressStyle.js";

type SheetRoute = Pick<RouteResponse, "preset" | "distance_m" | "duration_s" | "climb_m" | "descent_m" | "geometry" | "attribution"> &
  Partial<RouteResponse>;

/** The distance column's head, the rider's units first (lib/units.ts). */
const markerHead = (): string => (metricFirst() ? tEs("Km (miles)") : tEs("Miles (km)"));

/** The file's language tag: the sheet is in Spanish or English. */
const sheetLang = (): string => locale(language() === "es" ? "es" : "en");

/** The road in full: a way the API names by what it is ("sidewalk beside ...") in the sheet's language, a street's name as it is. */
function roadSaid(row: CueRow): string {
  if (row.own || language() !== "es") return row.road;
  const said = wayWords(row.road);
  return said === row.road ? said : said.charAt(0).toUpperCase() + said.slice(1);
}

type Part = { text: string; size: number; font: PdfFont };

/** A column: its head, its width, and its cell's text, wrapped in the column's face and size or set as given parts. */
interface Column {
  head: string;
  width: number;
  cell: (row: CueRow) => string | Part[];
  font: PdfFont;
  /** The road's column: a blazed trail's painted blaze after its name's last word (Ride's BlazeChip on paper). */
  blazed?: boolean;
}

/**
 * A trail's painted blaze on paper (Stephen, 2026-12-21: "Add colored blazes for directions"): an upright mark in the
 * light map's shade of it (stressStyle.js BLAZE_LABEL, as Ride's chip on the light card) with a dark rim, so a white or
 * yellow blaze shows on white paper; sized to the type as the chip is (blazeChip.css). Nothing for a word not known.
 */
const BLAZE_RIM = "#16181d";
const blazeFill = (blaze: string | undefined): string | null =>
  blaze && Object.hasOwn(BLAZE_LABEL.light, blaze) ? BLAZE_LABEL.light[blaze as keyof typeof BLAZE_LABEL.light] : null;
const chipWidth = (size: number) => size * 0.45;
const chipHeight = (size: number) => size * 0.8;
const chipGap = (size: number) => size * 0.3;

/** Wrapped lines with a space kept at each break, so the text layer reads "about 10 min", not "about10 min". */
function spaced(lines: readonly string[]): string[] {
  return lines.map((line, i) => (i < lines.length - 1 && line ? `${line} ` : line));
}

/** A page flow: text set top to bottom, a new page when the next block will not fit (footers are added at the end). */
class Flow {
  page = -1;
  y = 0;
  readonly pdf: TaggedPdf;
  readonly margin: { top: number; bottom: number; side: number };
  constructor(pdf: TaggedPdf, margin: { top: number; bottom: number; side: number }) {
    this.pdf = pdf;
    this.margin = margin;
    this.newPage();
  }
  newPage(): void {
    this.page = this.pdf.addPage();
    this.y = this.pdf.height - this.margin.top;
  }
  /** Room for `height` more points on this page, or a new page. */
  need(height: number): boolean {
    if (this.y - height >= this.margin.bottom) return false;
    this.newPage();
    return true;
  }
  /**
   * A paragraph of wrapped lines under `owner`. `keep` is the height of what must follow it on the same page (a
   * heading kept with the next block): the paragraph and that much are moved to a new page together.
   */
  para(owner: StructElement | null, text: string, size: number, font: PdfFont, gapAfter: number, keep = 0): void {
    const lead = size * 1.25;
    const lines = spaced(wrapText(text, font, size, this.pdf.width - 2 * this.margin.side));
    if (keep > 0) this.need(lines.length * lead + gapAfter + keep);
    for (const line of lines) {
      this.need(lead);
      this.y -= lead;
      this.pdf.text(this.page, owner, this.margin.side, this.y + size * 0.25, size, font, line);
    }
    this.y -= gapAfter;
  }
}

const pageMark = (n: number, count: number): string => tEs("Page {n} of {count}", { n, count });

/** The footer's credit lines, wrapped beside the page mark at the widest any page count makes it. */
function footerLines(width: number, side: number, size: number, credit: string): string[] {
  return wrapText(credit, "regular", size, width - 2 * side - textWidth(pageMark(888, 888), "regular", size) - 8);
}

/** The footer's height above its baseline `y`, so the page's bottom margin is set from it and never overlaps it. */
function footerTop(width: number, side: number, y: number, size: number, credit: string): number {
  return y + footerLines(width, side, size, credit).length * size * 1.2;
}

/** The footer on each page, once the count is known: the credit and "Page 1 of 2", as Artifacts. */
function footers(pdf: TaggedPdf, side: number, y: number, size: number, credit: string): void {
  const lines = footerLines(pdf.width, side, size, credit);
  for (let page = 0; page < pdf.pageCount; page += 1) {
    const mark = pageMark(page + 1, pdf.pageCount);
    lines.forEach((line, i) => pdf.text(page, null, side, y + (lines.length - 1 - i) * size * 1.2, size, "regular", line));
    pdf.text(page, null, pdf.width - side - textWidth(mark, "regular", size), y, size, "regular", mark);
  }
}

interface CellLine {
  line: string;
  size: number;
  font: PdfFont;
  /** The baseline's depth below the row's top. */
  depth: number;
}

/** A painted blaze in a cell: its fill, its left edge from the cell's text start, and the line it ends. */
interface CellChip {
  fill: string;
  dx: number;
  depth: number;
  size: number;
}

/** A table measured before it is set: each row's cells as lines, its height, and the header's. */
interface TableLayout {
  columns: readonly Column[];
  rows: { cells: CellLine[][]; chips: (CellChip | null)[]; height: number }[];
  headHeight: number;
  headSize: number;
  pad: number;
}

function layoutTable(rows: readonly CueRow[], columns: readonly Column[], size: number, headSize: number, pad: number): TableLayout {
  const laid = rows.map((row) => {
    // Each cell's lines, each with its own size and the depth of its baseline below the row's top.
    const cells = columns.map((c) => {
      const made = c.cell(row);
      const given = typeof made === "string" ? [{ text: made, size, font: c.font }] : made;
      // A blazed road's lines are wrapped short of the chip, so it always fits after the last word.
      const fill = c.blazed && given.some((p) => p.text) ? blazeFill(row.blaze) : null;
      const room = (size: number) => (fill ? chipGap(size) + chipWidth(size) + 1 : 0);
      // A part's type is made smaller (to 8 pt at least) until its longest word fits (beside the chip, on a blazed
      // road), so a long street name is never split mid-word ("Massachusetts", not "Massachuse" / "tts").
      const parts = given.map((part) => {
        const longest = part.text.split(/\s+/).reduce((w, word) => Math.max(w, textWidth(word, part.font, 1)), 0);
        const fit = longest > 0 ? (c.width - pad * 2 - room(0)) / (longest + room(1) - room(0)) : part.size;
        return { ...part, size: Math.max(Math.min(part.size, Math.floor(fit * 2) / 2), 8) };
      });
      let depth = pad;
      const lines = parts.flatMap((part) =>
        wrapText(part.text, part.font, part.size, c.width - pad * 2 - room(part.size)).map((line) => {
          depth += part.size * 1.2;
          return { line, size: part.size, font: part.font, depth };
        }),
      );
      const text = spaced(lines.map((l) => l.line));
      const last = lines[lines.length - 1];
      const chip = fill && last ? { fill, dx: textWidth(last.line.trimEnd(), last.font, last.size) + chipGap(last.size), depth: last.depth, size: last.size } : null;
      return { lines: lines.map((l, j) => ({ ...l, line: text[j] })), chip };
    });
    return {
      cells: cells.map((c) => c.lines),
      chips: cells.map((c) => c.chip),
      height: Math.max(...cells.map((c) => c.lines[c.lines.length - 1]?.depth ?? 0)) + pad,
    };
  });
  return { columns, rows: laid, headHeight: headSize * 1.2 + pad * 2, headSize, pad };
}

/** The table's header and first row: what a heading before it is kept with, and the header itself too. */
function tableKeep(t: TableLayout): number {
  return t.headHeight + (t.rows[0]?.height ?? 0);
}

/** A measured table set in the flow: header in THead, rows in TBody; the header carried onto later pages as an Artifact. */
function drawTable(flow: Flow, t: TableLayout): void {
  const { pdf, margin } = flow;
  const { columns, pad, headSize } = t;
  const tableEl = pdf.element("Table");
  const right = pdf.width - margin.side;
  const header = (tagged: boolean) => {
    const tr = tagged ? pdf.element("TR", pdf.element("THead", tableEl)) : null;
    flow.y -= pad + headSize * 1.2;
    let x = margin.side;
    for (const c of columns) {
      const th = tr ? pdf.element("TH", tr, "Column") : null;
      pdf.text(flow.page, th, x + pad, flow.y + headSize * 0.25, headSize, "bold", c.head);
      x += c.width;
    }
    flow.y -= pad;
    pdf.rule(flow.page, margin.side, flow.y, right, flow.y, 1);
  };
  // The header is kept with the first row at its real height.
  flow.need(tableKeep(t));
  header(true);
  const body = pdf.element("TBody", tableEl);
  for (const row of t.rows) {
    if (flow.need(row.height)) header(false);
    const tr = pdf.element("TR", body);
    let x = margin.side;
    columns.forEach((c, i) => {
      const td = pdf.element("TD", tr);
      for (const part of row.cells[i]) {
        if (part.line) pdf.text(flow.page, td, x + pad, flow.y - part.depth + part.size * 0.25, part.size, part.font, part.line);
      }
      const chip = row.chips[i];
      // Sat on the name's baseline, a touch below it as on the card (blazeChip.css); drawn, not read (the words say the road).
      if (chip) pdf.box(flow.page, x + pad + chip.dx, flow.y - chip.depth + chip.size * 0.2, chipWidth(chip.size), chipHeight(chip.size), chip.fill, BLAZE_RIM, 0.75);
      x += c.width;
    });
    flow.y -= row.height;
    pdf.rule(flow.page, margin.side, flow.y, right, flow.y, 0.4);
  }
}

const LETTER = { width: 612, height: 792 };
/** 3 by 11 inches: a strip to print at actual size and cut out. */
const STRIP = { width: 216, height: 792 };

/** The strip's turn cell: the turn large, and a hazard's short reason small under it ("Caution", "Avoid-rated"). */
function stripTurn(row: CueRow): Part[] {
  return [{ text: row.turn, size: 13, font: "bold" }, ...(row.reason ? [{ text: row.reason, size: 7, font: "regular" as const }] : [])];
}

/** The strip's road cell: the road, and a jog's later turns under it, which have no row of their own. */
function stripRoad(row: CueRow): Part[] {
  const road: Part = { text: row.own ? row.road : abbreviateStreet(row.road), size: 13, font: "regular" };
  // No name, no blank line above them.
  return row.then ? [...(row.road ? [road] : []), { text: row.then, size: 9, font: "bold" }] : [road];
}

/** The PDF file of a cue sheet for the route shown. `vias` are the plan's via points by index, not cues, as in Ride. */
export function cueSheetPdf(route: SheetRoute, kind: CueSheetKind, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map()): Uint8Array<ArrayBuffer> {
  return cueSheetDocument(route, kind, vias, names).bytes;
}

/** The PDF file of a cue sheet and how many pages (or strips) it runs to. */
export function cueSheetDocument(route: SheetRoute, kind: CueSheetKind, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map()): { bytes: Uint8Array<ArrayBuffer>; pages: number } {
  const rows = cueRows(route, kind, vias, names);
  const title = cueSheetTitle(route, kind);
  const credit = sheetCredit(route);
  if (kind === "sheet") {
    const foot = { side: 54, y: 36, size: 8 };
    const pdf = new TaggedPdf(LETTER.width, LETTER.height, { title, creator: CREATOR, lang: sheetLang() });
    const flow = new Flow(pdf, { top: 54, bottom: footerTop(LETTER.width, foot.side, foot.y, foot.size, credit) + 12, side: 54 });
    flow.para(pdf.element("H1"), exportName(route), 18, "bold", 4);
    flow.para(pdf.element("P"), `${tEs("Rider cue sheet.")} ${summaryLine(route)}`, 11, "regular", 10);
    const warnings = sheetWarnings(route);
    if (warnings.length) {
      flow.para(pdf.element("H2"), tEs("Warnings"), 13, "bold", 2, 10.5 * 1.25);
      for (const w of warnings) flow.para(pdf.element("P"), w, 10.5, "regular", 4);
      flow.y -= 6;
    }
    const t = layoutTable(
      rows,
      [
        { head: markerHead(), width: 96, cell: rowDistance, font: "bold" },
        { head: tEs("Turn"), width: 64, cell: (r) => r.turn, font: "bold" },
        { head: tEs("Road"), width: 164, cell: roadSaid, font: "regular", blazed: true },
        { head: tEs("Notes"), width: LETTER.width - 108 - 96 - 64 - 164, cell: (r) => r.notes, font: "regular" },
      ],
      10,
      10,
      4,
    );
    flow.para(pdf.element("H2"), tEs("Cues"), 13, "bold", 2, tableKeep(t));
    drawTable(flow, t);
    flow.y -= 12;
    flow.para(pdf.element("H2"), tEs("Credits"), 13, "bold", 2, 10 * 1.25);
    flow.para(pdf.element("P"), credit, 10, "regular", 0);
    footers(pdf, foot.side, foot.y, foot.size, credit);
    return { bytes: pdf.bytes(), pages: pdf.pageCount };
  }
  const foot = { side: 12, y: 14, size: 6 };
  const pdf = new TaggedPdf(STRIP.width, STRIP.height, { title, creator: CREATOR, lang: sheetLang() });
  const flow = new Flow(pdf, { top: 18, bottom: footerTop(STRIP.width, foot.side, foot.y, foot.size, credit) + 8, side: 12 });
  flow.para(pdf.element("H1"), exportName(route), 11, "bold", 2);
  flow.para(pdf.element("P"), `${tEs("Handlebar cue strip.")} ${summaryLine(route)}`, 7.5, "regular", 4);
  // "Izquierda" is longer than "Right": a little more room, so it stays large.
  const turn = language() === "es" ? 60 : 50;
  const t = layoutTable(
    rows,
    [
      {
        head: markerHead(),
        width: 54,
        cell: (r) => [
          { text: markerFigure(r.atM), size: 16, font: "bold" },
          { text: formatMileMarkerUnits(r.atM), size: 7, font: "regular" },
        ],
        font: "bold",
      },
      { head: tEs("Turn"), width: turn, cell: stripTurn, font: "bold" },
      { head: tEs("Road"), width: STRIP.width - 24 - 54 - turn, cell: stripRoad, font: "regular", blazed: true },
    ],
    13,
    8,
    3,
  );
  drawTable(flow, t);
  flow.y -= 6;
  flow.para(pdf.element("P"), credit, 6.5, "regular", 0);
  footers(pdf, foot.side, foot.y, foot.size, credit);
  return { bytes: pdf.bytes(), pages: pdf.pageCount };
}
