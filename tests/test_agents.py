import asyncio
from typing import cast

from frontier_scraper.agents.page_classifier import PageClassifierAgent
from frontier_scraper.agents.navigator import NavigatorAgent
from frontier_scraper.agents.retry_recovery import RetryRecoveryAgent
from frontier_scraper.agents.validator import ValidatorDeduplicatorAgent
from frontier_scraper.config import ScraperConfig
from frontier_scraper.llm_client import llm_enabled, repair_enabled
from frontier_scraper.storage.sqlite import CatalogStore


def test_page_classifier_deterministic_product_page():
    agent = PageClassifierAgent()

    result = agent.classify_signals(
        "https://www.safcodental.com/product/example",
        {
            "has_product_title": True,
            "has_price": True,
            "has_sku_text": True,
            "grouped_item_rows": 1,
            "has_listing_grid": False,
            "product_link_count": 0,
            "pagination_link_count": 0,
            "blocked_or_error_text": False,
        },
    )

    assert result.page_type == "product_page"
    assert result.confidence >= 0.6
    assert "url_contains_product" in result.detected_signals


def test_page_classifier_deterministic_category_page():
    agent = PageClassifierAgent()

    result = agent.classify_signals(
        "https://www.safcodental.com/catalog/gloves",
        {
            "has_product_title": False,
            "has_price": False,
            "has_sku_text": False,
            "grouped_item_rows": 0,
            "has_listing_grid": True,
            "product_link_count": 8,
            "pagination_link_count": 1,
            "blocked_or_error_text": False,
        },
    )

    assert result.page_type == "category_page"
    assert result.confidence >= 0.6
    assert "url_contains_catalog" in result.detected_signals


def test_validator_deduplicates_and_collects_quality_warnings():
    agent = ValidatorDeduplicatorAgent()
    payload = {
        "product_name": "Example",
        "sku": "ABC-1",
        "product_url": "https://www.safcodental.com/product/example",
    }

    result = agent.validate_products([payload, payload])

    assert len(result["valid_products"]) == 1
    assert result["deduped_count"] == 1
    assert result["invalid_products"] == []
    warnings = [item["warning"] for item in result["quality_warnings"]]
    assert "missing brand" in warnings
    assert "duplicate product_url + sku skipped" in warnings


def test_navigator_canonicalizes_first_listing_page_urls():
    config = ScraperConfig.model_validate(
        {
            "site_name": "Safco",
            "base_url": "https://www.safcodental.com",
            "start_urls": ["https://www.safcodental.com/catalog/gloves"],
        }
    )
    agent = NavigatorAgent(config, store=cast(CatalogStore, object()))

    assert (
        agent._normalize_url("https://www.safcodental.com/catalog/gloves?page=1")
        == "https://www.safcodental.com/catalog/gloves"
    )
    assert (
        agent._normalize_url("https://www.safcodental.com/catalog/gloves?p=1&product_list_order=name")
        == "https://www.safcodental.com/catalog/gloves?product_list_order=name"
    )


def test_retry_recovery_skips_safely_when_llm_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_ENABLED", raising=False)
    monkeypatch.delenv("REPAIR_ENABLED", raising=False)
    monkeypatch.delenv("LLM_DISABLED", raising=False)
    monkeypatch.delenv("REPAIR_DISABLED", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    script = tmp_path / "extractor.py"
    script.write_text("class ExtractorAgent: pass\n", encoding="utf-8")
    instructions = tmp_path / "extractor_agent.md"
    instructions.write_text("# Extractor Agent\n\n## Repair History\n", encoding="utf-8")
    agent = RetryRecoveryAgent(project_root=tmp_path)

    result = asyncio.run(
        agent.handle_failure(
            failed_agent_name="ExtractorAgent",
            failed_script_path=script,
            error=RuntimeError("selector failed"),
            failed_url="https://www.safcodental.com/product/example",
            instruction_markdown_path=instructions,
        )
    )

    assert result["repair_skipped"] is True
    assert script.read_text(encoding="utf-8") == "class ExtractorAgent: pass\n"
    assert "Repair skipped" in instructions.read_text(encoding="utf-8")


def test_llm_and_repair_are_enabled_by_api_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("LLM_ENABLED", raising=False)
    monkeypatch.delenv("REPAIR_ENABLED", raising=False)
    monkeypatch.delenv("LLM_DISABLED", raising=False)
    monkeypatch.delenv("REPAIR_DISABLED", raising=False)

    assert llm_enabled()
    assert repair_enabled()


def test_llm_and_repair_stay_disabled_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_DISABLED", raising=False)
    monkeypatch.delenv("REPAIR_DISABLED", raising=False)

    assert not llm_enabled()
    assert not repair_enabled()


def test_llm_and_repair_can_be_disabled_explicitly(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_DISABLED", "true")
    monkeypatch.setenv("REPAIR_DISABLED", "true")

    assert not llm_enabled()
    assert not repair_enabled()


def test_retry_recovery_strips_markdown_fences():
    assert RetryRecoveryAgent.strip_markdown_fences("```python\nprint('ok')\n```") == "print('ok')"


def test_retry_recovery_appends_repair_history(tmp_path):
    instructions = tmp_path / "validator_agent.md"
    instructions.write_text("# Validator Agent\n\n## Repair History\n", encoding="utf-8")
    agent = RetryRecoveryAgent(project_root=tmp_path)

    agent.append_repair_history(
        instruction_path=instructions,
        timestamp="2026-05-14T18:30:00",
        failed_agent_name="ValidatorDeduplicatorAgent",
        failed_url=None,
        error_summary="validation failed",
        repair_action="Repair skipped during test",
        backup_path=None,
        validation="Repair skipped",
        notes="LLM disabled",
    )

    content = instructions.read_text(encoding="utf-8")
    assert "### 2026-05-14T18:30:00" in content
    assert "- Agent: ValidatorDeduplicatorAgent" in content
    assert "- Failed URL: N/A" in content
