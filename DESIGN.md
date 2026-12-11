---
name: Jhenaidah Building Materials & Hardware
description: The merchant's yard, online. Lettered navy bays, shelf-edge tags, one stock gauge, bilingual English and Arabic.
colors:
  navy: "#173b57"
  plate: "#173b57"
  blue: "#246bce"
  gold: "#e5a52b"
  background: "#f4f6f8"
  foreground: "#252d36"
  surface: "#ffffff"
  muted: "#5b6672"
  success: "#1f7a4d"
  danger: "#b42318"
  border: "#dde3e9"
  yard: "#e4e8ec"
  rule: "#c3ccd5"
typography:
  display:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "3.75rem"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.025em"
  bay-letter:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "6rem"
    fontWeight: 800
    lineHeight: 1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 800
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.4
  price:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 800
    lineHeight: 1
    letterSpacing: "-0.025em"
    fontFeature: "tnum"
  body:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.43
  label:
    fontFamily: "Inter, Noto Sans Arabic, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.33
rounded:
  plate: "0px"
  tag-sm: "2px"
  tag-md: "3px"
  app-md: "6px"
  app-lg: "8px"
  pill: "9999px"
spacing:
  hair: "4px"
  sm: "8px"
  gutter: "12px"
  md: "16px"
  lg: "20px"
  section: "48px"
components:
  button-primary:
    backgroundColor: "{colors.blue}"
    textColor: "{colors.surface}"
    rounded: "{rounded.app-md}"
    padding: "8px 14px"
  button-primary-hover:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.surface}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.app-md}"
    padding: "8px 14px"
  button-secondary-hover:
    backgroundColor: "{colors.background}"
  button-ghost:
    textColor: "{colors.blue}"
    rounded: "{rounded.app-md}"
    padding: "8px 14px"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.surface}"
    rounded: "{rounded.app-md}"
    padding: "8px 14px"
  cart-button:
    backgroundColor: "{colors.gold}"
    textColor: "{colors.navy}"
    typography: "{typography.body}"
    padding: "0 16px"
    height: "40px"
  search-gate-input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.tag-md}"
    padding: "0 20px"
    height: "72px"
  search-gate-submit:
    backgroundColor: "{colors.blue}"
    textColor: "{colors.surface}"
    rounded: "{rounded.tag-md}"
    padding: "0 40px"
    height: "72px"
  search-gate-submit-hover:
    backgroundColor: "{colors.navy}"
  bay-plate:
    backgroundColor: "{colors.plate}"
    textColor: "{colors.surface}"
    typography: "{typography.bay-letter}"
    rounded: "{rounded.plate}"
    padding: "20px"
    height: "384px"
  listing-plate:
    backgroundColor: "{colors.plate}"
    textColor: "{colors.surface}"
    rounded: "{rounded.plate}"
    padding: "20px"
  bay-chip:
    backgroundColor: "{colors.plate}"
    textColor: "{colors.surface}"
    rounded: "{rounded.plate}"
    size: "28px"
  shelf-tag:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.plate}"
    padding: "16px 32px 16px 16px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.app-md}"
    padding: "8px 12px"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.app-lg}"
    padding: "20px"
  badge-neutral:
    backgroundColor: "{colors.background}"
    textColor: "{colors.muted}"
    rounded: "{rounded.pill}"
    padding: "2px 8px"
  erp-sidebar:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.surface}"
    width: "256px"
---

# Design System: Jhenaidah Building Materials & Hardware

## Overview

**Creative North Star: "The Merchant's Yard"**

The public shop is laid out like a building-materials yard you could walk. The ground is galvanised grey. Each top-level category is a lettered bay marked by a navy enamel plate with a gold kick-plate along its foot. Each product is a white shelf-edge tag with square corners, a ruled edge, a dashed rule above the price and the same three-bar stock gauge as every other tag. The order page draws the journey from yard to site as one continuous load line. The world is dense on purpose. Trade buyers and walk-in customers both need to see the whole range, the price per unit and whether it is in stock at a glance, and the yard holds more on one screen than rounded promo cards would.

The staff ERP and POS are the same system in its application register. They share the brand tokens (navy, blue, gold, the neutrals, Inter and Noto Sans Arabic, the 1px tag ring for depth), but not the yard scope. Their corners are gently rounded (6–8px), their ground is the cool off-white background, and their one piece of yard character is the navy sidebar with gold section labels and a gold marker on the active page. Both registers use colour by role: blue only for actions, gold for edges and for the cart, navy for structure and for money figures.

