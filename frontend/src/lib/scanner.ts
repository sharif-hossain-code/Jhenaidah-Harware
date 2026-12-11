/**
 * Tells a USB keyboard-wedge barcode scanner apart from a person typing.
 *
 * A scanner "types" the whole code in a fast burst and ends it with Enter. A person
 * types slower and in short runs. The till uses this to catch a scan that lands in
 * the wrong field (a quantity, a discount, the customer search) and treat it as a
 * scan instead of a value: without it, scanning while the quantity field has focus
 * turned a quantity of 1 into 6291.
 */

/** Longest gap between two keys of one scanner burst, in milliseconds. */
export const SCAN_GAP_MS = 50;

/** Shortest code treated as a scan; shorter bursts are left alone. */
export const SCAN_MIN_LENGTH = 4;

export type ScanStep =
  /**
   * Let the key through: it may be a person typing. `release` holds keys swallowed
   * earlier in a burst that turned out not to be a scan; put them back first.
   */
  | { kind: "pass"; release?: string }
  /** Swallow the key: it is part of a fast burst. */
  | { kind: "hold" }
  /** The burst ended in Enter: this is a scan of `code`. */
  | { kind: "scan"; code: string };

/**
 * Feed it every key that reaches a field that should not receive scans.
 *
 * The first key of a burst always passes (nothing tells it apart yet), so a scan
 * leaves one stray character in the field; the caller restores the field's value
 * from before that key when the scan completes. If a burst stops without Enter,
 * `flush()` returns the keys that were held so the caller can put them back.
 */
export class ScanDetector {
  private buffer = "";
  private last = -Infinity;

  constructor(
    private readonly gapMs = SCAN_GAP_MS,
    private readonly minLength = SCAN_MIN_LENGTH,
  ) {}

  /** `key` is a KeyboardEvent.key; `time` its timeStamp in milliseconds. */
  key(key: string, time: number): ScanStep {
    const fast = this.buffer !== "" && time - this.last <= this.gapMs;
    if (key === "Enter") {
      const code = this.buffer;
      if (fast && code.length >= this.minLength) {
        this.reset();
        return { kind: "scan", code };
      }
      return this.release();
    }
    if (key.length !== 1) {
      // Arrows, Backspace, Tab and the like end any burst.
      return this.release();
    }
    this.last = time;
    if (fast) {
      this.buffer += key;
      return { kind: "hold" };
    }
    this.buffer = key;
    return { kind: "pass" };
  }

  /** True while a burst has held keys back. */
  get holding(): boolean {
    return this.buffer.length > 1;
  }

  /** End a burst that never reached Enter; returns the keys that were held back. */
  flush(): string {
    const held = this.buffer.slice(1);
    this.reset();
    return held;
  }

  private release(): ScanStep {
    const held = this.flush();
    return held ? { kind: "pass", release: held } : { kind: "pass" };
  }

  reset(): void {
    this.buffer = "";
    this.last = -Infinity;
  }
}
