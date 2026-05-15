from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import HttpUrl

from frontier_scraper.models import Product


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CatalogStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS crawl_queue (
              url TEXT PRIMARY KEY,
              kind TEXT NOT NULL,
              source_category_url TEXT,
              category_name TEXT,
              status TEXT NOT NULL DEFAULT 'pending',
              attempts INTEGER NOT NULL DEFAULT 0,
              last_error TEXT,
              discovered_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS products (
              product_key TEXT PRIMARY KEY,
              product_url TEXT NOT NULL,
              sku TEXT,
              product_name TEXT NOT NULL,
              brand TEXT,
              source_category_url TEXT,
              payload TEXT NOT NULL,
              scraped_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_crawl_status_kind
              ON crawl_queue(status, kind);

            CREATE INDEX IF NOT EXISTS idx_crawl_source_status_kind
              ON crawl_queue(source_category_url, status, kind);

            CREATE INDEX IF NOT EXISTS idx_products_url
              ON products(product_url);
            """
        )
        self.conn.commit()

    def enqueue(
        self,
        url: str,
        kind: str,
        source_category_url: str | HttpUrl | None = None,
        category_name: str | None = None,
    ) -> bool:
        now = utc_now()
        cursor = self.conn.execute(
            """
            INSERT OR IGNORE INTO crawl_queue
              (url, kind, source_category_url, category_name, discovered_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (url, kind, str(source_category_url) if source_category_url else None, category_name, now, now),
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def next_pending(self, kind: str | None = None, source_category_url: str | None = None) -> sqlite3.Row | None:
        params: list[Any] = []
        query = "SELECT * FROM crawl_queue WHERE status = 'pending'"
        if kind:
            query += " AND kind = ?"
            params.append(kind)
        if source_category_url:
            query += " AND source_category_url = ?"
            params.append(source_category_url)
        query += " ORDER BY discovered_at ASC LIMIT 1"
        return self.conn.execute(query, params).fetchone()

    def mark_in_progress(self, url: str) -> None:
        self.conn.execute(
            "UPDATE crawl_queue SET status = 'in_progress', attempts = attempts + 1, updated_at = ? WHERE url = ?",
            (utc_now(), url),
        )
        self.conn.commit()

    def mark_done(self, url: str) -> None:
        self.conn.execute(
            "UPDATE crawl_queue SET status = 'done', last_error = NULL, updated_at = ? WHERE url = ?",
            (utc_now(), url),
        )
        self.conn.commit()

    def mark_failed(self, url: str, error: str, max_retries: int) -> None:
        row = self.conn.execute("SELECT attempts FROM crawl_queue WHERE url = ?", (url,)).fetchone()
        status = "failed"
        if row and row["attempts"] < max_retries:
            status = "pending"
        self.conn.execute(
            "UPDATE crawl_queue SET status = ?, last_error = ?, updated_at = ? WHERE url = ?",
            (status, error[:1000], utc_now(), url),
        )
        self.conn.commit()

    def upsert_product(self, product: Product) -> None:
        now = utc_now()
        payload = product.model_dump_json(indent=2)
        self.conn.execute(
            """
            INSERT INTO products
              (product_key, product_url, sku, product_name, brand, source_category_url, payload, scraped_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(product_key) DO UPDATE SET
              product_url = excluded.product_url,
              sku = excluded.sku,
              product_name = excluded.product_name,
              brand = excluded.brand,
              source_category_url = excluded.source_category_url,
              payload = excluded.payload,
              scraped_at = excluded.scraped_at,
              updated_at = excluded.updated_at
            """,
            (
                product.product_key,
                str(product.product_url),
                product.sku,
                product.product_name,
                product.brand,
                str(product.source_category_url) if product.source_category_url else None,
                payload,
                product.scraped_at.isoformat(),
                now,
            ),
        )
        self.conn.commit()

    def product_count_for_category(self, source_category_url: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS count FROM products WHERE source_category_url = ?",
            (source_category_url,),
        ).fetchone()
        return int(row["count"])

    def has_product_url(self, product_url: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM products WHERE rtrim(product_url, '/') = rtrim(?, '/') LIMIT 1",
            (product_url,),
        ).fetchone()
        return row is not None

    def requeue_for_refresh(self, seed_urls: list[str]) -> dict[str, int]:
        now = utc_now()
        product_cursor = self.conn.execute(
            """
            UPDATE crawl_queue
            SET status = 'pending', attempts = 0, last_error = NULL, updated_at = ?
            WHERE kind = 'product'
              AND EXISTS (
                SELECT 1
                FROM products
                WHERE rtrim(products.product_url, '/') = rtrim(crawl_queue.url, '/')
              )
            """,
            (now,),
        )
        seed_count = 0
        for url in seed_urls:
            cursor = self.conn.execute(
                """
                UPDATE crawl_queue
                SET status = 'pending', attempts = 0, last_error = NULL, updated_at = ?
                WHERE url = ?
                """,
                (now, url),
            )
            seed_count += cursor.rowcount
        self.conn.commit()
        return {"products": product_cursor.rowcount, "seed_urls": seed_count}

    def all_products(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT payload FROM products ORDER BY product_name ASC").fetchall()
        return [Product.model_validate(json.loads(row["payload"])).model_dump(mode="json") for row in rows]

    def summary(self) -> dict[str, int]:
        queue_rows = self.conn.execute(
            "SELECT status, COUNT(*) AS count FROM crawl_queue GROUP BY status"
        ).fetchall()
        product_count = self.conn.execute("SELECT COUNT(*) AS count FROM products").fetchone()["count"]
        summary = {row["status"]: int(row["count"]) for row in queue_rows}
        summary["products"] = int(product_count)
        return summary
