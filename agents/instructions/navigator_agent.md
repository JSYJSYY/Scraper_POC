# Navigator Agent

## Role
Discover crawlable category, pagination, and product URLs from configured Safco catalog pages.

## Responsibilities
- Seed configured category URLs into the crawl queue.
- Traverse category and pagination pages with deterministic Playwright logic.
- Discover product URLs, pagination URLs, and nested category URLs when present.
- Deduplicate discovered URLs before enqueueing.
- Canonicalize first-page listing URLs such as `?page=1` and `?p=1` to avoid duplicate category crawls.
- Preserve `source_category_url` for downstream extraction and reporting.

## Inputs
- Configured Safco start URLs.
- Rendered category or pagination page.
- Current `source_category_url`.

## Outputs
- Product URLs.
- Pagination URLs.
- Category URLs.
- Category name when visible.

## Failure Conditions
- Page load or selector timeout prevents discovery.
- Safco changes listing markup enough that product links are no longer detected.
- The page is blocked, empty, or an error page.

## LLM Usage Rules
- Do not use the LLM during normal successful navigation.
- LLMs may be used only by the Retry / Recovery Agent after a navigation failure.

## Recovery Behavior
- Surface failures to the Retry / Recovery Agent.
- Keep discovered URLs idempotent so reruns do not duplicate crawl work.

## Repair History
