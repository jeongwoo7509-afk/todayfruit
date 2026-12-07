"""data + content로 docs/ 아래 정적 페이지를 만든다 (GitHub Pages가 docs/를 그대로 띄움)."""
import os, json, html, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")
SITE = "https://todayfruit.kr"
KST = datetime.timezone(datetime.timedelta(hours=9))


def load(p, default):
    p = os.path.join(HERE, p)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


FRUITS = load("content/fruits.json", {})
MONTHS = load("content/months.json", {})
HIST = {d: v for d, v in load("data/history.json", {}).items() if d[:2] == "20" and isinstance(v, dict)}
CP = load("data/coupang.json", {})
CFG = load("content/config.json", {})
E = html.escape


def keys_of(f):
    ks = list(f.get("price_keys") or [])
    if f.get("price_key") and f["price_key"] not in ks:
        ks.insert(0, f["price_key"])
    return ks


def best_key(f):
    """후보 품목 이름 중 자료가 가장 많은 것"""
    ks = keys_of(f)
    cnt = lambda k: sum(1 for d in HIST if k in HIST[d])
    best = max(ks, key=cnt) if ks else None
    if best and cnt(best):
        return best
    # 후보 이름이 시장 품목명과 다르면, 같은 분류(예: 참다래(키위)) 안에서 거래가 제일 많은 품종으로
    cats = f.get("price_cats", [])
    alt = {}
    for d in HIST:
        for k, v in HIST[d].items():
            if k.split("/")[0] in cats:
                alt[k] = alt.get(k, 0) + v[0]
    return max(alt, key=alt.get) if alt else best


def raw_of(key):
    return [(d, HIST[d][key]) for d in sorted(HIST) if key and key in HIST[d] and HIST[d][key][0] > 0]


def series(key):
    """거래일별 kg당 값의 5거래일 가중 평균 [(날짜, 원)]"""
    if not key:
        return []
    raw = raw_of(key)
    out = []
    for i in range(len(raw)):
        w = raw[max(0, i - 4):i + 1]
        out.append((raw[i][0], round(sum(x[1][1] for x in w) / sum(x[1][0] for x in w))))
    return out


def trend(s):
    """최근 2주(10거래일) 변화"""
    if len(s) < 6:
        return None, "새로 나오는 중", "new"
    base = s[-11][1] if len(s) >= 11 else s[0][1]
    ch = round((s[-1][1] / base - 1) * 100)
    if ch <= -15: return ch, f"▼ 2주 새 {abs(ch)}% 내림", "down"
    if ch <= -5: return ch, "▼ 내리는 중", "down"
    if ch < 5: return ch, "– 큰 변화 없음", "flat"
    if ch < 15: return ch, "▲ 오르는 중", "up"
    return ch, f"▲ 2주 새 {ch}% 오름", "up"


def won(n):
    return f"{n:,}원"


def icon(f):
    c = f["color"]
    return (f'<svg width="40" height="40" viewBox="0 0 44 44" aria-hidden="true"><circle cx="22" cy="24" r="15" fill="{c}"/>'
            f'<path d="M22 9c2-3 6-4 8-2" fill="none" stroke="#2F7D4F" stroke-width="3" stroke-linecap="round"/></svg>')


def chart(s):
    pts = s[-30:]
    lo = min(v for _, v in pts); hi = max(v for _, v in pts)
    pad = (hi - lo) * 0.15 or hi * 0.1 or 1
    lo -= pad; hi += pad
    W, H = 310, 120
    xy = [(round(5 + i * (W - 10) / max(1, len(pts) - 1), 1), round(H - 10 - (v - lo) / (hi - lo) * (H - 20), 1)) for i, (_, v) in enumerate(pts)]
    poly = " ".join(f"{x},{y}" for x, y in xy)
    lx, ly = xy[-1]
    return (f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="최근 가격 흐름 그래프">'
            f'<line x1="5" y1="110" x2="305" y2="110" stroke="#E7DDD2"/><line x1="5" y1="60" x2="305" y2="60" stroke="#F1EAE2"/>'
            f'<polyline fill="none" stroke="var(--line)" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" points="{poly}"/>'
            f'<circle cx="{lx}" cy="{ly}" r="5" fill="var(--line)"/></svg>'
            f'<div class="axis"><span>{pts[0][0][5:].replace("-", "/")} · kg당 {won(pts[0][1])}</span><span>{pts[-1][0][5:].replace("-", "/")} · kg당 {won(pts[-1][1])}</span></div>')


