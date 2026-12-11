# Research synthesis: shop search, filtering and product display

**Method:** desk research. Published usability research (Baymard Institute's free articles), public commentary on leading hardware and trade sites, and platform guidance on B2B ordering, compared against our own shop.
**Participants:** none. No interviews, usability sessions or analytics data from our customers were used.
**Date:** December 2026.
**Sites and sources:** Home Depot, Grainger, Lowe's, B&H and McMaster-Carr (through Baymard's benchmark and published commentary); ACE UAE and Danube Home (public listing pages and third-party guides); Shopify, BigCommerce, Microsoft Dynamics 365 and Adobe B2B guidance.

## Executive summary

Leading hardware and trade sites win on finding, not on decoration. They:
- complete and correct the query as it is typed;
- let shoppers narrow the results with several filters at once, each showing a count;
- keep the applied filters visible;
- show the same facts on every product in a list.

Our shop already does several of these well:
- suggestions with prices and stock;
- full keyboard support;
- recent searches;
- Arabic-aware matching;
- filters kept in the URL.

The largest gaps, roughly in order of impact:
1. Search only matches the exact phrase. "cement portland" and "cemnt" both find nothing.
2. There is no price filter.
3. Brand allows only one choice.
4. Search results cannot be narrowed by category.
5. On phones the filters sit above the results instead of in a panel.
6. Applied filters are not shown as removable chips.

For trade buyers, "buy again" and quick order by SKU are the next lever. Both are recommended but not built here.

## Key themes

### Theme 1: autocomplete should guide the query, not just list products

**Prevalence:**
- 80% of sites offer autocomplete, but only 19% get every detail right.
- 58% don't copy the highlighted suggestion into the field.
- 69% give nothing useful for a misspelling.

**Summary:** Baymard's recommendations:
- keep the list short (about 10 rows on desktop, 4 to 8 on phones);
- separate "query in category" scope rows visually;
- bold the part the shopper has not typed yet;
- let the keyboard loop back to the field;
- dim the page behind the open panel on desktop.

Home Depot shows scope suggestions indented and in italics under the main suggestion.

**Evidence:**
- "only 19% get all the details right" (Baymard, Autocomplete design).
- 69% of mass-merchant sites fail on misspellings (Baymard, Mass-merchant best practices).

**Our state:**
- Done: arrow keys, Escape, looping, recent searches, category rows, product rows with price and stock, prefetch.
- Missing: scope rows ("cement in Cement"), typo tolerance.
- Different from the guidance: we bold the typed part rather than the completion, and we don't dim the page.
- Baymard advises against product thumbnails in the panel. We show them because the owner asked for them; we keep them and keep the list short.

**Implication:** add scope rows and "did you mean", bold the completion, and dim the page on desktop.

### Theme 2: filters must match what the list shows, allow several choices, and show counts

**Prevalence:**
- 38% of sites have no filter for some attribute shown in the list.
- 14% allow only one option per filter.
- 20% hide which filters are applied.
- 25% of desktop and 40% of mobile sites use unclear filter labels.

**Summary:** Baymard's recommendations:
- checkboxes, OR within a group, AND across groups;
- a count beside each option;
- applied filters shown as removable chips, with "Clear all";
- status filters such as "in stock";
- on phones, a full-screen or bottom panel with a sticky "Show N results" button.

Price is among the first filters shoppers expect.

**Our state:**
- We have a single-choice brand select with counts and an "in stock" toggle.
- Filters are kept in the URL.
- Missing: price filter, multiple brands, category filter on search results, chips, a phone filter panel.
- Our tiles show price, unit and stock, but there is no price filter.

**Implication:** multi-select brand, a price range, a category facet with counts on search, chips with "Clear all", and a phone filter panel.

### Theme 3: search must forgive the way people actually type

**Prevalence:** 56% of sites don't fully support common query types (Baymard, Search bar UI).

**Summary:** shoppers type words in any order, leave out words, misspell, or type a SKU or part number. Grainger's field says "Search by product name, brand, or part number."

**Our state:**
- The backend matches the whole query as one phrase (`icontains`), so "cement portland" finds nothing.
- Exact SKU and barcode do match.
- There is no correction for typos.

**Implication:**
- Match each word on its own, in any field.
- Rank name matches first.
- When nothing matches, correct to the closest known word and say so ("Showing results for cement").

This works on our catalogue size without new infrastructure.

### Theme 4: consistent, spec-led product display builds trust

**Prevalence:** 68% of mass-merchant sites show inconsistent attributes across list items.

**Summary:** McMaster-Carr is the benchmark for spec-heavy catalogues: curated specs, a table per size, and browsing by category ahead of brand. Baymard's home and hardware review finds these sites struggle most when shoppers narrow, compare or check fit.

**Our state:**
- Every tile shows the same facts: bay, name, price per unit, stock.
- Product pages have specifications.
- There is no comparison.

**Implication:** keep tiles consistent. Specification filters per category (size, gauge, finish) are the next step after this work and need structured specification data from the catalogue.

### Theme 5: returning trade buyers need speed

**Prevalence:** vendor sources say about 7 in 10 B2B buyers prefer to order online. Treat this as directional: the figure comes from Shopify.

**Summary:** the recurring patterns are:
- account pricing shown as soon as the buyer signs in;
- "order again" from history;
- saved lists;
- quick order by SKU with quantities.

**Our state:**
- Business pricing is shown after sign-in.
- Order history exists.
- There is no "buy again", no quick order and no saved lists.
- Recently viewed products are not remembered.

