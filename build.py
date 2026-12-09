"""오늘제철(todayfruit.kr) 페이지 생성기.
data/history.json(가락시장 도매가) + data/coupang.json(쿠팡 파트너스) + content/*.json 으로 docs/ 아래 HTML을 만든다.
첫 화면 결론 문장·TOP3·판정·추천·자주 묻는 질문은 매일 데이터로 자동 생성."""
import os, re, json, html, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")
SITE = "https://todayfruit.kr"
NAME = "오늘제철"
KST = datetime.timezone(datetime.timedelta(hours=9))
E = html.escape


def load(p, default):
    p = os.path.join(HERE, p)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


FRUITS = load("content/fruits.json", {})
MONTHS = load("content/months.json", {})
HIST = {d: v for d, v in load("data/history.json", {}).items() if d[:2] == "20" and isinstance(v, dict)}
CP = load("data/coupang.json", {})
CFG = load("content/config.json", {})
LAST = max(HIST) if HIST else None


# ---------------- 데이터 ----------------
def keys_of(f):
    ks = list(f.get("price_keys") or [])
    if f.get("price_key") and f["price_key"] not in ks:
        ks.insert(0, f["price_key"])
    return ks


def best_key(f):
    ks = keys_of(f)
    cnt = lambda k: sum(1 for d in HIST if k in HIST[d])
    best = max(ks, key=cnt) if ks else None
    if best and cnt(best):
        return best
    cats = f.get("price_cats", [])
    alt = {}
    for d in HIST:
        for k, v in HIST[d].items():
            if k.split("/")[0] in cats:
                alt[k] = alt.get(k, 0) + v[0]
    return max(alt, key=alt.get) if alt else best


def raw_of(key):
    return [(d, HIST[d][key]) for d in sorted(HIST) if key and key in HIST[d] and HIST[d][key][0] > 0]


def daily(key):
    """거래일별 kg당 값 [(날짜, 원)]"""
    return [(d, round(t / q)) for d, (q, t) in raw_of(key)]


def series(key):
    """5거래일 가중 평균 [(날짜, 원)]"""
    raw = raw_of(key)
    out = []
    start = 0  # 20일 넘게 거래가 끊기면 새 철로 보고 평균을 새로 시작 (지난 철 값이 섞이지 않게)
    for i in range(len(raw)):
        if i and (datetime.date.fromisoformat(raw[i][0]) - datetime.date.fromisoformat(raw[i - 1][0])).days > 20:
            start = i
        w = raw[max(start, i - 4):i + 1]
        out.append((raw[i][0], round(sum(x[1][1] for x in w) / sum(x[1][0] for x in w))))
    return out


def _d(x):
    return datetime.date.fromisoformat(x)


def chg_period(s):
    """지금 이어지는 거래 구간(20일 넘게 끊기면 새 구간) 안에서 비교.
    14일 전 값이 있으면 '2주', 구간이 짧으면 구간 첫 거래일과 비교.
    반환: (변화%, 기준일, 종류 '2w'|'first'|'since') 또는 (None, None, None)"""
    if len(s) < 3:
        return None, None, None
    i = len(s) - 1
    while i > 0 and (_d(s[i][0]) - _d(s[i - 1][0])).days <= 20:
        i -= 1
    run = s[i:]
    if len(run) < 3:
        return None, None, None
    last = _d(run[-1][0])
    cand = [x for x in run if (last - _d(x[0])).days >= 14]
    if cand:
        base = cand[-1]
        kind = "2w" if (last - _d(base[0])).days <= 18 else "since"
    else:
        base = run[0]
        # 자료 맨 앞이 아니라 앞에 빈 기간이 있으면 '이번 철 첫 거래'
        kind = "first" if (i > 0 or (_d(base[0]) - _d(min(HIST))).days > 20) else "since"
    return round((run[-1][1] / base[1] - 1) * 100, 1), base[0], kind


def chg2w(s):
    return chg_period(s)[0]


def period_words(base, kind):
    """(…새/이후, …보다, 짧은 표기)"""
    if not base or kind == "2w":
        return "2주 새", "2주 전보다", "2주"
    b = _d(base); t = f"{b.month}월 {b.day}일"
    if kind == "first":
        return f"{t} 첫 거래 이후", f"첫 거래일({t})보다", f"{b.month}/{b.day} 첫 거래 이후"
    return f"{t} 이후", f"{t}보다", f"{b.month}/{b.day} 이후"


def seasons(fid):
    return [m for m in range(1, 13) if fid in MONTHS.get(str(m), {}).get("fruits", {})]


QD = CP.get("_q", {})
NRAW = load("data/nutrition_raw.json", {}).get("items", {})
# 식약처 식품영양성분DB 응답 칸(AMT_NUM) → 영양소. 100g 기준
NCOLS = [("에너지", 1, "kcal"), ("수분", 2, "g"), ("단백질", 3, "g"), ("지방", 4, "g"), ("탄수화물", 6, "g"), ("당류", 7, "g"),
         ("식이섬유", 8, "g"), ("칼륨", 12, "mg"), ("비타민 C", 21, "mg")]


def nutr_of(fid):
    """원재료성 '생것' 중 대표 1개 (이름이 짧은 것 = 품종 구분 없는 기본값 우선)"""
    c = [x for x in NRAW.get(fid, []) if "생것" in (x.get("FOOD_NM_KR") or "") and (x.get("SERVING_SIZE") or "").startswith("100")
         and x.get("AMT_NUM1")]
    if not c:
        return None
    want = FRUITS[fid].get("nutr")
    exact = [x for x in c if x["FOOD_NM_KR"] == want]
    if exact:
        x = exact[0]
    else:  # 지정한 이름이 없으면 같은 과일 이름으로 시작하는 것만 (배추 같은 다른 식품 섞이지 않게)
        heads = tuple(h + ", " for h in {FRUITS[fid]["name"], FRUITS[fid]["kw"], (want or "@").split(", ")[0]})
        c = [x for x in c if x["FOOD_NM_KR"].startswith(heads)]
        if not c:
            return None
        x = sorted(c, key=lambda x: (-sum(1 for _, i, _ in NCOLS if x.get(f"AMT_NUM{i}")), len(x["FOOD_NM_KR"])))[0]
    items = []
    for k, i, u in NCOLS:
        v = x.get(f"AMT_NUM{i}")
        if v not in (None, ""):
            fv = float(v)
            items.append((k, f"{fv:g}" if fv >= 10 or fv == 0 else f"{fv:.2g}" if fv < 1 else f"{fv:.1f}".rstrip("0").rstrip("."), u))
    return {"food": x["FOOD_NM_KR"], "per": "100g", "items": items, "src": "식품의약품안전처 식품영양성분 데이터베이스"}
LANDINGS = load("content/landings.json", [])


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

PROC = re.compile(r"냉동|잼|주스|원액|퓨레|퓌레|건조|말린|말랭이|갈아만든|갈아 만든|분말|가루|시럽|동결|통조림|젤리|스무디|요거트|빙수|디저트|케이크|음료|착즙|과즙")  # 생과가 아닌 가공품
UGLY = re.compile(r"못난이|파지|가정용|B급|b급|비품|흠과|소과|꼬마|못생긴|상처|혼합과|랜덤")


def wholesale_kg(fid):
    s = series(best_key(FRUITS[fid]))
    if not s or LAST is None or (datetime.date.fromisoformat(LAST) - datetime.date.fromisoformat(s[-1][0])).days > 10:
        return None
    return s[-1][1]


def clean(rows, fid, ugly=False):
    """kg당 다시 계산 → 등급(못난이 등) 거르기 → 도매가보다 싼 값은 버림(계산이 틀렸을 가능성) → kg당 싼 순"""
    wk = wholesale_kg(fid)
    out, seen = [], set()
    for r in rows:
        if not r.get("url") or r["name"] in seen:
            continue
        if PROC.search(r["name"]):
            continue
        is_ugly = bool(UGLY.search(r["name"]))
        if is_ugly != ugly:
            continue
        kg = kg_of(r["name"])
        per = round(int(r["price"]) / kg) if kg else None
        if per is None or (wk and per < wk):
            continue
        seen.add(r["name"])
        out.append(dict(r, kg=kg, per_kg=per))
    return sorted(out, key=lambda r: (r["per_kg"], r["price"]))


def raw_q(q):
    return QD.get(q, {}).get("rows", [])


def qrows(q, ugly=False):
    v = QD.get(q, {})
    return clean(v.get("rows", []), v.get("fid"), ugly) if v.get("fid") else []


def fid_rows(fid, ugly=False):
    rows = [dict(r, q=q) for q, v in QD.items() if v.get("fid") == fid for r in v.get("rows", [])]
    legacy = CP.get(fid) if isinstance(CP.get(fid), list) else []
    return clean(rows or legacy, fid, ugly)


def cheapest(rows):
    rows = [r for r in rows if r.get("per_kg")]
    return min(rows, key=lambda r: r["per_kg"]) if rows else None


def cp_best(fid):
    return cheapest(fid_rows(fid))


CPH_PATH = os.path.join(HERE, "data", "cp_history.json")
CPH = load("data/cp_history.json", {})


def record_cp():
    """검색어별 쿠팡 최저가(정리된 값)를 받은 날짜로 기록 - 매일 쌓아서 '어제보다 얼마' 계산"""
    for q, v in QD.items():
        if not v.get("ts") or not v.get("fid"):
            continue
        rows = qrows(q, ugly=(v.get("kind") == "q"))
        if rows:
            CPH.setdefault(q, {})[v["ts"]] = [int(rows[0]["price"]), rows[0]["per_kg"]]
    for q in CPH:
        CPH[q] = dict(sorted(CPH[q].items())[-400:])
    json.dump(CPH, open(CPH_PATH, "w", encoding="utf-8"), ensure_ascii=False, sort_keys=True)


def cp_delta(q):
    """'어제보다 1,200원 내림' 같은 문구 (가격 기록 2일 이상일 때)"""
    h = CPH.get(q or "", {})
    if len(h) < 2:
        return ""
    ds = sorted(h)
    d1, d0 = ds[-1], ds[-2]
    diff = h[d1][0] - h[d0][0]
    gap = (datetime.date.fromisoformat(d1) - datetime.date.fromisoformat(d0)).days
    when = "어제보다" if gap == 1 else f"{md(d0)}보다"
    if diff == 0:
        return f'<span class="dl">{when} 그대로</span>'
    return f'<span class="dl {"dn" if diff < 0 else "up"}">{when} {abs(diff):,}원 {"↓" if diff < 0 else "↑"}</span>'


def wq(fid, w):
    return f'{FRUITS[fid]["kw"]} {w}'


def cp_date(q):
    t = QD.get(q, {}).get("ts")
    return md(t) if t else None


def won(n):
    return f"{n:,}원"


def md(d):
    y, m, dd = d.split("-")
    return f"{int(m)}월 {int(dd)}일"


def stamp(now, d=None):
    """업데이트일과 시세 기준일을 같이 표기"""
    d = d or LAST
    return f"{now.month}월 {now.day}일 업데이트 · 가락시장 {md(d)} 경매 기준" if d else f"{now.month}월 {now.day}일 업데이트"


def pnote(a):
    """비교 기간이 2주가 아니면 작은 글씨로 표시"""
    return "" if a.get("kind") in (None, "2w") else f'<small style="display:block;font-weight:400;color:var(--sub);font-size:11px">{E(a["pl"])}</small>'


def josa(word, a, b):
    """받침 있으면 a, 없으면 b (이/가, 은/는, 을/를)"""
    c = word[-1]
    if "가" <= c <= "힣":
        return a if (ord(c) - 0xAC00) % 28 else b
    return b


def verdict(fid, ch, now, ps="2주 새"):
    """(문구, 태그 class, 설명)"""
    if now.month in FRUITS[fid].get("late", []):
        return "끝물", "t-mid", "제철 끝 무렵이라 물량이 줄고 맛·값이 들쭉날쭉할 수 있어요. 고를 때 더 꼼꼼히 보세요."
    if now.month not in seasons(fid):
        return "제철 아님", "t-mid", "지금은 제철이 아니라 저장품·하우스 물량이라 값이 비쌀 수 있어요."
    if ch is None:
        return "막 나오는 중", "t-mid", "출하 초기라 값이 아직 높을 수 있어요. 물량이 늘면 내려가는 편이에요."
    if ch <= -5:
        return "지금 사요", "t-buy", f"제철인 데다 {ps} 도매가가 {abs(ch):g}% 내렸어요."
    if ch >= 5:
        return "조금 기다려요", "t-wait", f"제철이지만 {ps} 도매가가 {ch:g}% 올랐어요. 급하지 않으면 1~2주 지켜보세요."
    return "보통이에요", "t-mid", f"제철이고 {ps} 값이 크게 변하지 않았어요. 필요할 때 사도 괜찮아요."


def info(fid):
    f = FRUITS[fid]; key = best_key(f); s = series(key)
    ch, base, kind = chg_period(s)
    ps, pv, pl = period_words(base, kind)
    return {"k": fid, "f": f, "name": f["name"], "key": key, "var": key.split("/")[-1] if key else "", "s": s,
            "cur": s[-1][1] if s else None, "chg": ch, "base": base, "kind": kind, "ps": ps, "pv": pv, "pl": pl,
            "color": f["color"], "cp": cp_best(fid),
            "fresh": bool(s) and LAST is not None and (datetime.date.fromisoformat(LAST) - datetime.date.fromisoformat(s[-1][0])).days <= 10}


# ---------------- 그림 ----------------
def fruit_svg(c, s=56):
    return (f'<svg viewBox="0 0 56 56" width="{s}" height="{s}" aria-hidden="true"><ellipse cx="28" cy="51" rx="16" ry="3" fill="#000" opacity=".08"/>'
            f'<circle cx="28" cy="31" r="18" fill="{c}"/><path d="M28 31 m-12 -4 a14 14 0 0 1 10 -10" stroke="#fff" stroke-width="4" stroke-linecap="round" fill="none" opacity=".35"/>'
            f'<path d="M28 14 q6 -8 13 -6 q-4 8 -13 6z" fill="#3f8f4f"/><rect x="27" y="10" width="2.4" height="6" rx="1" fill="#6b4a2b"/></svg>')