Everything is bilingual. The shop wrapper sets `lang` and `dir` per route, layout uses logical properties (start/end, inline/block), and Arabic text is never given negative letter-spacing. No logo and no store or product photography is in the repository yet. A product without a photo shows its bay letter on a navy plate in place of an image.

**Key Characteristics:**
- Galvanised-grey ground with white tag stock, inside the shop only (the `.yard` scope).
- Monumental bay letters (A, B, C…; I and O skipped) in heavy Inter as the main wayfinding.
- Square tag corners in the shop (2–3px); gently rounded corners in the ERP and POS (6–8px).
- Depth from a 1px ring plus a faint drop shadow, with a deeper lift only on hover or focus.
- One three-bar stock gauge, identical on every tag.
- Tabular figures for every price, count and quantity.
- Bilingual by construction: logical properties, per-wrapper `dir`, no Arabic tracking.

## Colors

A cool navy-and-steel palette with one saturated blue for action and one warm gold for edges and the cart.

### Primary
- **Enamel Navy** (`navy`, also exposed as `plate`): the structural colour. Bay plates, the listing header plate, bay chips, the shop header and footer, the ERP sidebar, money figures on tags, headings, and the travelled part of the load line. As text on white it carries prices and page titles.

### Secondary
- **Action Blue** (`blue`): actions only. Primary buttons, the search submit, text links ("View all products", "Clear filters"), the 2px focus outline, the text caret in the shop, the highlighted search suggestion (10% tint), and the hover colour of tag and product names. Buttons darken to navy on hover.

### Tertiary
- **Kick-plate Gold** (`gold`): edges and the cart. The 4px rule under the header and over the footer, the 6px kick-plate along the foot of each bay plate, the 4px rule under the listing plate, the ERP sidebar's brand rule, section labels and active-page marker, the cart button, the low-stock gauge bar, the current stop on the load line, and the text-selection tint (45%).

### Neutral
- **Galvanised Grey** (`yard`): the shop's ground, the empty part of an image frame and thumbnail, and the scrollbar track.
- **Steel Rule** (`rule`): the tag ring, dashed price rules, empty gauge bars, unfinished load-line stops and table header rules.
- **Tag Stock White** (`surface`): tags, panels, inputs, ERP cards and the ERP top bar.
- **Cool Off-white** (`background`): the page ground of the ERP and POS, row hover in tables, secondary-button hover.
- **Ink** (`foreground`): body text.
- **Slate** (`muted`): secondary text, units ("per Metre"), counts, placeholders (5.9:1 on white).
- **Hairline** (`border`): input strokes, dividers between rows and list items in the application register.
- **Ledger Green** (`success`) and **Signal Red** (`danger`): stock and status states only (in stock, out of stock, failed delivery, errors), as text or as a 10% tint behind text.

### Named Rules
**The Blue Acts Rule.** Blue appears only where something can be pressed, typed into or followed. A heading, an icon or a decorative block is never blue.

**The Gold Edge Rule.** Gold runs along edges (rules, kick-plates, markers) and fills exactly one control: the cart. Gold is never body text on white. Where a warning needs it, the text is navy on a 25% gold tint.

**The Navy Money Rule.** Prices on white are extra-bold navy with tabular figures. On a navy plate they turn semibold white.

## Typography

**Display Font:** Inter (with Noto Sans Arabic, then system sans)
**Body Font:** Inter (with Noto Sans Arabic, then system sans)

**Character:** One family at every size. Extra-bold (800) Inter carries the bay letters, the gate headline and prices. Regular and medium weights do the reading. Noto Sans Arabic loads lazily and takes over glyph by glyph through the shared font stack, so bilingual names sit side by side on one plate.

