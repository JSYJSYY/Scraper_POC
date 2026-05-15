# Frontier Dental Safco Catalog Scraper

Agent-based proof of concept for scraping and normalizing product catalog data from Safco Dental Supply.

## Target Scope

The prototype is configured for the two categories from the take-home prompt:

- Sutures & surgical products: `https://www.safcodental.com/catalog/sutures-surgical-products`
- Dental Exam Gloves: `https://www.safcodental.com/catalog/gloves`

The crawler is intentionally config-driven so additional categories can be added without code changes.

## Five-Agent Workflow

The scraper is organized into five agents: Navigator, Page Classifier, Extractor, Validator/Deduplicator, and Retry/Recovery. The normal path uses deterministic Python and Playwright logic for repeatability and auditability. LLMs are used selectively only where they add practical value: ambiguous page classification, extraction fallback for irregular layouts, reasoning over navigation failures, and script repair when selectors drift. In a successful run, the LLM is not used.

- `NavigatorAgent`: seeds category URLs, discovers product links and pagination links, deduplicates discovered URLs, and preserves `source_category_url`.
- `PageClassifierAgent`: classifies rendered pages as `category_page`, `product_page`, `unknown_page`, or `blocked_or_error_page` with structured confidence and signal metadata.
- `ExtractorAgent`: extracts product fields from rendered product pages using the existing deterministic selectors and cleanup logic.
- `ValidatorDeduplicatorAgent`: validates payloads with the existing Pydantic `Product` and `ProductVariant` models, normalizes through model validators, deduplicates by `product_url + sku`, and reports invalid records or quality warnings.
- `RetryRecoveryAgent`: captures failures and can optionally trigger a simple LLM-assisted repair flow.

| Agent | Normal behavior | LLM use |
| --- | --- | --- |
| Navigator Agent | Deterministic URL discovery and pagination | Optional only if navigation fails or category structure changes |
| Page Classifier Agent | Rule-based page type detection | Optional fallback if page type is ambiguous |
| Extractor Agent | Deterministic Playwright selectors | Optional fallback for irregular layouts or missing fields |
| Validator / Deduplicator Agent | Pydantic + rule-based cleaning | No LLM needed |
| Retry / Recovery Agent | Retry, logging, error capture | LLM selector/script repair only after failure |

SQLite is used for both durable crawl state and product storage. JSON and CSV are exports, not the primary checkpoint mechanism.

The markdown files in `agents/instructions/` document each agent's role, inputs, outputs, failure modes, LLM usage rules, and repair history. They are instruction and audit files only; the executable logic lives in `src/frontier_scraper/agents/`.

## Technical Stack

- Python 3.11+
- Playwright for rendered/dynamic pages
- Pydantic for product schema validation
- SQLite for checkpointing, retries, idempotent upserts, and local querying
- `argparse` CLI to avoid framework overhead
- `pytest` for focused model and agent tests

## Key Design Choices

- Deterministic scraping is the primary path because catalog extraction should be repeatable, testable, and auditable.
- LLMs are used only as fallback/recovery because stable product pages are better handled with selectors, schema validation, retries, and deterministic cleanup.
- SQLite is used for local durability, resumability, and idempotent upserts without adding infrastructure overhead for a 24-hour POC.
- Pydantic models enforce schema consistency and centralize cleanup logic before data is stored or exported.
- The five-agent structure separates navigation, classification, extraction, validation, and recovery so each responsibility can be tested and scaled independently.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

The checked-in config uses the local Google Chrome Playwright channel. If Chrome is not available, set `browser_channel` to `null` in `configs/safco.json` and run `python -m playwright install chromium`.

## Run

```bash
python -m frontier_scraper.cli --config configs/safco.json crawl
python -m frontier_scraper.cli --config configs/safco.json export --format all
```

To refresh fields that may change over time, such as price or availability, rerun the crawl with `--refresh`. This requeues already-stored product URLs and the configured seed category pages, then updates product rows through the same idempotent upsert path:

```bash
python -m frontier_scraper.cli --config configs/safco.json crawl --refresh
python -m frontier_scraper.cli --config configs/safco.json export --format all
```

The configured product limit can be overridden at crawl time:

```bash
python -m frontier_scraper.cli --config configs/safco.json crawl --max-products 4
python -m frontier_scraper.cli --config configs/safco.json crawl --all-products
```

`--max-products N` means N products per configured category. `--all-products` removes the per-category sample limit for that crawl.

If you want a fresh crawl that applies a smaller product limit to an existing local database, back up the current SQLite file first:

```bash
mv data/catalog.sqlite data/catalog.sqlite.backup
python -m frontier_scraper.cli --config configs/safco.json crawl --max-products 4
python -m frontier_scraper.cli --config configs/safco.json export --format all
```

After installation, the console script is also available:

```bash
frontier-scraper --config configs/safco.json crawl
frontier-scraper --config configs/safco.json export --format all
```

Outputs are written to:

- `data/catalog.sqlite`
- `data/output/sample_products.json`
- `data/output/sample_products.csv`

