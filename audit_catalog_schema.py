#!/usr/bin/env python3
"""Read-only, redacted inspection of Budpostach's authenticated catalog feed. Recheck after secret update."""
import json
import os
from urllib.request import Request, urlopen

budpostach_url = os.environ.get("BUDPOSTACH_CATALOG_URL", "").strip()
postgres_url = os.environ.get("POSTGRES_CATALOG_URL", "").strip()
if budpostach_url.startswith("https://"):
    url = budpostach_url
    print("SECRET_STATUS: BUDPOSTACH_CATALOG_URL is present")
elif postgres_url.startswith("https://"):
    url = postgres_url
    print("SECRET_STATUS: POSTGRES_CATALOG_URL is present; expected BUDPOSTACH_CATALOG_URL is absent")
else:
    raise SystemExit("SECRET_STATUS: neither expected catalog secret name is present as an HTTPS URL.")

request = Request(url, headers={
    "User-Agent": "Budpostach-Schema-Audit/1.0",
    "Accept": "application/json",
})
try:
    with urlopen(request, timeout=90) as response:
        raw_body = response.read()
        http_status = response.status
        content_type = response.headers.get("Content-Type", "unknown").split(";")[0]
except Exception as exc:
    # Never print the URL or exception text: the URL contains a private access key.
    raise SystemExit(f"CATALOG_FETCH_FAILED: {type(exc).__name__}")

try:
    payload = json.loads(raw_body.decode("utf-8-sig"))
except Exception:
    prefix = raw_body.lstrip()[:24].lower()
    if not raw_body:
        body_kind = "EMPTY"
    elif prefix.startswith(b"<!doctype html") or prefix.startswith(b"<html"):
        body_kind = "HTML_DOCUMENT"
    elif prefix.startswith(b"<"):
        body_kind = "XML_OR_HTML"
    else:
        body_kind = "NON_JSON_BODY"
    raise SystemExit(
        f"CATALOG_RESPONSE_FORMAT: {body_kind}; HTTP_STATUS={http_status}; "
        f"CONTENT_TYPE={content_type}; BODY_BYTES={len(raw_body)}"
    )

if not isinstance(payload, dict) or payload.get("ok") is not True:
    safe_keys = sorted(k for k in payload.keys() if not any(t in k.lower() for t in ("key","token","secret","auth"))) if isinstance(payload, dict) else []
    raise SystemExit("CATALOG_RESPONSE_INVALID; safe_top_keys=" + json.dumps(safe_keys))

cat = payload.get("cat")
if not isinstance(cat, dict):
    raise SystemExit("CATALOG_RESPONSE_HAS_NO_CAT_OBJECT")

products = cat.get("D") or []
cities = cat.get("RG") or []
print("SECRET_STATUS: PRESENT_AND_VALID")
print("CATALOG_TOP_KEYS:", json.dumps(sorted(k for k in cat if not any(t in k.lower() for t in ("key","token","secret","auth"))), ensure_ascii=False))
print("PRODUCT_COUNT:", len(products))
print("CITY_LIST:", json.dumps(cities, ensure_ascii=False))
if not isinstance(products, list) or not products:
    raise SystemExit("CATALOG_HAS_NO_PRODUCTS")

all_keys = sorted({str(k) for p in products if isinstance(p, dict) for k in p
                   if not any(t in str(k).lower() for t in ("key","token","secret","auth"))})
print("ALL_PRODUCT_KEYS:", json.dumps(all_keys, ensure_ascii=False))

def safe_product(p):
    out = {}
    for key, value in p.items():
        if any(t in str(key).lower() for t in ("key","token","secret","auth","password","cookie")):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value
        elif isinstance(value, list):
            out[key] = {"type": "list", "len": len(value), "sample": value[:16]}
        elif isinstance(value, dict):
            out[key] = {"type": "dict", "keys": sorted(value.keys())[:30]}
        else:
            out[key] = {"type": type(value).__name__}
    return out

# Find representative rows by supplier code1C where possible.
wanted = {"126336", "142540", "138080", "147981", "163074", "104157", "122628"}
found = set()
for product in products:
    if not isinstance(product, dict):
        continue
    identifiers = {str(product.get(k, "")).strip() for k in ("a", "id", "code1C", "code", "sku", "i")}
    hit = identifiers & wanted
    if hit:
        for code in sorted(hit):
            if code in wanted and code not in found:
                print("SAMPLE_PRODUCT_FOR_CODE_" + code + ":", json.dumps(safe_product(product), ensure_ascii=False, sort_keys=True))
                found.add(code)
    if found == wanted:
        break
print("MATCHED_SAMPLE_CODES:", json.dumps(sorted(found), ensure_ascii=False))
# Print safe key/value shape of first 3 rows as fallback.
for index, product in enumerate(p for p in products if isinstance(p, dict)):
    if index >= 3:
        break
    print(f"PRODUCT_SAMPLE_{index}:", json.dumps(safe_product(product), ensure_ascii=False, sort_keys=True))
