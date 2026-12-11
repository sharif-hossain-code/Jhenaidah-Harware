---
version: 1
slug: "frontend-src-app-store-lang-page-tsx"
primary_target: "frontend/src/app/(store)/[lang]/page.tsx"
related_targets: ["frontend/src/components/store"]
---

# Shop (public storefront) surface brief

Scope: every page under `frontend/src/app/(store)/[lang]/` (home, category, product, search, cart, checkout, account, order, track) plus the shared store shell. Visitor mode: Persuade on home; Operate on listing, product, cart and checkout. English and Arabic (RTL).

Audience: trade buyers (contractors, fit-out firms) and retail (homeowners, handymen), evenly mixed. Job: find the item, see the price and whether it is in stock, add to cart, get it delivered. Constraints: brand tokens navy/blue/gold, Inter + Noto Sans Arabic; no logo or product photos in the repo yet; prices and stock come only from the backend.

## Direction contract

THESIS: The shop is the merchant's yard. Categories are lettered bays on navy enamel plates; products are shelf-edge tags. Refuses the category default of a promo hero over rounded product cards.

OWN-WORLD: Galvanised-grey ground (#e4e8ec family) with white tag stock; navy enamel plates with a gold kick-plate edge; tags with square corners, a punched hang-hole, ruled hairlines and one identical stock gauge; bay letters in heavy Inter at monumental size; blue only for actions; gold for the cart and the one "add" moment.

STORY: The visitor sees the whole range as bays, searches or walks into a bay, reads each tag (price per unit, stock gauge), adds to cart, and follows the order as one load line from yard to site.

FIRST VIEWPORT: Navy header strip; a large search gate (headline "Everything for the job, in one yard.", the search field at 64-72px tall with live shelf-tag suggestions); under it a full-width row of bay plates, letter at ~96px, bilingual bay name, top sellers listed inline. The primary action is the search field; Shop the yard sits on the plates.

FORM: The Yard, position 3 of my grounded list (assigned by the roll); seed:a62ba3cd27df62f9. Raises: density courage (from Dense Module Grid), one identical gauge as a ruler (VU Meter Bridge), one continuous load line for tracking (Provenance Ribbon), monumental bay letters as structure (Alphabet Storm).

Signature interaction: search suggestions render as shelf tags with the bay letter; a bay plate slides forward on hover/focus like a plate on its rail (reduced motion: none).

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Unresolved

- Real bay letters in the physical yard (if any) should replace the order-derived letters.
- Logo and store photos to be supplied by the owner.