def big_chart(s, label, col, plain=False):
    v = [x[1] for x in s]
    W, H, ml, mr, mt, mb = 640, 320, 60, 24, 40, 34
    mx, mn = max(v) * 1.05, min(v) * .85
    rng = (mx - mn) or 1
    x = lambda i: ml + i * (W - ml - mr) / max(1, len(v) - 1)
    y = lambda val: mt + (mx - val) / rng * (H - mt - mb)
    pts = " ".join(f"{x(i):.1f},{y(a):.1f}" for i, a in enumerate(v))
    step = next(t for t in (500, 1000, 2000, 2500, 5000, 10000, 20000) if (mx - mn) / t <= 5)
    ticks = [t for t in range(int(mn // step + 1) * step, int(mx), step)]
    tl = lambda t: f"{t / 10000:g}만" if t >= 10000 else f"{t:,}"
    L = len(v) - 1
    st = 'style="paint-order:stroke;stroke:var(--bg);stroke-width:4px"'
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{E(label)}"><defs><linearGradient id="g" x1="0" x2="0" y1="0" y2="1">'
            f'<stop offset="0" stop-color="var(--{col})" stop-opacity=".25"/><stop offset="1" stop-color="var(--{col})" stop-opacity="0"/></linearGradient></defs>'
            + "".join(f'<line x1="{ml}" x2="{W - mr}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="var(--line)"/>' + ("" if plain else f'<text x="{ml - 8}" y="{y(t) + 4:.1f}" text-anchor="end" font-size="13" fill="var(--sub)">{tl(t)}</text>') for t in ticks)
            + f'<polygon points="{ml},{H - mb} {pts} {x(L):.1f},{H - mb}" fill="url(#g)"/>'
            f'<polyline points="{pts}" fill="none" stroke="var(--{col})" stroke-width="3.5" stroke-linejoin="round"/>'
            f'<circle cx="{x(0):.1f}" cy="{y(v[0]):.1f}" r="5" fill="var(--bg)" stroke="var(--{col})" stroke-width="3"/>'
            f'<circle cx="{x(L):.1f}" cy="{y(v[L]):.1f}" r="7" fill="var(--{col})"/>'
            f'<text x="{x(0) + 10:.1f}" y="{y(v[0]) - 10:.1f}" font-size="14" font-weight="700" fill="var(--ink)" {st}>{md(s[0][0])}{"" if plain else " " + won(v[0])}</text>'
            f'<text x="{x(L):.1f}" y="{y(v[L]) - 14:.1f}" text-anchor="end" font-size="15" font-weight="900" fill="var(--{col})" {st}>{("지금 " + ("▼" if v[L] < v[0] else "▲") + f" {abs(round((v[L] / v[0] - 1) * 100))}%") if plain else "지금 " + won(v[L])}</text>'
            f'<text x="{ml}" y="{H - 10}" font-size="13" fill="var(--sub)">{md(s[0][0])}</text><text x="{W - mr}" y="{H - 10}" text-anchor="end" font-size="13" fill="var(--sub)">{md(s[-1][0])}</text>'
            f'<text x="{W - mr}" y="22" text-anchor="end" font-size="13" fill="var(--sub)">{E(label)}</text></svg>')


def spark(v, col):
    w, h = 90, 26
    mx, mn = max(v), min(v)
    pts = " ".join(f"{i * (w - 4) / max(1, len(v) - 1) + 2:.1f},{h - 3 - (a - mn) / ((mx - mn) or 1) * (h - 6):.1f}" for i, a in enumerate(v))
    return f'<svg width="{w}" height="{h}" aria-hidden="true"><polyline points="{pts}" fill="none" stroke="var(--{col})" stroke-width="2"/></svg>'


def bars(ms):
    W, H = 640, 180
    hi = max(v for _, v in ms) or 1
    n = len(ms); bw = (W - 10) / n
    out = []
    for i, (m, v) in enumerate(ms):
        h = max(2, round(v / hi * (H - 50)))
        xx = 5 + i * bw + bw * .15; yy = H - 22 - h
        out.append(f'<rect x="{xx:.1f}" y="{yy}" width="{bw * .7:.1f}" height="{h}" rx="4" fill="{"var(--or)" if i == n - 1 else "var(--orsoft2)"}"/>'
                   f'<text x="{xx + bw * .35:.1f}" y="{H - 6}" font-size="12" text-anchor="middle" fill="var(--sub)">{int(m[5:])}월</text>'
                   f'<text x="{xx + bw * .35:.1f}" y="{yy - 5}" font-size="11" text-anchor="middle" fill="var(--ink)">{v:,}</text>')
    return f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="월별 평균 도매가">{"".join(out)}</svg>'


def monthly(key):
    agg = {}
    for d, (q, t) in raw_of(key):
        a = agg.setdefault(d[:7], [0.0, 0.0]); a[0] += q; a[1] += t
    return [(m, round(a[1] / a[0])) for m, a in sorted(agg.items()) if a[0] > 0][-12:]


# ---------------- 공통 틀 ----------------
CSS = """
:root{color-scheme:light;--bg:#ffffff;--ink:#1b1712;--sub:#6f665c;--line:#ece6de;--card:#faf7f3;--or:#f2600c;--orsoft:#fff1e6;--orsoft2:#fbd3b5;--gr:#1f6b3a;--up:#d62a2a;--dn:#1f5fd6}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Noto Sans KR",system-ui,sans-serif;overflow-x:clip}
a{color:var(--or)}
.w{max-width:1100px;margin:0 auto;padding-left:max(5vw,16px);padding-right:max(5vw,16px)}
header{border-bottom:1px solid var(--line)}
header .w{display:flex;align-items:center;gap:20px;height:60px}
.logo{font-weight:900;font-size:22px;letter-spacing:-.03em;text-decoration:none;color:var(--ink)}
.logo b{color:var(--or)}
header nav{display:flex;gap:16px;margin-left:auto;font-size:15px;flex-wrap:wrap}
header nav a{color:var(--sub);text-decoration:none}
.hero{background:var(--orsoft)}
.hero .w{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:32px;padding-block:36px}
.hero.one .w{grid-template-columns:1fr}
.date{font-size:14px;color:var(--sub)}
h1{font-size:clamp(30px,4.6vw,50px);line-height:1.1;letter-spacing:-.03em;margin:8px 0 14px;font-weight:900}
h1 em{font-style:normal}
.lead{font-size:17px;color:var(--sub);margin:0 0 18px}
.big{display:flex;gap:28px;flex-wrap:wrap}
.big div{white-space:nowrap}
.big strong{display:block;font-size:30px;font-weight:900;letter-spacing:-.02em}
.big span{font-size:14px;color:var(--sub)}
.btn{display:inline-block;margin-top:20px;background:var(--or);color:#fff;font-weight:700;padding:12px 20px;border-radius:12px;text-decoration:none}
.fig{background:var(--bg);border-radius:18px;border:1px solid var(--line);padding:6px;align-self:center}
.fig svg{display:block;width:100%;height:auto}
.band{padding-block:40px}
h2{font-size:26px;letter-spacing:-.02em;margin:0 0 6px;font-weight:900}
.h2s{color:var(--sub);margin:0 0 20px;font-size:15px}
.movers{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.mv{border:1px solid var(--line);border-radius:16px;padding:18px 20px}
.mv h3{margin:0 0 10px;font-size:17px}
.row{display:flex;align-items:center;gap:12px;padding:9px 0;border-top:1px solid var(--line)}
.row .n{font-weight:700;width:4.5em;color:var(--ink);text-decoration:none}
.row .bar{flex:1;height:10px;border-radius:5px;background:var(--line);overflow:hidden}
.row .bar i{display:block;height:100%;border-radius:5px}
.row .p{white-space:nowrap;font-weight:700;font-variant-numeric:tabular-nums;width:4.6em;text-align:right}
.empty{color:var(--sub);font-size:14px;padding:9px 0;border-top:1px solid var(--line);margin:0}
.up{color:var(--up)}.dn{color:var(--dn)}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:15px}
th{text-align:left;font-size:13px;color:var(--sub);font-weight:500;padding:8px 10px;border-bottom:2px solid var(--ink)}
td{padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:middle}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap;text-align:right}
td.f{font-weight:700;white-space:nowrap}td.f a{color:var(--ink);text-decoration:none}
.dot{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:8px;vertical-align:-1px}
.tag{display:inline-block;font-size:13px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}
.t-buy{background:#e3f3e8;color:var(--gr)}.t-wait{background:#fde8e8;color:var(--up)}.t-mid{background:var(--line);color:var(--sub)}
.picks{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
.pk{border:1px solid var(--line);border-radius:16px;overflow:hidden;background:var(--bg)}
.pk .ph{height:130px;display:flex;align-items:center;justify-content:center}
.pk .b{padding:14px 16px 16px}
.pk h3{margin:0 0 4px;font-size:17px}
.pk .why{font-size:14px;color:var(--sub);margin:0 0 10px}
.pk .cp{font-size:14px;border-top:1px dashed var(--line);padding-top:10px}
.pk .cp b{font-size:18px}
.pk a.go{display:block;text-align:center;margin-top:10px;background:var(--ink);color:var(--bg);border-radius:10px;padding:9px;font-weight:700;text-decoration:none;font-size:15px}
.season{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}
.sc{border-radius:14px;padding:14px;background:var(--card);border:1px solid var(--line);text-decoration:none;color:var(--ink);display:block}
.sc h3{margin:6px 0 2px;font-size:16px}
.sc p{margin:0;font-size:13px;color:var(--sub)}
.sc .pr{margin-top:6px;font-size:13px;font-weight:700}
.ans{font-size:17px;line-height:1.7;margin:4px 0 10px;max-width:760px}
.seol{background:var(--gr);color:#fff;border-radius:20px;padding:26px 28px;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:20px;align-items:center}
.seol h2{color:#fff}.seol p{margin:0;opacity:.9}
.seol a{background:#fff;color:var(--gr);padding:12px 18px;border-radius:12px;font-weight:700;text-decoration:none;white-space:nowrap}
details{border-bottom:1px solid var(--line);padding:14px 0}
summary{font-weight:700;cursor:pointer;font-size:16px}
details p{margin:8px 0 0;color:var(--sub)}
footer{border-top:1px solid var(--line);padding-block:24px;font-size:13px;color:var(--sub)}
footer nav{display:flex;flex-wrap:wrap;gap:6px 16px;margin-bottom:10px}footer nav a{color:var(--sub)}
.note{font-size:13px;color:var(--sub);margin-top:10px}
.crumb{font-size:13px;color:var(--sub);margin:0 0 4px}.crumb a{color:var(--sub)}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:18px 0 0}
.st{background:var(--bg);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.st span{display:block;font-size:13px;color:var(--sub)}.st strong{font-size:20px;font-weight:900;white-space:nowrap}
.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px}
.box{border:1px solid var(--line);border-radius:16px;padding:18px 20px}
.box h2{font-size:21px}.box .fig,.box>svg,.band .fig,.w>svg{max-width:760px}.box ol{margin:8px 0 0;padding-left:20px;line-height:1.8}
.months{display:grid;grid-template-columns:repeat(12,1fr);gap:3px;margin:10px 0}
.months span{text-align:center;font-size:12px;padding:7px 0;border-radius:6px;background:var(--line);color:var(--sub)}
.months span.on{background:var(--or);color:#fff;font-weight:700}
.prods{display:grid;gap:10px}
.prod{display:grid;grid-template-columns:64px 1fr;gap:4px 12px;align-items:center;text-decoration:none;color:var(--ink);border:1px solid var(--line);border-radius:12px;padding:10px}
.prod img{grid-row:span 2;border-radius:8px;width:64px;height:64px;object-fit:cover}
.prod .pn{font-size:14px;line-height:1.4}.prod .pp{font-size:14px;color:var(--sub)}.prod .pp b{color:var(--ink)}
.verdict{font-size:24px;font-weight:900;margin:4px 0}
.txt{max-width:760px;line-height:1.8}.txt h2{margin-top:28px;font-size:20px}
.mnav{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}.mnav a{padding:6px 12px;border-radius:999px;background:var(--card);border:1px solid var(--line);color:var(--sub);text-decoration:none;font-size:14px}
.mnav a[aria-current]{background:var(--or);color:#fff;border-color:var(--or)}
.wcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.wc{border:1px solid var(--line);border-radius:16px;padding:16px 18px;background:var(--card)}
.wc .wl{font-weight:900;font-size:18px}.wc .wprice{font-size:28px;font-weight:900;letter-spacing:-.02em;margin-top:4px}
.wc .wsub{font-size:13px;color:var(--sub);margin-top:2px}.wc .go{display:block;text-align:center;margin-top:12px;background:var(--ink);color:#fff;border-radius:10px;padding:9px;font-weight:700;text-decoration:none;font-size:15px}
.hero.top .w{display:block;padding-block:28px 32px}
.tps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-top:6px}
.tp{background:var(--bg);border:1px solid var(--line);border-radius:18px;overflow:hidden;display:flex;flex-direction:column}
.tp-top{display:flex;gap:12px;align-items:center;padding:14px 16px}
.tp-what{font-size:24px;font-weight:900;letter-spacing:-.02em;margin-top:4px}.tp-what a{color:var(--ink);text-decoration:none}
.tp-qa{display:grid;grid-template-columns:3.6em 1fr;align-items:baseline;gap:8px 12px;margin:0;padding:14px 16px 4px;flex:1;align-content:start}
.tp-qa dt{font-size:13px;font-weight:700;color:var(--or)}.tp-qa dd{margin:0;font-size:14px}
.tp-price{font-size:22px;font-weight:900}.dl{font-size:13px;font-weight:700;white-space:nowrap;color:var(--sub)}.dl.dn{color:var(--dn)}.dl.up{color:var(--up)}.wprice .dl{vertical-align:middle}.tp-qa dd span{color:var(--sub);font-size:13px}
.tp .go{display:block;margin:12px 16px 16px;text-align:center;background:var(--or);color:#fff;border-radius:12px;padding:11px;font-weight:700;text-decoration:none}
.tps2{grid-template-columns:repeat(auto-fit,minmax(0,1fr))}.chips{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:18px}.chips span{font-size:13px;color:var(--sub);margin-right:4px}
.chip2{background:var(--bg);border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-size:14px;font-weight:700;color:var(--ink);text-decoration:none}
.news .w{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:32px}.nh{font-size:30px;line-height:1.2;margin:6px 0 12px}.nh em{font-style:normal}
.pk{display:flex;flex-direction:column}.pk .b{flex:1;display:flex;flex-direction:column}.pk .why{flex:1}
.cpn,.wc .wsub{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.cpn{color:var(--sub);font-size:13px;min-height:2.9em;line-height:1.45;margin-top:2px}
.wc{display:flex;flex-direction:column}.wc .wsub{flex:1;min-height:2.9em;line-height:1.45}.wc .go{margin-top:12px}
@media(max-width:820px){.hero .w{grid-template-columns:1fr}.tps,.tps2{grid-template-columns:1fr}.news .w{grid-template-columns:1fr}.picks{grid-template-columns:1fr}.movers{grid-template-columns:1fr}.seol{grid-template-columns:1fr}.cols{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:600px){header nav{display:none}table{font-size:13px}th,td{padding:8px 5px}.hide-s{display:none}}
"""

NOYR = '<span style="font-size:14px;color:var(--sub)">자료 쌓는 중</span>'
DISCLOSURE = "이 사이트의 일부 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."


_ga = (CFG.get("ga_id") or "").strip()
GA = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={_ga}"></script>'
      f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{_ga}');"
      # 쿠팡 버튼 클릭 기록 (주요 이벤트용): 어느 페이지에서 어떤 상품을 눌렀는지
      "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href*=\"coupang.com\"]');if(!a)return;"
      "var c=a.closest('.tp,.wc,.prod,li,tr,.box,section');var t=(c&&c.innerText||a.innerText||'').replace(/\\s+/g,' ').slice(0,80);"
      "gtag('event','coupang_click',{page_path:location.pathname,link_text:t,transport_type:'beacon'});},true);</script>") if _ga.startswith(("G-", "GT-", "GTM-")) else ""


def base_ld(title, descr, canon, body, now):
    """전 페이지 공통 구조화 데이터: 운영자·사이트·이 페이지(수정일)·빵부스러기"""
    org = {"@type": "Organization", "@id": f"{SITE}/#org", "name": NAME, "url": SITE + "/",
           "legalName": CFG.get("business_name", "송강컴퍼니")}
    if CFG.get("contact_email"):
        org["email"] = CFG["contact_email"]
    site = {"@type": "WebSite", "@id": f"{SITE}/#site", "name": NAME, "url": SITE + "/", "inLanguage": "ko-KR", "publisher": {"@id": f"{SITE}/#org"}}
    page = {"@type": "WebPage", "@id": canon, "url": canon, "name": title, "description": descr, "inLanguage": "ko-KR",
            "isPartOf": {"@id": f"{SITE}/#site"}, "dateModified": now.strftime("%Y-%m-%d")}
    graph = [org, site, page]
    m = re.search(r'<p class="crumb">(.*?)</p>', body, re.S)
    if m:
        items = []
        for part in m.group(1).split("›"):
            a = re.search(r'href="([^"]+)"[^>]*>(.*?)</a>', part)
            name = html.unescape(re.sub(r"<[^>]+>", "", a.group(2) if a else part)).strip()
            url = (SITE + a.group(1)) if a and a.group(1).startswith("/") else canon
            if name:
                items.append({"@type": "ListItem", "position": len(items) + 1, "name": name, "item": url})
        if len(items) >= 2:
            graph.append({"@type": "BreadcrumbList", "itemListElement": items})
    return {"@context": "https://schema.org", "@graph": graph}


def shell(title, descr, canon, body, now, ld=None):
    verify = "".join(f'<meta name="{k}" content="{E(v)}">' for k, v in CFG.get("verify", {}).items())
    ld = [base_ld(title, descr, canon, body, now)] + list(ld or [])
    ldj = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in (ld or []))
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><meta name="description" content="{E(descr)}"><link rel="canonical" href="{canon}"><link rel="alternate" type="application/rss+xml" title="{NAME}" href="{SITE}/rss.xml">
<meta property="og:site_name" content="{NAME}"><meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(descr)}"><meta property="og:url" content="{canon}"><meta property="og:type" content="website"><meta property="og:locale" content="ko_KR"><meta property="article:modified_time" content="{now.strftime("%Y-%m-%d")}">{verify}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>{CSS}</style>{ldj}{GA}</head><body>
<header><div class="w"><a class="logo" href="/">오늘<b>제철</b></a>
<nav><a href="/month-{now.month}.html">이번 달 제철</a><a href="/fruits.html">과일별 시세</a><a href="/fruits.html#how">고르는 법</a><a href="/p/seol-gift.html">설 선물</a><a href="/note/">제철 노트</a></nav></div></header>
{body}
<footer><div class="w"><nav><a href="/fruits.html">과일 전체</a><a href="/about.html">사이트 소개</a><a href="/privacy.html">개인정보처리방침</a><a href="/contact.html">연락처</a></nav>
{NAME} · 가락시장 공개 자료 기반 과일 시세 · 가격은 참고용이며 실제 판매가와 다를 수 있어요.<br>{DISCLOSURE}</div></footer>
</body></html>"""


def faq_html(qa, open_first=True):
    return "".join(f'<details{" open" if open_first and i == 0 else ""}><summary>{E(q)}</summary><p>{E(a)}</p></details>' for i, (q, a) in enumerate(qa))


def faq_ld(qa):
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}


def pct(a, b):
    return round((a / b - 1) * 100, 1) if b else None


def arrow(c):
    if c is None:
        return '<span style="color:var(--sub)">–</span>'
    cls = "dn" if c < 0 else "up" if c > 0 else ""
    return f'<span class="{cls}">{"▼" if c < 0 else "▲" if c > 0 else "–"} {abs(c):g}%</span>'


# ---------------- 첫 화면 ----------------
def home(now):
    m = now.month
    mm = MONTHS.get(str(m), {"fruits": {}})
    act = [info(k) for k in FRUITS]
    act = [a for a in act if a["fresh"] and a["chg"] is not None]
    inseason = [a for a in act if m in seasons(a["k"])]
    pool = inseason or act
    hero = max(pool, key=lambda a: abs(a["chg"])) if pool else None
    date_txt = f"{md(LAST)} 가락시장 경매 기준 · 매일 오전 6시 갱신" if LAST else "매일 오전 6시 갱신"

    if hero:
        dn = hero["chg"] < 0; col = "dn" if dn else "up"
        nm = hero["name"]; s = hero["s"]
        month_ago = s[-21][1] if len(s) >= 21 and (_d(s[-1][0]) - _d(s[-21][0])).days <= 40 else next(x[1] for x in s if x[0] == hero["base"])
        mchg = pct(hero["cur"], month_ago)
        word = "내렸어요" if dn else "올랐어요"
        cpb = hero["cp"]
        since = "한 달 전보다" if len(s) >= 21 and (_d(s[-1][0]) - _d(s[-21][0])).days <= 40 else hero["pv"]
        lead = (f"가락시장 도매가 기준 {since} {abs(round(mchg))}% {'내렸어요' if mchg < 0 else '올랐어요'}. " if mchg else "") + \
            ("제철이라 지금 사기 좋은 때예요." if dn and m in seasons(hero["k"]) else "급하지 않으면 1~2주 지켜보세요." if not dn else "")
        cp_big = (f'<div><strong>{won(round(cpb["per_kg"] / 10))}</strong><span>쿠팡 100g당 최저</span></div>') if cpb else ""
        hero_html = f"""<section class="band news"><div class="w"><div>
