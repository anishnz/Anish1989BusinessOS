import { describe, expect, it } from "vitest";

import { homePath, visibleNav } from "../nav";

describe("menu", () => {
  it("shows only what the person can use", () => {
    const shopStaff = ["products.view", "crm.view", "crm.create", "crm.edit", "orders.view", "orders.create", "orders.edit"];
    expect(visibleNav(shopStaff).map((i) => i.label)).toEqual(["Orders", "Board", "Inbox", "Products", "Customers"]);
    expect(homePath(shopStaff)).toBe("/orders");
  });

  it("owners land on the dashboard; people with nothing see the empty page", () => {
    expect(homePath(["reports.view", "orders.view"])).toBe("/");
    expect(visibleNav([])).toEqual([]);
    expect(homePath([])).toBe("/nothing");
  });
});

describe("FarmConnect dashboards in the menu (task F.8a)", () => {
  it("lands students on My dashboard and FarmConnect staff on the FarmConnect dashboard", () => {
    expect(homePath(["farmconnect.student"])).toBe("/student"); // My account works for every student, even before the email check
    expect(homePath(["farmconnect.student", "farmconnect.driver"])).toBe("/student");
    expect(homePath(["farmconnect.view", "farmconnect.approve"])).toBe("/farmconnect");
    expect(visibleNav(["farmconnect.view"]).map((n) => n.to)).toContain("/farmconnect");
    expect(visibleNav(["farmconnect.student"]).map((n) => n.to)).not.toContain("/farmconnect");
  });
});
