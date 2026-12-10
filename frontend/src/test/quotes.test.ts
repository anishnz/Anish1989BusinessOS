import { describe, expect, it } from "vitest";

import { AI_DRAFT_NOTICE, cents, extraLine, fromCents, lineTotal, move, packageLine, plainNumber, totals } from "../quotes";
import type { Package } from "../types";

const gold = { id: 3, name: "Gold menu", description: "", items: "Momo\nKheer", price_per_guest: "45.00", min_guests: 30,
  is_active: true, sort_order: 0, updated_at: "" } as Package;

describe("quote helpers", () => {
  it("works in cents, rounding half up", () => {
    expect(cents("0.1") + cents("0.2")).toBe(30);
    expect(cents("1.005")).toBe(101);
    expect(cents("nonsense")).toBe(0);
    expect(lineTotal({ quantity: "2.5", unit_price: "0.33" })).toBe(83);
    expect(lineTotal({ quantity: "5", unit_price: "38.50" })).toBe(19250);
    expect(fromCents(211250)).toBe("2112.50");
  });

  it("matches the server's totals", () => {
    const lines = [{ quantity: "40", unit_price: "45" }, { quantity: "5", unit_price: "38.50" }, { quantity: "10", unit_price: "12" }];
    expect(totals(lines, "", "")).toEqual({ subtotal: 211250, discount: 0, total: 211250, gst: 27554 });
    expect(totals(lines, "percent", "10")).toMatchObject({ discount: 21125, total: 190125 });
    expect(totals(lines, "amount", "112.50")).toMatchObject({ discount: 11250, total: 200000 });
    expect(totals(lines, "amount", "99999")).toMatchObject({ discount: 211250, total: 0, gst: 0 });
    expect(totals(lines, "percent", "-5")).toMatchObject({ discount: 0 });
  });

  it("makes new lines", () => {
    expect(packageLine(gold, 40)).toMatchObject({ kind: "package", package: 3, name: "Gold menu", description: "Momo\nKheer", quantity: "40", unit_price: "45.00", unit: "guest" });
    expect(packageLine(gold, 10).quantity).toBe("30");
    expect(packageLine(gold, null).quantity).toBe("30");
    expect(extraLine()).toMatchObject({ kind: "extra", package: null, unit: "each", quantity: "1" });
  });

  it("shows quantities without trailing zeros", () => {
    expect(plainNumber("250.00")).toBe("250");
    expect(plainNumber("2.50")).toBe("2.5");
    expect(plainNumber("abc")).toBe("abc");
  });

  it("moves lines", () => {
    expect(move(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(move(["a", "b", "c"], 2, -1)).toEqual(["a", "c", "b"]);
    expect(move(["a", "b"], 0, -1)).toEqual(["a", "b"]);
    expect(move(["a", "b"], 1, 1)).toEqual(["a", "b"]);
  });
});

describe("AI quote draft notice (task 3.4)", () => {
  it("says what is sent and that nothing goes to the customer", () => {
    expect(AI_DRAFT_NOTICE).toContain("This sends the enquiry details, package list and the chat messages (with phone numbers and email addresses removed) to the AI provider in your AI order.");
    expect(AI_DRAFT_NOTICE).toContain("Street addresses and card or bank numbers are removed too.");
  });
});