<div class="date">이번 주 가격 뉴스 (가락시장 도매가)</div>
<h2 class="nh">{E(nm)} 값, {E(hero["ps"])}<br><em class="{col}">{abs(round(hero['chg']))}% {word}</em></h2>
<p class="lead">{E(lead)}</p>
<div class="big"><div><strong class="{col}">{'▼' if dn else '▲'} {abs(hero['chg']):g}%</strong><span>{E(hero["pv"])} (도매)</span></div>{cp_big}</div>
<a class="btn" href="/fruit/{hero['k']}.html">{E(nm)} 가격·고르는 법 보기</a></div>
<div class="fig">{big_chart(s[-25:], f"{hero['var']} 도매가 흐름 (가락시장)", col, plain=True)}</div></div></section>"""
        title_lead = f"{nm} 값 {hero['ps']} {abs(round(hero['chg']))}% {'내림' if dn else '오름'}"
    else:
        hero_html = ""
        title_lead = "오늘 과일 시세"

    srt = sorted(act, key=lambda a: a["chg"])
    downs = [a for a in srt if a["chg"] < 0][:3]
    ups = [a for a in reversed(srt) if a["chg"] > 0][:3]

    def rows(lst, cls, none):
        if not lst:
            return f'<p class="empty">{none}</p>'
        mx = max(abs(a["chg"]) for a in lst) or 1
        return "".join(f'<div class="row"><a class="n" href="/fruit/{a["k"]}.html">{E(a["name"])}</a><span class="bar"><i style="width:{abs(a["chg"]) / mx * 100:.0f}%;background:var(--{cls})"></i></span>'
                       f'<span class="p {cls}">{"▲" if a["chg"] > 0 else "▼"} {abs(a["chg"]):g}%{pnote(a)}</span></div>' for a in lst)

    trs = []
    for a in srt:
        t, c, _ = verdict(a["k"], a["chg"], now, a["ps"])
        col = "dn" if a["chg"] < 0 else "up"
        cp = won(round(a["cp"]["per_kg"] / 10)) if a["cp"] else "–"
        trs.append(f'<tr><td class="f"><span class="dot" style="background:{a["color"]}"></span><a href="/fruit/{a["k"]}.html">{E(a["name"])}</a></td>'
                   f'<td class="num {col}">{"▲" if a["chg"] > 0 else "▼" if a["chg"] < 0 else "–"} {abs(a["chg"]):g}%{pnote(a)}</td>'
                   f'<td class="hide-s">{spark([x[1] for x in a["s"][-20:]], col)}</td><td class="num">{cp}</td><td><span class="tag {c}">{t}</span></td></tr>')

    picks = [a for a in srt if m in seasons(a["k"]) and a["chg"] <= -5 and a["cp"]][:3]
    if len(picks) < 3:
        picks += [a for a in srt if m in seasons(a["k"]) and a["cp"] and a not in picks and a["chg"] < 5][:3 - len(picks)]
    date_short = md(LAST) if LAST else ""
    cards = []
    for n, a in enumerate(picks, 1):
        cp = a["cp"]
        t, tc, _ = verdict(a["k"], a["chg"], now, a["ps"])
        wt = f'{cp["kg"]:g}kg' if cp.get("kg") else ""
        if a["chg"] <= -5:
            why = f'지금 제철 · 도매가 {a["ps"]} {abs(round(a["chg"]))}% 내림'
        elif a["chg"] < 5:
            why = "지금 제철 · 값이 안정적"
        else:
            why = f'지금 제철 · 다만 {a["ps"]} {round(a["chg"])}% 오름'
        cards.append(f'''<div class="tp"><div class="tp-top" style="background:color-mix(in srgb,{a["color"]} 16%,var(--bg))">{fruit_svg(a["color"], 64)}
<div><span class="tag {tc}">{n}위 · {E(t)}</span><div class="tp-what"><a href="/fruit/{a["k"]}.html">{E(FRUITS[a["k"]]["kw"])} {E(wt)}</a></div></div></div>
<dl class="tp-qa"><dt>왜?</dt><dd>{E(why)}</dd>
<dt>얼마?</dt><dd><b class="tp-price">{won(int(cp["price"]))}</b> <span>100g당 {won(round(cp["per_kg"] / 10))}</span> {cp_delta(cp.get("q"))}</dd>
<dt>어디서?</dt><dd>쿠팡 최저가 <span class="cpn" style="min-height:0">{E(cp["name"][:60])}</span></dd></dl>
<a class="go" href="{E(cp["url"])}" target="_blank" rel="sponsored noopener">쿠팡에서 바로 보기</a></div>''')
    chips = "".join(f'<a class="chip2" href="/p/{x["slug"]}.html">{E(x["title"].replace(" 가격 최저가", "").replace(" 가격 5kg·10kg 최저가", "").replace(" 언제? 지금 사도 될까", "").replace(" 차이 - 지금 뭘 사야 할까", ""))}</a>' for x in LANDINGS)
    top_html = f'''<section class="hero top"><div class="w"><div>
<div class="date">{stamp(now)} · 매일 오전 6시 갱신</div>
<h1>오늘 뭐 살까?<br><em style="color:var(--or)">지금 사기 좋은 과일 {len(picks)}</em></h1>
<p class="lead">제철이면서 값이 내려가는 과일을 골라, 쿠팡에서 제일 싼 상품까지 찾아 놨어요.</p>
<div class="tps">{"".join(cards)}</div>
<div class="chips"><span>많이 찾는 가격</span>{chips}</div></div></div></section>''' if picks else ""
    picks_sec = ""
    # 오늘의 추천(직접 판매) - 자리만. config.json "my_picks": [{"name","desc","url","price"}] 가 있으면 보임
    my = CFG.get("my_picks") or []
    my_sec = ""
    if my:
        cards = "".join(f'<div class="pk"><div class="b"><h3>{E(p.get("name", ""))}</h3><p class="why">{E(p.get("desc", ""))}</p>'
                        f'<div class="cp"><b>{E(p.get("price", ""))}</b></div><a class="go" href="{E(p.get("url", "#"))}" target="_blank" rel="noopener">보러 가기</a></div></div>' for p in my)
        my_sec = f'<section class="band"><div class="w"><h2>오늘의 추천 (직접 판매)</h2><p class="h2s">{NAME}이 직접 골라 파는 과일이에요</p><div class="picks">{cards}</div></div></section>'

    sc = []
    for fid, note in mm.get("fruits", {}).items():
        a = info(fid)
        pr = f'<div class="pr">{"쿠팡 100g당 " + won(round(a["cp"]["per_kg"] / 10)) + " " if a["cp"] else "도매 "}{arrow(a["chg"])}</div>' if a["fresh"] and a["cur"] else ""
        sc.append(f'<a class="sc" href="/fruit/{fid}.html">{fruit_svg(a["color"])}<h3>{E(a["name"])}</h3><p>{E(note)}</p>{pr}</a>')

    # 자주 묻는 질문 (매일 자동)
    names = ", ".join(FRUITS[k]["name"] for k in mm.get("fruits", {}))
    qa = [(f"{m}월 제철 과일은 뭐가 있나요?", f"{names}{josa(names, "이에요", "예요")}." + (f" 그중 {hero['name']}{josa(hero['name'], '은', '는')} {hero['ps']} 도매가가 {abs(hero['chg']):g}% {'내렸어요' if hero['chg'] < 0 else '올랐어요'}." if hero else ""))]
    if downs:
        a = downs[0]; ss = seasons(a["k"])
        qa.append((f"{a['name']}{josa(a['name'], '은', '는')} 언제 제일 싸요?",
                   f"보통 출하량이 많은 제철({', '.join(f'{x}월' for x in ss)})에 값이 내려가요. 지금은 {a['ps']} kg당 도매가가 {abs(a['chg']):g}% 내렸어요."))
    qa.append(("도매가랑 마트 가격은 왜 다른가요?", "도매가는 경매에서 상자 단위로 거래되는 값이에요. 소매가는 여기에 포장·배송·유통 비용과 마진이 붙어서 더 비싸요. 그래서 이 사이트는 도매가를 '오르는 중인지, 내리는 중인지' 흐름을 보는 데 쓰고, 실제로 살 수 있는 값은 쿠팡 kg당 가격으로 따로 보여드려요."))
    if ups:
        a = ups[0]
        qa.append((f"{a['name']} 값이 오르고 있나요?", f"네, {a['ps']} kg당 도매가가 약 {a['chg']:g}% 올랐어요. 급하지 않으면 1~2주 지켜보는 것도 방법이에요."))
    qa.append(("시세는 어디서 가져오나요?", "한국농수산식품유통공사가 공공데이터포털로 공개하는 가락시장 정산 자료를 매일 오전 6시에 받아와요. 쿠팡 가격은 쿠팡 파트너스로 매일 받아와요."))

    body = f"""{top_html}{hero_html}
<section class="band" style="padding-top:0"><div class="w"><h2>이번 주 많이 움직인 과일</h2><p class="h2s">kg당 도매가, 대부분 2주 전과 비교 (출하 초기 과일은 첫 거래일과 비교)</p>
<div class="movers"><div class="mv"><h3 class="dn">▼ 내린 과일</h3>{rows(downs, "dn", "크게 내린 과일이 없어요")}</div>
<div class="mv"><h3 class="up">▲ 오른 과일</h3>{rows(ups, "up", "크게 오른 과일이 없어요")}</div></div></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>오늘의 과일 시세표</h2><p class="h2s">변화·흐름은 가락시장 도매가 기준(기본 2주, 출하 초기 과일은 첫 거래일부터) · 쿠팡 100g당 최저가 · 지금 사도 될까</p>
<div class="scroll"><table><thead><tr><th>과일</th><th style="text-align:right">변화</th><th class="hide-s">흐름</th><th style="text-align:right">쿠팡 100g당</th><th>판정</th></tr></thead>
<tbody>{"".join(trs)}</tbody></table></div>
<p class="note">변화율·흐름·판정은 가락시장 정산 자료(5거래일 평균)로 계산하고, 쿠팡 가격은 매일 받아온 100g당 최저가예요(못난이·가정용 등은 제외).</p></div></section>
{my_sec}{picks_sec}
<section class="band"><div class="w"><h2>{m}월 제철 과일</h2><p class="h2s">이번 달에 사면 맛있고 실패가 적어요</p><div class="season">{"".join(sc)}</div></div></section>
<section class="band" style="padding-top:0" id="seol"><div class="w"><div class="seol"><div><h2>설 선물 과일, 뭘 보내야 할까?</h2><p>사과·배·한라봉·레드향 선물세트 값과 요즘 시세 흐름을 한 번에 비교해요.</p></div><a href="/p/seol-gift.html">설 선물 고르기</a></div></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(qa)}</div></section>"""
    title = f"오늘 과일 시세 {md(now.date().isoformat())} - {title_lead} | {NAME}"
    descr = f"가락시장 도매가로 보는 오늘 과일 시세. {m}월 제철과일({names}) 가격 흐름, 오른 과일·내린 과일, 쿠팡 100g당 최저가와 지금 사도 되는지 판정까지 매일 갱신."
    return shell(title, descr, SITE + "/", body, now, [faq_ld(qa)])


# ---------------- 월별 페이지 ----------------
def month_page(m, now):
    mm = MONTHS[str(m)]
    nav = "".join(f'<a href="/month-{i}.html"{" aria-current=\"page\"" if i == m else ""}>{i}월</a>' for i in range(1, 13))
    sc = []
    for fid, note in mm["fruits"].items():
        a = info(fid)
        pr = f'<div class="pr">{"쿠팡 100g당 " + won(round(a["cp"]["per_kg"] / 10)) + " " if a["cp"] else "도매 "}{arrow(a["chg"])}</div>' if a["fresh"] and a["cur"] else ""
        sc.append(f'<a class="sc" href="/fruit/{fid}.html">{fruit_svg(a["color"])}<h3>{E(a["name"])}</h3><p>{E(note)}</p>{pr}</a>')
    feat = FRUITS[mm["feature"]]
    names = ", ".join(FRUITS[k]["name"] for k in mm["fruits"])
    body = f"""<section class="hero one"><div class="w"><div><p class="crumb"><a href="/">{NAME}</a> › {m}월 제철과일</p>
<h1>{m}월 제철과일</h1><p class="lead">{m}월에 사면 맛있고 실패가 적은 과일: {E(names)}</p></div></div></section>
<section class="band"><div class="w"><div class="mnav">{nav}</div><div class="season">{"".join(sc)}</div></div></section>
<section class="band" style="padding-top:0"><div class="w"><div class="box" id="how"><h2>{m}월 대표 과일 {E(feat["name"])}, 이렇게 고르세요</h2><ol>{"".join(f"<li>{E(t)}</li>" for t in feat.get("tips", []))}</ol>
<p class="note"><a href="/fruit/{mm["feature"]}.html">{E(feat["name"])} 시세·보관법 더 보기 ›</a></p></div></div></section>"""
    title = f"{m}월 제철과일 - {names} 가격과 고르는 법 | {NAME}"
    descr = f"{m}월에 제일 맛있는 제철과일({names})과 최근 가격 흐름, 실패 없이 고르는 법을 한눈에 보세요."
    return shell(title, descr, f"{SITE}/month-{m}.html", body, now)


# ---------------- 과일 상세 ----------------
def prod_list(rows, n=3):
    if not rows:
        return '<p class="note">쿠팡 상품을 모으는 중이에요. 하루 이틀 안에 채워져요.</p>'
    return '<div class="prods">' + "".join(
        f'<a class="prod" href="{E(r["url"])}" target="_blank" rel="sponsored noopener">'
        + (f'<img src="{E(r["img"])}" alt="{E(r["name"][:60])}" loading="lazy" width="64" height="64">' if r.get("img") else "<span></span>")
        + f'<span class="pn">{E(r["name"][:60])}</span><span class="pp">{won(int(r["price"]))}'
        + (f' · <b>100g당 {won(round(r["per_kg"] / 10))}</b>' if r.get("per_kg") else "") + (" · 로켓" if r.get("rocket") else "") + "</span></a>"
        for r in rows[:n]) + "</div>"


def weight_cards(fid, ws=None):
    f = FRUITS[fid]; out = []
    for w in ws or f.get("weights", []):
        q = wq(fid, w); rows = qrows(q); b = rows[0] if rows else None
        top = (f'<div class="wprice">{won(b["price"])} {cp_delta(q)}</div><div class="wsub">100g당 {won(round(b["per_kg"] / 10))} · {E(b["name"][:34])}</div>'
               f'<a class="go" href="{E(b["url"])}" target="_blank" rel="sponsored noopener">쿠팡 최저가 보기</a>') if b else '<div class="wsub">상품 모으는 중</div>'
        out.append(f'<div class="wc"><div class="wl">{E(f["kw"])} {E(w)}</div>{top}</div>')
    return '<div class="wcards">' + "".join(out) + "</div>"


def price_block(a, now):
    """오늘 시세 수치 + 곡선 + 월별 막대"""
    key = a["key"]; dl = daily(key) if key else []
    if not (dl and a["fresh"]):
        return "", ""
    last_d, last_v = dl[-1]
    prev = dl[-2][1] if len(dl) >= 2 else None
    ld = datetime.date.fromisoformat(last_d)

    def near(days):
        target = (ld - datetime.timedelta(days=days)).isoformat()
        c = [x for x in dl if x[0] <= target]
        if not c or (datetime.date.fromisoformat(target) - datetime.date.fromisoformat(c[-1][0])).days > 7:
            return None
        return c[-1][1]
    m1, y1 = near(30), near(365)
    stats = (f'<div class="stats"><div class="st"><span>{md(last_d)} 하루 도매 kg당</span><strong>{won(last_v)}</strong></div>'
             f'<div class="st"><span>전 거래일 대비</span><strong>{arrow(pct(last_v, prev) if prev else None)}</strong></div>'
             f'<div class="st"><span>한 달 전 대비</span><strong>{arrow(pct(last_v, m1) if m1 else None)}</strong></div>'
             f'<div class="st"><span>1년 전 대비</span><strong>{arrow(pct(last_v, y1)) if y1 else NOYR}</strong></div></div>')
    ms = monthly(key)
    mb = f'<h3 style="margin:22px 0 6px;font-size:17px">월별 평균 도매가</h3>{bars(ms)}' if len(ms) >= 2 else ""
    chart = (f'<div class="fig" style="border:0;padding:0;margin-top:16px">{big_chart(a["s"][-30:], a["var"] + " kg당 도매가 (5거래일 평균)", "dn" if (a["chg"] or 0) < 0 else "up")}</div>{mb}'
             f'<p class="note">출처: 한국농수산식품유통공사 공영도매시장(가락시장) 정산정보 · 1년 시세는 매일 자료가 쌓이면서 채워져요.</p>')
    return stats, chart


def verdict_box(a, now):
    ss = seasons(a["k"])
    t, tc, td = verdict(a["k"], a["chg"], now, a["ps"])
    if not a["fresh"]:
        t, tc, td = ("지금은 거의 안 나와요", "t-mid", "도매시장 거래가 거의 없는 때예요. 제철 달에 다시 확인해 보세요.") if now.month not in ss else ("가격 정보를 모으는 중", "t-mid", "제철이라 맛은 좋은 때예요.")
    return t, tc, td, f'<div class="box" style="background:var(--bg)"><span class="tag {tc}">지금 사도 돼?</span><div class="verdict">{E(t)}</div><p style="margin:0;color:var(--sub)">{E(td)}</p></div>'


def nutrition_box(fid):
    n = nutr_of(fid)
    if not n:
        return ""
    rows = "".join(f'<tr><td>{E(k)}</td><td class="num">{E(str(v))} {E(u)}</td></tr>' for k, v, u in n["items"])
    return (f'<div class="box"><h2>{E(FRUITS[fid]["name"])} 영양성분 ({E(n.get("per", "100g"))} 기준)</h2>'
            f'<table style="max-width:420px"><tbody>{rows}</tbody></table>'
            f'<p class="note">출처: {E(n.get("src", "식품의약품안전처 식품영양성분 데이터베이스"))} · 식품명: {E(n.get("food", ""))}</p></div>')


def others_html(fid):
    ss = seasons(fid); same = []
    for x in ss:
        for o in MONTHS[str(x)]["fruits"]:
            if o != fid and o not in same:
                same.append(o)
    others = (same + [k for k in FRUITS if k != fid and k not in same])[:8]
    return "".join(f'<a class="sc" href="/fruit/{o}.html">{fruit_svg(FRUITS[o]["color"], 40)}<h3>{E(FRUITS[o]["kw"])} 가격</h3></a>' for o in others)


def fruit_page(fid, now):
    if fid in GEO:
        return fruit_page_geo(fid, now)
    a = info(fid); f = a["f"]; nm = a["name"]; kw = f["kw"]
    ss = seasons(fid); season_txt = ", ".join(f"{x}월" for x in ss)
    today = f"{now.month}월 {now.day}일"
    ws = f.get("weights", [])
    best_w = [(w, (qrows(wq(fid, w)) or [None])[0]) for w in ws]
    t, tc, td, vbox = verdict_box(a, now)
    stats, chart = price_block(a, now)

    # 첫 문단: 검색어 그대로 ('귤 10kg 가격')
    parts = [f"{kw} {w} 최저가는 {won(b['price'])}(100g당 {won(round(b['per_kg'] / 10))})" for w, b in best_w if b]
    lead = (f"오늘 쿠팡 기준 " + ", ".join(parts) + "이에요. " if parts else f"{kw} {' · '.join(ws)} 가격을 매일 쿠팡에서 비교해요. ") + \
        f"가락시장 도매가 흐름으로 지금 사도 되는지도 알려드려요."

    reg = f.get("regions", [])
    reg_html = ""
    if reg:
        cards = []
        for r in reg:
            rows = qrows(r["q"]); b = rows[0] if rows else None
            inner = (f'<div class="wprice">{won(b["price"])}</div><div class="wsub">{E(b["name"][:34])}' + (f' · 100g당 {won(round(b["per_kg"] / 10))}' if b.get("per_kg") else "") + '</div>'
                     f'<a class="go" href="{E(b["url"])}" target="_blank" rel="sponsored noopener">쿠팡에서 보기</a>') if b else '<div class="wsub">상품 모으는 중</div>'
            cards.append(f'<div class="wc"><div class="wl">{E(r["name"])}</div>{inner}</div>')
        reg_html = (f'<section class="band" style="padding-top:0"><div class="w"><h2>산지별 {E(kw)} 가격</h2><p class="h2s">주산지: {E(f.get("origin", ""))}</p>'
                    f'<div class="wcards">{"".join(cards)}</div></div></section>')
    elif f.get("origin"):
        reg_html = f'<section class="band" style="padding-top:0"><div class="w"><h2>{E(nm)} 산지</h2><p class="h2s">주산지: {E(f["origin"])}</p></div></section>'

    nbox = nutrition_box(fid)
    nut_html = f'<section class="band" style="padding-top:0"><div class="w">{nbox}</div></section>' if nbox else ""

    qa = []
    for w, b in best_w:
        if b:
            qa.append((f"{kw} {w} 가격은 얼마예요?", f"{cp_date(wq(fid, w)) or today} 쿠팡 기준 {kw} {w} 최저가는 {won(b['price'])}(100g당 {won(round(b['per_kg'] / 10))})이에요. 상품마다 크기·등급이 달라서 100g당 값으로 비교하면 편해요."))
    qa.append((f"{nm} 지금 사도 돼요?", f"{t}. {td}"))
    qa.append((f"{nm} 제철은 언제예요?", f"{season_txt}에 제일 맛있어요." if ss else "제철 정보를 정리하는 중이에요."))
    if a["fresh"] and a["cur"]:
        qa.append((f"{nm} 오늘 도매가는 얼마예요?", f"{md(a['s'][-1][0])} 가락시장 기준 {a['var']} kg당 {won(a['cur'])}(5거래일 평균)이에요."
                   + (f" {a['pv']} {abs(a['chg']):g}% {'내렸어요' if a['chg'] < 0 else '올랐어요'}." if a["chg"] else "")))
    if f.get("origin"):
        qa.append((f"{nm} 주산지는 어디예요?", f["origin"]))
    if f.get("tips"):
        qa.append((f"{nm} 고를 때 뭘 봐야 해요?", " / ".join(f["tips"])))
    if f.get("store"):
        qa.append((f"{nm} 보관은 어떻게 해요?", " / ".join(f["store"][:2])))
    qa = qa[:7]

    wtxt = "·".join(ws)
    market_html = (f'<section class="band" style="padding-top:0"><div class="w"><h2>시장 시세 (가락시장)</h2>'
                   f'<p class="h2s">{E(a["var"] or nm)} 도매가 · 경매에서 상자 단위로 거래되는 값이라 소비자 가격과 달라요</p>{stats}{chart}</div></section>') if stats else ""
    body = f"""<section class="hero one"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/fruits.html">과일별 시세</a> › {E(nm)}</p>
