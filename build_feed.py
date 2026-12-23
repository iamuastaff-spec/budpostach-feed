#!/usr/bin/env python3
"""Build a separate Prom.ua Price.ua XML feed from the live Budpostach catalog."""
from __future__ import annotations

import base64
import gzip
import json
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MAPPING_FILE = ROOT / "product_mapping_data.gz.b64"
OUTPUT = ROOT / "docs" / "budpostach.xml"
PHOTO_BASE = "https://budpostach.osadchyvitalia.workers.dev/e/"
SUPPLIER_URL = "https://budpostach.osadchyvitalia.workers.dev/"
CATALOG_URL = os.environ.get("BUDPOSTACH_CATALOG_URL", "").strip()
# Test-only path. GitHub Actions does not set this; production always downloads the live catalog.
CATALOG_FILE = os.environ.get("BUDPOSTACH_CATALOG_FILE", "").strip()
DEFAULT_NET_MARKUP_PCT = 46.0


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def add(parent: ET.Element, tag: str, value: object) -> ET.Element:
    child = ET.SubElement(parent, tag)
    child.text = "" if value is None else str(value)
    return child


def load_mapping() -> tuple[dict, dict[str, str], dict[str, tuple[str, float]]]:
    try:
        encoded = MAPPING_FILE.read_text(encoding="ascii").strip()
        compressed = base64.b64decode(encoded, validate=True)
        decoded = gzip.decompress(compressed).decode("utf-8")
        mapping = json.loads(decoded)
    except Exception as exc:
        fail(f"Cannot decode the reviewed product mapping ({type(exc).__name__}).")

    if not isinstance(mapping, dict):
        fail("The reviewed product mapping must be a JSON object.")

    raw_categories = mapping.get("categories")
    raw_products = mapping.get("products")
    if not isinstance(raw_categories, dict) or not isinstance(raw_products, list):
        fail("The reviewed mapping must contain categories and products.")

    categories = {str(key).strip(): str(value).strip()
                  for key, value in raw_categories.items()
                  if str(key).strip() and str(value).strip()}
    products: dict[str, tuple[str, float]] = {}
    for row in raw_products:
        if not isinstance(row, list) or len(row) < 3:
            fail("A product mapping row has an invalid shape.")
        sku, portal_id = str(row[0]).strip(), str(row[1]).strip()
        try:
            commission_pct = float(row[2])
        except (TypeError, ValueError):
            fail(f"Invalid commission in mapping for SKU {sku or '[empty]'}.")
        if not sku or portal_id not in categories or not (0 <= commission_pct < 100):
            fail(f"Invalid product/category/commission mapping for SKU {sku or '[empty]'}.")
        if sku in products:
            fail(f"Duplicate SKU in mapping: {sku}.")
        products[sku] = (portal_id, commission_pct)

    if not products or not categories:
        fail("The reviewed product/category mapping is empty.")
    return mapping, categories, products


