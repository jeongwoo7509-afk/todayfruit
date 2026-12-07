"""식약처 식품영양성분DB(공공데이터포털 FoodNtrCpntDbInfo03)에서 과일별 원본 자료를 받아 data/nutrition_raw.json에 저장.
공공데이터포털에서 이 API '활용신청'이 돼 있어야 함(키는 DATA_GO_KR_KEY 그대로 씀). 한 달에 한 번만 받음.
화면에 쓰는 숫자는 사람이 확인해서 content/nutrition.json에 옮긴다(100g 기준·출처 표시)."""
import os, json, datetime, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "nutrition_raw.json")
URL = "https://apis.data.go.kr/1471000/FoodNtrCpntDbInfo03/getFoodNtrCpntDbInq03"


def run(kq):
    fruits = json.load(open(os.path.join(HERE, "content", "fruits.json"), encoding="utf-8"))
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    full = all(old.get("items", {}).get(k) for k in fruits)
    if old.get("ok") and old.get("v") == 4 and full and old.get("date", "") >= (datetime.date.today() - datetime.timedelta(days=30)).isoformat():
        return
    res = {"date": datetime.date.today().isoformat(), "v": 4, "ok": False, "items": {}, "errors": []}
    for fid, f in fruits.items():
        try:
            keep = []
            for nm in dict.fromkeys([f["name"] + ", ", f.get("kw", f["name"]) + ", ", f["name"], f.get("kw", f["name"])]):
                # 이름에 검색어가 들어간 모든 식품 중 원재료성(생과일)만 남김 - 가공식품·음식은 버림
                q = urllib.parse.urlencode({"FOOD_NM_KR": nm, "type": "json", "numOfRows": 500, "pageNo": 1})
                r = urllib.request.urlopen(f"{URL}?serviceKey={kq}&{q}", timeout=60).read().decode("utf-8", "ignore")
                j = json.loads(r)
                items = j.get("body", {}).get("items") or j.get("response", {}).get("body", {}).get("items") or []
                if isinstance(items, dict):
                    items = items.get("item", [])
                if isinstance(items, dict):
                    items = [items]
                heads = (f["name"] + ", ", f.get("kw", f["name"]) + ", ", (f.get("nutr") or "@").split(", ")[0] + ", ")
                keep += [x for x in items if "생것" in (x.get("FOOD_NM_KR") or "") and (x.get("FOOD_NM_KR") or "").startswith(heads)]
            res["items"][fid] = list({x["FOOD_CD"]: x for x in keep}.values())[:40]
            res["ok"] = True
        except Exception as e:
            if old.get("items", {}).get(fid):  # 실패하면 예전 자료 유지
                res["items"][fid] = old["items"][fid]
            res["errors"].append(f"{fid}: {type(e).__name__} {str(e)[:120]}")
            if len(res["errors"]) >= 3 and not res["ok"]:
                break
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