<div class="date">{stamp(now, a["s"][-1][0] if a["s"] else None)}</div>
<h1>{E(kw)} {E(ws[0]) if ws else ""} 가격{f", {E(ws[1])} 최저가" if len(ws) > 1 else ""}<br><em style="color:var(--or)">{today} 오늘 시세</em></h1>
<p class="lead">{E(lead)}</p>{"".join(f'<a class="chip2" style="margin-right:8px" href="/p/{x["slug"]}.html">{E(x["title"].split(" - ")[0])} ›</a>' for x in LANDINGS if x["fid"] == fid)}</div></div></section>
<section class="band"><div class="w"><h2>중량별 {E(kw)} 쿠팡 최저가</h2><p class="h2s">{E(kw)} {E(wtxt)} · 100g당 값이 싼 상품 기준 · 매일 갱신</p>{weight_cards(fid)}</div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>{E(nm)} 지금 사도 돼?</h2><p class="h2s">가락시장 도매가 흐름으로 판단해요{f" · {a['ps']} {abs(a['chg']):g}% {'내림' if a['chg'] < 0 else '오름'}" if a["chg"] else ""}</p>
{vbox}</div></section>
{reg_html}{cheap_section(fid)}{nut_html}
<section class="band" style="padding-top:0"><div class="w"><div class="cols">
<div class="box"><h2>{E(nm)} 고르는 법</h2><ol>{"".join(f"<li>{E(x)}</li>" for x in f.get("tips", []))}</ol></div>
<div class="box"><h2>{E(nm)} 보관법</h2><ol>{"".join(f"<li>{E(x)}</li>" for x in f.get("store", []))}</ol></div></div></div></section>
{market_html}
<section class="band" style="padding-top:0"><div class="w"><h2>{E(nm)} 자주 묻는 질문</h2>{faq_html(qa)}</div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>다른 과일 가격</h2><p class="h2s">같은 철에 맛있는 과일부터</p><div class="season">{others_html(fid)}</div></div></section>"""
    title = (f"{kw} {ws[0]} 가격·{ws[1]} 최저가 오늘 시세 {today} | {nm} 고르는 법·보관법" if len(ws) > 1 else f"{kw} 가격 오늘 시세 {today} | 고르는 법·보관법")
    descr = (lead + f" 제철({season_txt}), 산지, 고르는 법·보관법까지.")[:155]
    return shell(title, descr, f"{SITE}/fruit/{fid}.html", body, now, [faq_ld(qa)])


# ---------------- GEO 시안: 질문형 과일 페이지 (content/geo.json 에 있는 과일만) ----------------
GEO = load("content/geo.json", {})


def count_per_kg(fid):
    """쿠팡 상품명의 'n-m과' 표기로 1kg에 몇 개인지. (과 수 범위, 무게kg, 상품명) 또는 None"""
    best = None
    for r in fid_rows(fid):
        mm = re.search(r"(\d+)\s*[-~]\s*(\d+)\s*(?:과|개|입)", r["name"])
        kg = kg_of(r["name"])
        if not mm or not kg:
            continue
        lo = int(mm.group(1)); hi = int(mm.group(2)) if mm.lastindex and mm.lastindex >= 2 else lo
        if lo <= 0 or hi < lo or hi / kg > 200:
            continue
        cand = (lo, hi, kg, r["name"])
        if best is None or kg > best[2]:
            best = cand
    return best


def sec(q, answer, body="", src=""):
    """질문형 섹션: H2 질문 → 첫 문장 결론 → 근거 → 출처"""
    return (f'<section class="band" style="padding-top:0"><div class="w"><h2>{E(q)}</h2>'
            f'<p class="ans">{answer}</p>{body}' + (f'<p class="note">출처: {src}</p>' if src else "") + '</div></section>')


def fruit_page_geo(fid, now):
    g = GEO[fid]
    a = info(fid); f = a["f"]; nm = a["name"]; kw = f["kw"]
    ss = seasons(fid); season_txt = ", ".join(f"{x}월" for x in ss)
    today = f"{now.month}월 {now.day}일"
    ws = f.get("weights", [])
    best_w = [(w, (qrows(wq(fid, w)) or [None])[0]) for w in ws]
    t, tc, td, vbox = verdict_box(a, now)
    stats, chart = price_block(a, now)
    asof = stamp(now, a["s"][-1][0] if a["s"] else None)
    i_nm = josa(nm, "은", "는")
    trend = (f"가락시장 도매가는 {a['ps']} {abs(a['chg']):g}% {'내렸어요' if a['chg'] < 0 else '올랐어요'}({md(a['s'][-1][0])} 경매 기준)."
             if a["fresh"] and a["chg"] is not None else "")

    # 첫 문단: 결론 → 숫자
    parts = [f"{kw} {w} {won(b['price'])}(100g당 {won(round(b['per_kg'] / 10))})" for w, b in best_w if b]
    lead = f"{t}. {td}" + (f" 오늘 쿠팡 최저가는 " + ", ".join(parts) + "이에요." if parts else "")

    # 1) 지금 사도 돼요?
    s_buy = sec(f"{nm} 지금 사도 돼요?", f'<span class="tag {tc}" style="font-size:15px;margin-right:6px">{E(t)}</span> {E(td)}', "",
                "한국농수산식품유통공사 가락시장 정산정보, " + E(asof))
    # 2) 얼마예요?
    cheap = min((b for _, b in best_w if b), key=lambda b: b["per_kg"], default=None)
    s_price = sec(f"{kw} {'·'.join(ws)} 가격은 얼마예요?",
                  (f"오늘 쿠팡에서 100g당 가장 싼 건 {E(kw)} {E(next(w for w, b in best_w if b is cheap))} {won(cheap['price'])}(100g당 {won(round(cheap['per_kg'] / 10))})이에요."
                   if cheap else "쿠팡 가격을 모으는 중이에요."),
                  weight_cards(fid), f"쿠팡 검색 결과 중 100g당 최저가 · 수집일 {E(cp_date(wq(fid, ws[0])) or today) if ws else E(today)}")
    # 3) 제철
    first_txt = ""
    if a["s"]:
        sx = a["s"]; i = len(sx) - 1
        while i > 0 and (_d(sx[i][0]) - _d(sx[i - 1][0])).days <= 20:
            i -= 1
        if i > 0 and len(sx) - i >= 5 and (now.date() - _d(sx[i][0])).days <= 90:
            first_txt = f" 가락시장에서 이번 철 첫 거래는 {md(sx[i][0])}이었어요."
    s_season = sec(f"{nm} 제철은 언제예요?",
                   E(g.get("season") or (f"{nm} 제철은 {season_txt}이에요." if ss else "")) + E(first_txt) + (" " + E(trend) if trend else ""),
                   "", E(g.get("season_src", "오늘제철 월별 제철 달력, 한국농수산식품유통공사 가락시장 정산정보")))
    # 4) 고르는 법
    s_pick = sec(f"맛있는 {nm}{josa(nm, '은', '는')} 어떻게 골라요?", E(g["pick"][0]),
                 f'<ol>{"".join(f"<li>{E(x)}</li>" for x in g["pick"][1:])}</ol>', E(g.get("pick_src", "")))
    # 5) 보관
    s_store = sec(f"{nm} 보관은 어떻게 해요? 얼마나 가요?", E(g["store"][0]),
                  f'<ol>{"".join(f"<li>{E(x)}</li>" for x in g["store"][1:])}</ol>', E(g.get("store_src", "")))
    # 6) 비슷한 과일과 차이
    c = g.get("compare")
    s_cmp = ""
    if c:
        th = "".join(f"<th>{E(x)}</th>" for x in c["cols"])
        rows = ""
        for r in c["rows"]:
            if isinstance(r[0], list):
                c0 = f'<td class="f"><a href="{E(r[0][1])}" style="color:var(--ink)">{E(r[0][0])}</a></td>'
            else:
                c0 = f'<td class="f">{E(r[0])}</td>'
            rows += "<tr>" + c0 + "".join(f"<td>{E(v)}</td>" for v in r[1:]) + "</tr>"
        s_cmp = sec(c["q"], E(c["a"]), f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table></div>'
                    + "".join(f'<a class="chip2" style="margin:10px 8px 0 0" href="{E(u)}">{E(x)} ›</a>' for x, u in c.get("links", [])), E(c.get("src", "")))
    # 7) 1kg에 몇 개
    cn = count_per_kg(fid)
    if cn:
        lo, hi, kg, pn = cn
        per_lo, per_hi = lo / kg, hi / kg
        rng = f"{per_lo:.0f}개" if round(per_lo) == round(per_hi) else f"{per_lo:.0f}~{per_hi:.0f}개"
        s_cnt = sec(f"{kw} 1kg에 몇 개예요?",
                    f"크기에 따라 다르지만 1kg에 약 {rng}예요. 쿠팡 상품 표기 기준 {kg:g}kg에 {lo}~{hi}과예요." if lo != hi else f"1kg에 약 {rng}예요. 쿠팡 상품 표기 기준 {kg:g}kg에 {lo}과예요.",
                    f'<p style="color:var(--sub);font-size:14px">같은 무게라도 과 수가 적을수록 알이 커요. ' + E(g.get("count_note", "")) + "</p>",
                    f"쿠팡 상품명 표기({E(pn[:40])}…) · 수집일 기준")
    else:
        s_cnt = sec(f"{kw} 1kg에 몇 개예요?", E(g.get("count", "크기마다 달라서 상품의 '몇 과' 표기를 확인하세요.")), "", E(g.get("count_src", "")))
    # 8) 영양
    n = nutr_of(fid)
    s_nut = ""
    if n:
        d = dict((k, (v, u)) for k, v, u in n["items"])
        first = "100g 기준 " + ", ".join(f"{k} {d[k][0]}{d[k][1]}" for k in ("에너지", "탄수화물", "비타민 C") if k in d) + "이에요."
        rows = "".join(f'<tr><td>{E(k)}</td><td class="num">{E(str(v))} {E(u)}</td></tr>' for k, v, u in n["items"])
        s_nut = sec(f"{nm} 영양 성분은 어떻게 돼요?", E(first), f'<table style="max-width:420px"><tbody>{rows}</tbody></table>',
                    f"식품의약품안전처 식품영양성분 데이터베이스 · 식품명 {E(n['food'])} · 100g 기준")
    # 9) 도매가
    s_mkt = ""
    if stats:
        s_mkt = sec(f"{nm} 도매 시세는 지금 얼마예요?",
                    f"{md(a['s'][-1][0])} 가락시장 기준 {E(a['var'])} kg당 {won(a['cur'])}(5거래일 평균)이에요." + (" " + E(trend.split("(")[0] + ".") if trend else ""),
                    f'<p style="color:var(--sub);font-size:14px">도매가는 경매에서 상자 단위로 거래되는 값이라 소비자 가격과 달라요. 오르는지 내리는지 흐름을 보는 데 써요.</p>{stats}{chart}', "")
    # FAQ
    qa = [(q, a_) for q, a_ in g.get("faq", [])][:5]
    qa = [(f"{nm} 지금 사도 돼요?", f"{t}. {td}")] + qa
    # 관련 링크
    rel = "".join(f'<a class="chip2" style="margin:0 8px 8px 0" href="{E(u)}">{E(x)} ›</a>' for x, u in g.get("related", []))
    body = f"""<section class="hero one"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/fruits.html">과일별 시세</a> › {E(nm)}</p>
