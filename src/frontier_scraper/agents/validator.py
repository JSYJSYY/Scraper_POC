from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from frontier_scraper.models import Product


class ValidatorDeduplicatorAgent:
    """Validate, normalize, and deduplicate product payloads without LLM calls."""

    def validate(self, product: Product | dict[str, Any]) -> Product:
        validated = Product.model_validate(product)
        image_urls = list(dict.fromkeys(validated.image_urls))
        alternative_products = list(dict.fromkeys(validated.alternative_products))
        return validated.model_copy(
            update={
                "image_urls": image_urls,
                "alternative_products": alternative_products,
                "category_hierarchy": validated.category_hierarchy,
            }
        )

    def validate_products(self, products: list[Product | dict[str, Any]]) -> dict[str, Any]:
        valid_products: list[Product] = []
        invalid_products: list[dict[str, Any]] = []
        quality_warnings: list[dict[str, Any]] = []
        seen: set[str] = set()
        deduped_count = 0

        for index, raw_product in enumerate(products):
            try:
                product = self.validate(raw_product)
                self._assert_json_serializable(product)
            except (TypeError, ValidationError, ValueError) as exc:
                invalid_products.append(
                    {
                        "index": index,
                        "error": str(exc),
                        "payload": raw_product.model_dump(mode="json") if isinstance(raw_product, Product) else raw_product,
                    }
                )
                continue

            dedupe_key = self._dedupe_key(product)
            if dedupe_key in seen:
                deduped_count += 1
                quality_warnings.append(
                    {
                        "product_url": str(product.product_url),
                        "sku": product.sku,
                        "warning": "duplicate product_url + sku skipped",
                    }
                )
                continue
            seen.add(dedupe_key)
            valid_products.append(product)
            quality_warnings.extend(self._quality_warnings(product))

        return {
            "valid_products": valid_products,
            "invalid_products": invalid_products,
            "deduped_count": deduped_count,
            "quality_warnings": quality_warnings,
        }

    def _dedupe_key(self, product: Product) -> str:
        return f"{str(product.product_url).rstrip('/')}#{(product.sku or '').strip().lower()}"

    def _assert_json_serializable(self, product: Product) -> None:
        json.dumps(product.model_dump(mode="json"))

    def _quality_warnings(self, product: Product) -> list[dict[str, Any]]:
        warnings: list[dict[str, Any]] = []
        checks = {
            "brand": product.brand,
            "sku": product.sku,
            "price": product.price,
            "description": product.description,
        }
        for field, value in checks.items():
            if value in (None, "", []):
                warnings.append(
                    {
                        "product_url": str(product.product_url),
                        "sku": product.sku,
                        "warning": f"missing {field}",
                    }
                )
        if product.description and product.description.strip().endswith("..."):
            warnings.append(
                {
                    "product_url": str(product.product_url),
                    "sku": product.sku,
                    "warning": "description appears truncated",
                }
            )
        return warnings


class ValidatorAgent(ValidatorDeduplicatorAgent):
    """Backward-compatible name used by the original scraper wiring."""

