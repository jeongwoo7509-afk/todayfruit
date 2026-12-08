"""쿠팡 파트너스 검색 API로 '사려고 검색하는' 검색어(중량·산지·못난이)별 상품을 받아 data/coupang.json에 저장.
키는 환경변수 CP_ACCESS_KEY, CP_SECRET_KEY.

저장 형태: {"_q": {검색어: {"ts": "YYYY-MM-DD", "fid": 과일id, "label": "10kg", "kind": "w|r|q", "rows": [...]}}}
호출 제한 때문에 한 번 돌 때 최대 MAX_CALLS번만 부르고(호출 사이 GAP초), 이번 달·다음 달 제철 과일과 추가 페이지 검색어를
오래된 것부터 새로 받는다. 실패하면 예전 결과는 그대로 두고 이유를 data/coupang_status.json에 남긴다(키는 기록 안 함)."""
import os, json, re, time, hmac, hashlib, datetime, urllib.request, urllib.parse, urllib.error

RAW_AK = os.environ["CP_ACCESS_KEY"]; RAW_SK = os.environ["CP_SECRET_KEY"]
# 비밀값에 액세스키·시크릿키가 같이 붙여넣어진 경우가 있어, 조각으로 나눠 모양으로 골라낸다
_toks = [t.strip('"\',;:') for t in (RAW_AK + " " + RAW_SK).split()]
_uuid = [t for t in _toks if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", t)]
_sec = [t for t in _toks if re.fullmatch(r"[0-9a-zA-Z]{40}", t)]
AK = _uuid[0] if _uuid else "".join(RAW_AK.split())
SK = _sec[0] if _sec else "".join(RAW_SK.split())
KEYINFO = {"ak_len": len(AK), "sk_len": len(SK), "found_access": bool(_uuid), "found_secret": bool(_sec)}

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "coupang.json")
STATUS = os.path.join(HERE, "data", "coupang_status.json")
PATH = "/v2/providers/affiliate_open_api/apis/openapi/v1/products/search"
MAX_CALLS = 20
GAP = 8  # 초. 1분에 8번 이하, 한 번 실행에 20번 이하(1시간 30번 아래)
KST = datetime.timezone(datetime.timedelta(hours=9))


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"{code} {msg}"); self.code = code; self.msg = msg


def search(kw):
    q = urllib.parse.urlencode({"keyword": kw, "limit": 10})
    dt = time.strftime("%y%m%d", time.gmtime()) + "T" + time.strftime("%H%M%S", time.gmtime()) + "Z"
    sig = hmac.new(SK.encode(), (dt + "GET" + PATH + q).encode(), hashlib.sha256).hexdigest()
    auth = f"CEA algorithm=HmacSHA256, access-key={AK}, signed-date={dt}, signature={sig}"
    try:
        r = urllib.request.urlopen(urllib.request.Request("https://api-gateway.coupang.com" + PATH + "?" + q,
                                                          headers={"Authorization": auth}), timeout=30)
    except urllib.error.HTTPError as e:
        raise ApiError(e.code, e.read().decode("utf-8", "ignore")[:300].replace(AK, "***"))
    except Exception as e:
        raise ApiError(0, (type(e).__name__ + ": " + str(e)).replace(AK, "***").replace(SK, "***")[:200])
    j = json.loads(r.read().decode("utf-8"))
    if str(j.get("rCode", "0")) not in ("0", "200"):
        raise ApiError(200, str(j.get("rMessage", ""))[:300])
    data = j.get("data") or {}
    return (data.get("productData") or []) if isinstance(data, dict) else []


W_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|KG|Kg|g|G)(?![a-zA-Z])")


def _kgs(text):
    out = set()
    for v, u in W_RE.findall(text):
        kg = float(v) / (1000 if u in ("g", "G") else 1)
        if 0.2 <= kg <= 30:
            out.add(round(kg, 3))
    return out


def kg_of(name):
    """상품명 무게(kg). 쿠팡 상품명은 '이름, 1박스, 5kg'처럼 쉼표 뒤가 고른 옵션이라 그 무게만 씀.
    무게가 2개 이상 섞여 있으면(예: '3kg, 5kg, 10kg' / '500g 1kg 2kg') 어느 값인지 몰라서 None"""
    parts = [p.strip() for p in name.split(",")]
    if len(parts) > 1:
        opt = set()
        for p in parts[1:]:
            opt |= _kgs(p)
        if len(opt) == 1:
            return opt.pop()
        if len(opt) > 1:
            return None
    allw = _kgs(name)
    return allw.pop() if len(allw) == 1 else None