<div class="date">{E(asof)}</div>
<h1>{E(kw)} {E(ws[0]) if ws else ""} 가격{f", {E(ws[1])} 최저가" if len(ws) > 1 else ""}<br><em style="color:var(--or)">{today} 오늘 시세</em></h1>
<p class="lead">{E(lead)}</p>{"".join(f'<a class="chip2" style="margin-right:8px" href="/p/{x["slug"]}.html">{E(x["title"].split(" - ")[0])} ›</a>' for x in LANDINGS if x["fid"] == fid)}</div></div></section>
<div style="height:28px"></div>
{s_buy}{s_price}{s_season}{cheap_section(fid)}{s_pick}{s_store}{s_cmp}{s_cnt}{s_nut}{s_mkt}
<section class="band" style="padding-top:0"><div class="w"><h2>{E(nm)} 자주 묻는 질문</h2>{faq_html(qa)}</div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>같이 보면 좋은 페이지</h2>{rel}<div class="season" style="margin-top:12px">{others_html(fid)}</div></div></section>"""
    title = (f"{kw} {ws[0]} 가격·{ws[1]} 최저가 오늘 시세 {today} | {nm} 고르는 법·보관법" if len(ws) > 1 else f"{kw} 가격 오늘 시세 {today} | 고르는 법·보관법")
    descr = (f"{today} {kw} 가격: " + ", ".join(parts) + f". {t}. 제철·고르는 법·보관법·1kg 몇 개까지." if parts else lead)[:155]
    return shell(title, descr, f"{SITE}/fruit/{fid}.html", body, now, [faq_ld(qa)])


GYUL_KINDS = [  # 출처: 농촌진흥청(감귤연구소·농사로) 자료. 시기는 날씨에 따라 조금씩 달라짐
    {"n": "극조생 귤", "m": [10, 11], "fid": "gyul", "t": "가장 먼저 나오는 귤. 껍질에 초록빛이 남은 것도 있고 새콤한 편"},
    {"n": "조생 귤 (노지)", "m": [11, 12, 1, 2, 3], "fid": "gyul", "q": "귤 10kg", "t": "겨울 귤의 주력. 11월 중순부터 본격 출하, 새콤달콤 균형"},
    {"n": "타이벡 감귤", "m": [11, 12, 1], "fid": "gyul", "q": "타이벡 감귤 5kg", "t": "품종이 아니라 재배 방식. 일반 귤보다 당도가 3브릭스 이상 높았다는 연구 결과가 있어요"},
    {"n": "하우스 귤", "m": [5, 6, 7, 8, 9], "fid": "gyul", "t": "비닐하우스에서 키워 여름에 나오는 귤. 겨울엔 거의 없어요"},
    {"n": "황금향", "m": [11, 12], "fid": None, "t": "만감류 중 일찍 나오는 편. 과즙이 많아요"},
    {"n": "레드향", "m": [12, 1, 2], "fid": "redhyang", "t": "껍질이 붉고 얇으며 아주 단 편. 출하 중심은 1~2월, 12월엔 이른 물량이 나와요"},
    {"n": "한라봉", "m": [1, 2, 3], "fid": "hallabong", "t": "꼭지가 볼록 튀어나온 만감류. 1~3월이 출하 중심"},
    {"n": "천혜향", "m": [2, 3], "fid": "cheonhyehyang", "t": "향이 진하고 껍질이 얇은 만감류. 2~3월이 출하 중심"},
]


def guide_gyul(L, now):
    m = now.month; today = f"{m}월 {now.day}일"
    a = info("gyul")
    on = [k for k in GYUL_KINDS if m in k["m"]]
    main = next((k for k in on if k["n"].startswith("조생")), on[0] if on else GYUL_KINDS[1])
    sweet = next((k for k in on if k["n"].startswith("타이벡")), None)
    b10 = (qrows(wq("gyul", "10kg")) or [None])[0]
    tb = (qrows("타이벡 감귤 5kg") or [None])[0]

    def buy(title, sub, r, q):
        if r:
            return (f'<div class="tp"><div class="tp-top" style="background:color-mix(in srgb,#F28C28 16%,var(--bg))">{fruit_svg("#F28C28", 56)}'
                    f'<div><div class="tp-what">{E(title)}</div><span style="font-size:13px;color:var(--sub)">{E(sub)}</span></div></div>'
                    f'<dl class="tp-qa"><dt>얼마?</dt><dd><b class="tp-price">{won(int(r["price"]))}</b> <span>100g당 {won(round(r["per_kg"] / 10))}</span> {cp_delta(q)}</dd>'
                    f'<dt>어디서?</dt><dd>쿠팡 최저가 <span class="cpn" style="min-height:0">{E(r["name"][:60])}</span></dd></dl>'
                    f'<a class="go" href="{E(r["url"])}" target="_blank" rel="sponsored noopener">쿠팡에서 바로 보기</a></div>')
        return (f'<div class="tp"><div class="tp-top" style="background:color-mix(in srgb,#F28C28 16%,var(--bg))">{fruit_svg("#F28C28", 56)}'
                f'<div><div class="tp-what">{E(title)}</div><span style="font-size:13px;color:var(--sub)">{E(sub)}</span></div></div>'
                f'<p style="padding:14px 16px;margin:0;color:var(--sub);font-size:14px">쿠팡 가격을 모으는 중이에요. 내일 아침에 채워져요.</p></div>')
    cards = buy("조생 귤 10kg", "지금 제일 많이 나오는 기본 귤", b10, wq("gyul", "10kg"))
    if sweet:
        cards += buy("타이벡 감귤 5kg", "더 단 걸 원하면 (조금 더 비쌈)", tb, "타이벡 감귤 5kg")
    head = f"{m}월엔 <em style=\"color:var(--or)\">{E(main['n'].split(' ')[0])} 귤</em>을 사세요"
    lead = (f"지금은 {main['n']}이 가장 많이 나오는 때예요." + (" 더 달게 먹고 싶으면 같은 시기에 나오는 타이벡 감귤을 고르세요." if sweet else "")
            + (f" 가락시장 귤 도매가는 {a['ps']} {abs(round(a['chg']))}% {'내렸어요' if a['chg'] < 0 else '올랐어요'}." if a.get("fresh") and a.get("chg") else ""))

    # 달력표
    th = "".join(f'<th style="text-align:center;padding:6px 2px">{x}</th>' for x in range(1, 13))
    rows = ""
    for k in GYUL_KINDS:
        cells = "".join(f'<td style="padding:6px 2px;text-align:center"><span style="display:block;height:14px;border-radius:4px;background:{"var(--or)" if x in k["m"] else "var(--line)"};{"outline:2px solid var(--ink);" if x == m and x in k["m"] else ""}"></span></td>' for x in range(1, 13))
        nm = f'<a href="/fruit/{k["fid"]}.html" style="color:var(--ink)">{E(k["n"])}</a>' if k["fid"] and k["fid"] != "gyul" else E(k["n"])
        rows += f'<tr><td class="f" style="padding:6px 8px">{nm}</td>{cells}</tr>'
    cal = f'<div class="scroll"><table><thead><tr><th>종류</th>{th}</tr></thead><tbody>{rows}</tbody></table></div>'

    # 비교 카드 (지금 가격은 데이터로)
    cmp = ""
    for k in GYUL_KINDS:
        now_on = m in k["m"]
        price = ""
        if k.get("q"):
            r = (qrows(k["q"]) or [None])[0]
            price = f'쿠팡 100g당 {won(round(r["per_kg"] / 10))}' if r else ""
        elif k["fid"] and now_on:
            cp = cp_best(k["fid"])
            price = f'쿠팡 100g당 {won(round(cp["per_kg"] / 10))}' if cp else ""
        cmp += (f'<div class="sc" style="{"border-color:var(--or)" if now_on else "opacity:.75"}"><h3>{E(k["n"])} '
                f'<span class="tag {"t-buy" if now_on else "t-mid"}" style="font-size:12px">{"지금 나옴" if now_on else "제철 아님"}</span></h3>'
                f'<p>{E(k["t"])}</p><p style="margin-top:6px">{", ".join(f"{x}월" for x in k["m"])}</p>'
                + (f'<div class="pr">{price}</div>' if price else "") + '</div>')

    qa = [("타이벡 감귤은 품종이에요?", "아니에요. 땅에 '타이벡'이라는 흰 피복 자재를 깔아 키운 재배 방식이에요. 농촌진흥청 감귤연구소 자료에서는 일반 감귤보다 당도가 3브릭스 이상 높게 나왔어요. 다만 모든 타이벡 감귤이 똑같이 단 건 아니에요."),
          ("극조생과 조생은 뭐가 달라요?", "수확 시기 차이예요. 극조생은 10월부터, 조생은 11월 중순부터 본격적으로 나와요. 극조생은 초록빛이 남아 새콤한 편이고, 조생이 겨울 귤의 주력이에요."),
          ("하우스 귤은 언제 나와요?", "비닐하우스에서 키워 주로 여름(5~9월)에 나와요. 겨울에 사는 귤은 대부분 노지 귤이에요."),
          ("한라봉·천혜향은 지금 사도 돼요?", "농촌진흥청 자료 기준으로 한라봉은 1~3월, 천혜향은 2~3월이 출하 중심이에요. 지금 나오는 건 이른 물량이라 값이 비싸거나 신맛이 남아 있을 수 있어요."),
          (f"귤 10kg은 지금 얼마예요?", f"{today} 쿠팡 기준 최저 {won(int(b10['price']))}(100g당 {won(round(b10['per_kg'] / 10))})이에요." if b10 else "쿠팡 가격을 모으는 중이에요.")]
    body = f"""<section class="hero top"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/fruit/gyul.html">귤 시세</a> › 귤 종류</p>
<div class="date">{stamp(now, a["s"][-1][0] if a["s"] else None)} · 귤 종류 한눈에 보기</div>
<h1>{head}</h1><p class="lead">{E(lead)}</p>
<div class="tps tps2" style="max-width:{760 if sweet else 380}px">{cards}</div></div></div></section>
<section class="band"><div class="w"><h2>귤 종류별 나오는 달</h2><p class="h2s">주황색이 나오는 달 · 테두리가 이번 달</p>{cal}
<p class="note">자료: 농촌진흥청(감귤연구소·농사로). 날씨에 따라 출하 시기가 조금씩 달라질 수 있어요.</p></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>종류별 특징과 지금 가격</h2><p class="h2s">지금 나오는 종류는 주황 테두리 · 가격은 쿠팡 100g당 최저가(주기적으로 갱신)</p><div class="season">{cmp}</div></div></section>
<section class="band" style="padding-top:0"><div class="w"><div class="box"><h2>귤 고르는 법</h2><ol>{"".join(f"<li>{E(t)}</li>" for t in FRUITS["gyul"].get("tips", []))}</ol>
<p class="note"><a href="/fruit/gyul.html">귤 시세·보관법 전체 보기 ›</a></p></div></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(qa)}</div></section>"""
    title = f"귤 종류 차이 - {m}월엔 어떤 귤? 극조생·조생·타이벡·하우스 | {NAME}"
    descr = f"{m}월에 사야 할 귤은? 극조생·조생·타이벡·하우스 귤과 레드향·한라봉·천혜향이 나오는 달, 맛 차이, 오늘 쿠팡 100g당 최저가까지 한눈에."
    return shell(title, descr, f"{SITE}/p/{L['slug']}.html", body, now, [faq_ld(qa)])

TTALGI_KINDS = [  # 출처: 농촌진흥청(농사로·월간 웹진), 한국농촌경제연구원. 점유율은 재배면적 기준
    {"n": "설향", "q": "설향 딸기", "share": "약 82~85%", "feel": "부드러움", "taste": "새콤달콤, 과즙 많음", "size": "보통(한 알 20g 안팎)",
     "t": "2005년 충남농업기술원이 만든 국산 대표 품종. 마트·쿠팡 딸기 대부분이 설향이에요"},
    {"n": "금실", "q": "금실 딸기", "share": "약 4~8%", "feel": "단단함", "taste": "진한 단맛",
     "size": "보통", "t": "과육이 단단해 잘 안 무르고 단맛이 진한 편. 수출을 가장 많이 하는 품종이에요"},
    {"n": "킹스베리", "q": "킹스베리 딸기", "share": "약 1%", "feel": "부드러움", "taste": "달콤, 향 좋음",
     "size": "아주 큼(한 알 40g 안팎)", "t": "설향보다 2배쯤 큰 대과 품종. 선물용으로 많이 찾고 값이 비싼 편"},
    {"n": "죽향", "q": "죽향 딸기", "share": "약 3%", "feel": "단단한 편", "taste": "당도 높은 편",
     "size": "보통", "t": "담양에서 만든 품종. 주요 품종 중 당도가 높기로 알려져 있어요"},
    {"n": "장희", "q": "장희 딸기", "share": "약 2%", "feel": "아주 부드러움", "taste": "달고 산미 적음",
     "size": "길쭉한 모양", "t": "일본 품종(아키히메). 수분이 많고 물러서 빨리 먹어야 해요"},
]


def guide_ttalgi(L, now):
    m = now.month; today = f"{m}월 {now.day}일"
    a = info("ttalgi")
    season = m in (12, 1, 2, 3, 4, 5)
    C = "#E5484D"
    names = [k["n"] for k in TTALGI_KINDS]
    # 여러 품종을 한 상품에 섞어 파는 건(예: '설향 금실' 옵션 상품) 그 품종 가격으로 안 씀
    pr = {k["n"]: next((r for r in qrows(k["q"]) if not any(o in r["name"] for o in names if o != k["n"])), None) for k in TTALGI_KINDS}

    def buy(k, sub):
        r = pr.get(k["n"])
        top = (f'<div class="tp"><div class="tp-top" style="background:color-mix(in srgb,{C} 14%,var(--bg))">{fruit_svg(C, 56)}'
               f'<div><div class="tp-what">{E(k["n"])} 딸기</div><span style="font-size:13px;color:var(--sub)">{E(sub)}</span></div></div>')
        if r:
            return (top + f'<dl class="tp-qa"><dt>왜?</dt><dd>{E(k["feel"])} · {E(k["taste"])}</dd>'
                    f'<dt>얼마?</dt><dd><b class="tp-price">{won(int(r["price"]))}</b> <span>100g당 {won(round(r["per_kg"] / 10))}</span> {cp_delta(k["q"])}</dd>'
                    f'<dt>어디서?</dt><dd>쿠팡 최저가 <span class="cpn" style="min-height:0">{E(r["name"][:60])}</span></dd></dl>'
                    f'<a class="go" href="{E(r["url"])}" target="_blank" rel="sponsored noopener">쿠팡에서 바로 보기</a></div>')
        return (top + f'<dl class="tp-qa"><dt>왜?</dt><dd>{E(k["feel"])} · {E(k["taste"])}</dd></dl>'
                f'<p style="padding:0 16px 14px;margin:0;color:var(--sub);font-size:14px">쿠팡 가격을 모으는 중이에요. 내일 아침에 채워져요.</p></div>')
    K = {k["n"]: k for k in TTALGI_KINDS}
    cards = buy(K["설향"], "처음이면 이거 · 가장 흔하고 무난") + buy(K["금실"], "단단하고 진하게 단 걸 원하면") + buy(K["킹스베리"], "선물용 · 크고 화려하게")
    if season:
        head = '딸기는 <em style="color:#E5484D">설향</em>이 무난해요'
        lead = "국내 딸기밭 10곳 중 8곳 이상이 설향이라 마트 딸기는 대부분 설향이에요. 단단하고 진한 단맛을 원하면 금실, 선물이면 알이 큰 킹스베리를 고르세요."
    else:
        head = '지금은 <em style="color:#E5484D">딸기 철이 아니에요</em>'
        lead = "국산 생딸기는 겨울 하우스 딸기라 12월부터 5월까지 나와요. 품종별 맛 차이는 아래에서 미리 보세요."
    if a.get("fresh") and a.get("chg"):
        lead += f" 가락시장 딸기 도매가는 {a['ps']} {abs(round(a['chg']))}% {'내렸어요' if a['chg'] < 0 else '올랐어요'}."

    th = "".join(f"<th>{x}</th>" for x in ("품종", "식감", "맛", "크기", "재배 비중", "쿠팡 100g당"))
    rows = ""
    for k in TTALGI_KINDS:
        r = pr.get(k["n"])
        rows += (f'<tr><td class="f">{E(k["n"])}</td><td>{E(k["feel"])}</td><td>{E(k["taste"])}</td><td>{E(k["size"])}</td>'
                 f'<td>{E(k["share"])}</td><td>{won(round(r["per_kg"] / 10)) if r else "-"}</td></tr>')
    table = f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table></div>'
    cmp = "".join(f'<div class="sc"><h3>{E(k["n"])}</h3><p>{E(k["t"])}</p>'
                  + (f'<div class="pr">쿠팡 100g당 {won(round(pr[k["n"]]["per_kg"] / 10))}</div>' if pr.get(k["n"]) else "") + "</div>" for k in TTALGI_KINDS)
    s = pr.get("설향")
    qa = [("설향·금실·킹스베리 중 뭐가 제일 달아요?", "품종보다 수확 시기와 숙성 정도에 따라 더 크게 달라져요. 일반적으로 금실과 죽향은 단맛이 진한 편, 설향은 새콤달콤, 킹스베리는 부드럽고 향이 좋은 편으로 알려져 있어요."),
          ("마트 딸기는 대부분 무슨 품종이에요?", "설향이에요. 국내 딸기 재배면적의 80% 이상이 설향이에요(농촌진흥청·한국농촌경제연구원 자료)."),
          ("딸기 제철은 언제예요?", "국산 생딸기는 대부분 겨울 하우스 딸기라 12월부터 5월까지 나와요. 한겨울~이른 봄에 맛이 좋다는 평이 많아요."),
          ("킹스베리는 왜 비싸요?", "알이 설향의 2배쯤(한 알 40g 안팎)으로 크고 재배 물량이 적어서예요. 주로 선물용으로 팔려요."),
          ("딸기 1kg은 지금 얼마예요?", f"{today} 쿠팡 기준 설향 딸기 최저 {won(int(s['price']))}(100g당 {won(round(s['per_kg'] / 10))})이에요." if s else "쿠팡 가격을 모으는 중이에요.")]
    body = f"""<section class="hero top"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/fruit/ttalgi.html">딸기 시세</a> › 딸기 품종</p>
<div class="date">{stamp(now, a["s"][-1][0] if a["s"] else None)} · 딸기 품종 한눈에 보기</div>
<h1>{head}</h1><p class="lead">{E(lead)}</p>
<div class="tps" style="max-width:1100px">{cards}</div></div></div></section>
<section class="band"><div class="w"><h2>딸기 품종 비교표</h2><p class="h2s">식감·맛·크기와 쿠팡 100g당 최저가(주기적으로 갱신)</p>{table}
<p class="note">자료: 농촌진흥청(농사로·월간 웹진), 한국농촌경제연구원. 재배 비중은 조사 연도에 따라 달라요. 맛은 일반적인 평가이고, 같은 품종도 농가·시기에 따라 달라요.</p></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>품종별 한 줄 정리</h2><div class="season">{cmp}</div></div></section>
<section class="band" style="padding-top:0"><div class="w"><div class="box"><h2>딸기 고르는 법</h2><ol>{"".join(f"<li>{E(t)}</li>" for t in FRUITS["ttalgi"].get("tips", []))}</ol>
<p class="note"><a href="/fruit/ttalgi.html">딸기 시세·보관법 전체 보기 ›</a></p></div></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(qa)}</div></section>"""
    title = f"딸기 품종 차이 - 설향·금실·킹스베리·죽향·장희 뭐가 맛있을까 | {NAME}"
    descr = "딸기 품종별 맛·식감·크기 차이와 오늘 쿠팡 100g당 최저가. 처음이면 설향, 단맛 진하게는 금실, 선물은 킹스베리."
    return shell(title, descr, f"{SITE}/p/{L['slug']}.html", body, now, [faq_ld(qa)])

SEOL = datetime.date(2027, 2, 7)  # 2027년 설날 (우주항공청 월력요항). 연휴 2/6~2/9
SEOL_KINDS = [  # (fid, 검색어, 카드 설명)
    ("sagwa", "사과 선물세트", "어른 선물로 가장 무난 · 저장 사과라 오래 둬도 괜찮아요"),
    ("bae", "배 선물세트", "차례상·어른 선물 단골 · 서늘한 곳에서 오래 가요"),
    ("hallabong", "한라봉 선물세트", "겨울 제철 만감류 · 1~3월이 출하 중심"),
    ("redhyang", "레드향 선물세트", "아주 단 만감류 · 1~2월이 출하 중심"),
]


def guide_seol(L, now):
    m = now.month; today = f"{m}월 {now.day}일"
    d = (SEOL - now.date()).days
    g0 = SEOL - datetime.timedelta(days=24); g1 = SEOL + datetime.timedelta(days=5)
    C = {"sagwa": "#D6453D", "bae": "#C9A54A", "hallabong": "#F28C28", "redhyang": "#E0603A"}
    items = []
    for fid, q, why in SEOL_KINDS:
        a = info(fid)
        r = (qrows(q) or [None])[0]
        items.append(dict(fid=fid, q=q, why=why, a=a, r=r, nm=a["name"]))
    fresh = [x for x in items if x["a"].get("fresh") and x["a"].get("chg") is not None]
    best = min(fresh, key=lambda x: x["a"]["chg"]) if fresh else items[0]
    order = [best] + [x for x in items if x is not best]

    def trend(x):
        ch = x["a"].get("chg")
        if not x["a"].get("fresh") or ch is None:
            return "시세 자료 모으는 중"
        return f"도매가 {x['a']['ps']} {abs(round(ch))}% {'↓ 내림' if ch < 0 else '↑ 오름'}"

    def card(x):
        top = (f'<div class="tp"><div class="tp-top" style="background:color-mix(in srgb,{C[x["fid"]]} 14%,var(--bg))">{fruit_svg(C[x["fid"]], 56)}'
               f'<div><div class="tp-what">{E(x["nm"])} 선물세트</div><span style="font-size:13px;color:var(--sub)">{E(x["why"])}</span></div></div>')
        qa = f'<dl class="tp-qa"><dt>왜?</dt><dd>{E(trend(x))}</dd>'
        if x["r"]:
            r = x["r"]
            return (top + qa + f'<dt>얼마?</dt><dd><b class="tp-price">{won(int(r["price"]))}</b> <span>100g당 {won(round(r["per_kg"] / 10))}</span></dd>'
                    f'<dt>어디서?</dt><dd>쿠팡 최저가 <span class="cpn" style="min-height:0">{E(r["name"][:60])}</span></dd></dl>'
                    f'<a class="go" href="{E(r["url"])}" target="_blank" rel="sponsored noopener">쿠팡에서 바로 보기</a></div>')
        return top + qa + '</dl><p style="padding:0 16px 14px;margin:0;color:var(--sub);font-size:14px">쿠팡 선물세트 가격을 모으는 중이에요.</p></div>'
    cards = "".join(card(x) for x in order[:3])
    if fresh:
        nm = best["nm"]; ga = "이" if (ord(nm[-1]) - 0xAC00) % 28 else "가"
        down = best["a"]["chg"] < 0
        head = f'설 과일 선물, 지금은 <em style="color:var(--or)">{E(nm)}</em>{ga} {"값이 내리는 중" if down else "제일 덜 올랐어요"}'
        lead = (f"가락시장 도매가 기준으로 {best['a']['ps']} {nm}{ga} " + (f"{abs(round(best['a']['chg']))}% 내려" if down else f"가장 적게({round(best['a']['chg'])}%) 올라")
                + " 사과·배·한라봉·레드향 중 값 부담이 가장 덜해요.")
    else:
        head = '설 과일 선물은 <em style="color:var(--or)">사과·배</em>가 무난해요'
        lead = "어른 선물로 가장 많이 찾는 건 사과·배 세트예요."
    lead += f" 설날({SEOL.month}월 {SEOL.day}일)까지 {d}일 남았어요." if d > 0 else ""

    rows = ""
    for x in items:
        r = x["r"]
        rows += (f'<tr><td class="f"><a href="/fruit/{x["fid"]}.html" style="color:var(--ink)">{E(x["nm"])}</a></td><td>{E(trend(x))}</td>'
                 f'<td>{won(int(r["price"])) if r else "-"}</td><td>{won(round(r["per_kg"] / 10)) if r else "-"}</td></tr>')
    table = f'<div class="scroll"><table><thead><tr><th>과일</th><th>요즘 시세 흐름</th><th>쿠팡 세트 최저가</th><th>100g당</th></tr></thead><tbody>{rows}</tbody></table></div>'
    tips = ["받는 분 집에 둘 곳을 생각하세요. 사과·배는 서늘한 곳에서 오래 가고, 한라봉·레드향은 껍질이 얇아 빨리 드시는 게 좋아요.",
            "선물세트는 '몇 kg에 몇 과'를 보세요. 같은 5kg이라도 과 수가 적을수록 알이 커요.",
            "설 직전 1~2주는 택배가 몰려요. 쇼핑몰마다 설 전 배송 마감일이 다르니 주문 전에 꼭 확인하세요.",
            "과일은 생물이라 받는 날짜를 맞추는 게 중요해요. 받는 분이 집에 없는 날 도착하지 않게 날짜를 정해 보내세요."]
    qa = [("2027년 설날은 언제예요?", "2027년 설날은 2월 7일 일요일이에요. 연휴는 2월 6일(토)부터 대체공휴일인 9일(화)까지 나흘이에요(우주항공청 월력요항)."),
          ("공무원·교사에게 과일 선물, 얼마까지 돼요?", f"청탁금지법상 농수산물 선물은 평소 15만 원, 설·추석 기간(명절 전 24일~후 5일)에는 30만 원까지예요. 2027년 설 기간은 {g0.month}월 {g0.day}일~{g1.month}월 {g1.day}일이에요. 다만 직무와 직접 관련 있는 사람에게는 금액과 상관없이 안 돼요."),
          ("사과랑 배 중에 뭐가 나아요?", "둘 다 저장성이 좋아 명절 선물로 무난해요. 값은 해마다 작황에 따라 달라서, 위 표의 요즘 시세 흐름을 보고 덜 오른 쪽을 고르면 같은 돈으로 더 좋은 세트를 살 수 있어요."),
          ("언제 사야 싸요?", "명절 직전에는 수요가 몰려 값이 오르기 쉬워요. 미리 사서 보관하기 어려운 과일은 설 2~3주 전쯤 날짜 지정 배송으로 주문하는 게 무난해요."),
          ("한라봉·레드향은 설 때 맛있어요?", "농촌진흥청 자료 기준으로 한라봉은 1~3월, 레드향은 1~2월이 출하 중심이라 설 즈음이 제철이에요.")]
    body = f"""<section class="hero top"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › 설 선물 과일</p>
