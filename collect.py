"""매일 가락시장 도매 정산가를 받아 data/history.json에 쌓는다.
키는 환경변수 DATA_GO_KR_KEY (공공데이터포털 일반 인증키)."""
import os, json, time, datetime, urllib.request, urllib.parse

KEY = os.environ["DATA_GO_KR_KEY"].strip()
KQ = KEY if "%" in KEY else urllib.parse.quote(KEY, safe="")
WANT = {"감귤", "딸기", "만감", "사과", "배", "단감", "참다래", "포도", "복숭아", "수박", "참외", "자두", "블루베리", "매실", "무화과", "금감", "토마토", "멜론"}
HERE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(HERE, "data", "history.json")
KST = datetime.timezone(datetime.timedelta(hours=9))


def call(day, page):
    q = urllib.parse.urlencode({"pageNo": page, "numOfRows": 1000, "returnType": "json",
                                "cond[trd_clcln_ymd::EQ]": day, "cond[whsl_mrkt_cd::EQ]": "110001"})
    u = "https://apis.data.go.kr/B552845/katSale/trades?serviceKey=" + KQ + "&" + q
    last = None
    for _ in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "todayfruit/1.0"}), timeout=60)
            return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            last = type(e).__name__
            time.sleep(4)
    raise RuntimeError(f"{day} p{page} 실패: {last}")


def fetch_day(day):
    agg = {}
    for p in range(1, 40):
        j = call(day, p)
        it = (((j.get("response") or {}).get("body") or {}).get("items") or {}).get("item") or []
        if isinstance(it, dict):
            it = [it]
        for x in it:
            m = x.get("gds_mclsf_nm", "")
            if m not in WANT:
                continue
            k = m + "/" + x.get("gds_sclsf_nm", "")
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
        try:
            v = fetch_day(d)
        except RuntimeError as e:
            print(e); continue
        if v:
            hist[d] = v
        print(d, len(v))
    cut = (today - datetime.timedelta(days=400)).isoformat()
    hist = {d: v for d, v in hist.items() if d >= cut}
    json.dump(hist, open(HIST, "w", encoding="utf-8"), ensure_ascii=False, sort_keys=True)


if __name__ == "__main__":
    main()
