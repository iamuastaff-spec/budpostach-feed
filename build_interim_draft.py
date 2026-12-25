#!/usr/bin/env python3
"""Create a non-publishable intermediate Budpostach XML from saved read-only extracts."""
from __future__ import annotations
import csv
import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT=Path(__file__).resolve().parent
XML_IN=ROOT/"docs"/"budpostach.xml"
OLD_DATA=ROOT/"work_data"/"previous_catalog_scrapes.json"
TRANSIT_DATA=ROOT/"work_data"/"transit_catalog_scrapes.json"
OUT_DIR=ROOT/"draft"
OUT_XML=OUT_DIR/"budpostach_interim_NOT_READY.xml"
OUT_REPORT=OUT_DIR/"budpostach_interim_report.json"
OUT_README=OUT_DIR/"README_NOT_READY.txt"

# Three catalog parents; preserve every portal subcategory 1:1.
PARENT_GROUPS=[
 ("bp-parent-posud","Посуд",[
  "1506","1708","150204","152102","152103","152108","152201","152202",
  "152206","152207","152208","152221","152301","152302","152904","172805",
  "6300406","15020801","15021102","15230302","15230304","15230305","15230307",
  "15230316","15230319","15230403","15230406","15230410","15230412","15230413",
  "15230414","15230415","15230416","15230420","15230422","15230423","15230455"
 ]),
 ("bp-parent-tekstyl","Текстиль",[
  "40303","40305","40501","40502","40505","40602","40603","4050705"
 ]),
 ("bp-parent-klining","Клінінг",[
  "121250","151401","151403","151405","151407","151409","151413","151415",
  "151406","151418","151419","151420","151602","151605","151607","154007","154008",
  "154010","154103"
 ]),
]
PORTAL_TO_SUB={}
PARENT_BY_PORTAL={}
for parent_id,parent_name,portal_ids in PARENT_GROUPS:
    for pid in portal_ids:
        if pid in PORTAL_TO_SUB:
            raise ValueError(f"Portal category {pid} assigned more than once.")
        PORTAL_TO_SUB[pid]="bp-"+pid
        PARENT_BY_PORTAL[pid]=parent_id

def clean_money(v):
    s=str(v or "").strip().replace("\u00a0","").replace(" ","").replace(",",".")
    if not s:
        return None
    try:
        n=Decimal(s)
        return n.quantize(Decimal("0.01"))
    except InvalidOperation:
        return None

def read_scrapes(path):
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("rows"),list):
        raise ValueError(f"Bad scrape file: {path.name}")
    return data["rows"]

def field(el,tag):
    return (el.findtext(tag) or "").strip()

