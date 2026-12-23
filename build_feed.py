#!/usr/bin/env python3
"""Build Prom Price.ua XML from the live Budpostach catalog."""
import base64, gzip, json, os, sys, tempfile, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MAPPING_FILE = ROOT / "product_mapping_data.gz.b64"
OUTPUT = ROOT / "docs" / "budpostach.xml"
PHOTO_BASE = "https://budpostach.osadchyvitalia.workers.dev/e/"
SUPPLIER_URL = "https://budpostach.osadchyvitalia.workers.dev/"
CATALOG_URL = os.environ.get("BUDPOSTACH_CATALOG_URL", "").strip()

def fail(message):
    print("ERROR: " + message, file=sys.stderr)
    raise SystemExit(1)

def add(parent, tag, value):
    el = ET.SubElement(parent, tag)
    el.text = "" if value is None else str(value)
    return el

def load_mapping():
    try:
        compressed = base64.b64decode(MAPPING_FILE.read_text(encoding="ascii").strip(), validate=True)
        mapping = json.loads(gzip.decompress(compressed).decode("utf-8"))
    except Exception:
        fail("The reviewed category mapping file is invalid.")
    categories = mapping.get("categories", {})
    products = {}
    for row in mapping.get("products", []):
        if len(row) >= 3:
            products[str(row[0]).strip()] = (str(row[1]), float(row[2]))
    if not products or not categories:
        fail("The reviewed product/category mapping is empty.")
    return mapping, categories, products

def load_catalog():
    if not CATALOG_URL.startswith("https://"):
        fail("Add the HTTPS catalog request as repository secret BUDPOSTACH_CATALOG_URL.")
    request = Request(CATALOG_URL, headers={
        "User-Agent": "Prospera-Budpostach-Feed/1.0",
        "Accept": "application/json"
    })
    try:
        with urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8-sig"))
    except Exception:
        # Never print the request URL: it contains the supplier access key.
        fail("Could not retrieve the Budpostach catalog. Check the secret/API access; the prior feed was kept.")
    if not isinstance(payload, dict) or payload.get("ok") is False or not isinstance(payload.get("cat"), dict):
        fail("Budpostach did not return a successful catalog; the prior feed was kept.")
    return payload["cat"]

def main():
    mapping, category_names, sku_map = load_mapping()
    catalog = load_catalog()
    cities = catalog.get("RG") or []
    city_index = next((i for i, city in enumerate(cities)
                       if str(city).strip().casefold() == "лубни"), None)
    if city_index is None:
        fail("Lubny stock region was not found; the prior feed was kept.")
    products = catalog.get("D") or []
    if not isinstance(products, list) or not products:
        fail("Budpostach product catalog is empty; the prior feed was kept.")

    target_markup = float(mapping.get("target_net_markup_pct", 46))
    by_id = {}
    skipped = {"no_lubny_stock": 0, "unmapped_category": 0,
               "no_photo": 0, "invalid_price_or_id": 0}
    for product in products:
        sku = str(product.get("a") or "").strip()
        if not sku:
            continue
        stock = 0
        stock_data = product.get("r") or []
        for idx in range(0, len(stock_data) - 1, 2):
            try:
                if int(stock_data[idx]) == city_index:
                    stock = int(float(stock_data[idx + 1]))
                    break
            except (TypeError, ValueError, IndexError):
                continue
        if stock <= 0:
            skipped["no_lubny_stock"] += 1
            continue
        if sku not in sku_map:
            skipped["unmapped_category"] += 1
            continue
        image_code = product.get("m")
        if image_code in (None, "", 0, "0"):
            skipped["no_photo"] += 1
            continue
        try:
            product_id = int(product.get("i"))
            purchase = float(str(product.get("c")).replace(",", "."))
            portal_id, commission = sku_map[sku]
        except (TypeError, ValueError):
            skipped["invalid_price_or_id"] += 1
            continue
        if product_id <= 0 or purchase <= 0 or not (0 <= commission < 100):
            skipped["invalid_price_or_id"] += 1
            continue
        category_name = str(category_names.get(portal_id) or "").strip()
        name = str(product.get("n") or "").strip()
        if not category_name or not name:
            skipped["unmapped_category"] += 1
            continue
        # The target +46% is calculated after Prom's single commission.
        sale_price = round(purchase * (1 + target_markup / 100) / (1 - commission / 100), 2)
        item = {
            "id": product_id, "sku": sku, "name": name,
            "brand": str(product.get("b") or "").strip(),
            "portal_id": portal_id, "category": category_name,
            "price": sale_price, "stock": stock,
            "image": PHOTO_BASE + str(image_code).strip() + ".jpg",
            "description": str(product.get("u") or "").strip()
        }
        # Deduplicate repeated supplier rows with the same product ID.
        by_id[product_id] = item

    if not by_id:
        fail("No eligible products with Lubny stock, a photo and a reviewed Prom category; prior feed was kept.")

    shop = ET.Element("shop")
    add(shop, "name", "Будпостач — окремий фід Лубни")
    add(shop, "company", "Prospera")
    add(shop, "url", SUPPLIER_URL)

    catalog_el = ET.SubElement(shop, "catalog")
    categories_el = ET.SubElement(catalog_el, "categories")
    category_ids = sorted({item["portal_id"] for item in by_id.values()})
    for portal_id in category_ids:
        category = ET.SubElement(categories_el, "category", {
            "id": "bp-" + portal_id, "portal_id": portal_id
        })
        category.text = category_names[portal_id]

    items = ET.SubElement(shop, "items")
    for product_id, item_data in sorted(by_id.items()):
        item = ET.SubElement(items, "item", {
            "id": "BP-" + str(product_id), "selling_type": "r"
        })
        add(item, "name", item_data["name"])
        add(item, "name_ua", item_data["name"])
        add(item, "categoryId", "bp-" + item_data["portal_id"])
        add(item, "portal_category_id", item_data["portal_id"])
        add(item, "price", f'{item_data["price"]:.2f}')
        add(item, "priceuah", f'{item_data["price"]:.2f}')
        add(item, "currencyId", "UAH")
        add(item, "image", item_data["image"])
        add(item, "vendorCode", item_data["sku"])
        if item_data["brand"]:
            add(item, "vendor", item_data["brand"])
        description = item_data["description"] or (
            item_data["name"] + (". Виробник: " + item_data["brand"] + "." if item_data["brand"] else ".")
        )
        add(item, "description", description)
        add(item, "description_ua", description)
        add(item, "quantity_in_stock", item_data["stock"])
        add(item, "available", "true")
        regions = ET.SubElement(item, "regions")
        add(regions, "region", "Лубни")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="budpostach-", suffix=".xml", dir=str(OUTPUT.parent))
    os.close(fd)
    temp = Path(temp_name)
    try:
        tree = ET.ElementTree(shop)
        ET.indent(tree, space="  ")
        tree.write(temp, encoding="utf-8", xml_declaration=True)
        root = ET.parse(temp).getroot()
        if root.tag != "shop" or root.find("./catalog/categories") is None or root.find("./items") is None:
            fail("Generated XML did not pass structural validation; prior feed was kept.")
        if len(root.findall("./items/item")) != len(by_id):
            fail("Generated XML item count did not validate; prior feed was kept.")
        temp.replace(OUTPUT)
    finally:
        if temp.exists():
            temp.unlink()

    print(json.dumps({
        "products": len(by_id),
        "categories": len(category_ids),
        "skipped": skipped,
        "markup_after_prom_commission_pct": target_markup,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "output": str(OUTPUT)
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