def tasks(fruits, months, landings, today):
    """(검색어, fid, label, kind, 필수단어들, 목표kg) 목록 - 제철 과일·추가 페이지 먼저"""
    hot = []
    for m in (today.month, today.month % 12 + 1):
        for fid in months.get(str(m), {}).get("fruits", {}):
            if fid in fruits and fid not in hot:
                hot.append(fid)
    out = []
    for L in landings:
        if L.get("type") == "query":
            out.append((L["q"], L["fid"], L["label"], "q", [L.get("must", fruits[L["fid"]]["name"])], None, 0))
        for x in L.get("qs", []):  # 안내 페이지용 추가 검색어 (예: 타이벡 감귤). 4번째 칸이 있으면 그 과일로
            q, label, mw = x[:3]; qf = x[3] if len(x) > 3 else L["fid"]
            out.append((q, qf, label, "r", fruits[qf].get("must", [fruits[qf]["name"]]) + [mw], kg_of(q), 1))  # 안내 페이지 가격은 7일마다
    for fid, f in fruits.items():
        pr = 0 if fid in hot else 1
        must = f.get("must", [f["name"]])
        for w in f.get("weights", []):
            out.append((f'{f["kw"]} {w}', fid, w, "w", must, kg_of(w), pr))
        for r in f.get("regions", []):
            out.append((r["q"], fid, r["name"], "r", must + [r["must"]], None, pr))
    # 추가 페이지(검색량 큰 검색어)에 쓰이는 건 맨 먼저
    top = set()
    for L in landings:
        f = fruits[L["fid"]]
        if L.get("type") == "weight":
            top.add(f'{f["kw"]} {L["w"]}')
        elif L.get("type") == "region":
            top.update(r["q"] for r in f.get("regions", []) if r["name"] == L["name"])
        elif L.get("type") == "query":
            top.add(L["q"])
        elif L.get("type") == "guide":
            pass  # 안내 페이지 검색어는 7일마다(맨 앞 자리는 검색량 큰 페이지용)
        else:
            top.update(f'{f["kw"]} {w}' for w in f.get("weights", []))
    return [t[:6] + (-1 if t[0] in top else t[6],) for t in out]


def main():
    fruits = json.load(open(os.path.join(HERE, "content", "fruits.json"), encoding="utf-8"))
    months = json.load(open(os.path.join(HERE, "content", "months.json"), encoding="utf-8"))
    landings = json.load(open(os.path.join(HERE, "content", "landings.json"), encoding="utf-8"))
    # 같은 날 수동으로 여러 번 돌려도 호출이 몰리지 않게: 마지막 실행 후 2시간 안이면 건너뜀
    if os.path.exists(STATUS):
        try:
            last = datetime.datetime.strptime(json.load(open(STATUS, encoding="utf-8"))["run"], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
            if datetime.datetime.now(KST) - last < datetime.timedelta(hours=2):
                print("최근 2시간 안에 실행해서 쿠팡 호출 건너뜀"); return
        except Exception:
            pass
    out = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    Q = out.setdefault("_q", {})
    today = datetime.datetime.now(KST).date()
    ts = today.isoformat()
    status = {"run": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "ok": [], "errors": [], "key": KEYINFO}
    todo = tasks(fruits, months, landings, today)
    # 제철 우선, 그다음 한 번도 안 받은 것, 그다음 오래된 것. 제철 아닌 과일은 7일에 한 번만
    def age(t):
        old = Q.get(t[0], {}).get("ts")
        return (today - datetime.date.fromisoformat(old)).days if old else 999
    todo = [t for t in todo if age(t) >= (1 if t[6] <= 0 else 7)]
    # 검색량 큰 페이지 먼저, 나머지는 '갱신할 때가 얼마나 지났나' 순 (처음 받는 건 맨 앞)
    todo.sort(key=lambda t: (0 if t[6] < 0 else 1, -age(t) / (1 if t[6] <= 0 else 7)))
    calls = 0; fails = 0
    for q, fid, label, kind, must, want, _ in todo:
        if calls >= MAX_CALLS or fails >= 2:
            break
        calls += 1
        try:
            items = search(q)
        except ApiError as e:
            fails += 1
            status["errors"].append({"q": q, "code": e.code, "msg": e.msg})
            print(q, "실패", e.code, e.msg[:120]); time.sleep(GAP); continue
        fails = 0
        rows = []
        for p in items:
            nm = p.get("productName", ""); pr = p.get("productPrice")
            if not pr or not all(any(w in nm for w in (mm if isinstance(mm, list) else [mm])) for mm in must):
                continue
            kg = kg_of(nm)
            if want and (not kg or abs(kg - want) > want * 0.08):
                continue
            rows.append({"name": nm, "price": int(pr), "kg": kg, "per_kg": round(pr / kg) if kg else None,
                         "url": p.get("productUrl"), "img": p.get("productImage"), "rocket": bool(p.get("isRocket"))})
        seen, uniq = set(), []
        for r in sorted(rows, key=lambda r: (r["per_kg"] is None, r["per_kg"] or 0, r["price"])):
            if r["name"] in seen:
                continue
            seen.add(r["name"]); uniq.append(r)
        Q[q] = {"ts": ts, "fid": fid, "label": label, "kind": kind, "rows": uniq[:6]}
        status["ok"].append({"q": q, "found": len(items), "kept": len(uniq)})
        print(q, len(items), len(uniq))
        time.sleep(GAP)
    status["calls"] = calls; status["waiting"] = max(0, len(todo) - calls)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(status, open(STATUS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
