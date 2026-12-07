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
HIST = load("data/history.json", {})
CP = load("data/coupang.json", {})
CFG = load("content/config.json", {})
E = html.escape


def series(key):
    """거래일별 kg당 값의 5거래일 가중 평균 [(날짜, 원)]"""
    if not key:
        return []
    raw = [(d, HIST[d][key]) for d in sorted(HIST) if key in HIST[d] and HIST[d][key][0] > 0]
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
.card a{font-size:12px;font-weight:700;text-decoration:none}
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
        f = FRUITS[fid]; s = series(f.get("price_key"))
        ch, label, cls = trend(s) if s else (None, "가격 정보 준비 중", "none")
        items.append((fid, f, desc, s, ch, label, cls))
    # 가격 소식: 이번 달 과일 중 2주 변화가 가장 큰 것
    news = [x for x in items if x[4] is not None]
    news.sort(key=lambda x: -abs(x[4]))
    cards = []
    for fid, f, desc, s, ch, label, cls in items:
        cp = [r for r in CP.get(fid, []) if r.get("per_kg")]
        link = f'<a href="{E(cp[0]["url"])}" target="_blank" rel="sponsored noopener">쿠팡 kg당 {won(cp[0]["per_kg"])}부터 ›</a>' if cp else ""
        cards.append(f'<article class="card">{icon(f)}<b>{E(f["name"])}</b><span>{E(desc)}</span><em class="chip {cls}">{E(label)}</em>{link}</article>')
    news_html = ""
    if news:
        fid, f, desc, s, ch, label, cls = news[0]
        word = "내렸어요" if ch < 0 else "올랐어요" if ch > 0 else "그대로예요"
        tip = {"down": "값이 내려가는 중이라 지금 사기 좋은 때예요.", "up": "값이 오르는 중이라 조금 기다려 보는 것도 방법이에요."}.get(cls, "값이 안정적인 편이에요.")
        news_html = (f'<section class="box"><em class="chip down" style="background:#E0EAFF">이번 주 가격 소식</em>'
                     f'<h2>{E(f["name"])} 값, 2주 새 {abs(ch)}% {word}</h2>{chart(s)}<p class="hero" style="padding:0;margin:0;font-size:13px;color:var(--sub)">{tip}</p>'
                     f'{products(fid)}<span class="src">가락시장 {E(f["price_key"].split("/")[-1])} 도매가, kg당 5거래일 평균 · 출처: 한국농수산식품유통공사 공영도매시장 정산정보</span></section>')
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
<header><a class="logo" href="/">오늘<span>과일</span></a><a href="#how" style="font-size:13px;text-decoration:none">고르는 법</a></header>
<nav aria-label="월 선택">{nav}</nav>
<section class="hero"><h1>지금 제일 맛있는<br>{m}월 제철과일</h1><p>이번 달에 사면 맛있고, 실패 안 하는 과일만 모았어요.</p>
<span class="upd">가격 업데이트: {now.strftime("%Y년 %m월 %d일")}</span></section>
<section class="grid" aria-label="{m}월 제철과일">{"".join(cards)}</section>
{news_html}{tip_html}
<section class="box" style="background:none;border:0;padding:0 0 0">{store_btn}</section>
<footer>이 페이지의 일부 링크는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.<br>가격 흐름은 도매시장 거래 자료를 정리한 참고용이며 실제 판매가와 다를 수 있어요.</footer>
</main></body></html>"""


def main():
    now = datetime.datetime.now(KST)
    os.makedirs(DOCS, exist_ok=True)
    urls = []
    for m in range(1, 13):
        out = page(m, now)
        if m == now.month:
            open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8").write(out); urls.append(SITE + "/")
        open(os.path.join(DOCS, f"month-{m}.html"), "w", encoding="utf-8").write(out); urls.append(SITE + f"/month-{m}.html")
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
