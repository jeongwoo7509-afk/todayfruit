"""쿠팡 파트너스 검색 API로 과일별 상품을 받아 kg당 가격순으로 data/coupang.json에 저장.
키는 환경변수 CP_ACCESS_KEY, CP_SECRET_KEY."""
import os, json, re, time, hmac, hashlib, urllib.request, urllib.parse

AK = os.environ["CP_ACCESS_KEY"].strip(); SK = os.environ["CP_SECRET_KEY"].strip()
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = "/v2/providers/affiliate_open_api/apis/openapi/v1/products/search"


def search(kw):
    q = urllib.parse.urlencode({"keyword": kw, "limit": 10})
    dt = time.strftime("%y%m%d", time.gmtime()) + "T" + time.strftime("%H%M%S", time.gmtime()) + "Z"
    sig = hmac.new(SK.encode(), (dt + "GET" + PATH + q).encode(), hashlib.sha256).hexdigest()
    auth = f"CEA algorithm=HmacSHA256, access-key={AK}, signed-date={dt}, signature={sig}"
    r = urllib.request.urlopen(urllib.request.Request("https://api-gateway.coupang.com" + PATH + "?" + q,
                                                      headers={"Authorization": auth}), timeout=30)
    return json.loads(r.read().decode("utf-8")).get("data", {}).get("productData") or []


def kg_of(name):
    m = re.findall(r"(\d+(?:\.\d+)?)\s*(kg|KG|Kg|g)(?![a-z])", name)
    if not m:
        return None
    v, u = m[-1]
    kg = float(v) / (1000 if u == "g" else 1)
    return kg if 0.2 <= kg <= 30 else None


def main():
    fruits = json.load(open(os.path.join(HERE, "content", "fruits.json"), encoding="utf-8"))
    out = {}
    for fid, f in fruits.items():
        must = f.get("must", [f["name"]])
        rows = []
        for kw in f.get("coupang", [])[:2]:
            try:
                items = search(kw)
            except Exception as e:
                print(fid, kw, "실패", type(e).__name__); continue
            for p in items:
                nm = p.get("productName", ""); pr = p.get("productPrice")
                if not pr or not any(w in nm for w in must):
                    continue
                kg = kg_of(nm)
                rows.append({"name": nm, "price": pr, "kg": kg, "per_kg": round(pr / kg) if kg else None,
                             "url": p.get("productUrl"), "img": p.get("productImage"), "rocket": bool(p.get("isRocket"))})
            time.sleep(2)
        seen, uniq = set(), []
        for r in sorted(rows, key=lambda r: (r["per_kg"] is None, r["per_kg"] or 0)):
            if r["name"] in seen:
                continue
            seen.add(r["name"]); uniq.append(r)
        out[fid] = uniq[:3]
        print(fid, len(uniq))
    json.dump(out, open(os.path.join(HERE, "data", "coupang.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()
