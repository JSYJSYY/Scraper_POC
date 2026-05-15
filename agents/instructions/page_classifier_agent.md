# Page Classifier Agent

## Role
Classify rendered pages before routing them to navigation or extraction.

## Responsibilities
- Classify pages as `category_page`, `product_page`, `unknown_page`, or `blocked_or_error_page`.
- Prefer deterministic signals from URL patterns and rendered DOM content.
- Return a structured result with page type, confidence, reason, and detected signals.

## Inputs
- Rendered Playwright page.
- Current URL.

## Outputs
- `page_type`
- `confidence`
- `reason`
- `detected_signals`

## Failure Conditions
- Page evaluation fails.
- The page contains insufficient deterministic signals.
- The site serves a blocked, captcha, or error page.

## LLM Usage Rules
- Do not call the LLM when deterministic confidence is sufficient.
- Optional LLM fallback is allowed only when `LLM_ENABLED=true`, an API key is present, and confidence is low.
- Send cleaned page text or a small snippet, not full raw HTML.

## Recovery Behavior
- Return `unknown_page` for low-confidence pages when LLM fallback is unavailable.
- Surface exceptions to the Retry / Recovery Agent.

## Repair History

