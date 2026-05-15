from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, Page, async_playwright

from frontier_scraper.config import ScraperConfig


@asynccontextmanager
async def browser_context(config: ScraperConfig) -> AsyncIterator[Browser]:
    async with async_playwright() as playwright:
        launch_options = {"headless": config.headless}
        if config.browser_channel:
            launch_options["channel"] = config.browser_channel
        browser = await playwright.chromium.launch(**launch_options)
        try:
            yield browser
        finally:
            await browser.close()


async def new_page(browser: Browser, config: ScraperConfig) -> Page:
    options = {"viewport": {"width": 1440, "height": 1100}}
    if config.user_agent:
        options["user_agent"] = config.user_agent
    context = await browser.new_context(**options)
    page = await context.new_page()
    page.set_default_timeout(config.timeout_ms)
    return page
