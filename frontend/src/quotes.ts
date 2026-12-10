/** Helpers for the quote editor (task 3.2). The server works the totals out again; these are for the live preview. */
import type { Package, QuoteLine } from "./types";

/** Money in cents, so 0.1 + 0.2 never shows as 0.30000000000000004. Rounds half up, like the server. */
// Shown before the AI draft button (task 3.4); the same text as the server's notice in apps/events/quote_ai.py
export const AI_DRAFT_NOTICE = "This sends the enquiry details, package list and the chat messages (with phone numbers and email addresses removed) to the AI provider in your AI order. Street addresses and card or bank numbers are removed too.";

export function cents(value: string | number): number {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.round(n * 100 + (n >= 0 ? 1e-7 : -1e-7));
}

export function lineTotal(line: Pick<QuoteLine, "quantity" | "unit_price">): number {
  return cents((cents(line.quantity) * cents(line.unit_price)) / 10000);
}

export interface Totals {
  subtotal: number;
  discount: number;
  total: number;
  gst: number;
}

/** Subtotal, discount, total and the GST included (3/23 of the total), all in cents. */
export function totals(lines: Pick<QuoteLine, "quantity" | "unit_price">[], kind: string, value: string): Totals {
  const subtotal = lines.reduce((sum, l) => sum + lineTotal(l), 0);
  let discount = 0;
  if (kind === "percent") discount = Math.round((subtotal * cents(value)) / 10000);
  else if (kind === "amount") discount = cents(value);
  discount = Math.max(0, Math.min(discount, subtotal));
  const total = subtotal - discount;
  return { subtotal, discount, total, gst: Math.round((total * 3) / 23) };
}

export function fromCents(value: number): string {
  return (value / 100).toFixed(2);
}

/** A new package line: the package's name, what is included and its price, for the quote's guests. */
export function packageLine(p: Package, guests: number | null): QuoteLine {
  return {
    kind: "package", package: p.id, name: p.name, description: p.items, unit: "guest",
    quantity: String(Math.max(guests ?? 0, p.min_guests)), unit_price: p.price_per_guest,
  };
}

export function extraLine(): QuoteLine {
  return { kind: "extra", package: null, name: "", description: "", unit: "each", quantity: "1", unit_price: "" };
}

/** Move a line up (-1) or down (+1); out of range does nothing. */
export function move<T>(rows: T[], index: number, step: -1 | 1): T[] {
  const to = index + step;
  if (to < 0 || to >= rows.length) return rows;
  const copy = [...rows];
  [copy[index], copy[to]] = [copy[to], copy[index]];
  return copy;
}

/** "250.00" -> "250", "2.50" -> "2.5": quantities without trailing zeros. */
export function plainNumber(value: string | number): string {
  const n = Number(value);
  return Number.isFinite(n) ? String(n) : String(value);
}
