"""매일 가락시장 도매 정산가를 받아 data/history.json에 쌓는다.
키는 환경변수 DATA_GO_KR_KEY (공공데이터포털 일반 인증키)."""
import os, json, time, datetime, traceback, urllib.request, urllib.parse

RAW = os.environ["DATA_GO_KR_KEY"]
# 일반 인증키(Encoding/Decoding) 두 개가 같이 들어간 경우가 있어 조각마다 후보로 둔다
CANDS = []
for t in RAW.split() or [RAW]:
    t = t.strip('"\',;:')
    if len(t) >= 20:
        CANDS.append(t if "%" in t else urllib.parse.quote(t, safe=""))
KQ = CANDS[0] if CANDS else ""
KEY = RAW.strip()
KEYINFO = {"pieces": len(RAW.split()), "cands": len(CANDS), "lens": [len(x) for x in CANDS]}
WANT = {"감귤", "딸기", "만감", "사과", "배", "단감", "참다래", "포도", "복숭아", "수박", "참외", "자두", "블루베리", "매실", "무화과", "금감", "토마토", "멜론",
        "키위", "참다래(키위)", "방울토마토", "유자", "매실", "천혜향", "샤인머스캣", "금귤"}
BACKFILL = 12  # 한 번 돌 때 과거 빈 날을 최대 몇 일 채울지 (1년치가 몇 주에 걸쳐 쌓임)
CATS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "categories.json")
HERE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(HERE, "data", "history.json")
KST = datetime.timezone(datetime.timedelta(hours=9))


def call(day, page):
    global KQ
    if page == 1 and len(CANDS) > 1 and not getattr(call, "ok", False):
        for kq in CANDS:
            KQ = kq
            try:
                j = _call(day, page); call.ok = True; return j
            except RuntimeError as e:
                last = e
        raise last
    return _call(day, page)


def _call(day, page):
    q = urllib.parse.urlencode({"pageNo": page, "numOfRows": 1000, "returnType": "json",
                                "cond[trd_clcln_ymd::EQ]": day, "cond[whsl_mrkt_cd::EQ]": "110001"})
    u = "https://apis.data.go.kr/B552845/katSale/trades?serviceKey=" + KQ + "&" + q
    last = None
    for _ in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "todayfruit/1.0"}), timeout=60)
            return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            last = (type(e).__name__ + " " + str(e)).replace(KEY, "***").replace(KQ, "***")[:150]
            time.sleep(4)
    raise RuntimeError(f"{day} p{page} 실패: {last}")


SEEN = {}
ERRS = []
LOG = []


def fetch_day(day):
    agg = {}
    for p in range(1, 40):
        j = call(day, p)
        body = ((j.get("response") or {}) if isinstance(j, dict) else {}).get("body") or {}
        items = body.get("items") if isinstance(body, dict) else None
        it = items if isinstance(items, list) else ((items or {}).get("item") if isinstance(items, dict) else None) or []
        if isinstance(it, dict):
            it = [it]
        for x in it:
            m = x.get("gds_mclsf_nm") or ""
            SEEN[m] = SEEN.get(m, 0) + 1
            if m not in WANT:
                continue
            k = m + "/" + (x.get("gds_sclsf_nm") or "")
            try:
                q = float(x.get("unit_tot_qty") or 0); t = float(x.get("totprc") or 0)
            except ValueError:
                continue
            a = agg.setdefault(k, [0.0, 0.0]); a[0] += q; a[1] += t
        if len(it) < 1000:
            break
    return {k: [round(v[0], 1), v[1]] for k, v in agg.items()}


def main():
    hist = json.load(open(HIST, encoding="utf-8")) if os.path.exists(HIST) else {}
    today = datetime.datetime.now(KST).date()
    for i in range(1, 8):  # 지난 7일 중 비어 있는 날만 (일요일·휴장은 빈 채로 둠)
        d = (today - datetime.timedelta(days=i)).isoformat()
        if d in hist:
            continue
        if d in hist.get("_empty", []):
            hist["_empty"].remove(d)
        try:
            v = fetch_day(d)
        except Exception as e:
            m = (d + " " + type(e).__name__ + " " + str(e)).replace(KEY, "***").replace(KQ, "***")[:200]
            print(m); ERRS.append(m); continue
        if v:
            hist[d] = v
        print(d, len(v)); LOG.append(f"{d} {len(v)}")
    # 과거 1년 중 빈 날 채우기 (일요일 제외, 휴장일은 empty로 표시해 다시 안 부름)
    empty = set(hist.get("_empty", []))
    n = 0; fails = 0
    for i in range(8, 366):
        if n >= BACKFILL:
            break
        dd = today - datetime.timedelta(days=i)
        d = dd.isoformat()
        if dd.weekday() == 6 or d in hist or d in empty:
            continue
        try:
            v = fetch_day(d)
        except Exception as e:
            m = (d + " " + type(e).__name__ + " " + str(e)).replace(KEY, "***").replace(KQ, "***")[:200]
            print(m); ERRS.append(m); fails += 1
            if fails >= 3:
                break
            continue
        n += 1
        if v:
            hist[d] = v
        else:
            empty.add(d)
        print("과거", d, len(v)); LOG.append(f"과거 {d} {len(v)}")
    cut = (today - datetime.timedelta(days=400)).isoformat()
    hist = {d: v for d, v in hist.items() if d >= cut and d != "_empty"}
    hist["_empty"] = sorted(x for x in empty if x >= cut)
    json.dump(hist, open(HIST, "w", encoding="utf-8"), ensure_ascii=False, sort_keys=True)
    json.dump({"run": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "log": LOG, "errors": ERRS[:20], "categories_seen": len(SEEN), "key": KEYINFO},
              open(os.path.join(HERE, "data", "collect_status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if SEEN:
        old = json.load(open(CATS, encoding="utf-8")) if os.path.exists(CATS) else {}
        for k, v in SEEN.items():
            old[k] = old.get(k, 0) + v
        json.dump(old, open(CATS, "w", encoding="utf-8"), ensure_ascii=False, sort_keys=True, indent=0)


def write_crash(e):
    m = (traceback.format_exc()[-600:]).replace(KEY, "***").replace(KQ, "***") if KEY else str(e)
    json.dump({"run": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "crash": m, "log": LOG, "errors": ERRS[:20], "key": KEYINFO},
              open(os.path.join(HERE, "data", "collect_status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("수집 중단", type(e).__name__)
        write_crash(e)
    try:  # 영양성분 원본(한 달에 한 번) - 실패해도 시세 수집엔 영향 없음
        import nutrition
        nutrition.run(KQ)
    except Exception as e:
        print("영양성분 건너뜀", e)
