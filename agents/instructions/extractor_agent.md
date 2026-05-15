# Extractor Agent

## Role
Extract normalized product payloads from rendered Safco product pages.

## Responsibilities
- Preserve the existing deterministic extraction path.
- Extract product name, brand, SKU, category hierarchy, URL, price, unit/pack size, availability, description, specifications, images, alternatives, variants, source category, and scrape timestamp.
- Surface missing critical fields and extraction exceptions to recovery.
- Avoid truncating descriptions with `...`.

## Inputs
- Rendered product page.
- `source_category_url`.

## Outputs
- Pydantic `Product` model.

## Failure Conditions
- Product content never loads.
- Required fields are missing.
- Product model validation fails.
- Selector drift causes JavaScript extraction errors.

## LLM Usage Rules
- Do not call the LLM during normal successful extraction.
- Optional fallback extraction may be used when `OPENAI_API_KEY` is present, deterministic extraction fails, and `LLM_DISABLED` is not set.
- Send cleaned page text or a small snippet, not full raw HTML.

## Recovery Behavior
- Raise extraction failures so the Retry / Recovery Agent can capture traceback, script content, and page snippet.

## Repair History
