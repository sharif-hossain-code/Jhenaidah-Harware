/** Shown on every payroll screen: these are records, not statutory payroll (spec 1.1, 7.14). */
export function PayrollNotice({ text }: { text?: string }) {
  return (
    <div
      role="note"
      data-testid="payroll-notice"
      className="mb-4 rounded-md border border-gold/50 bg-gold/10 p-3 text-sm"
    >
      {text ??
        "Payroll records only. This is not statutory payroll and not a WPS salary file: Qatar-specific payroll rules have not been confirmed or validated."}
    </div>
  );
}
