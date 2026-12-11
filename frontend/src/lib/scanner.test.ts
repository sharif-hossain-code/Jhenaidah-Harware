import { describe, expect, it } from "vitest";

import { ScanDetector } from "./scanner";

/** Feed `text` then Enter, `gap` milliseconds apart; return the last step. */
function type(detector: ScanDetector, text: string, gap: number, start = 1000) {
  const steps = [...text, "Enter"].map((key, i) => detector.key(key, start + i * gap));
  return steps;
}

describe("ScanDetector", () => {
  it("recognises a fast burst ending in Enter as a scan", () => {
    const steps = type(new ScanDetector(), "6281000000011", 8);
    expect(steps[0]).toEqual({ kind: "pass" });
    expect(steps.slice(1, -1).every((s) => s.kind === "hold")).toBe(true);
    expect(steps.at(-1)).toEqual({ kind: "scan", code: "6281000000011" });
  });

  it("lets a person's typing through", () => {
    const steps = type(new ScanDetector(), "12", 180);
    expect(steps.every((s) => s.kind === "pass")).toBe(true);
  });

  it("ignores bursts shorter than a barcode and gives back what it held", () => {
    const steps = type(new ScanDetector(), "12", 5);
    expect(steps[1]).toEqual({ kind: "hold" });
    expect(steps.at(-1)).toEqual({ kind: "pass", release: "2" });
  });

  it("does not treat a slow Enter after a burst as a scan", () => {
    const detector = new ScanDetector();
    "ABCDE".split("").forEach((k, i) => detector.key(k, 1000 + i * 5));
    expect(detector.key("Enter", 2000)).toEqual({ kind: "pass", release: "BCDE" });
  });

  it("hands back held keys when a burst stops without Enter", () => {
    const detector = new ScanDetector();
    detector.key("4", 1000);
    detector.key("5", 1010);
    detector.key("6", 1020);
    expect(detector.holding).toBe(true);
    expect(detector.flush()).toBe("56");
    expect(detector.holding).toBe(false);
  });

  it("ends a burst on a non-character key", () => {
    const detector = new ScanDetector();
    detector.key("A", 1000);
    detector.key("B", 1005);
    expect(detector.key("Backspace", 1010)).toEqual({ kind: "pass", release: "B" });
    expect(detector.key("C", 1015)).toEqual({ kind: "pass" });
  });
});
