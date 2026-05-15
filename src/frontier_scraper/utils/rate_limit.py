from __future__ import annotations

import asyncio
import random

from frontier_scraper.config import RateLimitConfig


class RateLimiter:
    def __init__(self, config: RateLimitConfig) -> None:
        self._config = config

    async def wait(self) -> None:
        maximum = max(self._config.min_delay_seconds, self._config.max_delay_seconds)
        delay = random.uniform(self._config.min_delay_seconds, maximum)
        if delay > 0:
            await asyncio.sleep(delay)