<div class="date">{stamp(now)} · 설날 {SEOL.month}월 {SEOL.day}일{f" · D-{d}" if d > 0 else ""}</div>
<h1>{head}</h1><p class="lead">{E(lead)}</p>
<div class="tps" style="max-width:1100px">{cards}</div></div></div></section>
<section class="band"><div class="w"><h2>설 선물 과일 한눈에 비교</h2><p class="h2s">시세 흐름은 가락시장 도매가(기본 2주, 출하 초기 과일은 첫 거래일부터) · 가격은 쿠팡 선물세트 최저가(주기적으로 갱신)</p>{table}
<p class="note">선물세트는 구성(무게·과 수·포장)에 따라 값이 크게 달라요. 표의 값은 검색된 세트 중 가장 싼 값이에요.</p></div></section>
<section class="band" style="padding-top:0"><div class="w"><div class="box"><h2>과일 선물 보낼 때 이것만 보세요</h2><ol>{"".join(f"<li>{E(t)}</li>" for t in tips)}</ol></div></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(qa)}</div></section>"""
    title = f"설 선물 과일 추천 - 사과·배·한라봉·레드향 선물세트 가격 비교 | {NAME}"
    descr = f"2027 설날(2월 7일) 과일 선물, 뭘 보낼까? 사과·배·한라봉·레드향 선물세트 쿠팡 최저가와 요즘 시세 흐름, 보낼 때 주의할 점까지."
    return shell(title, descr, f"{SITE}/p/{L['slug']}.html", body, now, [faq_ld(qa)])


def landing_page(L, now):
    if L.get("type") == "guide":
        return {"ttalgi": guide_ttalgi, "seol": guide_seol}.get(L.get("g", L["fid"]), guide_gyul)(L, now)
    fid = L["fid"]; a = info(fid); f = a["f"]; kw = f["kw"]; nm = a["name"]
    today = f"{now.month}월 {now.day}일"
    t, tc, td, vbox = verdict_box(a, now)
    stats, chart = price_block(a, now)
    typ = L["type"]
    if typ == "weight":
        q = wq(fid, L["w"]); label = f"{kw} {L['w']}"
    elif typ == "region":
        r = next(x for x in f["regions"] if x["name"] == L["name"]); q = r["q"]; label = r["name"]
    elif typ == "query":
        q = L["q"]; label = L["label"]
    else:
        q = None; label = f"{nm} 제철"
    rows = qrows(q, ugly=(typ == "query")) if q else []
    b = rows[0] if rows else None
    if b:
        lead = f"{cp_date(q) or today} 쿠팡 기준 {label} 최저가는 {won(b['price'])}" + (f"(100g당 {won(round(b['per_kg'] / 10))})" if b.get("per_kg") else "") + "예요. 100g당 값이 싼 순서로 모았어요."
    elif typ == "season":
        lead = f"{nm} 제철은 {', '.join(f'{x}월' for x in seasons(fid))}이에요. 오늘 도매가 흐름으로 지금 사도 되는지 알려드려요."
    else:
        lead = f"{label} 가격을 매일 쿠팡에서 모아 100g당 값으로 비교해요."
    sec_prod = (f'<section class="band"><div class="w"><h2>{E(label)} 최저가 순위</h2><p class="h2s">100g당 값이 싼 순서 · 매일 갱신</p>{prod_list(rows, 6)}</div></section>') if q else \
        (f'<section class="band"><div class="w"><h2>{E(nm)} 제철 달력</h2><div class="months">{"".join(f"<span class={chr(34)}{"on" if x in seasons(fid) else ""}{chr(34)}>{x}</span>" for x in range(1, 13))}</div>'
         f'<p class="h2s" style="margin-top:12px">중량별 쿠팡 최저가</p>{weight_cards(fid)}</div></section>')
    others = [f'<a class="tag t-mid" style="text-decoration:none" href="/p/{x["slug"]}.html">{E(x["title"].split(" 가격")[0].split(" 제철")[0])}</a>' for x in LANDINGS if x["slug"] != L["slug"]]
    qa = []
    if b:
        qa.append((f"{label} 가격은 얼마예요?", lead))
    qa.append((f"{nm} 지금 사도 돼요?", f"{t}. {td}"))
    qa.append((f"{nm} 제철은 언제예요?", f"{', '.join(f'{x}월' for x in seasons(fid))}에 제일 맛있어요."))
    if a["fresh"] and a["cur"]:
        qa.append((f"{nm} 도매가는 지금 얼마예요?", f"{md(a['s'][-1][0])} 가락시장 기준 kg당 {won(a['cur'])}(5거래일 평균)이에요."))
    if f.get("tips"):
        qa.append((f"{nm} 고르는 법은?", " / ".join(f["tips"])))
    body = f"""<section class="hero one"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/fruit/{fid}.html">{E(nm)} 시세</a> › {E(label)}</p>
<div class="date">{stamp(now, a["s"][-1][0] if a["s"] else None)}</div><h1>{L["h1"]}</h1><p class="lead">{E(lead)}</p></div></div></section>
{sec_prod}
<section class="band" style="padding-top:0"><div class="w"><h2>{E(nm)} 지금 사도 돼?</h2>{vbox}{stats}{chart}
<p class="note"><a href="/fruit/{fid}.html">{E(nm)} 시세·산지·고르는 법·보관법 전체 보기 ›</a></p></div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(qa)}</div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>많이 찾는 과일 가격</h2><div style="display:flex;flex-wrap:wrap;gap:8px">{"".join(others)}</div></div></section>"""
    title = f"{L['title']} 오늘 {today} | {NAME}"
    return shell(title, lead[:155], f"{SITE}/p/{L['slug']}.html", body, now, [faq_ld(qa)])


def fruits_index(now):
    order = sorted(FRUITS, key=lambda k: (now.month not in seasons(k), FRUITS[k]["name"]))
    cards = []
    for k in order:
        a = info(k)
        pr = f'<div class="pr">{"쿠팡 100g당 " + won(round(a["cp"]["per_kg"] / 10)) + " " if a["cp"] else "도매 "}{arrow(a["chg"])}</div>' if a["fresh"] and a["cur"] else '<div class="pr" style="color:var(--sub)">제철 아님</div>'
        cards.append(f'<a class="sc" href="/fruit/{k}.html">{fruit_svg(a["color"])}<h3>{E(a["name"])}</h3><p>{", ".join(f"{x}월" for x in seasons(k))}</p>{pr}</a>')
    tips = "".join(f'<div class="box"><h3 style="margin:0 0 6px">{E(FRUITS[k]["name"])}</h3><ol style="margin:0">{"".join(f"<li>{E(t)}</li>" for t in FRUITS[k].get("tips", [])[:2])}</ol></div>' for k in order[:6])
    body = f"""<section class="hero one"><div class="w"><div><p class="crumb"><a href="/">{NAME}</a> › 과일별 시세</p><h1>과일별 시세</h1>