def products(fid, n=3):
    rows = [r for r in CP.get(fid, []) if r.get("url")][:n]
    if not rows:
        return ""
    li = []
    for r in rows:
        per = f'<b>kg당 {won(r["per_kg"])}</b>' if r.get("per_kg") else ""
        rk = '<em>로켓</em>' if r.get("rocket") else ""
        img = f'<img src="{E(r["img"])}" alt="" loading="lazy" width="64" height="64">' if r.get("img") else ""
        li.append(f'<a class="prod" href="{E(r["url"])}" target="_blank" rel="sponsored noopener">{img}<span class="pn">{E(r["name"][:60])}</span>'
                  f'<span class="pp">{won(r["price"])} {per} {rk}</span></a>')
    return '<div class="prods">' + "".join(li) + "</div>"


CSS = """
:root{--bg:#FFFBF5;--ink:#1F1A17;--sub:#5B524B;--mute:#6B625B;--card:#fff;--edge:#F0E6DA;--accent:#C2410C;--line:#1E40AF}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:'Noto Sans KR',system-ui,sans-serif}
a{color:var(--accent)}main{max-width:480px;margin:0 auto}
header{display:flex;justify-content:space-between;align-items:center;padding:16px 20px}
.logo{font-size:18px;font-weight:900;text-decoration:none;color:var(--ink)}.logo span{color:var(--accent)}
nav{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;padding:4px 20px 12px}
nav a{text-align:center;padding:8px 0;border-radius:999px;background:#F3EDE6;color:var(--sub);font-size:13px;text-decoration:none}
nav a[aria-current]{background:var(--ink);color:#fff;font-weight:700}
.hero{padding:8px 20px 20px}h1{margin:0;font-size:30px;line-height:1.25;font-weight:900;letter-spacing:-.8px}
.hero p{margin:10px 0 0;font-size:14px;line-height:1.6;color:var(--sub)}.upd{font-size:12px;color:var(--mute)}
.grid{padding:0 20px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.card{background:var(--card);border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:6px;border:1px solid var(--edge)}
.card b{font-size:17px}.card span{font-size:12px;color:var(--sub)}
.chip{align-self:flex-start;padding:3px 8px;border-radius:6px;font-size:12px;font-weight:700}
.down{background:#E0EAFF;color:#1E40AF}.up{background:#FDE2E2;color:#B91C1C}.flat,.none{background:#F1EDE8;color:#5B524B}.new{background:#FFF4D6;color:#8A5A00}
.card a{font-size:12px;font-weight:700;text-decoration:none}.card a.fn{font-size:17px;color:var(--ink)}
.box{margin:16px 20px 0;padding:20px;border-radius:20px;background:#fff;border:1px solid var(--edge);display:flex;flex-direction:column;gap:12px}
.box.warm{background:#FFF1E6;border:0}h2{margin:0;font-size:21px;line-height:1.35;font-weight:900;letter-spacing:-.4px}
.big{font-size:26px;font-weight:900;color:var(--line)}.chart{display:block;width:100%;height:auto}
.axis{display:flex;justify-content:space-between;font-size:11px;color:var(--mute)}.src{font-size:11px;line-height:1.5;color:var(--mute)}
ol{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:10px;counter-reset:t}
ol li{display:flex;gap:10px;font-size:14px;line-height:1.55;counter-increment:t}
ol li:before{content:counter(t);flex:0 0 24px;height:24px;border-radius:50%;background:var(--accent);color:#fff;font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center}
.prods{display:flex;flex-direction:column;gap:8px}.prod{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:10px;border:1px solid var(--edge);border-radius:12px;text-decoration:none;color:var(--ink);background:#fff}
.prod img{border-radius:8px;object-fit:cover}.pn{flex:1 1 160px;font-size:13px;line-height:1.4}.pp{width:100%;font-size:13px;color:var(--sub)}
.pp b{color:var(--accent);margin-left:4px}.pp em{font-style:normal;font-size:11px;color:#1E40AF;margin-left:4px}
.btn{display:flex;align-items:center;justify-content:center;min-height:52px;border-radius:14px;background:var(--accent);color:#fff;text-decoration:none;font-size:16px;font-weight:700}
.btn.green{background:#1F6B43}footer{margin-top:28px;padding:20px;border-top:1px solid var(--edge);font-size:11px;line-height:1.6;color:var(--mute)}
"""