def load_catalog() -> dict:
    if CATALOG_FILE:
        try:
            with open(CATALOG_FILE, "r", encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except Exception as exc:
            fail(f"Cannot read the local catalog fixture ({type(exc).__name__}).")
    else:
        if not CATALOG_URL.startswith("https://"):
            fail("GitHub Actions secret BUDPOSTACH_CATALOG_URL is missing or is not HTTPS.")
        request = Request(
            CATALOG_URL,
            headers={
                "User-Agent": "Prospera-Budpostach-Feed/1.0",
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=90) as response:
                data = json.loads(response.read().decode("utf-8-sig"))
        except Exception as exc:
            # Do not echo the catalog URL: it contains a private supplier access key.
            fail(f"Could not download Budpostach catalog ({type(exc).__name__}).")

    if not isinstance(data, dict) or data.get("ok") is not True:
        fail("Budpostach API did not return ok=true; the published XML was not changed.")
    if not isinstance(data.get("cat"), dict):
        fail("Budpostach API response has no catalog object; the published XML was not changed.")
    return data["cat"]


def get_city_stock(product: dict, city_index: int) -> int:
    """Budpostach r is a flattened [city_index, quantity, ...] list."""
    region_stock = product.get("r") or []
    if isinstance(region_stock, dict):
        raw = region_stock.get(str(city_index), region_stock.get(city_index, 0))
        try:
            return max(0, int(float(raw)))
        except (TypeError, ValueError):
            return 0
    if not isinstance(region_stock, list):
        return 0
    for offset in range(0, len(region_stock) - 1, 2):
        try:
            if int(region_stock[offset]) == city_index:
                return max(0, int(float(region_stock[offset + 1])))
        except (TypeError, ValueError, IndexError):
            continue
    return 0


def clean_text(value: object) -> str:
    return " ".join(str(value or "").replace("\x00", " ").split())


def main() -> None:
    mapping, categories, product_map = load_mapping()
    try:
        target_markup_pct = float(mapping.get("target_net_markup_pct", DEFAULT_NET_MARKUP_PCT))
    except (TypeError, ValueError):
        fail("The target net markup in mapping is invalid.")
    if not (0 <= target_markup_pct < 1000):
        fail("The target net markup is outside the accepted range.")

    catalog = load_catalog()
    cities = catalog.get("RG") or []
    if not isinstance(cities, list):
        fail("Budpostach region list has an invalid structure; the published XML was not changed.")
    city_index = next(
        (index for index, city in enumerate(cities)
         if clean_text(city).casefold() == "лубни"),
        None,
    )
    if city_index is None:
        fail("Lubny was not found in the Budpostach region list; the published XML was not changed.")

    source_products = catalog.get("D")
    if not isinstance(source_products, list) or not source_products:
        fail("Budpostach product catalog is empty or malformed; the published XML was not changed.")

    skipped = Counter()
    eligible_by_id: dict[int, dict] = {}
    seen_id_skus: dict[int, str] = {}

    for product in source_products:
        if not isinstance(product, dict):
            skipped["malformed_product"] += 1
            continue
        sku = clean_text(product.get("a"))
        if not sku:
            skipped["empty_sku"] += 1
            continue

        stock = get_city_stock(product, city_index)
        if stock <= 0:
            skipped["no_lubny_stock"] += 1
            continue
        if sku not in product_map:
            skipped["unmapped_category"] += 1
            continue

        try:
            photo_code_id = int(product.get("m"))
        except (TypeError, ValueError):
            skipped["no_photo_code"] += 1
            continue
        # Budpostach uses 0 and -1 as missing-photo sentinels, not real image IDs.
        if photo_code_id <= 0:
            skipped["no_photo_code"] += 1
            continue
        photo_code = str(photo_code_id)

        try:
            product_id = int(product.get("i"))
            purchase_cost = float(str(product.get("c")).replace(",", "."))
        except (TypeError, ValueError):
            skipped["bad_purchase_price_or_id"] += 1
            continue
        if product_id <= 0 or purchase_cost <= 0:
            skipped["bad_purchase_price_or_id"] += 1
            continue

        portal_category_id, commission_pct = product_map[sku]
        if not (0 <= commission_pct < 100):
            fail(f"Prom commission is outside the valid range for SKU {sku}.")

        name = clean_text(product.get("n"))
        category_name = categories.get(portal_category_id, "")
        if not name or not category_name:
            skipped["missing_name_or_category_name"] += 1
            continue

        # Net target = (sale price - purchase cost - Prom commission) / purchase cost.
        sale_price = round(
            purchase_cost * (1 + target_markup_pct / 100) / (1 - commission_pct / 100),
            2,
        )
        description = clean_text(product.get("u"))
        if not description:
            # Use only known source fields; do not invent product properties.
            description = name + (f". Виробник: {clean_text(product.get('b'))}."
                                  if clean_text(product.get("b")) else ".")

        item = {
            "id": product_id,
            "sku": sku,
            "name": name,
            "brand": clean_text(product.get("b")),
            "category_id": portal_category_id,
            "category_name": category_name,
            "price": sale_price,
            "stock": stock,
            "image": PHOTO_BASE + photo_code + ".jpg",
            "description": description,
        }

        previous_sku = seen_id_skus.get(product_id)
        if previous_sku is not None and previous_sku != sku:
            fail(f"Budpostach reused product ID {product_id} for different SKUs; XML was not changed.")
        seen_id_skus[product_id] = sku

        # The source can repeat one product row. Keep the row with the larger Lubny stock.
        previous = eligible_by_id.get(product_id)
        if previous is None or item["stock"] >= previous["stock"]:
            eligible_by_id[product_id] = item
        skipped["duplicate_source_row"] += previous is not None

    if not eligible_by_id:
        fail("No eligible Lubny products remain after filters; the published XML was not changed.")

    shop = ET.Element("shop")
    add(shop, "name", "Budpostach — окремий фід Лубни")
    add(shop, "company", "Prospera")
    add(shop, "url", SUPPLIER_URL)

    catalog_el = ET.SubElement(shop, "catalog")
    categories_el = ET.SubElement(catalog_el, "categories")
    used_category_ids = sorted({item["category_id"] for item in eligible_by_id.values()})
    for portal_id in used_category_ids:
        category = ET.SubElement(
            categories_el,
            "category",
            {"id": "bp-" + portal_id, "portal_id": portal_id},
        )
        category.text = categories[portal_id]

    items_el = ET.SubElement(shop, "items")
    for product_id, item_data in sorted(eligible_by_id.items()):
        item = ET.SubElement(
            items_el,
            "item",
            {"id": f"BP-{product_id}", "selling_type": "r"},
        )
        add(item, "name", item_data["name"])
        add(item, "name_ua", item_data["name"])
        add(item, "categoryId", "bp-" + item_data["category_id"])
        add(item, "portal_category_id", item_data["category_id"])
        add(item, "priceuah", f"{item_data['price']:.2f}")
        add(item, "image", item_data["image"])
        add(item, "vendorCode", item_data["sku"])
        if item_data["brand"]:
            add(item, "vendor", item_data["brand"])
        add(item, "description", item_data["description"])
        add(item, "description_ua", item_data["description"])
        add(item, "quantity_in_stock", item_data["stock"])
        add(item, "available", "true")
        regions = ET.SubElement(item, "regions")
        add(regions, "region", "Лубни")

    # Validate the complete XML before atomically replacing the published file.
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor, temp_name = tempfile.mkstemp(
        prefix="budpostach-", suffix=".xml", dir=str(OUTPUT.parent)
    )
    os.close(file_descriptor)
    temp_path = Path(temp_name)
    try:
        tree = ET.ElementTree(shop)
        ET.indent(tree, space="  ")
        tree.write(temp_path, encoding="utf-8", xml_declaration=True)

        parsed = ET.parse(temp_path)
        root = parsed.getroot()
        if root.tag != "shop":
            fail("Generated XML root is not <shop>.")
        if root.find("./catalog/categories") is None or root.find("./items") is None:
            fail("Generated XML is missing the Price.ua category or items block.")
        exported_items = root.findall("./items/item")
        if len(exported_items) != len(eligible_by_id):
            fail("Generated XML item count does not match the eligible catalog.")
        ids = [entry.get("id") for entry in exported_items]
        if len(ids) != len(set(ids)):
            fail("Generated XML contains duplicate item IDs.")
        for entry in exported_items:
            required_tags = ("name", "name_ua", "categoryId", "portal_category_id",
                             "priceuah", "image", "vendorCode", "description",
                             "description_ua", "quantity_in_stock", "available")
            if any(entry.findtext(tag) in (None, "") for tag in required_tags):
                fail("Generated XML contains an item with a missing required field.")
            if entry.findtext("available") != "true":
                fail("Generated XML includes an item not marked available.")

        if temp_path.stat().st_size > 180 * 1024 * 1024:
            fail("Generated XML exceeds Prom's recommended 180 MB limit.")
        temp_path.replace(OUTPUT)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    summary = {
        "output": str(OUTPUT),
        "products": len(eligible_by_id),
        "categories": len(used_category_ids),
        "mapping_skus": len(product_map),
        "source_products": len(source_products),
        "lubny_city_index": city_index,
        "target_net_markup_pct": target_markup_pct,
        "skipped": dict(skipped),
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