<p class="lead">과일을 누르면 오늘 시세·제철·고르는 법·보관법을 볼 수 있어요. 지금 제철인 과일이 앞에 있어요.</p></div></div></section>
<section class="band"><div class="w"><div class="season">{"".join(cards)}</div></div></section>
<section class="band" style="padding-top:0" id="how"><div class="w"><h2>제철 과일 고르는 법</h2><p class="h2s">자세한 건 과일별 페이지에서 볼 수 있어요</p><div class="cols">{tips}</div></div></section>"""
    return shell(f"과일별 시세·제철·고르는 법 모음 | {NAME}", "감귤·딸기·사과·배·한라봉 등 20가지 과일의 오늘 시세, 제철, 고르는 법, 보관법을 모았어요.", f"{SITE}/fruits.html", body, now)


# ---------------- 제철 노트 (질문형 정보 글) ----------------
def _wavg(key, lo, hi, base):
    xs = [v for d, v in raw_of(key) if lo <= (_d(d) - base).days <= hi]
    q = sum(x[0] for x in xs); t = sum(x[1] for x in xs)
    return round(t / q) if q else None


def note_mangam(now):
    ks = [("redhyang", "레드향"), ("hallabong", "한라봉"), ("cheonhyehyang", "천혜향")]
    rows = ""
    for fid, nm in ks:
        a = info(fid); cp = a["cp"]
        tr = f"{a['ps']} {abs(round(a['chg']))}% {'↓' if a['chg'] < 0 else '↑'}" if a["fresh"] and a["chg"] is not None else "거래 적음"
        rows += f'<tr><td class="f"><a href="/fruit/{fid}.html" style="color:var(--ink)">{nm}</a></td><td>{won(round(cp["per_kg"] / 10)) if cp and a["fresh"] else "-"}</td><td>{E(tr)}</td></tr>'
    cheap = sorted([(info(f)["cp"]["per_kg"], n) for f, n in ks if info(f)["cp"] and info(f)["fresh"]])
    cheap_txt = f"오늘 쿠팡 100g당 최저가로는 {cheap[0][1]}{josa(cheap[0][1], '이', '가')} 가장 싸요." if cheap else "오늘은 비교할 가격 자료가 부족해요."
    secs = [
        ("레드향·천혜향·한라봉은 뭐예요?", "셋 다 일반 감귤과 오렌지류를 교배해 만든 '만감류'예요. 일반 귤보다 크고 늦게(주로 1~3월) 나와요.",
         "", "농촌진흥청 국립원예특작과학원 감귤연구소"),
        ("언제 나와요?", "황금향 11~12월, 레드향 1~2월, 한라봉 1~3월, 천혜향 2~3월이 출하 중심이에요.",
         '<div class="scroll"><table><thead><tr><th>종류</th><th>출하 중심</th><th>생김새</th></tr></thead><tbody>'
         '<tr><td class="f">레드향</td><td>1~2월</td><td>껍질이 붉고 얇음</td></tr><tr><td class="f">한라봉</td><td>1~3월</td><td>꼭지가 볼록 튀어나옴</td></tr>'
         '<tr><td class="f">천혜향</td><td>2~3월</td><td>향이 진함</td></tr><tr><td class="f">황금향</td><td>11~12월</td><td>만감류 중 일찍 나옴</td></tr></tbody></table></div>',
         "농촌진흥청 국립원예특작과학원 감귤연구소"),
        ("뭐가 제일 달아요?", "제주 상품 기준 당도는 한라봉 12.0브릭스 이상, 레드향·천혜향 11.0브릭스 이상이에요. 다만 실제 당도는 농가와 수확 시기에 따라 더 크게 달라져요.",
         '<p style="color:var(--sub);font-size:14px">상품 기준은 "이 정도는 넘어야 상품으로 판다"는 최소선이에요. 브릭스 표기가 있는 상품이면 그 숫자를 보는 게 더 정확해요.</p>',
         "제주특별자치도농업기술원"),
        ("크기는 얼마나 달라요?", "제주 상품 기준 무게는 한라봉 200g 이상, 레드향·천혜향 150g 이상이에요. 한라봉이 가장 큰 편이에요.",
         "", "제주특별자치도농업기술원"),
        ("지금 뭐가 제일 싸요?", E(cheap_txt),
         f'<div class="scroll"><table><thead><tr><th>종류</th><th>쿠팡 100g당 최저가</th><th>도매가 흐름</th></tr></thead><tbody>{rows}</tbody></table></div>',
         f"쿠팡 검색 결과(매일 갱신), 한국농수산식품유통공사 가락시장 정산정보 · {E(stamp(now))}"),
        ("설 선물로는 뭐가 좋아요?", "설 직전 물량으로는 레드향이 많아요. 제주 레드향은 설날 전 15~20일 사이에 출하량이 많아요.",
         '<p><a class="chip2" href="/p/seol-gift.html">설 선물 과일 가격 비교 ›</a></p>', "제주특별자치도농업기술원 레드향 재배기술(2021)"),
    ]
    faq = [("레드향이랑 천혜향 중 뭐가 먼저 나와요?", "레드향이 먼저예요. 레드향은 1~2월, 천혜향은 2~3월이 출하 중심이에요(농촌진흥청)."),
           ("한라봉은 왜 꼭지가 튀어나와 있어요?", "한라봉 품종의 생김새 특징이에요. 그래서 한라산 봉우리를 닮았다는 뜻의 이름이 붙었어요."),
           ("12월에도 살 수 있어요?", "레드향·한라봉은 12월에 이른 물량이 나오고, 천혜향은 2월 전엔 거의 없어요.")]
    return dict(slug="redhyang-cheonhyehyang-hallabong", title="레드향 천혜향 한라봉 차이 - 뭐가 더 달고 언제 나올까",
                h1="레드향·천혜향·한라봉,<br>뭐가 달라요?", pub="2026-12-08",
                lead="셋 다 감귤과 오렌지를 교배한 만감류예요. 나오는 때(레드향 1~2월, 한라봉 1~3월, 천혜향 2~3월)와 크기, 당도 기준이 달라요.",
                secs=secs, faq=faq, rel=[("레드향 시세", "/fruit/redhyang.html"), ("한라봉 시세", "/fruit/hallabong.html"), ("천혜향 시세", "/fruit/cheonhyehyang.html"), ("귤 종류 차이", "/p/gyul-kinds.html")])


GYUL_SIZE = [("2S", "49~54mm", 53, 63), ("S", "54~59mm", 63, 83), ("M", "59~63mm", 83, 107), ("L", "63~67mm", 107, 124)]


def note_gyul10(now):
    rows = "".join(f'<tr><td class="f">{s}</td><td>{mm}</td><td>{lo}~{hi}g</td><td>약 {round(10000 / hi)}~{round(10000 / lo)}개</td></tr>' for s, mm, lo, hi in GYUL_SIZE)
    m_lo, m_hi = round(10000 / 107), round(10000 / 83)
    mid = (m_lo + m_hi) // 2
    days = "".join(f"<tr><td>하루 {n}개</td><td>약 {mid // n}일</td></tr>" for n in (3, 5, 10))
    b = (qrows(wq("gyul", "10kg")) or [None])[0]
    price = f"{cp_date(wq('gyul', '10kg')) or md(now.date().isoformat())} 쿠팡 기준 귤 10kg 최저가는 {won(int(b['price']))}(100g당 {won(round(b['per_kg'] / 10))})이에요." if b else "쿠팡 가격을 모으는 중이에요."
    secs = [
        ("귤 10kg은 몇 개예요?", f"크기에 따라 약 80~190개예요. 많이 파는 M 크기면 약 {m_lo}~{m_hi}개예요.",
         f'<div class="scroll"><table><thead><tr><th>크기</th><th>지름</th><th>한 개 무게</th><th>10kg 개수(계산)</th></tr></thead><tbody>{rows}</tbody></table></div>'
         '<p style="color:var(--sub);font-size:14px">개수는 한 개 무게 범위로 10kg을 나눈 계산값이에요. 실제 상자는 크기가 섞이거나 무게가 조금 넘게 담기기도 해요.</p>',
         "제주 노지 온주밀감 상품 규격(서귀포시 2026 입점 기준 자료), 2026 감귤 출하 기준 보도"),
        ("귤 10kg이면 며칠 먹어요?", f"M 크기(약 {mid}개) 기준으로 하루 5개씩 먹으면 약 {mid // 5}일이에요.",
         f'<div class="scroll"><table><thead><tr><th>먹는 양</th><th>M 크기 10kg</th></tr></thead><tbody>{days}</tbody></table></div>',
         "오늘제철 계산 (M 크기 개수 기준)"),
        ("어떤 크기를 사야 해요?", "2S·S·M이 한 입에 먹기 좋아 많이 찾는 크기예요. 상품 기준은 지름 49~70mm(2S~2L)예요.",
         "", "2026 감귤 출하 기준 보도, 제주 감귤 업계 보도"),
        ("10kg 사면 다 먹기 전에 상하지 않아요?", "받자마자 상자를 열어 무른 귤을 골라내고, 조금씩 나눠 담아 10℃ 정도 서늘한 곳에 두세요. 하나가 상하면 옆 귤도 빨리 상해요.",
         "<ol><li>상자에 둘 땐 키친타월을 깔고 꼭지가 아래로 가게</li><li>너무 습하면 환기, 너무 마르면 신문지로 덮기</li><li>정해진 보관 날수는 공식 자료에 없어서 자주 확인하는 게 가장 중요</li></ol>",
         "농촌진흥청 웹진(2023.1)"),
        ("지금 귤 10kg 얼마예요?", E(price), '<p><a class="chip2" href="/p/gyul-10kg.html">귤 10kg 최저가 보기 ›</a></p>', "쿠팡 검색 결과(매일 갱신)"),
    ]
    faq = [("귤 10kg 몇 개 들어 있어요?", f"크기에 따라 약 80~190개예요. M 크기면 약 {m_lo}~{m_hi}개예요(한 개 무게 기준 계산)."),
           ("귤 2S·S·M·L은 뭐예요?", "귤 지름에 따른 크기 등급이에요. 2S가 가장 작고(49~54mm) L은 63~67mm예요."),
           ("귤 10kg 사면 몇 명이 먹기 좋아요?", f"M 크기 약 {mid}개라 3~4인 가족이 하루 5개씩 먹으면 3주쯤 가요(계산값).")]
    return dict(slug="gyul-10kg-count", title="귤 10kg 몇 개? 크기별 개수와 며칠 먹는지 계산",
                h1="귤 10kg은 몇 개고,<br>며칠 먹을까?", pub="2026-12-08",
                lead=f"크기에 따라 약 80~190개, 많이 파는 M 크기면 {m_lo}~{m_hi}개예요. 하루 5개씩 먹으면 약 {mid // 5}일 가요.",
                secs=secs, faq=faq, rel=[("귤 10kg 최저가", "/p/gyul-10kg.html"), ("귤 5kg 최저가", "/p/gyul-5kg.html"), ("귤 종류 차이", "/p/gyul-kinds.html"), ("귤 시세", "/fruit/gyul.html")])


def note_seol_when(now):
    base = datetime.date(2026, 2, 17)  # 2026년 설날
    ks = [("sagwa", "사과"), ("bae", "배"), ("hallabong", "한라봉"), ("redhyang", "레드향"), ("cheonhyehyang", "천혜향")]
    rows = ""; cheaper3 = []
    for fid, nm in ks:
        key = best_key(FRUITS[fid])
        v = [_wavg(key, lo, hi, base) for lo, hi in ((-21, -15), (-14, -8), (-7, -1), (1, 14))]
        if not all(v):
            continue
        if v[0] < min(v[1], v[2]):
            cheaper3.append(nm)
        rows += f'<tr><td class="f">{nm}</td>' + "".join(f"<td>{won(x)}</td>" for x in v) + f"<td>{round((v[3] / max(v[:3]) - 1) * 100)}%</td></tr>"
    g0 = SEOL - datetime.timedelta(days=24)
    secs = [
        ("설 선물 과일은 언제 사야 싸요?", f"올해(2026년) 설 기준으로는 설 3주 전이 2주 전·1주 전보다 쌌어요({', '.join(cheaper3)}). 설이 지나면 다섯 과일 모두 더 내려갔어요.",
         f'<div class="scroll"><table><thead><tr><th>과일</th><th>설 3주 전</th><th>2주 전</th><th>1주 전</th><th>설 지난 2주</th><th>설 뒤 vs 설 전 최고</th></tr></thead><tbody>{rows}</tbody></table></div>'
         '<p style="color:var(--sub);font-size:14px">2026년 설날(2월 17일) 앞뒤 가락시장 kg당 도매가(거래량 가중 평균)예요. 한 해 자료라 해마다 다를 수 있고, 소비자 가격이 아니라 흐름을 보는 참고용이에요.</p>',
         "한국농수산식품유통공사 가락시장 정산정보, 오늘제철 계산"),
        ("2027년 설은 언제예요?", "2027년 설날은 2월 7일(일)이고, 연휴는 2월 6일~9일이에요.", "", "우주항공청 2027년 월력요항"),
        ("그럼 2027년엔 언제 사면 돼요?", f"작년 흐름대로라면 설 3주 전쯤인 1월 중순({g0.month}월 {g0.day}일 무렵부터)에 주문해 날짜 지정 배송으로 받는 게 무난해요.",
         '<p style="color:var(--sub);font-size:14px">설 직전 1~2주는 값이 오르고 택배도 몰리기 쉬워요. 다만 과일은 생물이라 너무 일찍 받으면 보관이 문제예요.</p>',
         "오늘제철 정리"),
        ("공무원에게 보내도 돼요?", f"청탁금지법상 농수산물 선물은 설 기간(명절 전 24일~후 5일)에 30만 원까지예요. 2027년 설 기간은 {g0.month}월 {g0.day}일부터예요.",
         "", "국민권익위원회, 청탁금지법 시행령"),
    ]
    faq = [("설 과일 선물 미리 사도 돼요?", "사과·배는 저온에 강해 0℃ 전후(김치냉장고 등)에 두면 비교적 오래 가요(농촌진흥청). 만감류는 받는 날짜를 맞춰 보내는 게 좋아요."),
           ("설 지나면 과일 값이 내려가요?", "2026년엔 설이 지난 2주 동안 사과·배·한라봉·레드향·천혜향 도매가가 모두 설 전보다 낮았어요(가락시장 자료).")]
    return dict(slug="seol-fruit-when-to-buy", title="설 선물 과일 언제 사야 쌀까 - 작년 설 앞뒤 시세로 본 답",
                h1="설 선물 과일,<br>언제 사야 쌀까?", pub="2026-12-08",
                lead=f"2026년 설 가락시장 시세로 보면 설 3주 전이 1~2주 전보다 쌌어요({', '.join(cheaper3)}). 2027년 설(2월 7일)이라면 1월 중순 주문이 무난해요.",
                secs=secs, faq=faq, rel=[("설 선물 과일 고르기", "/p/seol-gift.html"), ("사과 시세", "/fruit/sagwa.html"), ("배 시세", "/fruit/bae.html"), ("레드향·천혜향·한라봉 차이", "/note/redhyang-cheonhyehyang-hallabong.html")])


NOTE_FUNCS = [note_seol_when, note_mangam, note_gyul10]


def _geo_list(fid, key):
    g = GEO.get(fid, {}); v = g.get(key, [])
    return v[0] if v else "", "".join(f"<li>{E(x)}</li>" for x in v[1:]), g.get(key + "_src", "")


def note_gyul_pick(now):
    a0, li, src = _geo_list("gyul", "pick")
    s0, sli, ssrc = _geo_list("gyul", "store")
    secs = [
        ("맛있는 귤은 어떻게 골라요?", a0, f"<ol>{li}</ol>", src),
        ("타이벡 감귤은 정말 더 달아요?", "타이벡은 품종이 아니라 땅에 흰 피복재를 깔아 키우는 재배 방식이에요. 농촌진흥청 감귤연구소 자료에서는 일반 감귤보다 당도가 3브릭스 이상 높게 나왔어요.",
         '<p><a class="chip2" href="/p/gyul-kinds.html">귤 종류 차이 보기 ›</a></p>', "농촌진흥청 감귤연구소"),
        ("귤 껍질 얼룩, 먹어도 돼요?", "네. 껍질 얼룩은 상처가 아물면서 생긴 자국이라 맛과는 관계없어요.", "", "농촌진흥청 웹진(2023.1)"),
        ("사 온 귤은 어떻게 보관해요?", s0, f"<ol>{sli}</ol>", ssrc),
    ]
    faq = [("귤 꼭지 색으로 뭘 알 수 있어요?", "꼭지가 가늘고 초록색을 띠는 귤이 좋아요(농촌진흥청)."),
           ("상자째 사도 괜찮아요?", "괜찮지만 살 때 상자 아래쪽에 상한 귤이 없는지 보고, 받으면 바로 나눠 담으세요. 하나가 상하면 옆 귤도 빨리 상해요(농촌진흥청).")]
    return dict(slug="gyul-how-to-pick", title="맛있는 귤 고르는 법 - 꼭지·껍질로 보는 법과 보관까지",
                h1="맛있는 귤,<br>어떻게 골라요?", pub="2026-12-08", lead=a0 + " 꼭지 주변이 울퉁불퉁한 게 더 단 편이고, 껍질 얼룩은 맛과 상관없어요.",
                secs=secs, faq=faq, rel=[("귤 시세", "/fruit/gyul.html"), ("귤 종류 차이", "/p/gyul-kinds.html"), ("귤 10kg 몇 개?", "/note/gyul-10kg-count.html")])


def note_ttalgi_store(now):
    s0, sli, ssrc = _geo_list("ttalgi", "store")
    p0, pli, psrc = _geo_list("ttalgi", "pick")
    secs = [
        ("딸기는 어떻게 보관해요?", s0, f"<ol>{sli}</ol>", ssrc),
        ("딸기 씻어서 넣어도 돼요?", "씻지 말고 넣으세요. 물기가 닿으면 빨리 물러지니 먹기 직전에 먹을 만큼만 씻는 게 좋아요.", "", "농촌진흥청 웹진, 농사로"),
        ("다 못 먹을 것 같으면요?", "꼭지를 떼고 물기를 없앤 뒤 냉동하세요. 딸기는 수확한 뒤 단맛이 크게 좋아지지 않는 과일이라 오래 두기보다 빨리 먹는 게 맛있어요.", "", "농촌진흥청 웹진(2026.11)"),
        ("오래 가는 딸기는 어떻게 골라요?", p0, f"<ol>{pli}</ol>", psrc),
    ]
    faq = [("딸기 며칠 가요?", "딸기는 보관 기간이 짧아서 사서 빨리 먹는 게 좋아요(농사로). 정해진 날수보다는 무른 알이 없는지 자주 확인하세요."),
           ("딸기 꼭지는 언제 떼요?", "씻을 때까지 붙여 두고, 씻은 뒤에 떼는 게 좋아요.")]
    return dict(slug="ttalgi-storage", title="딸기 보관법 - 씻지 말고 냉장, 남으면 냉동",
                h1="딸기,<br>어떻게 보관해요?", pub="2026-12-08", lead=s0,
                secs=secs, faq=faq, rel=[("딸기 시세", "/fruit/ttalgi.html"), ("딸기 품종 차이", "/p/ttalgi-kinds.html"), ("딸기 제철 언제?", "/p/ttalgi-season.html")])


def note_gam(now):
    c = GEO["dangam"]["compare"]
    rows = "".join("<tr>" + "".join(f"<td>{E(v)}</td>" for v in r) + "</tr>" for r in c["rows"])
    p0, pli, psrc = _geo_list("dangam", "pick")
    secs = [
        ("단감이랑 홍시는 뭐가 달라요?", c["a"], f'<div class="scroll"><table><thead><tr>{"".join(f"<th>{E(x)}</th>" for x in c["cols"])}</tr></thead><tbody>{rows}</tbody></table></div>', c["src"]),
        ("단감을 두면 홍시가 돼요?", "단감도 오래 두면 부드러워질 수 있지만, 모든 단감이 홍시용 감처럼 맛있게 익는 건 아니에요.", "", "농촌진흥청 웹진(2026.11)"),
        ("맛있는 단감은 어떻게 골라요?", p0, f"<ol>{pli}</ol>", psrc),
        ("단감은 어떻게 보관해요?", "단감은 저온에 강해 0℃ 전후(김치냉장고 등)에 두는 게 알맞아요. 사과와는 따로 두세요.", "", "농촌진흥청 보관 요령(2025.9)"),
    ]
    faq = [("아삭한 감이 좋으면 뭘 사요?", "단감을 사세요. 부드럽고 달콤한 걸 원하면 잘 익은 홍시·연시를 고르면 돼요(농촌진흥청)."),
           ("단감 제철은 언제예요?", "가을(10~11월)이에요. 12월은 끝물이라 물량이 줄어요.")]
    return dict(slug="dangam-vs-hongsi", title="단감 홍시 차이 - 아삭한 감과 말랑한 감, 뭘 살까",
                h1="단감이랑 홍시,<br>뭐가 달라요?", pub="2026-12-08", lead=c["a"],
                secs=secs, faq=faq, rel=[("단감 시세", "/fruit/dangam.html"), ("사과 시세", "/fruit/sagwa.html")])


def note_sagwa_kinds(now):
    c = GEO["sagwa"]["compare"]
    rows = "".join("<tr>" + "".join(f"<td>{E(v)}</td>" for v in r) + "</tr>" for r in c["rows"])
    p0, pli, psrc = _geo_list("sagwa", "pick")
    s0, sli, ssrc = _geo_list("sagwa", "store")
    secs = [
        ("사과 품종은 뭐가 달라요?", c["a"], f'<div class="scroll"><table><thead><tr>{"".join(f"<th>{E(x)}</th>" for x in c["cols"])}</tr></thead><tbody>{rows}</tbody></table></div>', c["src"]),
        ("겨울에 사는 사과는 언제 딴 거예요?", "대부분 가을에 수확해 저온 저장한 사과예요. 그래서 겨울엔 늦게 익는 부사(후지)가 주로 나와요.", "", "농촌진흥청(2019 설 과일 구매 요령)"),
        ("맛있는 사과는 어떻게 골라요?", p0, f"<ol>{pli}</ol>", psrc),
        ("사과는 어떻게 보관해요?", s0, f"<ol>{sli}</ol>", ssrc),
    ]
    faq = [("부사와 후지는 같은 사과예요?", "네, 같은 품종을 부르는 이름이에요."),
           ("사과는 왜 따로 보관해요?", "에틸렌이 많이 나와 옆에 있는 과일·채소를 빨리 시들게 하기 때문이에요(농촌진흥청).")]
    return dict(slug="sagwa-kinds", title="사과 품종 차이 - 부사·홍로·아리수·감홍, 언제 뭘 살까",
                h1="사과 품종,<br>뭐가 달라요?", pub="2026-12-08", lead=c["a"],
                secs=secs, faq=faq, rel=[("사과 시세", "/fruit/sagwa.html"), ("청송사과 최저가", "/p/cheongsong-sagwa.html"), ("못난이 사과 가격", "/p/mot-sagwa.html")])


NOTE_FUNCS += [note_gyul_pick, note_ttalgi_store, note_gam, note_sagwa_kinds]


def month_stats(fid):
    """2026년 가락시장 월별 kg당 도매가 (거래일 5일 이상, 거래량이 너무 적은 달 제외)"""
    key = best_key(FRUITS[fid])
    if not key:
        return []
    agg = {}
    for d, (q, t) in raw_of(key):
        a = agg.setdefault(d[:7], [0.0, 0.0, 0]); a[0] += q; a[1] += t; a[2] += 1
    rows = [(m, a[1] / a[0], a[0], a[2]) for m, a in agg.items() if a[0] > 0 and a[2] >= 5]
    if not rows:
        return []
    qs = sorted(r[2] for r in rows); med = qs[len(qs) // 2]
    return sorted([(m, round(v), n) for m, v, q, n in rows if q >= med * 0.15])


def cheap_info(fid):
    ms = month_stats(fid)
    if len(ms) < 4:
        return None
    lo = min(ms, key=lambda x: x[1]); hi = max(ms, key=lambda x: x[1])
    return {"ms": ms, "lo": lo, "hi": hi, "gap": round((hi[1] / lo[1] - 1) * 100)}


def cheap_section(fid):
    c = cheap_info(fid)
    if not c:
        return ""
    nm = FRUITS[fid]["name"]
    mo = lambda m: f"{int(m[5:])}월"
    ans = (f"올해(2026년) 가락시장 자료로는 {mo(c['lo'][0])}이 가장 쌌어요(kg당 {won(c['lo'][1])}). "
           f"가장 비쌌던 {mo(c['hi'][0])}({won(c['hi'][1])})보다 {round((1 - c['lo'][1] / c['hi'][1]) * 100)}% 낮아요.")
    rows = "".join(f'<tr><td>{mo(m)}</td><td class="num">{won(v)}</td></tr>' for m, v, n in c["ms"])
    body = (f'<div class="scroll"><table style="max-width:420px"><thead><tr><th>달</th><th style="text-align:right">kg당 도매가(월평균)</th></tr></thead><tbody>{rows}</tbody></table></div>'
            '<p style="color:var(--sub);font-size:14px">거래가 5일 미만이거나 물량이 아주 적은 달은 뺐어요. 한 해 자료라 해마다 달라질 수 있어요.</p>')
    return sec(f"{nm}{josa(nm, '은', '는')} 1년 중 언제 제일 싸요?", E(ans), body, "한국농수산식품유통공사 가락시장 정산정보(2026년 1월 말~), 오늘제철 계산")


def note_cheapest_month(now):
    mo = lambda m: f"{int(m[5:])}월"
    items = []
    for fid in FRUITS:
        c = cheap_info(fid)
        if c:
            items.append((fid, c))
    items.sort(key=lambda x: -x[1]["gap"])
    rows = "".join(f'<tr><td class="f"><a href="/fruit/{fid}.html" style="color:var(--ink)">{E(FRUITS[fid]["name"])}</a></td><td>{mo(c["lo"][0])}</td><td class="num">{won(c["lo"][1])}</td>'
                   f'<td>{mo(c["hi"][0])}</td><td class="num">{won(c["hi"][1])}</td><td class="num">{c["gap"]}%</td></tr>' for fid, c in items)
    top = items[:3]
    lead = "2026년 가락시장 월평균 도매가로 보면 " + ", ".join(f"{FRUITS[f]['name']}{josa(FRUITS[f]['name'], '은', '는')} {mo(c['lo'][0])}" for f, c in top) + "에 가장 쌌어요. 비싼 달과 싼 달 차이가 큰 과일일수록 사는 때를 고르면 아낄 수 있어요."
    secs = [
        ("과일마다 언제 제일 싸요?", lead,
         f'<div class="scroll"><table><thead><tr><th>과일</th><th>가장 싼 달</th><th>kg당</th><th>가장 비싼 달</th><th>kg당</th><th>차이</th></tr></thead><tbody>{rows}</tbody></table></div>'
         '<p style="color:var(--sub);font-size:14px">kg당 도매가 월평균(거래량 가중)이에요. 거래가 5일 미만이거나 물량이 아주 적은 달은 뺐어요. 차이가 큰 순서로 정렬했어요.</p>',
         "한국농수산식품유통공사 가락시장 정산정보(2026년 1월 말~), 오늘제철 계산"),
        ("왜 달마다 값이 이렇게 달라요?", "보통 출하량이 많은 제철엔 값이 내려가고, 물량이 적은 철 끝이나 하우스·저장 물량만 나오는 때엔 올라가요.",
         "", "오늘제철 정리"),
        ("이 표는 매년 같아요?", "아니에요. 날씨와 작황에 따라 해마다 달라요. 지금은 2026년 한 해 자료이고, 자료가 쌓이면 여러 해 평균으로 바꿀게요.", "", ""),
    ]
    faq = [(f"{FRUITS[f]['name']}{josa(FRUITS[f]['name'], '은', '는')} 언제 제일 싸요?", f"2026년 가락시장 자료로는 {mo(c['lo'][0])}이 가장 쌌어요(kg당 {won(c['lo'][1])}).") for f, c in top]
    return dict(slug="cheapest-month", title="과일별 가장 싼 달 - 1년 가락시장 시세로 본 가격 달력",
                h1="과일마다<br>언제 제일 쌀까?", pub="2026-12-08", lead=lead, secs=secs, faq=faq,
                rel=[("이번 달 제철 과일", "/note/this-month.html"), ("설 선물 과일 언제 사야 싸나", "/note/seol-fruit-when-to-buy.html")])


def note_this_month(now):
    m = now.month
    mm = MONTHS.get(str(m), {"fruits": {}})
    rows = ""; buys = []
    for fid, txt in mm.get("fruits", {}).items():
        if fid not in FRUITS:
            continue
        a = info(fid); t, tc, _ = verdict(fid, a["chg"], now, a["ps"])
        if not a["fresh"]:
            t, tc = "거래 적음", "t-mid"
        if t == "지금 사요":
            buys.append(a["name"])
        ch = f"{'▼' if a['chg'] < 0 else '▲'} {abs(a['chg']):g}% ({a['pl']})" if a["fresh"] and a["chg"] is not None else "-"
        cp = won(round(a["cp"]["per_kg"] / 10)) if a["cp"] else "-"
        rows += (f'<tr><td class="f"><a href="/fruit/{fid}.html" style="color:var(--ink)">{E(a["name"])}</a></td><td>{E(txt)}</td><td class="num">{E(ch)}</td>'
                 f'<td class="num">{cp}</td><td><span class="tag {tc}">{E(t)}</span></td></tr>')
    names = ", ".join(FRUITS[k]["name"] for k in mm.get("fruits", {}) if k in FRUITS)
    lead = f"{m}월 제철 과일은 {names}{josa(names, "이에요", "예요")}." + (f" 지금 도매가가 내려가 사기 좋은 건 {', '.join(buys)}이에요." if buys else "")
    secs = [
        (f"{m}월 제철 과일은 뭐예요?", lead,
         f'<div class="scroll"><table><thead><tr><th>과일</th><th>{m}월 특징</th><th>도매가 흐름</th><th>쿠팡 100g당</th><th>지금 사도 돼?</th></tr></thead><tbody>{rows}</tbody></table></div>',
         f"한국농수산식품유통공사 가락시장 정산정보, 쿠팡 검색 결과 · {E(stamp(now))}"),
        ("판정은 어떻게 정해요?", "제철인 과일 중 가락시장 도매가가 최근 5% 넘게 내리면 '지금 사요', 5% 넘게 오르면 '조금 기다려요'로 매일 자동 판정해요.", "", "오늘제철 판정 기준"),
    ]
    faq = [(f"{m}월에 제일 맛있는 과일은요?", f"{names}{josa(names, '이', '가')} {m}월 제철이에요."),
           (f"{m}월에 싸게 살 과일은요?", (f"{', '.join(buys)}{josa(buys[-1], '은', '는')} 최근 도매가가 내려가는 중이에요." if buys else "이번 주엔 뚜렷하게 내려가는 제철 과일이 없어요. 필요할 때 사도 괜찮아요."))]
    return dict(slug="this-month", title=f"{m}월 제철 과일 한눈에 - 지금 사기 좋은 과일과 가격",
                h1=f"{m}월 제철 과일,<br>뭐가 싸요?", pub="2026-12-08", lead=lead, secs=secs, faq=faq,
                rel=[(f"{m}월 제철 과일 자세히", f"/month-{m}.html"), ("과일별 가장 싼 달", "/note/cheapest-month.html")])


NOTE_FUNCS += [note_this_month, note_cheapest_month]


def note_page(n, now):
    secs = "".join(sec(q, E(a) if "<" not in a else a, b, s) for q, a, b, s in n["secs"])
    rel = "".join(f'<a class="chip2" style="margin:0 8px 8px 0" href="{E(u)}">{E(x)} ›</a>' for x, u in n["rel"])
    mod = now.strftime("%Y-%m-%d")
    body = f"""<section class="hero one"><div class="w"><div>
