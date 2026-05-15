from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from playwright.async_api import Page

from frontier_scraper.config import ScraperConfig
from frontier_scraper.storage.sqlite import CatalogStore


@dataclass(frozen=True)
class DiscoveredLinks:
    product_urls: list[str]
    pagination_urls: list[str]
    category_urls: list[str]
    category_name: str | None


class NavigatorAgent:
    def __init__(self, config: ScraperConfig, store: CatalogStore) -> None:
        self.config = config
        self.store = store
        self.base_host = urlparse(config.base_url_str).netloc

    def seed(self) -> None:
        for url in self.config.start_url_strings:
            self.store.enqueue(url, "category", source_category_url=url, category_name=self._category_name_from_url(url))

    async def discover(self, page: Page, category_url: str) -> DiscoveredLinks:
        await self._wait_for_catalog_content(page)
        raw = await page.evaluate(
            """
            () => {
              const abs = href => new URL(href, location.href).toString();
              const anchors = Array.from(document.querySelectorAll('a[href]')).map(a => ({
                href: abs(a.getAttribute('href')),
                text: (a.textContent || '').trim(),
                cls: String(a.className || ''),
                containerCls: String(a.closest('.product-item, li.product, .ais-Hits-item, .product-item-info, [class*="product-item"]')?.className || ''),
                rel: a.getAttribute('rel') || '',
                aria: a.getAttribute('aria-label') || ''
              }));
              const title = document.querySelector('h1, .page-title')?.textContent?.trim() || document.title;
              return { anchors, title };
            }
            """
        )
        product_urls: set[str] = set()
        pagination_urls: set[str] = set()
        category_urls: set[str] = set()
        for anchor in raw["anchors"]:
            href = self._normalize_url(anchor["href"])
            if not href or not self._same_site(href):
                continue
            label = " ".join(
                [
                    anchor.get("text", ""),
                    anchor.get("cls", ""),
                    anchor.get("containerCls", ""),
                    anchor.get("rel", ""),
                    anchor.get("aria", ""),
                ]
            )
            if self._looks_like_product_url(href, label):
                product_urls.add(href)
            elif self._looks_like_pagination_url(href, label):
                pagination_urls.add(href)
            elif self._looks_like_category_url(href):
                category_urls.add(href)
        return DiscoveredLinks(
            product_urls=sorted(product_urls),
            pagination_urls=sorted(pagination_urls),
            category_urls=sorted(category_urls),
            category_name=" ".join(raw["title"].split()) if raw["title"] else self._category_name_from_url(category_url),
        )

    def enqueue_discovered(self, links: DiscoveredLinks, source_category_url: str) -> tuple[int, int]:
        added_products = 0
        added_pages = 0
        for url in links.pagination_urls:
            if self.store.enqueue(url, "category", source_category_url=source_category_url, category_name=links.category_name):
                added_pages += 1
        for url in links.product_urls:
            if self.store.enqueue(url, "product", source_category_url=source_category_url, category_name=links.category_name):
                added_products += 1
        return added_products, added_pages

    async def _wait_for_catalog_content(self, page: Page) -> None:
        try:
            await page.wait_for_load_state("networkidle", timeout=self.config.timeout_ms)
        except Exception:
            pass
        for selector in [
            ".product-item",
            ".product-items",
            "[data-product-id]",
            "a[href*='product']",
            ".items.pages",
        ]:
            try:
                await page.wait_for_selector(selector, timeout=5000)
                break
            except Exception:
                continue

    def _normalize_url(self, href: str) -> str | None:
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            return None
        parsed = urlparse(href)
        query_pairs = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if not (key in {"p", "page"} and value == "1")
        ]
        clean = urlunparse(parsed._replace(query=urlencode(query_pairs, doseq=True), fragment=""))
        return clean.rstrip("/")

    def _same_site(self, href: str) -> bool:
        return urlparse(href).netloc == self.base_host

    def _looks_like_product_url(self, href: str, label: str) -> bool:
        lowered = f"{href} {label}".lower()
        if any(token in lowered for token in ["add to cart", "compare", "wishlist", "login"]):
            return False
        if "/catalog/" in href:
            return False
        if not any(token in lowered for token in ["product-item", "item product", "ais-hits-item"]):
            return False
        return any(token in lowered for token in ["/product/", "/products/", "/item/", "product-item-link", "product-name"])

    def _looks_like_pagination_url(self, href: str, label: str) -> bool:
        lowered = f"{href} {label}".lower()
        return "/catalog/" in href and ("?p=" in href or "page=" in href or "next" in lowered)

    def _looks_like_category_url(self, href: str) -> bool:
        return "/catalog/" in href

    def _category_name_from_url(self, url: str) -> str:
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        return slug.replace("-", " ").title()
