#!/usr/bin/env python3
import json, os
from urllib.request import Request, urlopen

url=os.environ.get("BUDPOSTACH_CATALOG_URL","").strip()
if not url.startswith("https://"):
    raise SystemExit("Catalog secret is missing or is not HTTPS.")
req=Request(url,headers={"User-Agent":"Budpostach-Schema-Audit/1.0","Accept":"application/json"})
with urlopen(req,timeout=90) as response:
    payload=json.loads(response.read().decode("utf-8-sig"))
if payload.get("ok") is not True or not isinstance(payload.get("cat"),dict):
    raise SystemExit("Catalog response is not valid.")
cat=payload["cat"]
products=cat.get("D") or []
cities=cat.get("RG") or []
print("CATALOG_TOP_KEYS:", sorted(cat.keys()))
print("PRODUCT_COUNT:",len(products))
print("CITY_LIST:",json.dumps(cities,ensure_ascii=False))
if not products:
    raise SystemExit("Catalog has no products.")
for index, product in enumerate(products[:8]):
    print(f"PRODUCT_{index}_KEYS:", sorted(product.keys()))
    compact={}
    for key,value in product.items():
        if isinstance(value,(str,int,float,bool)) or value is None:
            compact[key]=value
        elif isinstance(value,list):
            compact[key]={"type":"list","len":len(value),"sample":value[:12]}
        elif isinstance(value,dict):
            compact[key]={"type":"dict","keys":sorted(value.keys())[:20]}
        else:
            compact[key]={"type":type(value).__name__}
    print(f"PRODUCT_{index}_SAMPLE:",json.dumps(compact,ensure_ascii=False,sort_keys=True))
# Detect keys that appear only on some product objects.
all_keys=sorted({key for p in products if isinstance(p,dict) for key in p})
print("ALL_PRODUCT_KEYS:",all_keys)