<p class="crumb"><a href="/">{NAME}</a> › <a href="/note/">제철 노트</a> › {E(n["title"].split(" - ")[0])}</p>
<div class="date">작성 {md(n["pub"])} · 수정 {md(mod)} · 가격·시세는 매일 갱신</div>
<h1>{n["h1"]}</h1><p class="lead">{E(n["lead"])}</p></div></div></section><div style="height:28px"></div>
{secs}
<section class="band" style="padding-top:0"><div class="w"><h2>자주 묻는 질문</h2>{faq_html(n["faq"])}</div></section>
<section class="band" style="padding-top:0"><div class="w"><h2>같이 보면 좋은 페이지</h2>{rel}</div></section>"""
    url = f"{SITE}/note/{n['slug']}.html"
    art = {"@context": "https://schema.org", "@type": "Article", "headline": n["title"], "description": n["lead"], "datePublished": n["pub"], "dateModified": mod,
           "author": {"@type": "Organization", "name": NAME, "url": SITE + "/"}, "publisher": {"@type": "Organization", "name": NAME}, "mainEntityOfPage": url, "inLanguage": "ko-KR"}
    return shell(f"{n['title']} | {NAME}", n["lead"][:155], url, body, now, [art, faq_ld(n["faq"])])


def notes_index(notes, now):
    cards = "".join(f'<a class="sc" href="/note/{n["slug"]}.html" style="text-decoration:none;color:inherit"><h3>{E(n["title"].split(" - ")[0])}</h3><p>{E(n["lead"])}</p><p class="note">작성 {md(n["pub"])}</p></a>' for n in notes)
    body = f"""<section class="hero one"><div class="w"><div><p class="crumb"><a href="/">{NAME}</a> › 제철 노트</p><h1>제철 노트</h1>
<p class="lead">과일 살 때 궁금한 것을 질문 하나에 답 하나로 정리해요. 숫자는 가락시장·농촌진흥청 등 출처를 함께 적어요.</p></div></div></section>
<section class="band"><div class="w"><div class="season">{cards}</div></div></section>"""
    return shell(f"제철 노트 - 과일 고르기·가격 궁금증 정리 | {NAME}", "레드향 천혜향 한라봉 차이, 귤 10kg 몇 개, 설 선물 과일 언제 사야 싸나 등 과일 살 때 궁금한 것을 정리했어요.", f"{SITE}/note/", body, now)


def static_pages(now):
    biz = CFG.get("business_name", "송강컴퍼니")
    mail = CFG.get("contact_email", "")
    mh = f'<a href="mailto:{E(mail)}">{E(mail)}</a>' if mail else "준비 중"
    wrap = lambda h, inner: f'<section class="hero one"><div class="w"><div><h1>{h}</h1></div></div></section><section class="band"><div class="w txt">{inner}</div></section>'
    about = wrap(f"{NAME} 소개", f"""<p>{NAME}은 매일 아침 과일 발주를 넣는 온라인 과일 셀러가 운영하는 사이트예요. "지금 무슨 과일을 사야 맛있고 쌀까?"에 답하려고 만들었어요. 매일 아침 과일 도매 시세를 정리하고, 과일마다 제철·고르는 법·보관법을 모았어요.</p>
<h2>어떤 자료를 쓰나요?</h2><p>시세는 가락시장 정산 자료, 영양 성분은 식품의약품안전처 식품영양성분 데이터베이스, 제철·고르는 법·보관법은 농촌진흥청 등 공공기관 자료를 쓰고 페이지마다 출처를 적어요. 출처를 확인하지 못한 내용은 넣지 않아요.</p>
<h2>가격 정보는 어디서 오나요?</h2><p>한국농수산식품유통공사가 공공데이터포털로 공개하는 공영도매시장(서울 가락시장) 정산 자료를 매일 오전 6시에 받아 kg당 값으로 정리해요. 도매가라서 소비자 판매가와 다르며, "오르는 중인지, 내리는 중인지" 흐름을 보는 참고용이에요.</p>
<h2>쿠팡 링크에 대해</h2><p>{DISCLOSURE} 상품 가격은 받아 온 시점의 값이라 실제 가격과 다를 수 있어요.</p>
<h2>운영</h2><p>운영: {E(biz)}<br>문의: {mh}</p>""")
    privacy = wrap("개인정보처리방침", f"""<p>시행일: 2026년 12월 7일</p><p>{E(biz)}(이하 "운영자")는 {NAME}(todayfruit.kr) 이용자의 개인정보를 소중히 다루며, 「개인정보 보호법」 등 관련 법령을 지킵니다.</p>
<h2>1. 수집하는 개인정보</h2><p>{NAME}은 회원가입, 주문, 댓글 기능이 없어 이름·연락처 같은 개인정보를 직접 받지 않아요. 이메일로 문의하시면 답변을 위해 보내신 이메일 주소와 내용만 받습니다.</p>
<h2>2. 자동으로 수집되는 정보와 쿠키</h2><p>사이트 이용 통계와 광고를 위해 방문 기록, 브라우저 종류, 접속 시간, 쿠키 같은 정보가 자동으로 만들어질 수 있어요. 구글 등 제3자 광고 사업자는 쿠키를 사용해 이용자의 이전 방문 기록을 바탕으로 광고를 보여줄 수 있어요. 이용자는 <a href="https://adssettings.google.com" target="_blank" rel="noopener">구글 광고 설정</a>에서 맞춤 광고를 끌 수 있고, 브라우저 설정에서 쿠키 저장을 거부할 수 있어요.</p>
<h2>3. 외부 링크</h2><p>쿠팡 등 외부 사이트로 가는 링크를 누르면 그 사이트의 개인정보처리방침이 적용돼요.</p>
<h2>4. 보관 기간과 파기</h2><p>문의 이메일은 답변이 끝난 뒤 1년 안에 지우며, 법령에 따로 정한 경우에는 그 기간 동안 보관해요.</p>
<h2>5. 이용자의 권리</h2><p>이용자는 자신의 개인정보 열람, 정정, 삭제, 처리 정지를 요청할 수 있어요. 아래 연락처로 요청하시면 지체 없이 처리할게요.</p>
<h2>6. 개인정보 보호 담당</h2><p>{E(biz)} · 이메일: {mh}</p><h2>7. 바뀔 때</h2><p>이 방침이 바뀌면 이 페이지에 시행일과 함께 알려 드려요.</p>""")
    contact = wrap("연락처", f"<p>사이트 내용 오류, 제휴 문의는 아래로 보내 주세요.</p><p>운영: {E(biz)}<br>이메일: {mh}</p><p>보통 2~3일 안에 답장드려요.</p>")
    return {"about.html": shell(f"{NAME} 소개 | 제철과일 시세와 고르는 법", f"{NAME}이 어떤 사이트이고 가격 정보를 어디서 가져오는지 소개해요.", f"{SITE}/about.html", about, now),
            "privacy.html": shell(f"개인정보처리방침 | {NAME}", f"{NAME} 개인정보처리방침", f"{SITE}/privacy.html", privacy, now),
            "contact.html": shell(f"연락처 | {NAME}", f"{NAME} 문의 연락처", f"{SITE}/contact.html", contact, now)}


def consistency_check(now):
    """문구와 데이터가 어긋나면 빌드 로그에 경고 (빌드는 계속)"""
    warns = []
    mon = {"초": 1, "중순": 11, "말": 21}
    for m, v in MONTHS.items():
        for fid, txt in v.get("fruits", {}).items():
            if fid not in FRUITS:
                continue
            a = info(fid)
            if not a["s"]:
                continue
            # 지금 이어지는 거래 구간의 첫 거래일
            s = a["s"]; i = len(s) - 1
            while i > 0 and (_d(s[i][0]) - _d(s[i - 1][0])).days <= 20:
                i -= 1
            first = _d(s[i][0])
            mm = re.search(r"(\d+)월 ?(초|중순|말)?부터", txt)
            if mm and int(mm.group(1)) == now.month or (mm and int(mm.group(1)) == now.month % 12 + 1):
                y = now.year + (1 if int(mm.group(1)) < now.month else 0)
                claim = datetime.date(y, int(mm.group(1)), mon.get(mm.group(2) or "초", 1))
                if first < claim - datetime.timedelta(days=7):
                    warns.append(f"[출하 시기] {m}월 {a['name']}: '{txt}' 인데 가락시장 첫 거래는 {first}")
            if int(m) == now.month and "시작" in txt and (now.date() - first).days > 45:
                warns.append(f"[출하 시기] {m}월 {a['name']}: '{txt}' 인데 거래는 {first}부터 이어짐")
    for fid in FRUITS:
        a = info(fid)
        if a["chg"] is None or not a["base"]:
            continue
        gap = (_d(a["s"][-1][0]) - _d(a["base"])).days
        if (a["kind"] == "2w") != (14 <= gap <= 18):
            warns.append(f"[기간 문구] {a['name']}: '{a['ps']}' 인데 실제 비교 간격 {gap}일")
    for x in warns:
        print("경고:", x)
    print(f"모순 점검: 경고 {len(warns)}건")
    return warns


def main():
    now = datetime.datetime.now(KST)
    consistency_check(now)
    record_cp()
    os.makedirs(os.path.join(DOCS, "fruit"), exist_ok=True)
    urls = []
    w = lambda name, s: open(os.path.join(DOCS, name), "w", encoding="utf-8").write(s)
    w("index.html", home(now)); urls.append(SITE + "/")
    for m in range(1, 13):
        w(f"month-{m}.html", month_page(m, now)); urls.append(f"{SITE}/month-{m}.html")
    for fid in FRUITS:
        w(os.path.join("fruit", f"{fid}.html"), fruit_page(fid, now)); urls.append(f"{SITE}/fruit/{fid}.html")
    os.makedirs(os.path.join(DOCS, "p"), exist_ok=True)
    for L in LANDINGS:
        w(os.path.join("p", L["slug"] + ".html"), landing_page(L, now)); urls.append(f'{SITE}/p/{L["slug"]}.html')
    w("fruits.html", fruits_index(now)); urls.append(SITE + "/fruits.html")
    os.makedirs(os.path.join(DOCS, "note"), exist_ok=True)
    notes = [f(now) for f in NOTE_FUNCS]
    for n in notes:
        w(os.path.join("note", n["slug"] + ".html"), note_page(n, now)); urls.append(f"{SITE}/note/{n['slug']}.html")
    w(os.path.join("note", "index.html"), notes_index(notes, now)); urls.append(f"{SITE}/note/")
    for name, s in static_pages(now).items():
        w(name, s); urls.append(f"{SITE}/{name}")
    d = now.strftime("%Y-%m-%d")
    w("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
      "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>" for u in urls) + "</urlset>")
    bots = ["Googlebot", "Yeti", "Bingbot", "Daumoa", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot", "Google-Extended"]
    w("robots.txt", "".join(f"User-agent: {b}\nAllow: /\n\n" for b in bots) + f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    # 네이버 서치어드바이저용 RSS (주요 페이지, 매일 갱신)
    import email.utils
    pub = email.utils.format_datetime(now)
    feed = [u for u in urls if "/fruit/" in u or "/p/" in u or "/note/" in u or u.endswith("/")]
    def ttl(u):
        rel = u[len(SITE) + 1:] or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        try:
            t = open(os.path.join(DOCS, rel), encoding="utf-8").read()
        except Exception:
            return u, ""
        mt = re.search(r"<title>(.*?)</title>", t); md_ = re.search(r'<meta name="description" content="(.*?)">', t)
        dsc = md_.group(1) if md_ else ""
        # 제철 노트는 본문 전체를 RSS에 (네이버 권장)
        if "/note/" in u and '<div style="height:28px"></div>' in t:
            body = t.split('<div style="height:28px"></div>', 1)[1].split("</body>")[0]
            body = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", body, flags=re.S)
            txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
            dsc = E(html.unescape(txt)[:3000])
        return (mt.group(1) if mt else u), dsc
    items = "".join(f"<item><title>{t}</title><link>{u}</link><guid>{u}</guid><description>{dsc}</description><pubDate>{pub}</pubDate></item>" for u in feed for t, dsc in [ttl(u)])
    w("rss.xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{NAME}</title><link>{SITE}/</link>'
      f"<description>매일 가락시장 도매 시세와 쿠팡 최저가로 보는 제철과일 정보</description><language>ko</language><lastBuildDate>{pub}</lastBuildDate>{items}</channel></rss>")
    w("CNAME", "todayfruit.kr\n")
    w(".nojekyll", "")
    print("built", len(urls))


if __name__ == "__main__":
    main()
