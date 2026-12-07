"""쿠팡 파트너스 검색 API로 과일별 상품을 받아 kg당 가격순으로 data/coupang.json에 저장.
키는 환경변수 CP_ACCESS_KEY, CP_SECRET_KEY.

호출 제한 때문에 한 번 돌 때 최대 MAX_CALLS번만 부른다 (이번 달·다음 달 제철 과일 우선, 나머지는 돌아가며).
실패하면 예전 결과는 그대로 두고, 실패 이유(HTTP 코드·메시지)를 data/coupang_status.json에 남긴다. 키는 절대 기록하지 않음."""
import os, json, re, time, hmac, hashlib, datetime, urllib.request, urllib.parse, urllib.error

RAW_AK = os.environ["CP_ACCESS_KEY"]; RAW_SK = os.environ["CP_SECRET_KEY"]
# 비밀값에 액세스키·시크릿키가 같이 붙여넣어진 경우가 있어, 조각으로 나눠 모양으로 골라낸다
# 액세스키: 8-4-4-4-12 형태(36자), 시크릿키: 40자 영숫자
_toks = [t.strip('"\',;:') for t in (RAW_AK + " " + RAW_SK).split()]
_uuid = [t for t in _toks if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", t)]
_sec = [t for t in _toks if re.fullmatch(r"[0-9a-zA-Z]{40}", t)]
AK = _uuid[0] if _uuid else "".join(RAW_AK.split())
SK = _sec[0] if _sec else "".join(RAW_SK.split())
KEYINFO = {"ak_len": len(AK), "sk_len": len(SK), "pieces": len(_toks), "found_access": bool(_uuid), "found_secret": bool(_sec)}
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "coupang.json")
STATUS = os.path.join(HERE, "data", "coupang_status.json")
PATHS = ["/v2/providers/affiliate_open_api/apis/openapi/v1/products/search",
         "/v2/providers/affiliate_open_api/apis/openapi/products/search"]
MAX_CALLS = 8
GAP = 8  # 초 (1분에 10번 아래로)
KST = datetime.timezone(datetime.timedelta(hours=9))


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"{code} {msg}"); self.code = code; self.msg = msg


def search(kw, path):
    q = urllib.parse.urlencode({"keyword": kw, "limit": 10})
    dt = time.strftime("%y%m%d", time.gmtime()) + "T" + time.strftime("%H%M%S", time.gmtime()) + "Z"
    sig = hmac.new(SK.encode(), (dt + "GET" + path + q).encode(), hashlib.sha256).hexdigest()
    auth = f"CEA algorithm=HmacSHA256, access-key={AK}, signed-date={dt}, signature={sig}"
    try:
        r = urllib.request.urlopen(urllib.request.Request("https://api-gateway.coupang.com" + path + "?" + q,
                                                          headers={"Authorization": auth}), timeout=30)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")[:300]
        raise ApiError(e.code, body.replace(AK, "***"))
    except Exception as e:
        raise ApiError(0, (type(e).__name__ + ": " + str(e)).replace(AK, "***").replace(SK, "***")[:200])
    j = json.loads(r.read().decode("utf-8"))
    if str(j.get("rCode", "0")) not in ("0", "200"):
        raise ApiError(200, str(j.get("rMessage", ""))[:300])
    data = j.get("data") or {}
    return data.get("productData") or [] if isinstance(data, dict) else []


def kg_of(name):
    m = re.findall(r"(\d+(?:\.\d+)?)\s*(kg|KG|Kg|g)(?![a-z])", name)
    if not m:
        return None
    v, u = m[-1]
    kg = float(v) / (1000 if u == "g" else 1)
    return kg if 0.2 <= kg <= 30 else None


def pick_order(fruits, months, today):
    """이번 달·다음 달 제철 과일 먼저, 그다음은 날짜에 따라 돌아가며"""
    first = []
    for m in (today.month, today.month % 12 + 1):
        for fid in months.get(str(m), {}).get("fruits", {}):
            if fid in fruits and fid not in first:
                first.append(fid)
    rest = [f for f in fruits if f not in first]
    k = today.toordinal() % max(1, len(rest))
    return first + rest[k:] + rest[:k]


def main():
    fruits = json.load(open(os.path.join(HERE, "content", "fruits.json"), encoding="utf-8"))
    months = json.load(open(os.path.join(HERE, "content", "months.json"), encoding="utf-8"))
    out = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    today = datetime.datetime.now(KST).date()
    status = {"run": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "ok": [], "errors": []}
    path = PATHS[0]; calls = 0; fails = 0
    for fid in pick_order(fruits, months, today):
        if calls >= MAX_CALLS or fails >= 2:
            break
        f = fruits[fid]
        kws = f.get("coupang", [])
        if not kws:
            continue
        kw = kws[today.toordinal() % len(kws)]
        must = f.get("must", [f["name"]])
        try:
            calls += 1
            try:
                items = search(kw, path)
            except ApiError as e:
                if e.code == 404 and path == PATHS[0]:
                    path = PATHS[1]; time.sleep(GAP); calls += 1
                    items = search(kw, path)
                else:
                    raise
        except ApiError as e:
            fails += 1
            status["errors"].append({"fruit": fid, "code": e.code, "msg": e.msg})
            print(fid, "실패", e.code, e.msg[:120])
            time.sleep(GAP); continue
        fails = 0
        rows = []
        for p in items:
            nm = p.get("productName", ""); pr = p.get("productPrice")
            if not pr or not any(w in nm for w in must):
                continue
            kg = kg_of(nm)
            rows.append({"name": nm, "price": pr, "kg": kg, "per_kg": round(pr / kg) if kg else None,
                         "url": p.get("productUrl"), "img": p.get("productImage"), "rocket": bool(p.get("isRocket"))})
        seen, uniq = set(), []
        for r in sorted(rows, key=lambda r: (r["per_kg"] is None, r["per_kg"] or 0)):
            if r["name"] in seen:
                continue
            seen.add(r["name"]); uniq.append(r)
        if uniq:
            out[fid] = uniq[:3]
        status["ok"].append({"fruit": fid, "found": len(items), "kept": len(uniq)})
        print(fid, len(items), len(uniq))
        time.sleep(GAP)
    status["path"] = path; status["key"] = KEYINFO
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(status, open(STATUS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