## Sample Output

A sample export is included under `data/output/`:

- `sample_products.json`
- `sample_products.csv`

The sample contains products from both required categories:

- Dental Exam Gloves
- Sutures & surgical products

The sample demonstrates product-level fields, variant-level SKUs/item numbers, manufacturer numbers, prices, availability, unit/pack sizes, specifications, image URLs, and related product names where visible.

## Output Schema

Each product record contains:

- `product_name`
- `brand`
- `sku`
- `category_hierarchy`
- `product_url`
- `price`
- `unit_pack_size`
- `availability`
- `description`
- `specifications`
- `image_urls`
- `alternative_products`
- `variants`
- `source_category_url`
- `scraped_at`

The product key is `product_url + sku`, which lets the scraper update records idempotently across repeated runs.

In CSV output, nested values are JSON-encoded strings:

- `category_hierarchy`: JSON array of category names
- `specifications`: JSON object of extracted attributes
- `image_urls`: JSON array of image URLs
- `alternative_products`: JSON array of related product names or URLs, depending on what the page exposes
- `variants`: JSON array of item-level rows with SKU/item number, manufacturer number, price, unit/pack size, and availability

For products with multiple purchasable variants, top-level `sku`, `price`, `unit_pack_size`, and `availability` represent the first/default or page-level visible value. Variant-specific values inside `variants` should be treated as the source of truth for item-level purchasing details.

Safco exposes most stock status at the item/variant row level. When visible, the scraper normalizes values such as `In stock`, `Backorder`, `Special order`, and mixed availability across variants. If a future page does not expose public stock text, `availability` is left `null`.

## Failure Handling

The `crawl_queue` table stores URL status, attempts, last error, and timestamps. Failed URLs are retried up to `max_retries` from config. Successful product writes are upserts, so re-running the crawler does not duplicate rows.

By default, completed URLs are not revisited. Use `crawl --refresh` when the stored sample should be checked again for changed page data. Existing product URLs are allowed through the per-category sample-size guard during refresh so their price and availability can be updated; newly discovered product URLs still respect the configured limit.

The Retry / Recovery Agent is a POC recovery mechanism. If an agent fails, it can capture the traceback, failed URL, current script, and page snippet, ask the LLM to generate a repaired script, rename the old script as a backup, replace it, rerun the failed agent when a simple rerun callback exists, and append a repair summary to the relevant instruction markdown file.

LLM repair is disabled by default. It runs only when all of these are set:

```bash
LLM_ENABLED=true
REPAIR_ENABLED=true
OPENAI_API_KEY=...
```

Optional model override:

```bash
OPENAI_MODEL=gpt-4.1-mini
```

In production, LLM-generated repairs should go through tests, CI/CD, and human review before deployment. Timestamped backup files, such as `extractor.py.old_20260514_183000`, allow rollback after a repair attempt.

## Production Scaling Path

This prototype can scale by replacing the local SQLite queue with Postgres plus a worker queue such as Redis, SQS, or Celery. The five agent boundaries already map to separable work units: category discovery, page classification, product page extraction, validation/deduplication, and retry/recovery.

For production hardening, I would add:

- Per-domain concurrency controls
- Stronger robots.txt and terms-of-use review
- Browser context pooling
- Proxy and block detection strategy if appropriate
- Content hashes to skip unchanged pages
- Separate raw HTML snapshots for audit/debugging
- Data quality dashboards for missing SKU/name/price and duplicate rates
- Alerting on extraction failures, product-count drops, and schema drift
- Dockerized scheduled jobs with secrets supplied through environment variables

## Data Quality Monitoring

For production, I would monitor both crawl health and catalog quality:

- Product count by category compared with historical baselines
- Percentage of products missing required fields such as `product_name`, `product_url`, `sku`, `price`, or `variants`
- Variant count changes per product
- Duplicate rate by `product_url + sku`
- Price and availability change rates between runs
- Extraction failure rate by agent and page type
- Number of products with empty `image_urls`, empty descriptions, or malformed specifications
- JSON/CSV serialization validation failures
- Sudden drops in discovered product URLs, which may indicate selector drift or blocking

The current POC supports some of this through structured run summaries, validation warnings, retry status, and SQLite crawl state.

## Verification

Run the core checks with:

```bash
pytest
python -m frontier_scraper.cli --config configs/safco.json crawl
python -m frontier_scraper.cli --config configs/safco.json export --format all
```

Output quality checks include:

- CSV JSON fields can be loaded with `json.loads`
- bad alternative product links: `0`
- bad unit/pack values: `[]`
- truncated descriptions ending in `...`: `[]`

## Current Limitations

- The selectors are intentionally generic and may need Safco-specific refinement after observing more page templates.
- LLM fallback and script repair are not enabled by default; the current successful path is deterministic.
- The prototype uses one browser page at a time to stay polite and easy to debug.
- SQLite is suitable for the take-home and local checkpointing, but Postgres or a managed queue would be better for full-site production runs.
