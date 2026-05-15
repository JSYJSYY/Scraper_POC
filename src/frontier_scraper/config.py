from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, HttpUrl


class RateLimitConfig(BaseModel):
    min_delay_seconds: float = Field(default=1.0, ge=0)
    max_delay_seconds: float = Field(default=3.0, ge=0)


class ScraperConfig(BaseModel):
    site_name: str
    base_url: HttpUrl
    start_urls: list[HttpUrl]
    database_path: Path = Path("data/catalog.sqlite")
    output_dir: Path = Path("data/output")
    headless: bool = True
    browser_channel: str | None = None
    timeout_ms: int = Field(default=45000, ge=5000)
    max_products_per_category: int | None = Field(default=25, ge=1)
    max_retries: int = Field(default=3, ge=1)
    rate_limit: RateLimitConfig = Field(default_factory=RateLimitConfig)
    user_agent: str | None = None

    @property
    def base_url_str(self) -> str:
        return str(self.base_url).rstrip("/")

    @property
    def start_url_strings(self) -> list[str]:
        return [str(url) for url in self.start_urls]


def load_config(path: str | Path) -> ScraperConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as handle:
        return ScraperConfig.model_validate(json.load(handle))
