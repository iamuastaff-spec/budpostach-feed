import csv, glob, json, re, xml.etree.ElementTree as ET
from pathlib import Path
from decimal import Decimal, InvalidOperation

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
BASE=ROOT/"docs"/"budpostach.xml"
OUT=ROOT/"docs"/"budpostach_manual.xml"
REPORT=ROOT/"manual_feed_report.json"

PARENTS={"9000001":"Посуд","9000002":"Текстиль","9000003":"Клінінг"}
CATS={
"910001":("Сковорідки","9000001"),"910002":("Каструлі та ковші","9000001"),
"910003":("Чайники та кавоварки","9000001"),"910004":("Ножі","9000001"),
"910005":("Кухонні аксесуари","9000001"),"910006":("Форми для випікання","9000001"),
"910007":("Тарілки та салатники","9000001"),"910008":("Чашки та кухлі","9000001"),
"910009":("Питне скло","9000001"),"910010":("Ємності та контейнери","9000001"),
"910011":("Пляшки та термоси","9000001"),"910012":("Столові прилади","9000001"),
"910013":("Кришки","9000001"),"910014":("Барбекю","9000001"),"910015":("Вази","9000001"),
"920002":("Рушники","9000002"),"920003":("Пледи","9000002"),
"920004":("Ковдри та подушки","9000002"),"920005":("Скатертини","9000002"),
"920006":("Сервірувальні килимки","9000002"),
"930001":("Швабри, віники, совки","9000003"),"930002":("Щітки та склоочисники","9000003"),
"930003":("Серветки, губки, рукавички","9000003"),"930004":("Ванна кімната","9000003"),
"930005":("Тази та відра","9000003"),"930006":("Зберігання та догляд за одягом","9000003")}
PORTAL={
"1506":"910014","1708":"910010","40303":"920002","40305":"920002","40501":"920003","40502":"920002","40505":"920005","40602":"920004","40603":"920004",
"121250":"930002","150204":"910010","151401":"930001","151403":"930003","151405":"930002","151406":"930003","151407":"930005","151409":"930003","151413":"930005","151415":"930004","151418":"930001","151419":"930001","151420":"930002","151602":"930006","151605":"930006","151607":"930006",
"152102":"910009","152103":"910008","152108":"910009","152201":"910007","152202":"910007","152206":"910012","152207":"910005","152208":"910003","152221":"910011","152301":"910012","152302":"910014","152904":"910005","154007":"930004","154008":"930004","154010":"930004","154103":"930006","172805":"910015","4050705":"920006","6300406":"910003","15020801":"910003","15021102":"910004","15230302":"910013","15230304":"910001","15230305":"910003","15230307":"910002",
"15230316":"910002","15230319":"910003","15230403":"910005","15230406":"910005","15230410":"910004","15230412":"910004","15230413":"910005","15230414":"910006","15230415":"910005","15230416":"910005","15230420":"910005","15230422":"910005","15230423":"910005","15230455":"910005"}
PATHS={
"сковорідки":"910001","каструлі та ковші":"910002","чайники та кавоварки":"910003","чайники заварювальні та френч-преси":"910003","ножі":"910004",
"кухонні аксесуари":"910005","форми для випікання":"910006","тарілки та салатники":"910007","скло":"910007","склокераміка":"910007","кам'яна кераміка":"910007","фарфор":"910007",
"чашки та кухлі":"910008","питне скло":"910009","ємності та контейнери":"910010","пластиковий посуд":"910010","пляшки та термоси":"910011","столові прилади":"910012","кришки":"910013","барбекю":"910014","вази":"910015",
"постільна білизна":"920004","рушники":"920002","пледи":"920003","ковдри та подушки":"920004","скатертини":"920005","сервірувальні килимки":"920006",
"швабри, віники, совки":"930001","щітки та склоочисники":"930002","серветки, губки, рукавички":"930003","ванна кімната":"930004","тази та відра":"930005","зберігання та догляд за одягом":"930006"}

def clean(v):
    return " ".join(str(v or "").replace("\x00"," ").split())

