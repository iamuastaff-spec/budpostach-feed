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

# 3 parent groups and exactly 26 general subgroups.
GROUPS=[
 ("bp-parent-posud","Посуд",[
  ("bp-sub-01","Посуд для сервірування",["152201","152202","152206","152207"]),
  ("bp-sub-02","Чашки і кружки",["152103"]),
  ("bp-sub-03","Келихи та фужери",["152108"]),
  ("bp-sub-04","Графини, глечики та питні набори",["152102"]),
  ("bp-sub-05","Заварювальні чайники та френч-преси",["152208"]),
  ("bp-sub-06","Турки та кавоварки",["6300406","15020801"]),
  ("bp-sub-07","Пляшки для напоїв і води",["152221"]),
  ("bp-sub-08","Каструлі, сковорідки та чайники",["15230304","15230305","15230307","15230316","15230319"]),
  ("bp-sub-09","Кришки та ручки для посуду",["15230302"]),
  ("bp-sub-10","Ножі, ножиці та столові прибори",["152301","15230410","15230412","15021102"]),
  ("bp-sub-11","Кухонне приладдя",["15230413","15230416","15230422"]),
  ("bp-sub-12","Форми для випічки та запікання",["15230414"]),
  ("bp-sub-13","Кухонні аксесуари",["152904","15230403","15230406","15230415","15230420","15230423","15230455"]),
  ("bp-sub-14","Контейнери для зберігання",["150204"]),
  ("bp-sub-15","Гриль, барбекю, кошики та вази",["1506","152302","1708","172805"]),
 ]),
 ("bp-parent-tekstyl","Текстиль",[
  ("bp-sub-16","Кухонний і столовий текстиль",["40303","40505","4050705"]),
  ("bp-sub-17","Рушники",["40305","40502"]),
  ("bp-sub-18","Пледи, ковдри та подушки",["40501","40602","40603"]),
 ]),
 ("bp-parent-klining","Клінінг",[
  ("bp-sub-19","Щітки та скребки",["121250","151405","151605"]),
  ("bp-sub-20","Серветки та ганчірки",["151403"]),
  ("bp-sub-21","Губки та мочалки",["151409","154007"]),
  ("bp-sub-22","Швабри, віники та совки",["151401","151418","151419","151420"]),
  ("bp-sub-23","Відра та тази",["151407","151413"]),
  ("bp-sub-24","Ванна й туалет",["154008","154010"]),
  ("bp-sub-25","Дозатори та ємності",["151415","154103"]),
  ("bp-sub-26","Прання й прасування",["151602","151607"]),
 ]),
]

