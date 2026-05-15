from __future__ import annotations

import re
from typing import Any

from playwright.async_api import Page

from frontier_scraper.models import Product


class ExtractorAgent:
    async def extract_product(self, page: Page, source_category_url: str | None = None) -> Product:
        await self._wait_for_product_content(page)
        payload = await page.evaluate(
            """
            () => {
              const clean = value => (value || '').replace(/\\s+/g, ' ').trim();
              const text = el => el ? clean(el.textContent || '') : null;
              const attr = (selector, name) => document.querySelector(selector)?.getAttribute(name) || null;
              const firstText = selectors => {
                for (const selector of selectors) {
                  const value = text(document.querySelector(selector));
                  if (value) return value;
                }
                return null;
              };
              const absolute = url => {
                try { return new URL(url, location.href).toString(); } catch { return null; }
              };
              const breadcrumbs = Array.from(document.querySelectorAll('.breadcrumbs li, .breadcrumb a, nav[aria-label*="breadcrumb" i] a'))
                .map(el => text(el)).filter(Boolean).filter(v => !/^home$/i.test(v));
              const bodyLines = (document.body.innerText || '').split('\\n').map(v => clean(v)).filter(Boolean);
              const productTitle = firstText(['h1.page-title span', '.page-title span', 'h1', '[itemprop="name"]']) || document.title;
              const brandFromHeader = (() => {
                const idx = bodyLines.findIndex((line, i) => line === productTitle && i < 80);
                const candidate = idx >= 0 ? bodyLines[idx + 1] : null;
                if (!candidate || candidate === productTitle || /review|from \\$|products|description|promo/i.test(candidate)) return null;
                return candidate;
              })();
              const metaDescription = attr('meta[name="description"]', 'content');
              const skuText = firstText([
                '.product.attribute.sku .value',
                '[itemprop="sku"]',
                '[data-th="SKU"]',
                '.sku .value',
                '.product-info-stock-sku .sku'
              ]);
              const description = firstText([
                '#description',
                '.product.attribute.description .value',
                '[itemprop="description"]',
                '.product-description',
                '.description'
              ]) || metaDescription;
              const compactAvailability = value => {
                if (!value) return null;
                const match = value.match(/(In stock|Backorder|Special order|Direct from manufacturer|Out of stock|Login to see availability|Notify Me)/i);
                return match ? match[1] : null;
              };
              const cleanUnit = value => clean(value).replace(/\\s+Details\\s+\\+\\s+-.*$/i, '').trim();
              const priceFrom = value => {
                const match = (value || '').match(/\\$\\s*[0-9][0-9,.]*/);
                return match ? match[0].replace(/\\s+/g, '') : null;
              };
              const itemNumberFrom = value => {
                const match = (value || '').match(/\\b\\d{4,}\\b/);
                return match ? match[0] : null;
              };
              const variants = Array.from(document.querySelectorAll('.grouped-items')).map(row => {
                const cells = {};
                Array.from(row.querySelectorAll('[data-attr]')).forEach(cell => {
                  const key = cell.getAttribute('data-attr');
                  if (!key || cells[key]) return;
                  cells[key] = text(cell);
                });
                const sku = itemNumberFrom(cells['Item #']);
                const name = cells['Product Name'] || null;
                const unit = cleanUnit(cells['Description']) || null;
                const availability = compactAvailability(cells['Stock Availability']);
                const price = priceFrom(cells['Price']);
                if (!sku && !name && !unit) return null;
                return {
                  sku,
                  name,
                  price,
                  unit_pack_size: unit,
                  availability,
                  attributes: {
                    item_number: sku,
                    manufacturer_number: cells['Mfr #'] || null,
                    raw_availability: cells['Stock Availability'] || null
                  }
                };
              }).filter(Boolean);
              const specs = {};
              Array.from(document.querySelectorAll('table tr')).forEach(row => {
                const cells = Array.from(row.querySelectorAll('th, td')).map(text).filter(Boolean);
                if (cells.length >= 2 && cells[0].length <= 80) specs[cells[0].replace(/:$/, '')] = cells.slice(1).join(' ');
              });
              Array.from(document.querySelectorAll('dl')).forEach(dl => {
                const children = Array.from(dl.children);
                for (let i = 0; i < children.length - 1; i += 2) {
                  const key = text(children[i]);
                  const value = text(children[i + 1]);
                  if (key && value && key.length <= 80) specs[key.replace(/:$/, '')] = value;
                }
              });
              Array.from(document.querySelectorAll('[class*="attribute"]')).forEach(el => {
                const label = text(el.querySelector('.label, [class*="label"]'));
                const value = text(el.querySelector('.value, [class*="value"]'));
                if (label && value && label.length <= 80) specs[label.replace(/:$/, '')] = value;
              });
              const images = Array.from(document.querySelectorAll('.product.media img, .gallery-placeholder img, img[itemprop="image"], meta[property="og:image"]'))
                .map(el => el.tagName === 'META' ? el.getAttribute('content') : el.getAttribute('src'))
                .map(absolute).filter(Boolean);
              const relatedNames = [];
              bodyLines.forEach((line, index) => {
                if (/^As low as\\s+\\$/i.test(line) && bodyLines[index - 1]) {
                  const candidate = bodyLines[index - 1];
                  if (candidate && candidate !== productTitle && !/^Safco$/i.test(candidate)) {
                    relatedNames.push(candidate);
                  }
                }
              });
              const relatedUrls = Array.from(document.querySelectorAll('a'))
                .map(a => absolute(a.getAttribute('href')))
                .filter(Boolean)
                .filter(url => url.includes('/product/'))
                .filter(url => !url.includes('/product/clearance-item'))
                .filter(url => !url.includes('/product/null'))
                .filter(url => !url.includes('#'))
                .filter(url => url.replace(/\\/$/, '') !== location.href.replace(/\\/$/, ''));
              const alternatives = relatedNames.length ? relatedNames : relatedUrls;
              const productAvailability = (() => {
                const values = Array.from(new Set(variants.map(v => v.availability).filter(Boolean)));
                if (values.length === 1) return values[0];
                if (values.length > 1) return `Mixed: ${values.join(', ')}`;
                const pageStock = compactAvailability(firstText(['.stock span', '.availability', '.stock', '[data-th="Availability"]']));
                if (pageStock) return pageStock;
                if (document.body.innerText.includes('Add to Cart')) return 'Add to Cart available';
                return null;
              })();
              return {
                product_name: productTitle,
                brand: brandFromHeader || firstText(['.product-brand', '[itemprop="brand"]', '[data-th="Manufacturer"]', '.manufacturer']),
                sku: skuText || variants[0]?.sku || null,
                category_hierarchy: breadcrumbs,
                product_url: location.href,
                price: firstText(['.price-box .price', '.price', '[data-price-amount]']),
                unit_pack_size: firstText(['[data-th="Unit"]', '[data-th="Package"]', '.pack-size', '.unit']) || variants[0]?.unit_pack_size || null,
                availability: productAvailability,
                description,
                specifications: specs,
                image_urls: Array.from(new Set(images)),
                alternative_products: Array.from(new Set(alternatives)).slice(0, 20),
                variants
              };
            }
            """
        )
        payload["sku"] = self._clean_sku(payload.get("sku"), await page.inner_text("body"))
        payload["brand"] = self._clean_brand(payload.get("brand"))
        payload["unit_pack_size"] = payload.get("unit_pack_size") or self._derive_unit_pack_size(payload.get("description"))
        payload["specifications"] = self._derive_specifications(
            payload.get("description"),
            payload.get("specifications", {}),
            payload.get("variants", []),
        )
        if payload["specifications"].get("Brand"):
            payload["brand"] = self._clean_brand(str(payload["specifications"]["Brand"])) or payload["brand"]
        payload["description"] = self._summarize_description(payload.get("description"))
        if source_category_url:
            payload["source_category_url"] = source_category_url
        return Product.model_validate(payload)

    async def _wait_for_product_content(self, page: Page) -> None:
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass
        try:
            grouped = page.locator("#pdp-grouped").first
            await grouped.scroll_into_view_if_needed(timeout=5000)
            await page.wait_for_selector(".grouped-items", timeout=15000)
        except Exception:
            pass
        for selector in ["h1", ".page-title", ".price", ".product-info-main"]:
            try:
                await page.wait_for_selector(selector, timeout=5000)
                break
            except Exception:
                continue

    def _clean_sku(self, extracted: str | None, body_text: str) -> str | None:
        if extracted:
            match = re.search(r"(?:SKU|Item\s*#|Item Number|Product Code)\s*:?\s*([A-Z0-9._-]+)", extracted, re.I)
            return match.group(1).strip() if match else extracted.strip()
        return self._regex_value(body_text, r"\b(?:SKU|Item\s*#|Item Number|Product Code)\s*:?\s*([A-Z0-9._-]+)")

    def _regex_value(self, text: str, pattern: str) -> str | None:
        match = re.search(pattern, text, re.I)
        if not match:
            return None
        return " ".join(match.group(1).split())

    def _clean_brand(self, value: str | None) -> str | None:
        if not value:
            return None
        normalized = " ".join(value.split()).strip(" :.")
        if not normalized or len(normalized) > 80:
            return None
        invalid = {"published date", "on t", "s", "partners", "description", "products"}
        if normalized.lower() in invalid:
            return None
        return normalized

    def _derive_unit_pack_size(self, description: str | None) -> str | None:
        if not description:
            return None
        patterns = [
            r"\b\d+\s*(?:gloves|syringes|pieces|pcs|pellets?)\s+per\s+(?:box|bag|case|pack)\b",
            r"\b\d+\s*/\s*(?:box|bag|case|pack)\b",
            r"\b(?:x-small|small|medium|large|x-large|xs|s|m|l|xl),?\s+\d+\s*/\s*(?:box|bag|case|pack)\b",
            r"\b\d+(?:\.\d+)?\s*(?:g|mg|mm|mL|ml)\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, description, re.I)
            if match:
                return " ".join(match.group(0).split())
        return None

    def _derive_specifications(
        self,
        description: str | None,
        existing: dict[str, Any],
        variants: list[dict[str, Any]],
    ) -> dict[str, Any]:
        specs = dict(existing or {})
        text = " ".join((description or "").split())
        spec_text = re.split(r"\b(?:Clinical Uses|Frequently Asked Questions|Customer Reviews)\b", text)[0]
        key_value_pairs = re.findall(
            r"\b(Brand|Product Type|Material|Thickness|Texture|Sterility|Color|Packaging|Available Sizes|Use Case)\s*:\s*([^:]+?)(?=\s+(?:Brand|Product Type|Material|Thickness|Texture|Sterility|Color|Packaging|Available Sizes|Use Case)\s*:|$)",
            spec_text,
            flags=re.I,
        )
        for key, value in key_value_pairs:
            specs.setdefault(key.title(), value.strip(" ."))
        simple_patterns = {
            "Material": r"\b(powder-free\s+(?:nitrile|latex)|nitrile|latex|collagen|stainless steel|cortical bone|cancellous bone)\b",
            "Texture": r"\b(textured\s+(?:fingertip|whole hand)\s+finish|micro-textured\s+finish)\b",
            "Cuff": r"\b(beaded cuff|longer cuff)\b",
            "Color": r"\b([A-Z][a-z]+)\s+color\b",
            "Thickness": r"\bThickness:\s*([^.;]+)",
            "Packaging": r"\b(\d+\s*(?:gloves|syringes|pieces|pcs|pellets?)\s+per\s+(?:box|bag|case|pack))\b",
            "Available Sizes": r"\bAvailable Sizes:\s*([^.;]+)",
            "Latex": r"\b(latex-free|do not contain natural rubber latex)\b",
        }
        for key, pattern in simple_patterns.items():
            if key in specs:
                continue
            match = re.search(pattern, text, re.I)
            if match:
                specs[key] = " ".join(match.group(1).split()).strip(" .")
        if variants:
            specs.setdefault("Variant Count", len(variants))
            mfr_numbers = [
                variant.get("attributes", {}).get("manufacturer_number")
                for variant in variants
                if variant.get("attributes", {}).get("manufacturer_number")
            ]
            if mfr_numbers:
                specs.setdefault("Manufacturer Numbers", mfr_numbers)
        return specs

    def _summarize_description(self, description: str | None) -> str | None:
        if not description:
            return None
        text = " ".join(description.split())
        text = re.split(r"\b(?:Frequently Asked Questions|Customer Reviews|Best Value Options|Trending Products)\b", text)[0].strip()
        return text
