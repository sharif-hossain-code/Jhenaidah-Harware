import { describe, expect, it } from "vitest";

import { returnActions, returnLines, type ReturnLine } from "./returns";

const line = (disposition: ReturnLine["disposition"]) =>
  ({ disposition }) as ReturnLine;
const all = { create: true, refund: true, receive: true };

describe("returnActions", () => {
  it("offers each step only to who may take it", () => {
    expect(
      returnActions(
        { status: "requested", lines: [], refund_status: null },
        all,
      ),
    ).toEqual(["authorise", "reject", "cancel"]);
    expect(
      returnActions(
        { status: "requested", lines: [], refund_status: null },
        { ...all, refund: false },
      ),
    ).toEqual(["cancel"]);
    expect(
      returnActions(
        { status: "authorised", lines: [], refund_status: null },
        { ...all, receive: false },
      ),
    ).toEqual(["cancel"]);
    expect(
      returnActions(
        { status: "authorised", lines: [], refund_status: null },
        all,
      ),
    ).toEqual(["receive", "cancel"]);
  });

  it("refunds only once every line is inspected, and retries a refused refund", () => {
    expect(
      returnActions(
        {
          status: "received",
          lines: [line("pending"), line("restocked")],
          refund_status: null,
        },
        all,
      ),
    ).toEqual([]);
    expect(
      returnActions(
        {
          status: "received",
          lines: [line("damaged"), line("restocked")],
          refund_status: null,
        },
        all,
      ),
    ).toEqual(["refund"]);
    expect(
      returnActions(
        { status: "refunded", lines: [], refund_status: "succeeded" },
        all,
      ),
    ).toEqual([]);
    expect(
      returnActions(
        { status: "refunded", lines: [], refund_status: "failed" },
        all,
      ),
    ).toEqual(["retry_refund"]);
  });
});

describe("returnLines", () => {
  it("leaves out empty and zero quantities", () => {
    expect(returnLines({ a: "1", b: "", c: "0", d: " 2.5 " })).toEqual([
      { order_line: "a", quantity: "1" },
      { order_line: "d", quantity: "2.5" },
    ]);
  });
});
