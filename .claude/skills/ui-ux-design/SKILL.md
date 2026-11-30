---
name: ui-ux-design
description: Design or build UI for the Jhenaidah ERP, POS or storefront in the Next.js frontend. Use when creating or changing pages, components, forms, tables or layouts, choosing colors or spacing, handling loading/empty/error states, or checking accessibility and Arabic RTL.
---

# UI/UX design for Jhenaidah

Source of truth: product document section 10, brand tokens in `frontend/src/app/globals.css`, and `docs/design/DESIGN_SYSTEM.md` once it exists. Read `frontend/AGENTS.md` before writing Next.js code: this is Next.js 16 with Cache Components, and its APIs differ from older versions.

## 1. Know which experience you are designing

| Experience | Users | Priorities |
|---|---|---|
| ERP admin | Managers, accountants, inventory, procurement | Dense but scannable tables, filters, forms, approvals. Desktop first, usable on tablet. |
| POS | Cashiers | Touch targets at least 48×48 px, minimal navigation, barcode → cart → payment in as few taps as possible, keyboard and scanner friendly, works on a fixed-size till screen. |
| Storefront | Customers (often on phones) | Mobile first, clear prices in QAR, obvious stock state, short checkout. |

Pick the experience first; the same component (a product row, a price) can look different in each.

## 2. Use the tokens, never ad hoc values

- Colors: Tailwind classes backed by tokens: `bg-navy`, `text-blue`, `bg-gold`, `bg-background`, `text-foreground`, `bg-surface`, `text-muted`, `text-success`, `text-danger`. No hex values or arbitrary Tailwind colors (`bg-[#...]`, `bg-red-500`) in components.
- If a token is missing (warning, info, border), add it to `globals.css` under `:root` and `@theme inline`, and note it in the design-system doc. Do not inline it.
- Gold is an accent (highlights, badges, primary call to action on navy). Do not put body text on gold or gold text on white: contrast fails.
- Spacing: Tailwind's 4 px scale only. Prefer `gap-*` over margins between siblings.
- Use logical properties so RTL works without rewrites: `ms-*`/`me-*`, `ps-*`/`pe-*`, `start-*`/`end-*`, `text-start`. Avoid `ml-`, `mr-`, `pl-`, `pr-`, `left-`, `right-`, `text-left`.

## 3. Every data view has four states

Design and implement all of them, not only the happy path:

1. **Loading**: skeleton matching the final layout (use `<Suspense>` boundaries in server components).
2. **Empty**: say what is missing and offer the next action ("No suppliers yet. Add supplier").
3. **Error**: plain-language message, a retry where it makes sense, and the API `request_id` in small text so support can trace it.
4. **Forbidden**: the user lacks permission. Hide actions the user cannot perform, but the backend still enforces it; the UI never decides access.

## 4. Forms

- Every input has a visible `<label>`; placeholder text is not a label.
- Validate on submit and on blur, not on every keystroke. Show the error under the field, link it with `aria-describedby`, and focus the first invalid field.
- Map API errors (`{"error": {"code", "message", "details"}}`) back to fields from `details`; show `message` at the top for non-field errors.
- Money and quantities: send strings, not JS floats. Display with `Intl.NumberFormat` (`currency: "QAR"`) and the unit of measure next to quantities.
- Dates display as `DD/MM/YYYY` in `Asia/Qatar`; the API sends UTC.
- Destructive or irreversible actions (post, approve, refund, void) need a confirmation dialog that names the object and amount.
- Disable the submit button while a request is in flight to prevent double posts.

## 5. Tables (ERP)

- Right-align numbers (`text-end tabular-nums`), left-align text.
- Sticky header, visible sort state, filters above the table, pagination from the API (`/api/v1/` endpoints paginate).
- Row actions in a final column or an overflow menu; bulk actions only when the backend supports them.
- On narrow screens, collapse to cards rather than horizontal scroll where practical.

## 6. Accessibility baseline (WCAG 2.1 AA)

- Text contrast ≥ 4.5:1 (≥ 3:1 for large text and UI borders). Check navy/blue/gold combinations.
- Everything works by keyboard; the global `:focus-visible` ring in `globals.css` must not be removed.
- Use semantic elements (`button`, `nav`, `main`, `table`, `th scope`), and `aria-labelledby` on sections, as in `components/status/service-status.tsx`.
- Do not convey status by color alone: pair it with text or an icon (see the `Pill` component).
- Icons that carry meaning need an accessible name; decorative ones get `aria-hidden="true"`.

## 7. Arabic and RTL

- English uses Inter, Arabic uses Noto Sans Arabic (both loaded in `app/layout.tsx`).
- Set `lang` and `dir` on `<html>` from the active locale. Mirror layouts with logical properties; do not mirror numbers, product codes, phone numbers or barcodes.
- Test any new layout in both directions before calling it done (product document scenario 14).

## 8. Before you finish

- [ ] Correct experience priorities applied (ERP / POS / storefront)
- [ ] Only design tokens and logical spacing properties used
- [ ] Loading, empty, error and forbidden states exist
- [ ] Keyboard, focus, labels and contrast checked
- [ ] Works at 375 px wide and on desktop; RTL checked
- [ ] Component tests (Vitest + Testing Library) cover states and interactions
- [ ] `make frontend-check` passes