def main():
    tree=ET.parse(XML_IN)
    root=tree.getroot()
    items_parent=root.find("./items")
    categories_parent=root.find("./catalog/categories")
    if items_parent is None or categories_parent is None:
        raise ValueError("Source XML has unexpected structure.")
    old_rows=read_scrapes(OLD_DATA)
    transit_rows=read_scrapes(TRANSIT_DATA)
    combined=defaultdict(list)
    for row in old_rows+transit_rows:
        code=str(row.get("code","")).strip()
        if code.isdigit():
            combined[code].append(row)

    original_categories={}
    for category in list(categories_parent.findall("category")):
        pid=(category.get("portal_id") or category.get("id") or "").strip()
        original_categories[pid]=(category.text or "").strip()

    # Build a product-code to existing XML item index.
    xml_items=list(items_parent.findall("item"))
    source_by_code={}
    for row in xml_items:
        item_id=(row.get("id") or "").strip()
        m=re.fullmatch(r"BP-(\d+)",item_id)
        if m:
            source_by_code[m.group(1)]=row

    # Portal category 151406 is used by six existing products but missing from the old category table.
    inferred_category_labels=[]
    if "151406" not in original_categories:
        original_categories["151406"]="Рукавички господарські"
        inferred_category_labels.append("151406")
    # Rebuild the exact portal category structure: 3 parents + all source categories used by products.
    missing_categories=sorted(set(original_categories)-set(PORTAL_TO_SUB))
    extra_categories=sorted(set(PORTAL_TO_SUB)-set(original_categories))
    if missing_categories or extra_categories:
        raise ValueError(f"Category map does not match source catalogue: missing={missing_categories}; extra={extra_categories}")
    for child in list(categories_parent):
        categories_parent.remove(child)
    for parent_id,parent_name,portal_ids in PARENT_GROUPS:
        parent=ET.SubElement(categories_parent,"category",{"id":parent_id})
        parent.text=parent_name
        for portal_id in portal_ids:
            attrs={"id":PORTAL_TO_SUB[portal_id],"parentId":parent_id,"portal_id":portal_id}
            sub=ET.SubElement(categories_parent,"category",attrs)
            sub.text=original_categories[portal_id]

    kept=[]
    excluded=[]
    updated_prices=0
    fallback_stock=0
    verified_stock=0
    unverified_prices=0
    price_conflicts=[]
    stock_conflicts=[]
    items_by_source={}

    # Keep every item with physical Lubny stock >=5 OR any quantity in transit.
    # Prom quantity is the sum of Lubny stock and in-transit units.
    for item in xml_items:
        product_code=(item.get("id") or "").replace("BP-","",1)
        source_rows=combined.get(product_code,[])
        existing_stock=int(field(item,"quantity_in_stock") or 0)

        if source_rows:
            physical_values=[int(r.get("stock",0) or 0) for r in source_rows]
            transit_values=[int(r.get("transit",0) or 0) for r in source_rows]
            physical=max(physical_values,default=existing_stock)
            in_transit=max(transit_values,default=0)
            verified_stock+=1
            if len(set(physical_values))>1:
                stock_conflicts.append({"code":product_code,"values":sorted(set(physical_values))})
        else:
            physical=existing_stock
            in_transit=0
            fallback_stock+=1

        total=physical+in_transit
        portal_id=field(item,"portal_category_id")
        child_id=PORTAL_TO_SUB.get(portal_id)
        if not child_id:
            raise ValueError(f"Product {product_code} has unmapped portal category {portal_id!r}.")

        candidate_prices=[]
        for r in source_rows:
            p=clean_money(r.get("price"))
            if p is not None and p>0:
                candidate_prices.append((r.get("runId",""),p))

        # Exclude low Lubny stock only when nothing is on the way.
        if physical<5 and in_transit==0:
            excluded.append({
                "code":product_code,"name":field(item,"name"),
                "vendor_code":field(item,"vendorCode"),"portal_category_id":portal_id,
                "lubny_stock":physical,"in_transit":in_transit,"total":total,
                "regular_price_captured":bool(candidate_prices)
            })
            items_parent.remove(item)
            continue

        cat_el=item.find("categoryId")
        if cat_el is None:
            cat_el=ET.SubElement(item,"categoryId")
        cat_el.text=child_id

        qty=item.find("quantity_in_stock")
        if qty is None:
            qty=ET.SubElement(item,"quantity_in_stock")
        qty.text=str(total)

        # Keep explicit diagnostic quantities in this draft for audit.
        for tag,value in (("draft_lubny_stock",physical),("draft_in_transit",in_transit)):
            node=item.find(tag)
            if node is None:
                node=ET.SubElement(item,tag)
            node.text=str(value)

        avail=item.find("available")
        if avail is None:
            avail=ET.SubElement(item,"available")

        if candidate_prices:
            chosen=candidate_prices[-1][1]
            distinct=sorted({str(p) for _,p in candidate_prices})
            if len(distinct)>1:
                price_conflicts.append({"code":product_code,"values":distinct,"selected":str(chosen)})
            price_el=item.find("priceuah")
            if price_el is None:
                price_el=ET.SubElement(item,"priceuah")
            price_el.text=f"{chosen:.2f}"
            price_status="regular_price_verified"
            avail.text="true"
            updated_prices+=1
        else:
            # Do not leave the old +46% price in a file that could be mistaken for final.
            price_el=item.find("priceuah")
            if price_el is None:
                price_el=ET.SubElement(item,"priceuah")
            price_el.text=""
            price_status="regular_price_pending"
            avail.text="false"
            unverified_prices+=1

        status_el=item.find("draft_price_status")
        if status_el is None:
            status_el=ET.SubElement(item,"draft_price_status")
        status_el.text=price_status

        # Never send promotions or old crossed-out-price fields.
        promotion_tags_removed=0
        for tag in ("oldprice","old_price","price_old","sale_price","discount_price","promo_price"):
            for node in list(item.findall(tag)):
                item.remove(node)
                promotion_tags_removed+=1

        kept.append({
            "code":product_code,"name":field(item,"name"),"vendor_code":field(item,"vendorCode"),
            "portal_category_id":portal_id,"category_id":child_id,
            "lubny_stock":physical,"in_transit":in_transit,"total":total,
            "supplier_regular_price_captured":bool(candidate_prices),
            "promo_price_verified":False,"price_status":price_status,
            "image_url":field(item,"image")
        })
        items_by_source[product_code]=item

    # Add an explicit machine-readable marker inside XML: this file must not be imported yet.
    root.insert(0,ET.Comment(" WORKING DRAFT — NOT READY FOR PROM IMPORT. Quantity = Lubny + in-transit. Products with unverified regular price are unavailable with blank price. No promotions are transmitted. "))

    OUT_DIR.mkdir(parents=True,exist_ok=True)
    ET.indent(tree,space="  ")
    tree.write(OUT_XML,encoding="utf-8",xml_declaration=True)

    # Validate generated XML and collect integrity checks.
    check=ET.parse(OUT_XML).getroot()
    output_items=check.findall("./items/item")
    output_categories=check.findall("./catalog/categories/category")
    images=sum(bool(field(x,"image")) for x in output_items)
    descriptions=sum(bool(field(x,"description")) for x in output_items)
    skus=sum(bool(field(x,"vendorCode")) for x in output_items)
    prices=sum(bool(field(x,"priceuah")) for x in output_items)
    total_groups=len(PARENT_GROUPS)
    total_subgroups=len(PORTAL_TO_SUB)
    report={
      "status":"NOT_READY_FOR_PROM_IMPORT",
      "source_file":"docs/budpostach.xml (main branch snapshot)",
      "input_xml_items":len(xml_items),
      "output_xml_items":len(output_items),
      "removed_low_lubny_stock_without_transit":len(excluded),
      "retained_because_in_transit_positive":sum(1 for x in kept if x["lubny_stock"]<5 and x["in_transit"]>0),
      "quantity_rule":"quantity_in_stock = Lubny physical stock + in-transit; keep if Lubny stock >=5 OR in-transit >0; remove only if Lubny stock <5 and in-transit = 0",
      "stock_source_confirmed_rows":verified_stock,
      "stock_fallback_rows_unverified":fallback_stock,
      "stock_rule":"Keep if Lubny stock >=5 OR in-transit >0; Prom quantity equals their sum.",
      "supplier_regular_prices_updated_1_to_1":updated_prices,
      "prices_left_unverified":unverified_prices,
      "price_conflict_codes":len(price_conflicts),
      "stock_conflict_codes":len(stock_conflicts),
      "sale_prices_verified":False,
      "promotions_transmitted":0,
      "oldprice_fields_added":0,
      "items_marked_unavailable_due_to_missing_regular_price":unverified_prices,
      "category_parents":total_groups,
      "category_subgroups":total_subgroups,
      "category_parent_names":[g[1] for g in PARENT_GROUPS],
      "category_nodes_total":len(output_categories),
      "inferred_category_labels":inferred_category_labels,
      "mapped_source_category_ids":len(PORTAL_TO_SUB),
      "unmapped_source_categories":[{"portal_id":k,"name":v} for k,v in original_categories.items() if k not in PORTAL_TO_SUB],
      "items_with_image_field":images,
      "items_with_description":descriptions,
      "items_with_vendor_code":skus,
      "items_with_price_field":prices,
      "items_with_empty_price":len(output_items)-prices,
      "items_available":sum(field(x,"available")=="true" for x in output_items),
      "image_urls_http_checked":False,
      "new_scraped_codes_not_in_existing_xml":len(set(combined)-set(source_by_code)),
      "new_scraped_codes_missing_from_feed":[{"code":code,"name":next((r.get("name","") for r in combined[code] if r.get("name")),""),"category":next((r.get("category","") for r in combined[code] if r.get("category")),""),"regular_price":next((r.get("price","") for r in reversed(combined[code]) if r.get("price")),""),"lubny_stock":max((int(r.get("stock",0) or 0) for r in combined[code]),default=0),"in_transit":max((int(r.get("transit",0) or 0) for r in combined[code]),default=0)} for code in sorted(set(combined)-set(source_by_code))],
      "excluded_examples":excluded[:100],
      "all_excluded_products":excluded,
      "price_conflicts":price_conflicts[:100],
      "stock_conflicts":stock_conflicts[:100],
      "retained_stock_audit":kept,
      "notes":[
        "This is an intermediate working file, not suitable for Prom import.",
        "Captured supplier prices are regular/list prices (the crossed-out old price where a sale was displayed); no promotional price or oldprice field is transmitted.",
        "For 403 items the correct regular price has not yet been captured: price is blank and available=false so the old +46% value is not carried forward.",
        "For 440 rows stock is still fallback from the previous XML snapshot; in-transit values for those rows have not been verified.",
        "All image fields and descriptions exist in the source XML, but image URL availability has not been tested.",
        "The source extracts cover only a portion of the catalogue; 457 scraped codes absent from the current XML are listed but not added because the complete Prom item mapping has not been independently verified."
      ]
    }
    OUT_REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    with OUT_DIR.joinpath("review_queue.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=["code1C","vendorCode","name","status","lubny_stock","in_transit","quantity_in_stock","supplier_regular_price_captured","price_status","promo_price_transmitted","portal_category_id","category","image_url"])
        writer.writeheader()
        for row in kept:
            writer.writerow({"code1C":row.get("code"),"vendorCode":row.get("vendor_code"),"name":row.get("name"),"status":"retained; price verified" if row.get("supplier_regular_price_captured") else "retained; regular price pending; unavailable","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"quantity_in_stock":row.get("total"),"supplier_regular_price_captured":row.get("supplier_regular_price_captured"),"price_status":row.get("price_status"),"promo_price_transmitted":False,"portal_category_id":row.get("portal_category_id"),"image_url":row.get("image_url")})
        for row in excluded:
            writer.writerow({"code1C":row.get("code"),"vendorCode":row.get("vendor_code"),"name":row.get("name"),"status":"excluded: Lubny stock <5 and in-transit =0","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"quantity_in_stock":row.get("total"),"supplier_regular_price_captured":row.get("regular_price_captured"),"price_status":"not_needed","promo_price_transmitted":False,"portal_category_id":row.get("portal_category_id")})
        for row in report["new_scraped_codes_missing_from_feed"]:
            writer.writerow({"code1C":row.get("code"),"name":row.get("name"),"status":"newly scraped; absent from current XML; mapping needed","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"quantity_in_stock":row.get("lubny_stock",0)+row.get("in_transit",0),"supplier_regular_price_captured":bool(row.get("regular_price")),"price_status":"regular_price_captured_but_product_mapping_pending","promo_price_transmitted":False,"category":row.get("category")})
    OUT_README.write_text(
      "БУДПОСТАЧ — ПРОМІЖНИЙ XML-ФІД\n"
      "СТАТУС: НЕ ГОТОВИЙ ДО ІМПОРТУ В PROM\n\n"
      "Що зроблено:\n"
      "- товар виключається лише якщо залишок у Лубнах менше 5 і товару немає в дорозі;\n"
      "- quantity_in_stock = залишок у Лубнах + кількість у дорозі;\n"
      "- використовується звичайна роздрібна ціна постачальника; якщо є знижка — береться закреслена стара ціна;\n"
      "- акційні ціни та oldprice не передаються;\n"
      "- структура категорій: 3 батьківські групи та 64 підкатегорії; одну (151406) додано за товарами, назву треба звірити з сайтом;\n"
      "- позиції без перевіреної звичайної ціни мають порожню ціну та available=false.\n\n"
      "Що ще не готово:\n"
      "- для частини позицій звичайну ціну ще треба зібрати;\n"
      "- залишки та «В дорозі» для частини позицій ще не підтверджені свіжим витягом;\n"
      "- 457 нових кодів із витягів ще не додані до XML, потрібне повне зіставлення ID/артикулу/категорії;\n"
      "- не перевірено фактичну доступність кожного фото;\n"
      "- потрібна фінальна перевірка імпорту Prom.\n\n"
      "Не імпортуйте цей файл у Prom до завершення перевірок.\n",
      encoding="utf-8"
    )
    print(json.dumps({k:v for k,v in report.items() if k not in ("retained_stock_audit","excluded_examples","price_conflicts","stock_conflicts")},ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()

# Build attempt marker: isolated draft only.
