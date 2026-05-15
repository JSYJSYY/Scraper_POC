import asyncio
import inspect
from typing import Any, cast

import pytest
from playwright.async_api import Browser

import frontier_scraper.cli as cli
from frontier_scraper.agents.extractor import ExtractorAgent
from frontier_scraper.agents.navigator import NavigatorAgent
from frontier_scraper.agents.page_classifier import PageClassifierAgent
from frontier_scraper.agents.retry_recovery import RetryRecoveryAgent
from frontier_scraper.agents.validator import ValidatorDeduplicatorAgent
from frontier_scraper.cli import CrawlRowError, apply_crawl_overrides
from frontier_scraper.config import ScraperConfig
from frontier_scraper.storage.sqlite import CatalogStore
from frontier_scraper.utils.rate_limit import RateLimiter


def base_config() -> ScraperConfig:
    return ScraperConfig.model_validate(
        {
            "site_name": "Safco",
            "base_url": "https://www.safcodental.com",
            "start_urls": ["https://www.safcodental.com/catalog/gloves"],
            "max_products_per_category": 12,
        }
    )


def test_apply_crawl_overrides_keeps_config_default():
    config = apply_crawl_overrides(base_config())

    assert config.max_products_per_category == 12


def test_apply_crawl_overrides_sets_max_products():
    config = apply_crawl_overrides(base_config(), max_products=4)

    assert config.max_products_per_category == 4


def test_apply_crawl_overrides_all_products_removes_limit():
    config = apply_crawl_overrides(base_config(), all_products=True)

    assert config.max_products_per_category is None


def test_apply_crawl_overrides_rejects_invalid_max_products():
    with pytest.raises(ValueError, match="--max-products"):
        apply_crawl_overrides(base_config(), max_products=0)


class FakeQueueStore:
    def __init__(self) -> None:
        self.row = {
            "url": "https://www.safcodental.com/catalog/gloves",
            "kind": "category",
            "source_category_url": "https://www.safcodental.com/catalog/gloves",
        }
        self.returned_row = False
        self.in_progress_urls: list[str] = []
        self.done_urls: list[str] = []
        self.failed_urls: list[str] = []

    def next_pending(self, kind: str | None = None, source_category_url: str | None = None) -> dict[str, str] | None:
        if self.returned_row:
            return None
        if kind and self.row["kind"] != kind:
            return None
        if source_category_url and self.row["source_category_url"] != source_category_url:
            return None
        self.returned_row = True
        return self.row

    def mark_in_progress(self, url: str) -> None:
        self.in_progress_urls.append(url)

    def mark_done(self, url: str) -> None:
        self.done_urls.append(url)

    def mark_failed(self, url: str, error: str, max_retries: int) -> None:
        self.failed_urls.append(url)


class FakeRecovery:
    def __init__(self) -> None:
        self.called = False

    async def handle_failure(self, **kwargs: Any) -> dict[str, str]:
        self.called = True
        rerun_callback = kwargs["rerun_callback"]
        rerun_result = rerun_callback()
        if inspect.isawaitable(rerun_result):
            await rerun_result
        return {"rerun_status": "Rerun passed"}


def test_process_queue_reruns_failed_url_after_repair(monkeypatch):
    fake_store = FakeQueueStore()
    fake_recovery = FakeRecovery()

    async def failing_process_crawl_row(*args: Any, **kwargs: Any) -> None:
        raise CrawlRowError(
            failed_agent_name="ExtractorAgent",
            original_error=RuntimeError("selector failed"),
            page_snippet="failed page text",
        )

    async def successful_repair_rerun(
        browser: Browser,
        config: ScraperConfig,
        store: CatalogStore,
        row: Any,
        limiter: RateLimiter,
    ) -> None:
        store.mark_done(row["url"])

    monkeypatch.setattr(cli, "process_crawl_row", failing_process_crawl_row)
    monkeypatch.setattr(cli, "rerun_failed_url_after_repair", successful_repair_rerun)

    asyncio.run(
        cli.process_queue(
            browser=cast(Browser, object()),
            config=base_config(),
            store=cast(CatalogStore, fake_store),
            navigator=cast(NavigatorAgent, object()),
            classifier=cast(PageClassifierAgent, object()),
            extractor=cast(ExtractorAgent, object()),
            validator=cast(ValidatorDeduplicatorAgent, object()),
            recovery=cast(RetryRecoveryAgent, fake_recovery),
            limiter=cast(RateLimiter, object()),
        )
    )

    assert fake_recovery.called
    assert fake_store.in_progress_urls == ["https://www.safcodental.com/catalog/gloves"]
    assert fake_store.done_urls == ["https://www.safcodental.com/catalog/gloves"]
    assert fake_store.failed_urls == []


def test_next_pending_for_category_prefers_listing_pages(tmp_path):
    from frontier_scraper.storage.sqlite import CatalogStore

    store = CatalogStore(tmp_path / "catalog.sqlite")
    source_url = "https://www.safcodental.com/catalog/gloves"
    store.enqueue("https://www.safcodental.com/product/example", "product", source_category_url=source_url)
    store.enqueue("https://www.safcodental.com/catalog/gloves?page=2", "category", source_category_url=source_url)

    row = cli.next_pending_for_category(store, source_url)

    assert row is not None
    assert row["kind"] == "category"
    assert row["url"] == "https://www.safcodental.com/catalog/gloves?page=2"
    store.close()
