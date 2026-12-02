import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { ageing, creditRefusal, invoiceBody, quotationActions, sameDecimal } from "./orders";

describe("quotationActions", () => {
  const both = { create: true, approve: true };
  it("offers edit and submit on a draft", () => {
    expect(quotationActions({ status: "draft", is_expired: false }, both)).toEqual(["edit", "submit", "cancel"]);
  });
  it("needs sales.approve to approve or reject", () => {
    expect(quotationActions({ status: "pending_approval", is_expired: false }, { create: true, approve: false })).toEqual(["revise", "cancel"]);
    expect(quotationActions({ status: "pending_approval", is_expired: false }, both)).toContain("approve");
  });
  it("does not offer accept once expired", () => {
    expect(quotationActions({ status: "approved", is_expired: true }, both)).not.toContain("accept");
    expect(quotationActions({ status: "approved", is_expired: false }, both)).toContain("accept");
  });
  it("offers nothing on a converted quotation", () => {
    expect(quotationActions({ status: "converted", is_expired: false }, both)).toEqual([]);
  });
});

describe("creditRefusal", () => {
  it("reads the figures from a 409", () => {
    const error = new ApiError(409, {
      code: "credit_limit_exceeded",
      message: "Over the limit",
      details: { credit: { available: "10.00" } },
    });
    expect(creditRefusal(error)).toMatchObject({ code: "credit_limit_exceeded", credit: { available: "10.00" } });
  });
  it("ignores other errors", () => {
    expect(creditRefusal(new ApiError(409, { code: "already_converted", message: "", details: null }))).toBeNull();
    expect(creditRefusal(new Error("x"))).toBeNull();
  });
});

describe("invoiceBody", () => {
  const lines = [
    { id: "a", remaining_quantity: "10.0000" },
    { id: "b", remaining_quantity: "4.0000" },
  ];
  it("sends no lines when everything remaining is invoiced", () => {
    expect(invoiceBody(lines, { a: "10", b: "4" }, "")).toEqual({});
  });
  it("sends the chosen lines for a part invoice", () => {
    expect(invoiceBody(lines, { a: "4", b: "" }, "2026-12-01")).toEqual({
      date: "2026-12-01",
      lines: [{ order_line: "a", quantity: "4" }],
    });
  });
  it("treats fully invoiced lines as done", () => {
    expect(invoiceBody([{ id: "a", remaining_quantity: "0.0000" }, ...lines.slice(1)], { b: "4.0" }, "")).toEqual({});
  });
});

describe("decimals", () => {
  it("compares exactly", () => {
    expect(sameDecimal("5", "5.0000")).toBe(true);
    expect(sameDecimal("0.1", "0.1001")).toBe(false);
  });
  it("ages open items into buckets", () => {
    const rows = ageing([
      { balance: "100.0000", days_overdue: 0 },
      { balance: "0.0050", days_overdue: 12 },
      { balance: "20.1000", days_overdue: 30 },
      { balance: "-5.0000", days_overdue: 95 },
    ]);
    expect(rows.map((r) => r.amount)).toEqual(["100.00", "20.11", "0.00", "0.00", "-5.00"]);
  });
});