**Implication:** add "recently viewed" now, since it is cheap and works for everyone. Plan "buy again" and quick order by SKU as the next trade-buyer feature.

## Insights → opportunities

| Insight | Opportunity | Impact | Effort |
|---|---|---|---|
| Phrase-only matching finds nothing for word-order changes or typos | Match each word on its own; correct to the closest catalogue word when nothing matches | High | Med |
| No price filter, the filter shoppers expect first | Min and max price filter, priced on the server | High | Low |
| Brand allows one choice only | Brand checkboxes (OR) with counts | Med | Low |
| Search results can't be narrowed by category | Category facet with counts on search; "query in category" scope rows in suggestions | High | Med |
| Applied filters aren't visible as a set | Removable chips plus "Clear all" above the results | Med | Low |
| On phones the filters push results down | A "Filters (n)" button that opens a panel with "Show N products" | Med | Med |
| Suggestions bold the typed text | Bold the completion instead; dim the page on desktop | Low | Low |
| Nothing brings a returning visitor back to what they looked at | "Recently viewed" on the home page and product pages | Med | Low |
| Trade buyers re-order the same items | "Buy again" from order history; quick order by SKU | High | Med–High |
| Specs are not filterable | Specification filters per category | Med | High |
| Delivery shown as a fee, not a date | Estimated delivery date per zone | Med | Med |

## User segments identified

These are assumed from the product document and the shop's design, not measured.

| Segment | Characteristics | Needs | Size |
|---|---|---|---|
| Trade buyers (contractors, site supervisors) | Know the item or SKU; repeat orders; business pricing | Fast SKU and part-number search, buy again, quantities, delivery dates | Unknown: check order data |
| Homeowners and DIY | Know the job, not the product name; often on phones | Forgiving search, category browsing, price filter, stock clarity | Unknown |
| Arabic-first shoppers | Arabic queries, possibly mixed with English brand names | Arabic matching that ignores diacritics, right-to-left layout, same filters | Unknown |

## Recommendations

1. **High: forgiving search.** Match each word, rank name matches first, and correct typos when nothing matches (themes 1 and 3).
2. **High: filters shoppers expect.**
   - Price range, multiple brands, and a category facet on search.
   - Applied-filter chips and a phone filter panel (theme 2).
3. **Medium: autocomplete details.** Scope rows, "did you mean", bold the completion, dim the page (theme 1).
4. **Medium: recently viewed products** (theme 5).
5. **Next phase: trade speed.** "Buy again", quick order by SKU, saved lists, delivery dates (theme 5).
6. **Later: specification filters.** These need structured specification data per category (theme 4).

Items 1 to 4 are built in this change. Items 5 and 6 need owner approval as product scope.

## Questions for further research

- What do our customers actually search for, and how many searches find nothing? Search logging would answer this.
- What share of orders are trade versus retail, and on phone versus desktop?
- Which specifications decide a purchase in each category (size, gauge, grade, finish)?
- Do Arabic-first shoppers search in Arabic, in English brand names, or both?
- Would WhatsApp ordering or enquiry, common in Qatar, convert better than the web checkout for trade buyers?

## Methodology notes

- This is secondary research. Baymard's detailed guidelines are behind a paywall; we used their free articles and benchmark summaries.
- Some figures are old, such as the 2015 sorting article; where used, they are marked as directional.
- Vendor guidance from Shopify, BigCommerce, Microsoft and Adobe promotes the vendors' own features.
- We found little detail on GCC hardware sites.
- None of this is validated with our own shoppers. Search logging and a short usability round with three to five trade buyers and three to five homeowners would confirm or overturn the priorities.

## Sources

- Baymard: [Autocomplete design](https://baymard.com/blog/autocomplete-design), [Copy the suggestion to the search field](https://baymard.com/research-articles/copy-search-suggestion-to-search-field), [Search bar UI](https://baymard.com/blog/search-bar-ui), [Ecommerce filter UI](https://baymard.com/blog/ecommerce-filter-ui), [Filters for list item info](https://baymard.com/research-articles/have-filters-for-list-item-info), [Category-specific sorting](https://baymard.com/research-articles/category-specific-sorting), [Mass-merchant best practices](https://baymard.com/research-articles/mass-merchant-best-practices), [Product list benchmark](https://baymard.com/research-articles/ecommerce-product-lists-report-and-benchmark).
- Baymard benchmark pages: [Home Depot filtering](https://baymard.com/ecommerce-design-examples/filtering-options/27940-home-depot), [Grainger search results](https://baymard.com/ecommerce-design-examples/33-search-results-page/15408-grainger), [Grainger homepage review](https://baymard.com/homepage-and-category-usability/benchmark/site-reviews/112-grainger).
- McMaster-Carr commentary: [The relentless utility of McMaster-Carr's website](https://unmatchedstyle.com/?p=62373), [Hackaday guide](https://hackaday.com/2017/09/13/noobs-guide-to-mcmaster-carr).
- B2B ordering: [Shopify B2B best practices](https://www.shopify.com/enterprise/blog/b2b-ecommerce-best-practices), [Dynamics 365 quick bulk orders](https://learn.microsoft.com/en-us/dynamics365/commerce/b2b/quick-bulk-orders), [BigCommerce wholesale ecommerce](https://www.bigcommerce.com/articles/b2b-ecommerce/wholesale-ecommerce/).
- Gulf retailers: [ACE UAE hardware listing](https://www.aceuae.com/en/category/diy-tools/hardware?page=21), [Bayut guide to Dubai hardware stores](https://www.bayut.com/mybayut/hardware-stores-dubai/).
