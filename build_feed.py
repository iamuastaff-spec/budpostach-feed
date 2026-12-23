#!/usr/bin/env python3
"""Build a Prom-compatible XML feed from the authenticated Budpostach catalog API.

Required environment variable:
  BUDPOSTACH_CATALOG_URL - full authenticated catalog URL, stored in GitHub Actions secrets.
"""
from __future__ import annotations
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

OUT = Path("public/budpostach.xml")
CATALOG_URL = os.environ.get("BUDPOSTACH_CATALOG_URL", "").strip()

def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)

def text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()

def get_lubny_index(cities) -> int:
    for i, city in enumerate(cities or []):
        if "лубн" in text(city).lower():
            return i
    fail("Lubny city index not found in catalog response.")

def main() -> None:
    if not CATALOG_URL.startswith("https://"):
        fail("Set BUDPOSTACH_CATALOG_URL as an HTTPS GitHub Actions secret.")
    request = urllib.request.Request(
        CATALOG_URL,
        headers={"User-Agent": "Prospera-Budpostach-Feed/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8-sig"))
    except Exception as exc:
        fail(f"Could not download catalog: {exc}")

    if payload.get("ok") is False:
        fail("Budpostach API returned ok=false; existing published feed was not changed.")
    data = payload.get("cat", {})
    cities = data.get("RG") or []
    products = data.get("D") or []
    lubny = get_lubny_index(cities)

    shop = ET.Element("shop")
    ET.SubElement(shop, "name").text = "Prospera — Budpostach"
    ET.SubElement(shop, "company").text = "Prospera"
    ET.SubElement(shop, "url").text = "https://budpostach.osadchyvitalia.workers.dev/"
    currencies = ET.SubElement(shop, "currencies")
    ET.SubElement(currencies, "currency", {"id": "UAH", "rate": "1"})
    categories_el = ET.SubElement(shop, "categories")
    offers_el = ET.SubElement(shop, "offers")
    categories: dict[str, str] = {}
    included = 0

    for p in products:
        stock = 0
        for pair in (p.get("r") or []):
            try:
                if int(pair[0]) == lubny:
                    stock = int(float(pair[1]))
                    break
            except (ValueError, TypeError, IndexError):
                continue
        if stock <= 0:
            continue

        name = text(p.get("n"))
        sku = text(p.get("a"))
        price_raw = p.get("c")
        photo_code = text(p.get("m"))
        cat_id = text(p.get("prom_category_id") or p.get("portal_category_id"))
        category_name = text(p.get("prom_category_name") or p.get("category_name") or p.get("y") or p.get("t"))
        if not name or not sku or not photo_code or not cat_id or not price_raw:
            continue
        try:
            cost = float(str(price_raw).replace(",", "."))
        except ValueError:
            continue
        if cost <= 0:
            continue
        try:
            commission = float(p.get("commission_percent", 0) or 0)
        except (ValueError, TypeError):
            commission = 0.0
        # Target net markup: sale price less supplier cost and Prom commission
        # equals 46% of supplier cost.
        sale_price = round(cost * 1.46 / (1.0 - commission / 100.0), 2) if commission < 100 else 0
        if sale_price <= 0:
            continue

        categories.setdefault(cat_id, category_name or f"Категорія {cat_id}")
        offer = ET.SubElement(offers_el, "offer", {
            "id": f"BP-{sku}",
            "available": "true",
        })
        ET.SubElement(offer, "url").text = f"https://budpostach.osadchyvitalia.workers.dev/"
        ET.SubElement(offer, "price").text = f"{sale_price:.2f}"
        ET.SubElement(offer, "currencyId").text = "UAH"
        ET.SubElement(offer, "categoryId").text = cat_id
        ET.SubElement(offer, "picture").text = f"https://budpostach.osadchyvitalia.workers.dev/e/{photo_code}.jpg"
        ET.SubElement(offer, "name").text = name
        if text(p.get("b")):
            ET.SubElement(offer, "vendor").text = text(p.get("b"))
        ET.SubElement(offer, "vendorCode").text = sku
        ET.SubElement(offer, "description").text = text(p.get("u")) or name
        ET.SubElement(offer, "quantity_in_stock").text = str(stock)
        included += 1

    for cid, cname in sorted(categories.items()):
        ET.SubElement(categories_el, "category", {"id": cid}).text = cname

    if not included:
        fail("No eligible Lubny products found; existing published feed was not changed.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(shop)
    ET.indent(tree, space="  ")
    tmp = OUT.with_suffix(".xml.tmp")
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    ET.parse(tmp)  # validate before replacing current public feed
    tmp.replace(OUT)
    print(f"Published feed built: {included} products; {len(categories)} categories; {datetime.now(timezone.utc).isoformat()}")

if __name__ == "__main__":
    main()