def page(m, now):
    mm = MONTHS[str(m)]
    items = []
    for fid, desc in mm["fruits"].items():
        f = FRUITS[fid]; s = series(best_key(f))
        ch, label, cls = trend(s) if s else (None, "가격 정보 준비 중", "none")
        items.append((fid, f, desc, s, ch, label, cls))
    # 가격 소식: 이번 달 과일 중 2주 변화가 가장 큰 것
    news = [x for x in items if x[4] is not None]
    news.sort(key=lambda x: -abs(x[4]))
    cards = []
    for fid, f, desc, s, ch, label, cls in items:
        cp = [r for r in CP.get(fid, []) if r.get("per_kg")]
        link = f'<a href="{E(cp[0]["url"])}" target="_blank" rel="sponsored noopener">쿠팡 kg당 {won(cp[0]["per_kg"])}부터 ›</a>' if cp else ""
        cards.append(f'<article class="card">{icon(f)}<b><a class="fn" href="/fruit/{fid}.html">{E(f["name"])}</a></b><span>{E(desc)}</span><em class="chip {cls}">{E(label)}</em>{link}</article>')
    news_html = ""
    if news:
        fid, f, desc, s, ch, label, cls = news[0]
        word = "내렸어요" if ch < 0 else "올랐어요" if ch > 0 else "그대로예요"
        tip = {"down": "값이 내려가는 중이라 지금 사기 좋은 때예요.", "up": "값이 오르는 중이라 조금 기다려 보는 것도 방법이에요."}.get(cls, "값이 안정적인 편이에요.")
        news_html = (f'<section class="box"><em class="chip down" style="background:#E0EAFF">이번 주 가격 소식</em>'
                     f'<h2>{E(f["name"])} 값, 2주 새 {abs(ch)}% {word}</h2>{chart(s)}<p class="hero" style="padding:0;margin:0;font-size:13px;color:var(--sub)">{tip}</p>'
                     f'{products(fid)}<span class="src">가락시장 {E(best_key(f).split("/")[-1])} 도매가, kg당 5거래일 평균 · 출처: 한국농수산식품유통공사 공영도매시장 정산정보</span></section>')
    feat = FRUITS[mm["feature"]]
    tips = feat.get("tips")
    tip_html = (f'<section class="box warm" id="how"><span class="src" style="font-weight:700;color:#9A3412">이번 달 대표 과일</span>'
                f'<h2>{E(feat["name"])}, 이렇게 고르면 안 실패해요</h2><ol>' + "".join(f"<li>{E(t)}</li>" for t in tips) + "</ol></section>") if tips else ""
    nav = "".join(f'<a href="{"/" if i == now.month else f"/month-{i}.html"}"{" aria-current=\"page\"" if i == m else ""}>{i}월</a>' for i in range(1, 13))
    store = CFG.get("store_url")
    store_btn = f'<a class="btn green" href="{E(store)}" target="_blank" rel="noopener">산지 직송 과일 보기 (오늘제철)</a>' if store else ""
    names = ", ".join(FRUITS[k]["name"] for k in mm["fruits"])
    title = f"{m}월 제철과일 - {names} 가격과 고르는 법 | 오늘과일"
    descr = f"{m}월에 제일 맛있는 제철과일({names})과 최근 2주 가격 흐름, 실패 없이 고르는 법을 한눈에 보세요."
    canon = SITE + ("/" if m == now.month else f"/month-{m}.html")
    verify = "".join(f'<meta name="{k}" content="{E(v)}">' for k, v in CFG.get("verify", {}).items())
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><meta name="description" content="{E(descr)}"><link rel="canonical" href="{canon}">
<meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(descr)}"><meta property="og:url" content="{canon}"><meta property="og:type" content="website">{verify}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;700;900&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><main>
<header><a class="logo" href="/">오늘<span>과일</span></a><a href="/fruits.html" style="font-size:13px;text-decoration:none">과일 전체 보기</a></header>
<nav aria-label="월 선택">{nav}</nav>
<section class="hero"><h1>지금 제일 맛있는<br>{m}월 제철과일</h1><p>이번 달에 사면 맛있고, 실패 안 하는 과일만 모았어요.</p>
<span class="upd">가격 업데이트: {now.strftime("%Y년 %m월 %d일")}</span></section>
<section class="grid" aria-label="{m}월 제철과일">{"".join(cards)}</section>
{news_html}{tip_html}
<section class="box" style="background:none;border:0;padding:0 0 0">{store_btn}</section>
<footer>{FOOTLINKS}이 페이지의 일부 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.<br>가격 흐름은 도매시장 거래 자료를 정리한 참고용이며 실제 판매가와 다를 수 있어요.</footer>
</main></body></html>"""


FOOTLINKS = ('<nav class="foot"><a href="/fruits.html">과일 전체</a><a href="/about.html">사이트 소개</a>'
             '<a href="/privacy.html">개인정보처리방침</a><a href="/contact.html">연락처</a></nav>')
CSS += """
.foot{display:flex;flex-wrap:wrap;gap:4px 14px;padding:0 0 10px;grid-template-columns:none}.foot a{background:none;padding:0;color:var(--sub);font-size:12px;text-decoration:underline}
.crumb{padding:0 20px;font-size:12px;color:var(--mute)}.crumb a{color:var(--mute)}
.verdict{font-size:22px;font-weight:900}.verdict.down{color:#1E40AF;background:none}.verdict.up{color:#B91C1C;background:none}.verdict.flat,.verdict.new,.verdict.none{color:var(--ink);background:none}
.months{display:grid;grid-template-columns:repeat(12,1fr);gap:3px}.months span{text-align:center;font-size:11px;padding:6px 0;border-radius:6px;background:#F3EDE6;color:var(--mute)}
.months span.on{background:var(--accent);color:#fff;font-weight:700}
.list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;padding:0 20px}
.list a{display:flex;align-items:center;gap:8px;padding:12px;border-radius:14px;background:#fff;border:1px solid var(--edge);text-decoration:none;color:var(--ink);font-weight:700}
.txt{padding:0 20px;font-size:14px;line-height:1.75;color:var(--ink)}.txt h2{margin:24px 0 8px;font-size:18px}
"""


def shell(title, descr, canon, body, now):
    verify = "".join(f'<meta name="{k}" content="{E(v)}">' for k, v in CFG.get("verify", {}).items())
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><meta name="description" content="{E(descr)}"><link rel="canonical" href="{canon}">
<meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(descr)}"><meta property="og:url" content="{canon}"><meta property="og:type" content="website">{verify}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;700;900&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><main>
<header><a class="logo" href="/">오늘<span>과일</span></a><a href="/fruits.html" style="font-size:13px;text-decoration:none">과일 전체 보기</a></header>
{body}
<footer>{FOOTLINKS}이 페이지의 일부 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.<br>가격 흐름은 도매시장 거래 자료를 정리한 참고용이며 실제 판매가와 다를 수 있어요.</footer>
</main></body></html>"""


def seasons(fid):
    return [m for m in range(1, 13) if fid in MONTHS.get(str(m), {}).get("fruits", {})]


def monthly(key):
    """월별 kg당 평균 (거래량 가중) 최근 12개월 [(YYYY-MM, 원)]"""
    agg = {}
    for d, (q, t) in raw_of(key):
        a = agg.setdefault(d[:7], [0.0, 0.0]); a[0] += q; a[1] += t
    return [(m, round(a[1] / a[0])) for m, a in sorted(agg.items()) if a[0] > 0][-12:]


def bars(ms):
    W, H = 310, 140
    hi = max(v for _, v in ms) or 1
    n = len(ms); bw = (W - 10) / n
    out = []
    for i, (m, v) in enumerate(ms):
        h = max(2, round(v / hi * (H - 50)))
        x = round(5 + i * bw + bw * 0.15, 1); y = H - 20 - h
        out.append(f'<rect x="{x}" y="{y}" width="{round(bw * 0.7, 1)}" height="{h}" rx="3" fill="{"var(--line)" if i == n - 1 else "#C7D2FE"}"/>'
                   f'<text x="{round(x + bw * 0.35, 1)}" y="{H - 6}" font-size="10" text-anchor="middle" fill="#6B625B">{int(m[5:])}월</text>'
                   f'<text x="{round(x + bw * 0.35, 1)}" y="{y - 4}" font-size="9" text-anchor="middle" fill="#5B524B">{v:,}</text>')
    return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="월별 평균 가격 그래프">{"".join(out)}</svg>'


def verdict(fid, s, now):
    on = now.month in seasons(fid)
    if not s:
        return ("none", "지금은 시장에 거의 안 나와요", "도매시장 거래가 거의 없는 때예요. 제철 달에 다시 확인해 보세요.") if not on else ("none", "가격 정보를 모으는 중이에요", "제철이라 맛은 좋은 때예요.")
    ch, label, cls = trend(s)
    if not on:
        nxt = [m for m in seasons(fid) if m > now.month] or seasons(fid)
        when = f"{nxt[0]}월" if nxt else "제철"
        return "none", "지금은 제철이 아니에요", f"맛은 {when}에 제일 좋아요. 지금 나오는 건 저장품이나 하우스 물량이라 값이 비쌀 수 있어요."
    return cls, {"down": "지금 사기 좋은 때예요", "flat": "평소 값이에요, 사도 괜찮아요", "up": "값이 오르는 중이에요",
                 "new": "막 나오기 시작했어요"}[cls], {
        "down": f"제철인 데다 최근 2주 도매가가 {abs(ch)}% 내렸어요." if ch is not None else "",
        "flat": "제철이고 최근 2주 값이 크게 변하지 않았어요.",
        "up": f"제철이지만 최근 2주 도매가가 {ch}% 올랐어요. 급하지 않으면 1~2주 기다려 보는 것도 방법이에요." if ch is not None else "",
        "new": "출하 초기라 값이 아직 높을 수 있어요. 물량이 늘면 내려가는 편이에요."}[cls]


def fruit_page(fid, now):
    f = FRUITS[fid]; key = best_key(f); s = series(key)
    ss = seasons(fid)
    vc, vt, vd = verdict(fid, s, now)
    mon = "".join(f'<span class="{"on" if m in ss else ""}">{m}</span>' for m in range(1, 13))
    season_txt = ", ".join(f"{m}월" for m in ss)
    price = ""
    if s:
        ms = monthly(key)
        long = (f'<h2 style="font-size:17px;margin-top:8px">월별 평균 시세</h2>{bars(ms)}' if len(ms) >= 2 else
                '<span class="src">1년 시세 그래프는 자료가 쌓이는 대로 매일 채워져요.</span>')
        price = (f'<section class="box"><h2>{E(f["name"])} 시세 흐름</h2><span class="big">kg당 {won(s[-1][1])}</span>'
                 f'<em class="chip {trend(s)[2]}">{E(trend(s)[1])}</em>{chart(s)}{long}'
                 f'<span class="src">가락시장 {E(key.split("/")[-1])} 도매가, kg당 5거래일 평균 · 출처: 한국농수산식품유통공사 공영도매시장 정산정보</span></section>')
    prod = products(fid)
    prod_html = f'<section class="box"><h2>쿠팡 kg당 최저가</h2>{prod}</section>' if prod else ""
    tips = "".join(f"<li>{E(t)}</li>" for t in f.get("tips", []))
    store = "".join(f"<li>{E(t)}</li>" for t in f.get("store", []))
    same = []
    for m in ss:
        for o in MONTHS[str(m)]["fruits"]:
            if o != fid and o not in same:
                same.append(o)
    rel = "".join(f'<a href="/fruit/{o}.html">{icon(FRUITS[o])}{E(FRUITS[o]["name"])}</a>' for o in same[:6])
    store_url = CFG.get("store_url")
    btn = f'<section class="box" style="background:none;border:0;padding:0"><a class="btn green" href="{E(store_url)}" target="_blank" rel="noopener">산지 직송 과일 보기 (오늘제철)</a></section>' if store_url else ""
    body = f"""<p class="crumb"><a href="/">오늘과일</a> › <a href="/fruits.html">과일 전체</a> › {E(f["name"])}</p>
<section class="hero"><h1>{E(f["name"])}<br>지금 사도 될까?</h1><p>{E(f["name"])} 제철 시기, 실패 없이 고르는 법, 오래 두는 보관법과 최근 시세를 한곳에 모았어요.</p>
<span class="upd">가격 업데이트: {now.strftime("%Y년 %m월 %d일")}</span></section>
<section class="box warm"><span class="src" style="font-weight:700;color:#9A3412">오늘의 판정</span><span class="verdict {vc}">{E(vt)}</span><p style="margin:0;font-size:14px;line-height:1.6">{E(vd)}</p></section>
<section class="box"><h2>{E(f["name"])} 제철은 언제?</h2><div class="months">{mon}</div><p style="margin:0;font-size:14px;color:var(--sub)">{E(season_txt) or "정보 준비 중"}에 제일 맛있어요.</p></section>
{price}
<section class="box"><h2>{E(f["name"])} 고르는 법</h2><ol>{tips}</ol></section>
<section class="box"><h2>{E(f["name"])} 보관법</h2><ol>{store}</ol></section>
{prod_html}{btn}
<section class="box" style="background:none;border:0;padding:0"><h2>같은 철에 맛있는 과일</h2></section>
<div class="list" style="margin-top:10px">{rel}</div>"""
    title = f"{f['name']} 제철·고르는 법·보관법과 오늘 시세 | 오늘과일"
    descr = f"{f['name']} 제철({season_txt}), 실패 없이 고르는 법 3가지, 오래 두는 보관법, 가락시장 도매가 흐름과 지금 사도 되는지 한눈에."
    return shell(title, descr, f"{SITE}/fruit/{fid}.html", body, now)


def fruits_index(now):
    order = sorted(FRUITS, key=lambda k: (now.month not in seasons(k), FRUITS[k]["name"]))
    items = "".join(f'<a href="/fruit/{k}.html">{icon(FRUITS[k])}{E(FRUITS[k]["name"])}</a>' for k in order)
    body = f'<section class="hero"><h1>과일 전체 보기</h1><p>과일을 누르면 제철·고르는 법·보관법·시세를 볼 수 있어요. 지금 제철인 과일이 앞에 있어요.</p></section><div class="list">{items}</div>'
    return shell("과일별 제철·고르는 법·보관법 모음 | 오늘과일", "감귤·딸기·사과·배·한라봉 등 20가지 과일의 제철 시기, 고르는 법, 보관법, 시세를 모았어요.", f"{SITE}/fruits.html", body, now)


def static_pages(now):
    biz = CFG.get("business_name", "송강컴퍼니")
    mail = CFG.get("contact_email", "")
    mail_html = f'<a href="mailto:{E(mail)}">{E(mail)}</a>' if mail else "준비 중"
    about = f"""<section class="hero"><h1>오늘과일 소개</h1></section><div class="txt">
<p>오늘과일은 "지금 무슨 과일을 사야 맛있을까?"에 답하는 사이트예요. 달마다 제철과일을 정리하고, 과일마다 고르는 법과 보관법을 모았어요.</p>
<h2>가격 정보는 어디서 오나요?</h2><p>한국농수산식품유통공사가 공공데이터포털로 공개하는 공영도매시장(서울 가락시장) 정산 자료를 매일 아침 받아, kg당 5거래일 평균으로 정리해요. 소비자 판매가가 아니라 도매가라서 "오르는 중인지, 내리는 중인지" 흐름을 보는 참고용이에요.</p>
<h2>쿠팡 링크에 대해</h2><p>일부 상품 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다. 상품 가격은 쿠팡에서 받아 온 시점의 값이라 실제 가격과 다를 수 있어요.</p>
<h2>운영</h2><p>운영: {E(biz)}<br>문의: {mail_html}</p></div>"""
    privacy = f"""<section class="hero"><h1>개인정보처리방침</h1><p>시행일: 2026년 12월 7일</p></section><div class="txt">
<p>{E(biz)}(이하 "운영자")는 오늘과일(todayfruit.kr) 이용자의 개인정보를 소중히 다루며, 「개인정보 보호법」 등 관련 법령을 지킵니다.</p>
<h2>1. 수집하는 개인정보</h2><p>오늘과일은 회원가입, 주문, 댓글 기능이 없어 이름·연락처 같은 개인정보를 직접 받지 않아요. 이메일로 문의하시면 답변을 위해 보내신 이메일 주소와 내용만 받습니다.</p>
<h2>2. 자동으로 수집되는 정보와 쿠키</h2><p>사이트 이용 통계와 광고를 위해 방문 기록, 브라우저 종류, 접속 시간, 쿠키 같은 정보가 자동으로 만들어질 수 있어요. 구글 등 제3자 광고 사업자는 쿠키를 사용해 이용자의 이전 방문 기록을 바탕으로 광고를 보여줄 수 있어요. 이용자는 <a href="https://adssettings.google.com" target="_blank" rel="noopener">구글 광고 설정</a>에서 맞춤 광고를 끌 수 있고, 브라우저 설정에서 쿠키 저장을 거부할 수 있어요.</p>
<h2>3. 외부 링크</h2><p>쿠팡 등 외부 사이트로 가는 링크를 누르면 그 사이트의 개인정보처리방침이 적용돼요.</p>
<h2>4. 보관 기간과 파기</h2><p>문의 이메일은 답변이 끝난 뒤 1년 안에 지우며, 법령에 따로 정한 경우에는 그 기간 동안 보관해요.</p>
<h2>5. 이용자의 권리</h2><p>이용자는 자신의 개인정보 열람, 정정, 삭제, 처리 정지를 요청할 수 있어요. 아래 연락처로 요청하시면 지체 없이 처리할게요.</p>
<h2>6. 개인정보 보호 담당</h2><p>{E(biz)} · 이메일: {mail_html}</p>
<h2>7. 바뀔 때</h2><p>이 방침이 바뀌면 이 페이지에 시행일과 함께 알려 드려요.</p></div>"""
    contact = f"""<section class="hero"><h1>연락처</h1><p>사이트 내용 오류, 제휴 문의는 아래로 보내 주세요.</p></section><div class="txt">
<p>운영: {E(biz)}<br>이메일: {mail_html}</p><p>보통 2~3일 안에 답장드려요.</p></div>"""
    return {"about.html": shell("오늘과일 소개 | 제철과일 가격과 고르는 법", "오늘과일이 어떤 사이트이고 가격 정보를 어디서 가져오는지 소개해요.", f"{SITE}/about.html", about, now),
            "privacy.html": shell("개인정보처리방침 | 오늘과일", "오늘과일 개인정보처리방침", f"{SITE}/privacy.html", privacy, now),
            "contact.html": shell("연락처 | 오늘과일", "오늘과일 문의 연락처", f"{SITE}/contact.html", contact, now)}


def main():
    now = datetime.datetime.now(KST)
    os.makedirs(os.path.join(DOCS, "fruit"), exist_ok=True)
    urls = []
    for m in range(1, 13):
        out = page(m, now)
        if m == now.month:
            open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8").write(out); urls.append(SITE + "/")
        open(os.path.join(DOCS, f"month-{m}.html"), "w", encoding="utf-8").write(out); urls.append(SITE + f"/month-{m}.html")
    for fid in FRUITS:
        open(os.path.join(DOCS, "fruit", f"{fid}.html"), "w", encoding="utf-8").write(fruit_page(fid, now)); urls.append(f"{SITE}/fruit/{fid}.html")
    open(os.path.join(DOCS, "fruits.html"), "w", encoding="utf-8").write(fruits_index(now)); urls.append(SITE + "/fruits.html")
    for name, out in static_pages(now).items():
        open(os.path.join(DOCS, name), "w", encoding="utf-8").write(out); urls.append(f"{SITE}/{name}")
    d = now.strftime("%Y-%m-%d")
    open(os.path.join(DOCS, "sitemap.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
        "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>" for u in urls) + "</urlset>")
    open(os.path.join(DOCS, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n")
    open(os.path.join(DOCS, "CNAME"), "w").write("todayfruit.kr\n")
    open(os.path.join(DOCS, ".nojekyll"), "w").write("")
    print("built", len(urls))


if __name__ == "__main__":
    main()
