from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


CSV_FIELDS = [
    "product_name",
    "brand",
    "sku",
    "category_hierarchy",
    "product_url",
    "price",
    "unit_pack_size",
    "availability",
    "description",
    "specifications",
    "image_urls",
    "alternative_products",
    "variants",
    "source_category_url",
    "scraped_at",
]


def export_json(products: list[dict[str, Any]], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "sample_products.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(products, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return path


def export_csv(products: list[dict[str, Any]], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "sample_products.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for product in products:
            row = {}
            for field in CSV_FIELDS:
                value = product.get(field)
                if isinstance(value, (dict, list)):
                    row[field] = json.dumps(value, ensure_ascii=False)
                else:
                    row[field] = value
            writer.writerow(row)
    return path