PORTAL_TO_SUB={}
SUB_INFO={}
for parent_id,parent_name,subs in GROUPS:
    for sub_id,sub_name,portal_ids in subs:
        SUB_INFO[sub_id]=(parent_id,sub_name,parent_name)
        for pid in portal_ids:
            PORTAL_TO_SUB[pid]=sub_id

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

    # Rebuild a clear hierarchy without discarding the source category ID.
    for child in list(categories_parent):
        categories_parent.remove(child)
    for parent_id,parent_name,subs in GROUPS:
        parent=ET.SubElement(categories_parent,"category",{"id":parent_id})
        parent.text=parent_name
        for sub_id,sub_name,portal_ids in subs:
            attrs={"id":sub_id,"parentId":parent_id}
            if portal_ids:
                attrs["portal_ids"]=",".join(portal_ids)
            sub=ET.SubElement(categories_parent,"category",attrs)
            sub.text=sub_name

    kept=[]
    excluded=[]
    updated_prices=0
    fallback_stock=0
    verified_stock=0
    unverified_prices=0
    price_conflicts=[]
    stock_conflicts=[]
    items_by_source={}

    # Remove item records that do not meet the combined Lubny + in-transit threshold.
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
        if total<5:
            excluded.append({"code":product_code,"name":field(item,"name"),"vendor_code":field(item,"vendorCode"),"portal_category_id":field(item,"portal_category_id"),"lubny_stock":physical,"in_transit":in_transit,"total":total})
            items_parent.remove(item)
            continue

        portal_id=field(item,"portal_category_id")
        sub_id=PORTAL_TO_SUB.get(portal_id)
        if not sub_id:
            # Do not silently discard. Keep it under a generic kitchen group and flag it.
            sub_id="bp-sub-13"
        cat_el=item.find("categoryId")
        if cat_el is None:
            cat_el=ET.SubElement(item,"categoryId")
        cat_el.text=sub_id

        qty=item.find("quantity_in_stock")
        if qty is None:
            qty=ET.SubElement(item,"quantity_in_stock")
        # Prom quantity represents operational availability, while the threshold is checked above.
        qty.text="100"
        avail=item.find("available")
        if avail is None:
            avail=ET.SubElement(item,"available")
        avail.text="true"

        # Use supplier's captured regular/list price, never the former +46% calculation.
        # Promotional/sale prices were not captured in these extracts and remain unverified.
        candidate_prices=[]
        for r in source_rows:
            p=clean_money(r.get("price"))
            if p is not None and p>0:
                candidate_prices.append((r.get("runId",""),p))
        if candidate_prices:
            # Rows from the transit-filtered pass are later in the merged list; prefer the last value.
            chosen=candidate_prices[-1][1]
            distinct=sorted({str(p) for _,p in candidate_prices})
            if len(distinct)>1:
                price_conflicts.append({"code":product_code,"values":distinct,"selected":str(chosen)})
            price_el=item.find("priceuah")
            if price_el is None:
                price_el=ET.SubElement(item,"priceuah")
            price_el.text=f"{chosen:.2f}"
            updated_prices+=1
        else:
            unverified_prices+=1

        kept.append({"code":product_code,"name":field(item,"name"),"vendor_code":field(item,"vendorCode"),"portal_category_id":portal_id,
                     "lubny_stock":physical,"in_transit":in_transit,"total":total,
                     "supplier_regular_price_captured":bool(candidate_prices),
                     "promo_price_verified":False,"image_url":field(item,"image")})
        items_by_source[product_code]=item

    # Add an explicit machine-readable marker inside XML: this file must not be imported yet.
    root.insert(0,ET.Comment(" WORKING DRAFT — NOT READY FOR PROM IMPORT. Promo prices, complete catalog coverage and every image URL still require verification. "))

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
    total_groups=len(GROUPS)
    total_subgroups=sum(len(g[2]) for g in GROUPS)
    report={
      "status":"NOT_READY_FOR_PROM_IMPORT",
      "source_file":"docs/budpostach.xml (main branch snapshot)",
      "input_xml_items":len(xml_items),
      "output_xml_items":len(output_items),
      "removed_below_5_lubny_plus_transit":len(excluded),
      "stock_source_confirmed_rows":verified_stock,
      "stock_fallback_rows_unverified":fallback_stock,
      "stock_rule":"Lubny stock + captured in-transit >= 5; quantity_in_stock in this draft set to 100",
      "supplier_regular_prices_updated_1_to_1":updated_prices,
      "prices_left_unverified":unverified_prices,
      "price_conflict_codes":len(price_conflicts),
      "stock_conflict_codes":len(stock_conflicts),
      "sale_prices_verified":False,
      "oldprice_fields_added":0,
      "category_parents":total_groups,
      "category_subgroups":total_subgroups,
      "category_nodes_total":len(output_categories),
      "mapped_source_category_ids":len(PORTAL_TO_SUB),
      "unmapped_source_categories":[{"portal_id":k,"name":v} for k,v in original_categories.items() if k not in PORTAL_TO_SUB],
      "items_with_image_field":images,
      "items_with_description":descriptions,
      "items_with_vendor_code":skus,
      "items_with_price_field":prices,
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
        "The saved extracts contain regular/list prices; exact promotional prices and crossed-out oldprice pairs were not captured.",
        "All image fields and descriptions exist in the source XML, but image URL availability has not been tested.",
        "The source extracts cover only a portion of the catalogue; unmatched source XML rows retain previous stock values and are flagged as fallback.",
        "Products found in scrapes but absent from the existing XML were not added because their complete Prom mapping was not independently verified."
      ]
    }
    OUT_REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    with OUT_DIR.joinpath("review_queue.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=["code1C","vendorCode","name","status","lubny_stock","in_transit","total","supplier_regular_price_captured","promo_price_verified","portal_category_id","category","image_url"])
        writer.writeheader()
        for row in kept:
            writer.writerow({"code1C":row.get("code"),"vendorCode":row.get("vendor_code"),"name":row.get("name"),"status":"retained; stock from scrape" if row.get("code") in combined else "retained; stock fallback from old XML","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"total":row.get("total"),"supplier_regular_price_captured":row.get("supplier_regular_price_captured"),"promo_price_verified":False,"portal_category_id":row.get("portal_category_id"),"image_url":row.get("image_url")})
        for row in excluded:
            writer.writerow({"code1C":row.get("code"),"vendorCode":row.get("vendor_code"),"name":row.get("name"),"status":"excluded: combined stock below 5","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"total":row.get("total"),"supplier_regular_price_captured":False,"promo_price_verified":False,"portal_category_id":row.get("portal_category_id")})
        for row in report["new_scraped_codes_missing_from_feed"]:
            writer.writerow({"code1C":row.get("code"),"name":row.get("name"),"status":"newly scraped; absent from current XML; mapping needed","lubny_stock":row.get("lubny_stock"),"in_transit":row.get("in_transit"),"total":row.get("lubny_stock",0)+row.get("in_transit",0),"supplier_regular_price_captured":bool(row.get("regular_price")),"promo_price_verified":False,"category":row.get("category")})
    OUT_README.write_text(
      "БУДПОСТАЧ — ПРОМІЖНИЙ XML-ФІД\n"
      "СТАТУС: НЕ ГОТОВИЙ ДО ІМПОРТУ В PROM\n\n"
      "Що зроблено:\n"
      "- прибрано товари, що не проходять поріг Лубни + В дорозі >= 5;\n"
      "- для товарів, що залишилися, quantity_in_stock встановлено 100;\n"
      "- для зібраних позицій ціни замінено на зафіксовану звичайну ціну постачальника;\n"
      "- створено 3 батьківські групи та 26 підгруп;\n"
      "- збережено наявні артикули, назви, фото-посилання та описи.\n\n"
      "Що ще не готово:\n"
      "- не зібрано акційні ціни та старі перекреслені ціни;\n"
      "- не перевірено фактичну доступність кожного фото;\n"
      "- залишки для частини товарів взяті зі старого XML, а не з нового витягу;\n"
      "- товари з нових витягів, яких не було в старому XML, не додані;\n"
      "- потрібна фінальна перевірка сумісності структури XML з імпортом Prom.\n\n"
      "Не імпортуйте цей файл у Prom до завершення перевірок.\n",
      encoding="utf-8"
    )
    print(json.dumps({k:v for k,v in report.items() if k not in ("retained_stock_audit","excluded_examples","price_conflicts","stock_conflicts")},ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()

# Build attempt marker: isolated draft only.