### Hierarchy
- **Display** (800, 36px rising to 60px from 640px, line-height 1.02, tracking -0.025em, balanced wrapping): the home search-gate headline only, in navy.
- **Bay letter** (800, 72px rising to 96px on bay plates and 60–72px on the listing plate, line-height 1, tracking -0.025em): the wayfinding letter. On thumbnails and photo fallbacks it drops to 20px (search) and 96px (product page). In bay chips it is 12–14px.
- **Headline** (800, 30px, line-height 1.25, tracking -0.025em): the product name on its page. Listing titles on the navy plate use 700 at 24–30px.
- **Title** (700, 20px): section headings ("The yard", "New in the store") in navy. Panel headings inside tags and cards are 600 at 14–16px.
- **Price** (800, 24px on tags, 18px in search suggestions, 30px on the product page, line-height 1, tabular figures, tracking -0.025em): every price on white. Top-seller prices on bay plates are the exception: 600, 12px, white.
- **Body** (400, 14px; 16px for the search bar and 18px for the gate lead, max-width about 42rem): all reading text, specs and order lines.
- **Label** (500–600, 12px): brand names, units, stock text, suggestion group headings, badges. The bay plate's product count is the one uppercase label (600, 12px, tracking 0.025em, white at 75%).

### Named Rules
**The Joined Script Rule.** Arabic letters join, so any negative tracking is reset to 0 under `:lang(ar)` inside the yard. Never tighten Arabic.

**The Tabular Rule.** Prices, counts, quantities and the cart count always use tabular figures so columns and totals line up.

**The Monumental Letter Rule.** The bay letter is the largest type on any screen that shows one, and it is always 800 weight on navy.

## Layout

The shop is a single centred column 72rem (1152px) wide with 16px side gutters. The header and footer run full width as navy bands. The home page stacks three sections 48px apart: the search gate, the yard (bay plates) and new arrivals.

- **Bay plates:** 2 columns on phones, 3 from 768px, 5 from 1280px, with 12px gutters. On phones an odd last plate spans both columns, so the row never ends with a gap. Plates are at least 176px tall, rising to 384px from 640px. Inline top sellers on plates show only from 640px.
- **Shelf tags:** 2 columns on phones, 3 from 640px, 4 from 1024px, with 12px gutters. Tags stretch to equal height, and the price block is pushed to the bottom.
- **Listings:** the navy listing plate, then sub-category chips (40px tall), then a 13rem filter panel beside the grid from 768px (stacked above it below that).
- **Product page:** two equal columns from 768px (image or letter plate, then price and add-to-cart tag), with description and specs below as tags.
- **Order page:** the load line runs vertically on phones and horizontally from 640px. The detail grid adds a 20rem side column from 1024px.
- **Header:** brand left, search in the middle, language, account and cart on the right. On phones the search wraps to its own full-width row. The home page hides the header search because the gate replaces it.
- **ERP and POS:** a 256px navy sidebar, sticky at full viewport height from 768px and collapsible behind a toggle below it. Content has a white top bar and 16–32px padding on the cool off-white ground.

**Loading keeps the layout.** While data loads, placeholders hold the final geometry so nothing below jumps. Bay plates are faded plates (navy at 15% with a gold kick-plate at 40%) at full plate height. The new-arrivals grid shows blank tags at 60% opacity (192px tall, 176px from 640px). The footer reserves a 44px block where the contact details will appear.

Spacing follows a 4px base. Inside tags it is 16px, inside plates and panels 20px, between grid items 12px and between home sections 48px.

## Elevation & Depth

Depth is drawn with a ring, not a cloud. A resting tag has a 1px steel-rule ring and a 1–2px navy shadow at 6% opacity, which reads as card stock lying on the yard floor. Shadows deepen only in response to pointing or focus. Bay plates have no resting shadow at all: they are flat enamel until they ride forward.

### Shadow Vocabulary
- **Tag** (`box-shadow: 0 0 0 1px #c3ccd5, 0 1px 2px rgb(23 59 87 / 0.06)`): every resting tag, panel, sub-category chip, ERP card and thumbnail frame.
- **Lift** (`box-shadow: 0 0 0 1px #9fb0c0, 0 10px 24px -8px rgb(23 59 87 / 0.28)`): a tag or chip under the pointer. The ring darkens and a soft shadow appears.
- **Plate forward** (`box-shadow: 0 18px 30px -14px rgb(23 59 87 / 0.55)`, with `translateY(-6px)`): a bay plate on hover or keyboard focus.
- **Suggestions** (`box-shadow: 0 0 0 1px #9fb0c0, 0 24px 48px -16px rgb(23 59 87 / 0.45)`): the search-suggestion panel, the highest surface in the shop.

### Named Rules
**The Ring Before Shadow Rule.** Every raised surface starts with a 1px ring. A soft shadow is added only for hover, focus or a floating panel, never at rest.

