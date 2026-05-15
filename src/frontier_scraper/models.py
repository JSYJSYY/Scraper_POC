from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ProductVariant(BaseModel):
    sku: str | None = None
    name: str | None = None
    price: str | None = None
    unit_pack_size: str | None = None
    availability: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("unit_pack_size")
    @classmethod
    def clean_variant_unit_pack_size(cls, value: str | None) -> str | None:
        return clean_unit_pack_size(value)


class Product(BaseModel):
    product_name: str
    brand: str | None = None
    sku: str | None = None
    category_hierarchy: list[str] = Field(default_factory=list)
    product_url: HttpUrl
    price: str | None = None
    unit_pack_size: str | None = None
    availability: str | None = None
    description: str | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    image_urls: list[HttpUrl] = Field(default_factory=list)
    alternative_products: list[str] = Field(default_factory=list)
    variants: list[ProductVariant] = Field(default_factory=list)
    source_category_url: HttpUrl | None = None
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("product_name")
    @classmethod
    def product_name_must_not_be_empty(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("product_name is required")
        return normalized

    @field_validator("category_hierarchy")
    @classmethod
    def remove_empty_categories(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            normalized = " ".join(item.replace("/", " ").split())
            if not normalized or normalized.lower() == "home":
                continue
            key = normalized.lower()
            if key not in seen:
                cleaned.append(normalized)
                seen.add(key)
        return cleaned

    @field_validator("brand")
    @classmethod
    def remove_suspicious_brand_values(cls, value: str | None) -> str | None:
        if not value:
            return None
        normalized = " ".join(value.split()).strip(" :")
        lowered = normalized.lower()
        invalid_values = {"partners", "description", "price", "actual price", "published date", "on t", "s"}
        if (
            lowered in invalid_values
            or lowered.endswith("of gloves.")
            or len(normalized) > 80
            or not re.search(r"[A-Za-z0-9]", normalized)
        ):
            return None
        return normalized

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if not value:
            return None
        cleaned = re.sub(r"#html-body\s+\[[^\]]+\]\{[^}]+\}", " ", value)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = re.sub(r"^Description\s+", "", cleaned, flags=re.I)
        return cleaned or None

    @field_validator("unit_pack_size")
    @classmethod
    def clean_product_unit_pack_size(cls, value: str | None) -> str | None:
        return clean_unit_pack_size(value)

    @field_validator("specifications")
    @classmethod
    def clean_specifications(cls, value: dict[str, Any]) -> dict[str, Any]:
        cleaned = {}
        for key, item in value.items():
            normalized_key = " ".join(str(key).split()).strip(" :")
            if not normalized_key:
                continue
            if normalized_key.lower() == "price" and str(item).lower().strip(" :") == "actual price":
                continue
            if normalized_key.lower() == "thickness":
                split = split_thickness(str(item))
                if split:
                    cleaned.update(split)
                    continue
            cleaned[normalized_key] = item
        return cleaned

    @field_validator("alternative_products")
    @classmethod
    def clean_alternative_products(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        has_names = any(item and not str(item).startswith("http") for item in value)
        for item in value:
            normalized = " ".join(str(item).split())
            if not normalized:
                continue
            if "/product/null" in normalized or normalized.endswith("#") or normalized.endswith("#contentarea"):
                continue
            if has_names and normalized.startswith("http"):
                continue
            key = normalized.lower()
            if key not in seen:
                cleaned.append(normalized)
                seen.add(key)
        return cleaned

    @property
    def product_key(self) -> str:
        sku = (self.sku or "").strip().lower()
        return f"{str(self.product_url).rstrip('/')}#{sku}"


class CrawlUrl(BaseModel):
    url: HttpUrl
    kind: str
    source_category_url: HttpUrl | None = None
    category_name: str | None = None


def clean_unit_pack_size(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\bSDS\b", " ", value, flags=re.I)
    cleaned = re.sub(r"\|", " ", cleaned)
    cleaned = re.sub(r"\s+Details\s+\+\s+-.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;")
    cleaned = normalize_size_casing(cleaned)
    return cleaned or None


def normalize_size_casing(value: str) -> str:
    replacements = {
        r"\bx\s*-\s*small\b": "X-small",
        r"\bxsmall\b": "X-small",
        r"\bxs\b": "X-small",
        r"\bsmall\b": "Small",
        r"\bmedium\b": "Medium",
        r"\blarge\b": "Large",
        r"\bx\s*-\s*large\b": "X-large",
        r"\bxlarge\b": "X-large",
        r"\bxl\b": "X-large",
    }
    normalized = value
    for pattern, replacement in replacements.items():
        normalized = re.sub(pattern, replacement, normalized, flags=re.I)
    return normalized


def split_thickness(value: str) -> dict[str, str]:
    specs: dict[str, str] = {}
    palm = re.search(r"palm\s*:?\s*([0-9.]+\s*mils?)", value, flags=re.I)
    fingertip = re.search(r"fingertip[s]?\s*:?\s*([0-9.]+\s*mils?)", value, flags=re.I)
    case_qty = re.search(r"Order\s+(\d+\s+boxes?)", value, flags=re.I)

    if palm:
        specs["thickness_palm"] = palm.group(1)
    if fingertip:
        specs["thickness_fingertip"] = fingertip.group(1)
    if case_qty:
        specs["case_order_quantity"] = case_qty.group(1)

    return specs