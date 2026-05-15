from frontier_scraper.models import Product
from frontier_scraper.storage.sqlite import CatalogStore


def test_product_upsert_is_idempotent(tmp_path):
    store = CatalogStore(tmp_path / "catalog.sqlite")
    product = Product.model_validate(
        {
            "product_name": "Example Product",
            "sku": "ABC-1",
            "product_url": "https://www.safcodental.com/product/example",
        }
    )

    store.upsert_product(product)
    store.upsert_product(product)

    assert store.summary()["products"] == 1
    store.close()


def test_refresh_requeues_stored_products_and_seed_urls(tmp_path):
    store = CatalogStore(tmp_path / "catalog.sqlite")
    seed_url = "https://www.safcodental.com/catalog/gloves"
    product = Product.model_validate(
        {
            "product_name": "Example Product",
            "sku": "ABC-1",
            "product_url": "https://www.safcodental.com/product/example",
            "source_category_url": seed_url,
        }
    )
    store.enqueue(seed_url, "category", source_category_url=seed_url)
    store.enqueue(str(product.product_url).rstrip("/"), "product", source_category_url=seed_url)
    store.upsert_product(product)
    store.mark_in_progress(seed_url)
    store.mark_done(seed_url)
    store.mark_in_progress(str(product.product_url).rstrip("/"))
    store.mark_done(str(product.product_url).rstrip("/"))

    refreshed = store.requeue_for_refresh([seed_url])

    assert refreshed == {"products": 1, "seed_urls": 1}
    assert store.summary()["pending"] == 2
    assert store.has_product_url("https://www.safcodental.com/product/example/")
    store.close()


def test_next_pending_can_filter_by_source_category(tmp_path):
    store = CatalogStore(tmp_path / "catalog.sqlite")
    gloves_url = "https://www.safcodental.com/catalog/gloves"
    sutures_url = "https://www.safcodental.com/catalog/sutures-surgical-products"
    store.enqueue("https://www.safcodental.com/product/suture", "product", source_category_url=sutures_url)
    store.enqueue("https://www.safcodental.com/product/glove", "product", source_category_url=gloves_url)

    row = store.next_pending(kind="product", source_category_url=gloves_url)

    assert row["url"] == "https://www.safcodental.com/product/glove"
    store.close()