**The Rail Rule.** Bay plates move only along their rail: 6px up, 320ms, `cubic-bezier(0.16, 1, 0.3, 1)`. Under `prefers-reduced-motion` they do not move at all.

## Shapes

The two registers have two corner languages, set by scope rather than by component.

- **In the shop (`.yard`):** Tailwind's radius scale is overridden so that small and large radii come out at 2px and medium and extra-large at 3px. Rounded utilities on inputs, buttons and panels therefore render as nearly square tag corners. Bay plates, the listing plate, bay chips, shelf tags, gauge bars and load-line stops have no radius at all.
- **In the ERP and POS:** the default scale applies. Controls are 6px and cards 8px, gently rounded.
- **Pills:** status badges are fully rounded in both registers.

Recurring geometry: the gold kick-plate is a solid 6px bottom border on plates and a 4px rule on bands. A tag's edge is the 1px steel-rule ring, never a border line. The stock gauge is three 6×10px bars with 2px gaps. Load-line stops are 24px squares joined by a 3px line, solid navy where travelled and dashed rule where not.

## Components

### Buttons
Plain and firm, filled for the main action.
- **Shape:** 6px in the ERP and POS (3px inside the shop).
- **Primary:** Action Blue fill, white 14px medium text, 8px × 14px padding. Hover goes to navy. Pressing scales to 0.97 over 150ms in the application register. Disabled is 60% opacity with a not-allowed cursor.
- **Secondary:** white with a hairline border and ink text. Hover goes to the off-white background.
- **Ghost:** blue text, 10% blue tint on hover.
- **Danger:** Signal Red fill with white text, used only to confirm a destructive step.
- **Add to cart (shop):** the primary style at full width with 10px vertical padding and 600 weight. It stays disabled while stock is out or the quantity is invalid.
- **Focus:** every control gets a 2px Action Blue outline 2px out.

### Cart Button
The one gold control. 40px tall, gold fill, bold navy text, and the item count in a small navy box with white tabular figures. It sits at the end of the header in both languages.

### Search Gate and Search Bar
- **Gate (home):** a 64px field (72px from 640px) with a 3px navy border, white fill, 20–24px text and a muted placeholder. On focus it gets a heavier 3px blue outline set 4px out. It sits beside a blue submit button of the same height (bold 18–20px, navy on hover).
- **Bar (header):** a borderless 44px white field with a blue submit, inside the navy header.
- **Suggestions:** a combobox listbox under the field, ringed and shadowed (see Elevation), with a 3px navy frame on its sides and bottom when it hangs from the gate. Groups are recent searches (clock icon, with "clear"), categories (bay chip, name and count) and products (48px thumbnail or bay-letter fallback on grey, highlighted name, then the price in 18px extra-bold navy tabular figures over the same stock gauge as the tags). A final "search for…" row is blue. The active option gets a 10% blue tint. Rows are at least 44px tall, and product rows at least 64px.

### Bay Plate (signature)
A navy enamel plate with a 6px gold kick-plate along its foot. It holds the bay letter, the category name in the page language (bold 18px), the name in the other language (14px, white at 75%, with its own `lang`), up to three top sellers below a white-at-20% hairline (from 640px), each a name with its price stacked underneath in semibold white, and the product count at the foot. On hover or focus it rides forward on its rail (see Elevation). Its focus outline sits 4px out.

### Listing Plate
The same enamel used as a page header for a category or search. It shows the bay letter at 60–72px, the title, the product count, and the sort select on a white 3px-cornered field. Instead of a kick-plate it has a 4px gold rule under it.

### Shelf Tag (signature)
A product as a white tag: white stock with a ruled edge (the 1px tag ring) and 16px padding (32px at the inline end). From top to bottom: an optional 4:3 photo framed in grey above a rule line, then the bay chip, the brand (12px muted) and the name (14px semibold, blue on hover), then a dashed steel rule, then the price (24px, 800, navy, with "from" when variants differ), the unit line ("per Metre") and the stock gauge. Hover swaps the ring for the lift shadow over 300ms. The same tag stock frames the product page's price panel, description, specs, empty states and the load line.

### Stock Gauge (signature)
Three bars, the same on every tag and in every product suggestion. In stock fills all three in green with green text. Low stock fills one in gold with navy text. Out of stock leaves all three in steel rule with red text. The gauge is decorative (`aria-hidden`), and the text label carries the meaning.

