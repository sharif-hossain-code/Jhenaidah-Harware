"use client";

import { forwardRef, useImperativeHandle, useRef, useState } from "react";

export type SignaturePadHandle = {
  /** The drawn signature as a PNG, or null when nothing was drawn. */
  toBlob: () => Promise<Blob | null>;
  clear: () => void;
};

/** A canvas the recipient signs on with a finger, pen or mouse. */
export const SignaturePad = forwardRef<SignaturePadHandle, { label: string; onChange?: (signed: boolean) => void }>(
  function SignaturePad({ label, onChange }, ref) {
    const canvas = useRef<HTMLCanvasElement>(null);
    const drawing = useRef(false);
    const [signed, setSigned] = useState(false);

    function point(e: React.PointerEvent<HTMLCanvasElement>) {
      const c = canvas.current!;
      const rect = c.getBoundingClientRect();
      return { x: ((e.clientX - rect.left) * c.width) / rect.width, y: ((e.clientY - rect.top) * c.height) / rect.height };
    }

    function mark(value: boolean) {
      setSigned(value);
      onChange?.(value);
    }

    useImperativeHandle(ref, () => ({
      toBlob: () =>
        new Promise((resolve) => {
          if (!signed || !canvas.current) return resolve(null);
          canvas.current.toBlob((b) => resolve(b), "image/png");
        }),
      clear: () => {
        const c = canvas.current;
        c?.getContext("2d")?.clearRect(0, 0, c.width, c.height);
        mark(false);
      },
    }));

    return (
      <div className="space-y-1">
        <canvas
          ref={canvas}
          width={600}
          height={200}
          role="img"
          aria-label={label}
          data-testid="signature-pad"
          className="h-40 w-full touch-none rounded-md border border-border bg-white"
          onPointerDown={(e) => {
            const ctx = canvas.current?.getContext("2d");
            if (!ctx) return;
            drawing.current = true;
            canvas.current!.setPointerCapture(e.pointerId);
            const p = point(e);
            ctx.lineWidth = 3;
            ctx.lineCap = "round";
            ctx.strokeStyle = "#0b2545";
            ctx.beginPath();
            ctx.moveTo(p.x, p.y);
          }}
          onPointerMove={(e) => {
            if (!drawing.current) return;
            const ctx = canvas.current?.getContext("2d");
            if (!ctx) return;
            const p = point(e);
            ctx.lineTo(p.x, p.y);
            ctx.stroke();
            if (!signed) mark(true);
          }}
          onPointerUp={() => {
            drawing.current = false;
          }}
          onPointerCancel={() => {
            drawing.current = false;
          }}
        />
        <p className="text-xs text-muted">{signed ? "Signed." : "Ask the recipient to sign in the box."}</p>
      </div>
    );
  },
);