def dec(v):
    if v is None: return None
    s=str(v).strip().replace("\u00a0"," ").replace("грн","").replace("₴","").replace("шт","")
    if not s: return None
    s=s.replace(" ","").replace(",",".")
    m=re.search(r"-?\d+(?:\.\d+)?",s)
    if not m: return None
    try: return Decimal(m.group())
    except InvalidOperation: return None

def find_code(fields):
    for i,v in enumerate(fields):
        if re.fullmatch(r"\d{4,6}",str(v).strip()): return i,str(v).strip()
    return None,None

def path_cat(path):
    p=clean(path).casefold()
    if not p: return None
    leaf=p.split(">")[-1].strip()
    for k,v in PATHS.items():
        if leaf==k or k in leaf: return v
    if p.startswith("посуд"): return "910005"
    if p.startswith("текстиль"): return "920004"
    if p.startswith("клінінг"): return "930001"
    return None

def from_obj(o,part,rid):
    code=str(o.get("code1C") or o.get("code") or o.get("id") or "").strip()
    if not re.fullmatch(r"\d{4,6}",code): return None
    return {"code":code,"name":clean(o.get("name")),"path":clean(o.get("category_path")),
      "cur":dec(o.get("current_price",o.get("price_current"))),"old":dec(o.get("crossed_out_price",o.get("price_old"))),
      "reg":dec(o.get("regular_price_uah",o.get("regular_price"))),"stock":dec(o.get("Lubny_stock",o.get("lubny_stock",o.get("stock_lubny")))),
      "transit":dec(o.get("in_transit",o.get("transit"))),"image":clean(o.get("image_src",o.get("image_url",o.get("image")))),
      "part":part,"rid":rid}

def from_line(line,part,rid):
    line=line.strip()
    skip=("category_path","code1C","Summary","Counts per category","Verification:","IMPORTANT:","Settings applied","Unique product","STATUS:","Total products","CSV Data","##","**","```","|")
    if not line or line.startswith(skip): return None
    if "грн" in line and "http" in line:
        m=re.search(r"(?P<code>\d{4,6}),(?P<name>.*?),(?P<cur>\d+,\d{2}) грн,(?P<old>\d+,\d{2}) грн,(?P<stock>\d+) шт,(?P<trans>\d+ шт)?\s*,(?P<img>https?://\S+)",line)
        if m:
            return {"code":m["code"],"name":clean(m["name"]),"path":"","cur":dec(m["cur"]),"old":dec(m["old"]),"reg":None,"stock":dec(m["stock"]),"transit":dec(m["trans"]),"image":m["img"],"part":part,"rid":rid}
    delim=";" if ";" in line else ("|" if "|" in line else ",")
    try: fields=next(csv.reader([line],delimiter=delim,quotechar='"',skipinitialspace=True))
    except Exception: return None
    fields=[x.strip() for x in fields]
    ci,code=find_code(fields)
    if ci is None: return None
    img_i=None
    for i in range(len(fields)-1,ci,-1):
        if fields[i].startswith(("https://","http://","/img/","/e/")): img_i=i; break
    image=fields[img_i] if img_i is not None else ""
    path=fields[0] if ci>0 and ">" in fields[0] else ""
    name=""; cur=old=reg=stock=transit=None
    if delim==";":
        if ci==0:
            if len(fields)>1: name=fields[1]
            if len(fields)>2: reg=dec(fields[2])
            if len(fields)>3: stock=dec(fields[3])
            if len(fields)>4: transit=dec(fields[4])
        elif ci==1 and path:
            if len(fields)>2: name=fields[2]
            if len(fields)>3: reg=dec(fields[3])
            if len(fields)>4: stock=dec(fields[4])
            if len(fields)>5: transit=dec(fields[5])
    elif delim=="|":
        if ci==0 and len(fields)>=4 and dec(fields[1]) is not None:
            reg=dec(fields[1]); stock=dec(fields[2]); transit=dec(fields[3])
        else:
            name=" ".join(fields[ci+1:img_i or len(fields)])
    else:
        if img_i is None or img_i-ci<5: return None
        cur=dec(fields[img_i-4]); old=dec(fields[img_i-3]); stock=dec(fields[img_i-2]); transit=dec(fields[img_i-1])
        name=",".join(fields[ci+1:img_i-4]).strip(" ,")
    return {"code":code,"name":clean(name),"path":clean(path),"cur":cur,"old":old,"reg":reg,"stock":stock,"transit":transit,"image":image,"part":part,"rid":rid}