### Bay Chip
A navy square (28px minimum, widening for two-letter bays) with the bay letter in extra-bold white. It goes before product names on tags and in search suggestions. Its photo fallback on the product page is a navy square, 40% of the frame, with a 6px gold kick-plate and a 96px letter.

### Load Line
The order's journey as one line of stops: placed, paid, prepared, on the way and delivered (or placed, paid, ready and collected for pickup). Done stops are navy squares with a white check. The current stop is gold with a 4px gold halo. A problem stop is red with a red halo. Stops still to come are white squares outlined in steel rule. A cancelled or expired order stops the line and says so in red.

### Chips (sub-categories)
40px white chips with the tag ring, a 14px medium name and a muted tabular count. Hover turns the text blue and adds the lift shadow.

### Inputs / Fields
- **Style:** white fill, 1px hairline border, 6px corners (3px in the shop), 8px × 12px padding, 14px text, placeholder in slate.
- **Focus:** the global 2px blue outline.
- **Error:** the border turns red through `aria-invalid`. The error text sits below in 14px red with `role="alert"` and is tied to the field with `aria-describedby`. Hints are 12px slate.

### Cards and Panels (application register)
White, 8px corners, 20px padding, the tag ring and no border. The title row is 16px semibold with actions at the end. Tables bleed to the card edges with 20px cell padding, a 2px steel-rule header line with 12px semibold slate headings, hairline row dividers, row hover in off-white, and tabular figures throughout.

### Badges
Fully rounded, 12px medium, with 2px × 8px padding, as a tinted fill behind same-hue text: neutral (slate on off-white), success (green on a 10% green tint), danger (red on 10% red), info (blue, or navy in the shop, on 10% blue) and warning (navy on a 25% gold tint). Order, payment and fulfilment status are always separate badges.

### Navigation
- **Shop header:** a navy band with a 4px gold rule beneath it. The store name is extra-bold white. Language, account and cart links are 40px tall, with a 10% white wash on hover. The language link carries the target `lang` and `hreflang`. A skip link appears on focus.
- **Shop footer:** a navy band with a 4px gold rule above it and three columns from 640px. Links are white or white at 75% and turn gold and underlined on hover.
- **ERP sidebar:** navy, 256px wide, headed by the product name over a 4px gold rule. A translucent filter field gets a gold border on focus. Group titles are 12px semibold gold. Items are 14px, white at 80%, with a 10% white wash on hover. The active page has a 15% white fill, semibold white text and a 4px rounded gold marker on its start edge.

## Do's and Don'ts

### Do:
- **Do** scope the yard to the public shop: the grey ground and square tag corners belong inside `.yard` only.
- **Do** give every product the shelf-tag anatomy: bay chip, name, dashed rule, navy price per unit, unit line, and the three-bar stock gauge with its text label.
- **Do** use the bay letter on a navy plate wherever a product has no photo.
- **Do** keep blue for actions and the focus ring, and darken blue buttons to navy on hover.
- **Do** put gold on edges (4px band rules, 6px kick-plates) and on the cart, and use navy text on a 25% gold tint when a warning needs gold.
- **Do** set prices and counts in tabular figures, extra-bold navy on white and gold on navy.
- **Do** use logical properties (start/end, inline/block) so every layout and marker mirrors in Arabic.
- **Do** give every loading state the final geometry (faded plates, blank tags, reserved blocks) so nothing jumps when data arrives.
- **Do** honour `prefers-reduced-motion`: bay plates stop moving entirely.

### Don't:
- **Don't** use rounded cards in the shop. Inside the yard, corners are 2–3px at most, and plates, tags and chips are square.
- **Don't** apply negative letter-spacing to Arabic text.
- **Don't** set gold text on white or on the grey ground. It fails contrast.
- **Don't** use blue for headings, icons or decoration.
- **Don't** add a different stock indicator. There is one gauge, identical on every tag.
- **Don't** invent a logo, store photos or product photography, or use stock imagery as the company's own products. None has been supplied.
- **Don't** carry the yard scope (grey ground, square corners) into the ERP or POS. They keep the 6–8px application register.
- **Don't** lean on drop shadows for structure. Start with the 1px ring and save soft shadows for hover, focus and floating panels.
