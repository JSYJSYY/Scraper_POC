import pytest

from frontier_scraper.cli import apply_crawl_overrides
from frontier_scraper.config import ScraperConfig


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

