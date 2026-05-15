from pydantic import ValidationError

from frontier_scraper.models import Product


def test_product_normalizes_name_and_categories():
    product = Product.model_validate(
        {
            "product_name": "  Exam   Gloves  ",
            "product_url": "https://www.safcodental.com/product/example",
            "category_hierarchy": [" Home ", "", " Gloves  "],
        }
    )

    assert product.product_name == "Exam Gloves"
    assert product.category_hierarchy == ["Gloves"]


def test_product_requires_name():
    try:
        Product.model_validate({"product_name": " ", "product_url": "https://www.safcodental.com/product/example"})
    except ValidationError as exc:
        assert "product_name" in str(exc)
    else:
        raise AssertionError("expected validation failure")


def test_product_cleans_noisy_export_fields():
    product = Product.model_validate(
        {
            "product_name": "OraSoothe",
            "product_url": "https://www.safcodental.com/product/orasoothe",
            "unit_pack_size": "Hygiene Rinse, 3.4 oz Bottle SDS |",
            "alternative_products": [
                "Safco Nitrilex",
                "https://www.safcodental.com/product/orasoothe#contentarea",
                "https://www.safcodental.com/product/null",
                "Safco Nitrilex",
            ],
            "specifications": {
                "Thickness": "at palm 3.1 mils; at fingertip 3.9 mils; +/- 1.2 Order 10 boxes to purchase a case"
            },
            "variants": [
                {
                    "sku": "123",
                    "unit_pack_size": "x-large, 25-pack SDS |",
                }
            ],
        }
    )

    assert product.unit_pack_size == "Hygiene Rinse, 3.4 oz Bottle"
    assert product.alternative_products == ["Safco Nitrilex"]
    assert product.specifications["thickness_palm"] == "3.1 mils"
    assert product.specifications["thickness_fingertip"] == "3.9 mils"
    assert product.specifications["case_order_quantity"] == "10 boxes"
    assert product.variants[0].unit_pack_size == "X-large, 25-pack"
