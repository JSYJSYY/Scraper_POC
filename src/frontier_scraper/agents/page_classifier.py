from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from playwright.async_api import Page

from frontier_scraper.llm_client import classify_page_with_llm, llm_enabled

PageType = Literal["category_page", "product_page", "unknown_page", "blocked_or_error_page"]


@dataclass(frozen=True)
class ClassificationResult:
    page_type: PageType
    confidence: float
    reason: str
    detected_signals: list[str]

    def model_dump(self) -> dict[str, Any]:
        return {
            "page_type": self.page_type,
            "confidence": self.confidence,
            "reason": self.reason,
            "detected_signals": self.detected_signals,
        }


class PageClassifierAgent:
    """Deterministically classify rendered Safco pages before extraction."""

    async def classify(self, page: Page, url: str) -> dict[str, Any]:
        signals = await self._collect_signals(page)
        result = self.classify_signals(url, signals)
        if result.confidence >= 0.6 or not llm_enabled():
            return result.model_dump()

        llm_result = classify_page_with_llm(url=url, page_text=signals.get("page_text", ""))
        page_type = llm_result.get("page_type")
        if page_type in {"category_page", "product_page", "unknown_page", "blocked_or_error_page"}:
            return ClassificationResult(
                page_type=page_type,
                confidence=float(llm_result.get("confidence", 0.55)),
                reason=f"LLM fallback: {llm_result.get('reason', 'ambiguous deterministic signals')}",
                detected_signals=[*result.detected_signals, "llm_fallback"],
            ).model_dump()
        return result.model_dump()

    def classify_signals(self, url: str, signals: dict[str, Any]) -> ClassificationResult:
        detected = self._detected_signal_names(url, signals)

        if signals.get("blocked_or_error_text"):
            return ClassificationResult(
                page_type="blocked_or_error_page",
                confidence=0.95,
                reason="Blocked or error text was found in the rendered page.",
                detected_signals=detected,
            )

        product_score = 0.0
        if "/product/" in url:
            product_score += 0.35
        if signals.get("has_product_title"):
            product_score += 0.25
        if signals.get("has_price"):
            product_score += 0.2
        if signals.get("has_sku_text"):
            product_score += 0.15
        if signals.get("grouped_item_rows", 0) > 0:
            product_score += 0.2

        category_score = 0.0
        if "/catalog/" in url:
            category_score += 0.35
        if signals.get("has_listing_grid"):
            category_score += 0.35
        if signals.get("product_link_count", 0) >= 4:
            category_score += 0.25
        if signals.get("pagination_link_count", 0) > 0:
            category_score += 0.1

        if product_score >= category_score and product_score >= 0.5:
            return ClassificationResult(
                page_type="product_page",
                confidence=min(product_score, 0.98),
                reason="Product URL/content signals were strongest.",
                detected_signals=detected,
            )
        if category_score >= 0.45:
            return ClassificationResult(
                page_type="category_page",
                confidence=min(category_score, 0.98),
                reason="Catalog URL/listing signals were strongest.",
                detected_signals=detected,
            )
        return ClassificationResult(
            page_type="unknown_page",
            confidence=max(product_score, category_score, 0.0),
            reason="Deterministic signals did not identify a category or product page.",
            detected_signals=detected,
        )

    async def _collect_signals(self, page: Page) -> dict[str, Any]:
        return await page.evaluate(
            """
            () => {
              const clean = value => (value || '').replace(/\\s+/g, ' ').trim();
              const bodyText = clean(document.body?.innerText || '');
              const hasProductTitle = !!document.querySelector('h1, .page-title, [itemprop="name"]');
              const hasPrice = !!document.querySelector('.price, [data-price-amount], .price-box');
              const hasSkuText = /\\b(SKU|Item\\s*#|Item Number|Product Code|Mfr\\s*#)\\b/i.test(bodyText);
              const groupedItemRows = document.querySelectorAll('.grouped-items, #pdp-grouped tbody tr').length;
              const hasListingGrid = !!document.querySelector(
                '.product-items, .product-item, li.product, .ais-Hits-list, .ais-Hits-item, [class*="product-item"]'
              );
              const productLinkCount = Array.from(document.querySelectorAll('a[href]'))
                .filter(a => /\\/product\\//i.test(a.href) || /product-item|product-name|item product/i.test(String(a.className || '')))
                .length;
              const paginationLinkCount = Array.from(document.querySelectorAll('a[href]'))
                .filter(a => /[?&](p|page)=/i.test(a.href) || /next|pagination|pages/i.test(`${a.textContent || ''} ${a.className || ''}`))
                .length;
              const blockedOrErrorText = /(access denied|captcha|robot check|too many requests|temporarily unavailable|403 forbidden|404 not found|service unavailable)/i.test(bodyText);
              return {
                has_product_title: hasProductTitle,
                has_price: hasPrice,
                has_sku_text: hasSkuText,
                grouped_item_rows: groupedItemRows,
                has_listing_grid: hasListingGrid,
                product_link_count: productLinkCount,
                pagination_link_count: paginationLinkCount,
                blocked_or_error_text: blockedOrErrorText,
                page_text: bodyText.slice(0, 4000)
              };
            }
            """
        )

    def _detected_signal_names(self, url: str, signals: dict[str, Any]) -> list[str]:
        detected: list[str] = []
        if "/catalog/" in url:
            detected.append("url_contains_catalog")
        if "/product/" in url:
            detected.append("url_contains_product")
        for key in [
            "has_product_title",
            "has_price",
            "has_sku_text",
            "has_listing_grid",
            "blocked_or_error_text",
        ]:
            if signals.get(key):
                detected.append(key)
        if signals.get("grouped_item_rows", 0) > 0:
            detected.append("grouped_item_rows")
        if signals.get("product_link_count", 0) > 0:
            detected.append("product_links")
        if signals.get("pagination_link_count", 0) > 0:
            detected.append("pagination_links")
        return detected

