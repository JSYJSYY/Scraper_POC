from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from playwright.async_api import Browser, Page

from frontier_scraper.agents.page_classifier import PageClassifierAgent
from frontier_scraper.agents.extractor import ExtractorAgent
from frontier_scraper.agents.navigator import NavigatorAgent
from frontier_scraper.agents.retry_recovery import RetryRecoveryAgent
from frontier_scraper.agents.validator import ValidatorDeduplicatorAgent
from frontier_scraper.browser import browser_context, new_page
from frontier_scraper.config import ScraperConfig, load_config
from frontier_scraper.storage.export import export_csv, export_json
from frontier_scraper.storage.sqlite import CatalogStore
from frontier_scraper.utils.logging import configure_logging
from frontier_scraper.utils.rate_limit import RateLimiter

logger = logging.getLogger(__name__)


async def crawl(config: ScraperConfig, refresh: bool = False) -> None:
    store = CatalogStore(config.database_path)
    navigator = NavigatorAgent(config, store)
    classifier = PageClassifierAgent()
    extractor = ExtractorAgent()
    validator = ValidatorDeduplicatorAgent()
    recovery = RetryRecoveryAgent()
    limiter = RateLimiter(config.rate_limit)
    navigator.seed()
    if refresh:
        refreshed = store.requeue_for_refresh(config.start_url_strings)
        logger.info(
            "refresh requeued %s stored product urls and %s seed category urls",
            refreshed["products"],
            refreshed["seed_urls"],
        )

    try:
        async with browser_context(config) as browser:
            await process_queue(
                browser,
                config,
                store,
                navigator,
                classifier,
                extractor,
                validator,
                recovery,
                limiter,
                refresh=refresh,
            )
    finally:
        logger.info("crawl summary: %s", store.summary())
        store.close()


async def process_queue(
    browser: Browser,
    config: ScraperConfig,
    store: CatalogStore,
    navigator: NavigatorAgent,
    classifier: PageClassifierAgent,
    extractor: ExtractorAgent,
    validator: ValidatorDeduplicatorAgent,
    recovery: RetryRecoveryAgent,
    limiter: RateLimiter,
    refresh: bool = False,
) -> None:
    script_paths = {
        "NavigatorAgent": Path("src/frontier_scraper/agents/navigator.py"),
        "PageClassifierAgent": Path("src/frontier_scraper/agents/page_classifier.py"),
        "ExtractorAgent": Path("src/frontier_scraper/agents/extractor.py"),
        "ValidatorDeduplicatorAgent": Path("src/frontier_scraper/agents/validator.py"),
        "RetryRecoveryAgent": Path("src/frontier_scraper/agents/retry_recovery.py"),
    }
    while True:
        row = store.next_pending()
        if row is None:
            return
        url = row["url"]
        source_category_url = row["source_category_url"] or url
        if row["kind"] == "product" and config.max_products_per_category:
            is_refreshing_existing_product = refresh and store.has_product_url(url)
            if (
                not is_refreshing_existing_product
                and store.product_count_for_category(source_category_url) >= config.max_products_per_category
            ):
                store.mark_done(url)
                continue
        store.mark_in_progress(url)
        page: Page | None = None
        current_agent_name = "RetryRecoveryAgent"
        try:
            await limiter.wait()
            page = await new_page(browser, config)
            logger.info("processing %s %s", row["kind"], url)
            await page.goto(url, wait_until="domcontentloaded", timeout=config.timeout_ms)
            current_agent_name = "PageClassifierAgent"
            classification = await classifier.classify(page, url)
            page_type = classification["page_type"]
            if row["kind"] == "category" or page_type == "category_page":
                current_agent_name = "NavigatorAgent"
                links = await navigator.discover(page, source_category_url)
                added_products, added_pages = navigator.enqueue_discovered(links, source_category_url)
                logger.info("discovered %s product urls and %s listing pages from %s", added_products, added_pages, url)
            elif row["kind"] == "product" or page_type == "product_page":
                current_agent_name = "ExtractorAgent"
                product = await extractor.extract_product(page, source_category_url=source_category_url)
                current_agent_name = "ValidatorDeduplicatorAgent"
                store.upsert_product(validator.validate(product))
                logger.info("saved product %s", product.product_name)
            elif page_type == "blocked_or_error_page":
                logger.warning("blocked or error page for %s: %s", url, classification["reason"])
            else:
                logger.warning("unknown page type for %s: %s", url, classification["reason"])
            store.mark_done(url)
        except Exception as exc:
            logger.exception("failed processing %s", url)
            page_snippet = await safe_page_snippet(page)
            await recovery.handle_failure(
                failed_agent_name=current_agent_name,
                failed_script_path=script_paths.get(current_agent_name, Path("src/frontier_scraper/cli.py")),
                error=exc,
                failed_url=url,
                page_snippet=page_snippet,
            )
            store.mark_failed(url, str(exc), config.max_retries)
        finally:
            if page:
                await page.context.close()


async def safe_page_snippet(page: Page | None) -> str | None:
    if page is None:
        return None
    try:
        text = await page.locator("body").inner_text(timeout=2000)
        return " ".join(text.split())[:4000]
    except Exception:
        try:
            html = await page.content()
            return " ".join(html.split())[:4000]
        except Exception:
            return None


def export(config: ScraperConfig, formats: list[str]) -> None:
    store = CatalogStore(config.database_path)
    try:
        products = store.all_products()
        paths: list[Path] = []
        if "json" in formats:
            paths.append(export_json(products, config.output_dir))
        if "csv" in formats:
            paths.append(export_csv(products, config.output_dir))
        for path in paths:
            logger.info("wrote %s", path)
    finally:
        store.close()


def apply_crawl_overrides(
    config: ScraperConfig,
    *,
    max_products: int | None = None,
    all_products: bool = False,
) -> ScraperConfig:
    if all_products:
        return config.model_copy(update={"max_products_per_category": None})
    if max_products is not None:
        if max_products < 1:
            raise ValueError("--max-products must be at least 1")
        return config.model_copy(update={"max_products_per_category": max_products})
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safco Dental agent-based catalog scraper prototype")
    parser.add_argument("--config", default="configs/safco.json", help="Path to scraper JSON config")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    subparsers = parser.add_subparsers(dest="command", required=True)

    crawl_parser = subparsers.add_parser("crawl", help="Run crawl and extraction workflow")
    crawl_parser.add_argument(
        "--refresh",
        action="store_true",
        help="Requeue already-stored product URLs and seed categories so price/availability can be refreshed",
    )
    product_limit_group = crawl_parser.add_mutually_exclusive_group()
    product_limit_group.add_argument(
        "--max-products",
        type=int,
        metavar="N",
        help="Override max products per configured category for this crawl",
    )
    product_limit_group.add_argument(
        "--all-products",
        action="store_true",
        help="Crawl all discovered products without a per-category sample limit",
    )

    export_parser = subparsers.add_parser("export", help="Export stored products")
    export_parser.add_argument("--format", choices=["json", "csv", "all"], default="all")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    configure_logging(args.verbose)
    config = load_config(args.config)
    if args.command == "crawl":
        config = apply_crawl_overrides(config, max_products=args.max_products, all_products=args.all_products)
        asyncio.run(crawl(config, refresh=args.refresh))
    elif args.command == "export":
        formats = ["json", "csv"] if args.format == "all" else [args.format]
        export(config, formats)


if __name__ == "__main__":
    main()