def merge(db,r):
    c=r["code"]; old=db.get(c)
    if old is None: db[c]=r.copy(); return
    newer=r["part"]>=old["part"]
    for k in ("name","path","image"):
        if r.get(k) and (newer or not old.get(k)): old[k]=r[k]
    for k in ("stock","transit"):
        if r.get(k) is not None and (newer or old.get(k) is None): old[k]=r[k]
    for k in ("cur","old","reg"):
        if r.get(k) is not None and (newer or old.get(k) is None): old[k]=r[k]
    if newer: old["part"]=r["part"]; old["rid"]=r["rid"]

def setv(parent,tag,value):
    el=parent.find(tag)
    if el is not None: parent.remove(el)
    child=ET.SubElement(parent,tag); child.text="" if value is None else str(value)

def money(v): return f"{Decimal(v):.2f}"

def main():
    if not BASE.exists(): raise SystemExit("Base XML docs/budpostach.xml not found")
    base=ET.parse(BASE).getroot()
    base_items=base.findall("./items/item")
    scraped={}; stats={"files":0,"lines":0,"csv_rows":0,"json_rows":0}
    for part,path in enumerate(sorted(glob.glob(str(DATA/"scrape_part*.json"))),1):
        stats["files"]+=1
        try: payload=json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception: continue
        runs=payload if isinstance(payload,list) else [{"id":Path(path).name,"result":str(payload)}]
        for run in runs:
            rid=str(run.get("id",Path(path).name)); raw=run.get("result","")
            if not isinstance(raw,str): raw=str(raw)
            for match in re.finditer(r"```json\s*(\[[\s\S]*?\])\s*```",raw):
                try:
                    for obj in json.loads(match.group(1)):
                        if isinstance(obj,dict):
                            rec=from_obj(obj,part,rid)
                            if rec: merge(scraped,rec); stats["json_rows"]+=1
                except Exception: pass
            for line in raw.splitlines():
                stats["lines"]+=1
                rec=from_line(line,part,rid)
                if rec: merge(scraped,rec); stats["csv_rows"]+=1

    base_by={}; unmapped={}
    for item in base_items:
        code=(item.get("id") or "").replace("BP-","",1)
        if not re.fullmatch(r"\d{4,6}",code): continue
        portal=(item.findtext("portal_category_id") or item.findtext("categoryId") or "").strip()
        if portal not in PORTAL: unmapped[portal]=unmapped.get(portal,0)+1
        base_by[code]=item

    final={}; counts={"stale_stock_excluded":0,"base_updated":0,"new_added":0,"current_price_updated":0,"regular_fallback":0,"below5":0,"unmapped":0,"stale_price_excluded":0,"no_price":0,"no_image":0}
    for code in sorted(set(base_by)|set(scraped),key=int):
        src=base_by.get(code); rec=scraped.get(code)
        if src is not None:
            portal=(src.findtext("portal_category_id") or src.findtext("categoryId") or "").strip()
            cat=PORTAL.get(portal)
        else: cat=path_cat(rec.get("path","")) if rec else None
        if not cat: counts["unmapped"]+=1; continue
        # Only use inventory confirmed in a current manual scrape. Never fall back to stale XML stock.
        if not rec or rec.get("stock") is None:
            counts["stale_stock_excluded"]+=1; continue
        stock=rec["stock"]; transit=rec.get("transit") or Decimal(0)
        if stock+transit<5: counts["below5"]+=1; continue

        if src is not None:
            item=ET.fromstring(ET.tostring(src,encoding="unicode"))
            name=rec.get("name") if rec.get("name") else clean(item.findtext("name"))
            price=rec.get("cur") if rec.get("cur") is not None else rec.get("reg")
            oldprice=rec.get("old")
            if rec.get("cur") is not None: counts["current_price_updated"]+=1
            elif rec.get("reg") is not None: counts["regular_fallback"]+=1
            else: counts["stale_price_excluded"]+=1; continue
            if rec.get("name"): counts["base_updated"]+=1
            image=rec.get("image") if rec.get("image") else item.findtext("image")
            desc=clean(item.findtext("description")) or name+"."
        else:
            name=clean(rec.get("name")); price=rec.get("cur"); oldprice=rec.get("old")
            if price is None:
                price=rec.get("reg")
                if price is not None: counts["regular_fallback"]+=1
            image=rec.get("image"); desc=name+"."
            if not name: continue
            item=ET.Element("item",{"id":f"BP-{code}","selling_type":"r"})
            setv(item,"currencyId","UAH"); setv(item,"vendorCode",code)
            counts["new_added"]+=1
        if price is None or price<=0: counts["no_price"]+=1; continue
        if not image: counts["no_image"]+=1; continue
        setv(item,"name",name); setv(item,"name_ua",name); setv(item,"categoryId",cat)
        setv(item,"portal_category_id",src.findtext("portal_category_id") if src is not None else "")
        setv(item,"priceuah",money(price))
        if oldprice is not None and oldprice>price: setv(item,"oldprice",money(oldprice))
        elif item.find("oldprice") is not None: item.remove(item.find("oldprice"))
        setv(item,"image",image)
        if not item.findtext("vendorCode"): setv(item,"vendorCode",code)
        setv(item,"description",desc or name+"."); setv(item,"description_ua",desc or name+".")
        setv(item,"quantity_in_stock","100"); setv(item,"available","true")
        regs=item.find("regions")
        if regs is None: regs=ET.SubElement(item,"regions")
        for child in list(regs): regs.remove(child)
        setv(regs,"region","Лубни")
        final[code]=item

    shop=ET.Element("shop")
    setv(shop,"name","Budpostach — ручне оновлення Лубни"); setv(shop,"company","Prospera")
    setv(shop,"url","https://budpostach.osadchyvitalia.workers.dev/")
    currencies=ET.SubElement(shop,"currencies"); ET.SubElement(currencies,"currency",{"id":"UAH","rate":"1"})
    catalog=ET.SubElement(shop,"catalog"); categories=ET.SubElement(catalog,"categories")
    for pid,name in PARENTS.items(): ET.SubElement(categories,"category",{"id":pid}).text=name
    for cid,(name,parent) in CATS.items(): ET.SubElement(categories,"category",{"id":cid,"parentId":parent}).text=name
    items=ET.SubElement(shop,"items")
    for code,item in sorted(final.items(),key=lambda x:int(x[0])): items.append(item)
    tree=ET.ElementTree(shop); ET.indent(tree,space="  "); tree.write(OUT,encoding="utf-8",xml_declaration=True)
    root=ET.parse(OUT).getroot()
    ids=[x.get("id") for x in root.findall("./items/item")]
    catids={x.get("id") for x in root.findall("./catalog/categories/category")}
    missing=[x.get("id") for x in root.findall("./items/item") if x.findtext("categoryId") not in catids]
    required=["name","name_ua","categoryId","priceuah","vendorCode","image","description","quantity_in_stock","available"]
    bad=[(x.get("id"),t) for x in root.findall("./items/item") for t in required if not x.findtext(t)]
    if len(ids)!=len(set(ids)) or missing or bad: raise SystemExit("XML validation failed")
    report={"status":"MANUAL_SNAPSHOT_DRAFT","base_products":len(base_items),"unique_scraped_codes":len(scraped),"parse_stats":stats,"final_products":len(final),"categories":len(catids),"counts":counts,"unmapped_portal_categories":unmapped,"validation":{"xml_parses":True,"unique_ids":True,"missing_category_refs":0,"missing_required_fields":0},"note":"One-time manual snapshot only; no automatic API refresh. Every included product has a manually captured Lubny stock value and Lubny+in-transit >= 5; products without a current stock row were excluded. Where a current discounted price was not present in the scrape, the supplier regular price was used as fallback (see counts.regular_fallback). Products without a confirmed image or mapped category were excluded. Review fallback-priced products against active promotions before importing to Prom."}
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))

if __name__=="__main__": main()
