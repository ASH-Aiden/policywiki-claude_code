# 시안 2판(간행물·신문 지면 방식) — 실제 자료 읽기는 첫 시안의 코드(make_mock)를 그대로 쓰고 화면 틀만 새로 짠다.
# 볼트는 읽기만 하고 .site/mockup 에 v2_*.html 만 쓴다.
import collections
import contextlib
import datetime
import html
import io
import json
import math
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
with contextlib.redirect_stdout(io.StringIO()):
    import make_mock as M  # noqa: E402  (11-21 브리프 + 26_11_20 수집 문서)

OUT = M.OUT
CSS = (HERE / "mock2.css").read_text(encoding="utf-8")
D = json.loads((HERE / "issue_proto.json").read_text(encoding="utf-8"))
esc, inline, gaejo = M.esc, M.inline, M.gaejo
FOCUS = "AI 데이터센터·전력"
n_all = len(D["notes"])


def mast(active, inner=False):
    tabs = ["오늘", "브리프", "수집 문서", "위키", "주간브리핑"]
    t = "".join(f'<a class="{"on" if x == active else ""}">{x}</a>' for x in tabs)
    return f"""<header class="mast{' in' if inner else ''}"><div class="wrap">
<div class="top"><span>{M.kdate(M.R)}</span><span>수집 문서 {n_all:,}건 · 03:52 갱신</span></div>
<div class="name sf">PolicyWiki<small>산업정책</small></div>
<nav>{t}<span class="sp"></span><span class="q">제목·기관·키워드</span><a class="ai">AI 검색</a></nav></div></header>"""


def page(title, active, body, inner=True):
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head><body>{mast(active, inner)}
{body}
<div class="wrap"><footer class="foot"><span>PolicyWiki 산업정책</span><span>매일 새벽 수집·정리</span><span>화면 밝기 전환</span></footer></div></body></html>"""


# ---------- 이슈 자료 ----------
issues = D["issues"]
notes = D["notes"]
pairs = {(a, b): c for a, b, c in D["pairs"]}
cnt = {i["name"]: i["count"] for i in issues}
grp = {i["name"]: i["group"] for i in issues}


def link(a, b):
    return pairs.get((a, b)) or pairs.get((b, a)) or 0


def idx_html():
    by = collections.OrderedDict()
    for i in issues:
        by.setdefault(i["group"], []).append(i)
    out = []
    for kind, label in (("산업", "산업별"), ("상황", "특수 상황")):
        gs = [(g.split("|", 1)[1], v) for g, v in by.items() if g.startswith(kind + "|")]
        blocks = "".join(f'<div class="g"><h4>{esc(g)}</h4>' + "".join(f'<div><span>{esc(x["name"])}</span><i></i><b>{x["count"]}</b></div>' for x in v) + "</div>"
                         for g, v in gs)
        out.append(f'<div class="idxh">{label}</div><div class="idx">{blocks}</div>')
    return "".join(out)


# ---------- 1) 홈 ----------
points = "".join(f"<li>{inline(re.sub(r'^[□■]\s+', '', ln))}</li>" for ln in M.summ)
wside = ""
for i in M.watch[:2]:
    wside += f"""<article><div class="n">{esc(i['no'])}<span>{esc(i['group'])}</span></div><h2 class="sf">{esc(i['title'])}</h2>
<div class="org">{esc(i['org'])}</div><p class="d">{inline(M.first_l1(i['lines']))}</p><a class="go">읽기</a></article>"""
# 새 형식(3~4줄, 줄 끝에 발행기관)의 예 — 26_11_20 수집 문서의 한줄요약에 있는 사실로 적었다
today = [("미 상무부 BIS, 첨단 반도체 원격접근 차단과 동남아·브라질 5개국 우회수출 허가제를 담은 잠정최종규칙 발표", "JETRO·일본총합연구소"),
         ("과기정통부, AI 데이터센터 특별법 하위법령 입법예고와 전력계통영향평가 제도 개선 추진", "과학기술정보통신부"),
         ("미 텍사스주, 데이터센터 급증에 종합 감사와 신규 인허가 절차 중단으로 대응", "JETRO"),
         ("트럼프 2기 대한국 관세 위협의 중심이 전기기기에서 자동차·부품으로 이동", "대외경제정책연구원")]
today_html = "".join(f"<li>{esc(t)} <em>({esc(o)})</em></li>" for t, o in today)
cnts = "".join(f'<div><span>{esc(g["ind"])}</span><i></i><b>{g["n"]}</b></div>' for g in sorted(M.groups, key=lambda g: -g["n"]))


def row(stem):
    f = M.note_of(stem)
    if not f:
        return ""
    u = M.used_in(f["stem"])
    mark = f'<span class="mark">{M.mmdd(u)} 브리프 수록</span>' if u else ""
    return f"""<div class="row"><div class="src">{esc(f['pub'])}<span>{esc(f['country'])} · {M.mmdd(f['date'])} · {M.vol_of(f)}</span></div>
<div><div class="t">{esc(f['ko'])}{mark}</div><p class="s">{esc(f['one'])}</p></div><div class="act"><a>요약</a> · <a>원문</a></div></div>"""


glist = ""
SHOW = {0: 4, 1: 3}
for gi, g in enumerate(M.groups):
    if gi in SHOW:
        k = SHOW[gi]
        glist += f'<h3 class="grp">{esc(g["ind"])}<span>{g["n"]}건</span></h3>' + "".join(row(s) for s in g["items"][:k])
        if g["n"] > k:
            glist += f'<div class="cont"><a>{esc(g["ind"])} 나머지 {g["n"] - k}건</a></div>'
glist += '<div class="cont">이어서 ' + "".join(f'<a>{esc(g["ind"])} {g["n"]}</a>' for g in M.groups[2:]) + "</div>"
past = "".join(f"<tr><td class='d'>{M.mmdd(p['date'])} ({M.WD[datetime.date.fromisoformat(p['date']).weekday()]})</td><td class='b'>{esc(p['brief'])}</td>"
               f"<td class='w'>{'<br>'.join(esc(w) for w in p['watch'])}</td></tr>" for p in M.past[:4])
dd = M.daily_date
home = f"""<div class="wrap">
<div class="kick">오늘의 브리프</div>
<section class="lead">
<article class="main"><div class="slug">정책브리프</div>
<h1 class="sf">{esc(M.brief['title'])}</h1><p class="stand">{esc(M.brief['src'])}</p>
<ul class="points">{points}</ul>
<div class="links"><a>전문 읽기</a><a>한글 파일</a><a>PDF</a><span class="basis">{esc(M.basis)}</span></div></article>
<aside class="side"><div class="slug">동향워치</div>{wside}</aside>
</section>

<section class="sec"><div class="sec-h"><h2 class="sf">수집 문서</h2><span>{int(dd[5:7])}월 {int(dd[8:10])}일 도착 {M.total}건</span><a>날짜별 보기</a></div>
<div class="dig"><div class="l"><div class="lab">오늘의 종합</div><ul>{today_html}</ul></div>
<div class="r"><div class="lab">산업별 건수</div><div class="cnt">{cnts}</div></div></div>
{glist}</section>

<section class="sec"><div class="sec-h"><h2 class="sf">지난 브리프</h2><a>전체 보기</a></div>
<table class="past"><tr><th>날짜</th><th>정책브리프</th><th>동향워치</th></tr>{past}</table></section>

<section class="sec"><div class="sec-h"><h2 class="sf">이슈</h2><span>이슈 {len(issues)}개 · 숫자는 문서 수</span><a>이슈 지도</a></div>
{idx_html()}</section>
</div>"""
(OUT / "v2_home.html").write_text(page("오늘의 브리프 — PolicyWiki", "오늘", home, inner=False), encoding="utf-8")

# ---------- 2) 브리프 전문 ----------
toc, art = "", ""
for s in M.brief["secs"]:
    h = s["h"]
    if h.startswith("요약"):
        art += f'<div class="sum"><h3>요약</h3><div class="g">{gaejo(s["lines"])}</div></div>'
        continue
    m = re.match(r"^(\d{2})\s+(.*)$", h)
    if m:
        toc += f"<li><span>{m.group(1)}</span>{esc(m.group(2))}</li>"
        art += f'<h2 class="s2"><b>{m.group(1)}</b>{esc(m.group(2))}</h2><div class="g">{gaejo(s["lines"])}</div>'
    elif h.startswith("붙임"):
        toc += f"<li><span>붙임</span>{esc(h[2:].strip())}</li>"
        art += f'<h2 class="s2 plain">붙임 · {esc(h[2:].strip())}</h2><div class="g">{gaejo(s["lines"])}</div>'
    elif "참고문헌" in h:
        art += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(s["lines"])}</div>'
wl = "".join(f"<li><span>{esc(i['no'])}</span>{esc(i['title'])}</li>" for i in M.watch[:2])
sel = M.entry.get("selection", {})
brief = f"""<div class="wrap"><div class="crumb">브리프 › {M.kdate(M.R)}</div>
<div class="page"><article class="main"><div class="slug">정책브리프</div>
<h1 class="title sf">{esc(M.brief['title'])}</h1><p class="sub">{esc(M.brief['src'])}</p>
{art}</article>
<aside class="aside">
<div class="blk"><h4>받기</h4><a class="u">한글 파일</a><a class="u">PDF</a><div class="fn">{esc(M.hwpx_name)}</div></div>
<div class="blk"><h4>차례</h4><ul>{toc}</ul></div>
<div class="blk"><h4>같은 날 동향워치</h4><ul>{wl}</ul></div>
<div class="blk"><h4>작성 근거</h4><dl><dt>원문 열람</dt><dd>{esc(re.sub(r"^[✔△✖]\s*", "", re.sub(r"\s*\(.*?\)\s*$", "", M.sr.get('brief', ''))))}</dd>
<dt>수치 대조</dt><dd>{esc(M.ck.get('brief', ''))}</dd><dt>선정 사유</dt><dd>{esc(sel.get('brief', ''))}</dd></dl></div>
</aside></div></div>"""
(OUT / "v2_brief.html").write_text(page(M.brief["title"], "브리프", brief), encoding="utf-8")

# ---------- 3) 이슈 지도 ----------
docs = sorted([n for n in notes if FOCUS in n["issues"]], key=lambda n: n["date"], reverse=True)
linked = sorted(((i["name"], link(FOCUS, i["name"])) for i in issues if i["name"] != FOCUS), key=lambda x: -x[1])
linked = [x for x in linked if x[1] >= 3][:9]
lk = "".join(f"<li>{esc(n)}<b>{c}</b></li>" for n, c in linked)
MIN_EDGE = 8
nodes = [{"id": i["name"], "g": i["group"], "n": i["count"], "k": i["group"].split("|")[0]} for i in issues]
edges = [{"s": a, "t": b, "w": c} for (a, b), c in pairs.items() if c >= MIN_EDGE or (FOCUS in (a, b) and c >= 5)]


def layout(nodes, edges, W=1000, H=760):
    seed = [5]

    def rnd():
        seed[0] = (seed[0] * 16807) % 2147483647
        return seed[0] / 2147483647
    G = list(dict.fromkeys(n["g"] for n in nodes))
    P = {}
    for n in nodes:
        a = 2 * math.pi * G.index(n["g"]) / len(G) - math.pi / 2 + (rnd() - .5) * .5
        d = 170 + rnd() * 150
        P[n["id"]] = {"x": W / 2 + math.cos(a) * d * 1.18, "y": H / 2 + math.sin(a) * d * 0.86, "vx": 0.0, "vy": 0.0, "r": 6 + math.sqrt(n["n"]) * 1.6}
    ids = [n["id"] for n in nodes]
    for it in range(1500):
        al = 1 - it / 1500
        for a in range(len(ids)):
            p = P[ids[a]]
            for b in range(a + 1, len(ids)):
                q = P[ids[b]]
                dx, dy = q["x"] - p["x"], q["y"] - p["y"]
                d = math.hypot(dx, dy) or 1
                mn = p["r"] + q["r"] + 94
                f = ((mn - d) * 0.45 if d < mn else 0) + 17000 / (d * d)
                dx, dy = dx / d, dy / d
                p["vx"] -= dx * f; p["vy"] -= dy * f; q["vx"] += dx * f; q["vy"] += dy * f
        for e in edges:
            p, q = P[e["s"]], P[e["t"]]
            dx, dy = q["x"] - p["x"], q["y"] - p["y"]
            d = math.hypot(dx, dy) or 1
            f = (d - 175) * 0.0035 * min(3, math.sqrt(e["w"]) / 2.2)
            dx, dy = dx / d, dy / d
            p["vx"] += dx * f; p["vy"] += dy * f; q["vx"] -= dx * f; q["vy"] -= dy * f
        for i in ids:
            n = P[i]
            n["vx"] += (W / 2 - n["x"]) * 0.0007; n["vy"] += (H / 2 - n["y"]) * 0.0012
            n["x"] += n["vx"] * al; n["y"] += n["vy"] * al
            n["vx"] *= .58; n["vy"] *= .58
            n["x"] = max(92, min(W - 92, n["x"])); n["y"] = max(26, min(H - 40, n["y"]))
    return P


P = layout(nodes, edges)
RED, INK = "#9b1c1c", "#141414"
sv = []
hot = [e for e in edges if FOCUS in (e["s"], e["t"])]
for e in edges:
    if e in hot:
        continue
    p, q = P[e["s"]], P[e["t"]]
    sv.append(f'<line x1="{p["x"]:.1f}" y1="{p["y"]:.1f}" x2="{q["x"]:.1f}" y2="{q["y"]:.1f}" stroke="#cfcfca" stroke-width="{min(8, 0.7 + e["w"] * 0.18):.1f}" stroke-linecap="round"/>')
for e in hot:
    p, q = P[e["s"]], P[e["t"]]
    sv.append(f'<line x1="{p["x"]:.1f}" y1="{p["y"]:.1f}" x2="{q["x"]:.1f}" y2="{q["y"]:.1f}" stroke="{RED}" stroke-width="{min(8, 1 + e["w"] * 0.28):.1f}" stroke-linecap="round" stroke-opacity=".8"/>')
for n in nodes:
    p = P[n["id"]]
    h = n["id"] == FOCUS
    fill = RED if h else ("#fff" if n["k"] == "산업" else INK)
    sv.append(f'<circle cx="{p["x"]:.1f}" cy="{p["y"]:.1f}" r="{p["r"]:.1f}" fill="{fill}" stroke="{RED if h else INK}" stroke-width="1.6"/>')
    sv.append(f'<text x="{p["x"]:.1f}" y="{p["y"] + p["r"] + 14:.1f}" text-anchor="middle" font-size="12" font-weight="{800 if h else 500}" fill="{INK}" paint-order="stroke" stroke="#fff" stroke-width="3.5">{esc(n["id"])}</text>')
for e in hot:
    p, q = P[e["s"]], P[e["t"]]
    f0, o = (p, q) if e["s"] == FOCUS else (q, p)
    x, y = f0["x"] + (o["x"] - f0["x"]) * 0.42, f0["y"] + (o["y"] - f0["y"]) * 0.42
    sv.append(f'<rect x="{x - 10:.1f}" y="{y - 8:.1f}" width="20" height="16" fill="#fff" stroke="{RED}" stroke-width="1"/><text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" fill="{RED}">{e["w"]}</text>')
svg = f'<svg viewBox="0 0 1000 760" xmlns="http://www.w3.org/2000/svg" font-family="Noto Sans KR, Malgun Gothic, sans-serif">{"".join(sv)}</svg>'
connected = sum(1 for n in notes if n["issues"])
recent = "".join(f"<li>{esc(n['ko'][:40])}</li>" for n in docs[:4])
imap = f"""<div class="wrap"><div class="crumb">위키 › 이슈 지도</div>
<div class="page"><div class="main"><div class="sec-h" style="border-bottom:0;margin-bottom:6px;padding-bottom:0"><h2 class="sf">이슈 지도</h2><span>이슈 {len(issues)}개 · 문서 {connected:,}건 연결</span></div>
<div class="mapbox">{svg}</div>
<div class="legend"><span><i style="background:#fff"></i>산업별 이슈</span><span><i style="background:#141414"></i>특수 상황</span><span><i style="background:{RED};border-color:{RED}"></i>선택한 이슈</span><span>원이 클수록 문서가 많고, 선이 굵을수록 두 이슈를 함께 다룬 문서가 많습니다. 숫자는 함께 다룬 문서 수입니다.</span></div></div>
<aside class="aside"><div class="blk"><h4>선택한 이슈</h4><div class="sf" style="font-size:20px;font-weight:900;line-height:1.35">{esc(FOCUS)}</div>
<div style="color:#666;margin:2px 0 8px">{esc(grp[FOCUS].split('|')[1])} · 문서 {cnt[FOCUS]}건</div><a class="u">이슈 쪽 열기</a></div>
<div class="blk"><h4>연결된 이슈와 그 정도</h4><ul>{lk}</ul><div class="fn">숫자는 두 이슈를 함께 다룬 문서 수</div></div>
<div class="blk"><h4>최근 문서</h4><ul>{recent}</ul></div></aside></div></div>"""
(OUT / "v2_issue_map.html").write_text(page("이슈 지도 — 위키", "위키", imap), encoding="utf-8")
(OUT / "_v2_map_only.html").write_text(f'<!doctype html><meta charset="utf-8"><body style="margin:0">{svg}', encoding="utf-8")

# ---------- 4) 이슈 쪽 ----------
C = lambda t: f" <cite>({esc(t)})</cite>"  # noqa: E731
trend = f"""<h3>지금</h3>
<p>미국에서 데이터센터 증설이 전력·인허가·주민 반대에 막히기 시작. 지역 반대로 취소된 투자가 2026년에만 2,600억 달러{C('ITIF 10.18.')}, 거주지 안 신설 반대 여론은 1년 새 42%에서 75%로 상승{C('한국은행 10.28.')}</p>
<p>중간선거 뒤 건설 일시중단 등 규제론 확산{C('Brookings 11.4., 일본총합연구소 11.11.')}, 텍사스주는 종합 감사와 신규 인허가 절차 중단{C('JETRO 11.20.')}</p>
<h3>흐름</h3>
<p>8~9월 — 투자 급증과 자금 구조에 대한 경고가 먼저 등장. 엔비디아·오픈AI를 둘러싼 순환금융{C('국제금융센터 8.26.')}, 미 빅테크 5개사 자본지출 2025년 4,115억 달러(+72.1%){C('한국은행 9.10.')}</p>
<p>10월 — 병목이 반도체에서 전력설비·입지로 이동. 변압기 납기 160주 초과{C('일본산업기계공업회 10.26.')}</p>
<p>11월 — 전력설비 220종의 공급망 취약성 평가{C('RAND 11.17.')}, 2025~32년 미국 구축비 약 10.3조 달러 추계{C('Brookings 11.17.')}</p>
<h3>위험 신호</h3>
<p>자금 구조: 데이터센터 수명은 15~20년인데 GPU는 4~6년이라 부채 만기와 어긋나고, 순환금융은 닷컴버블 때의 벤더금융과 유사{C('한국은행 10.28.')}. 4대 하이퍼스케일러의 장부 밖 부채 2.4조 달러{C('Brookings 11.17.')}</p>
<p>투자 조정: AI 투자 수익성 우려로 빅테크 투자가 줄면 반도체 경기가 꺾이는 시나리오{C('한국은행 8.29.')}, 규제가 확정될 때까지 투자를 미룰 가능성{C('일본총합연구소 11.13.')}</p>
<p>엇갈리는 견해: 전기요금 상승의 주원인은 데이터센터가 아니라 연료비·용량시장·송배전 투자라는 반론{C('ITIF 11.18.')}</p>
<h3>한국</h3>
<p>AI 데이터센터 특별법 하위법령 입법예고, 비수도권 50MW 이하는 전력계통영향평가 면제{C('과학기술정보통신부 11.20.')}. 민간 18.4GW 구축 계획과 2027년 예산안 0.5조 원{C('국회예산정책처 10.31.')}</p>"""
mon = collections.Counter(n["date"][:7] for n in docs)
months = sorted(mon)[-4:]
mmx = max(mon[m] for m in months)
mon_html = "".join(f'<div><b>{mon[m]}</b><i style="height:{max(3, round(mon[m] / mmx * 44))}px"></i>{int(m[5:7])}월</div>' for m in months)
rows = "".join(f"""<div class="row"><div class="src">{esc(n['pub'])}<span>{esc(n['country'])} · {int(n['date'][5:7])}.{int(n['date'][8:10])}.</span></div>
<div><div class="t">{esc(n['ko'])}</div></div><div class="act"><a>요약</a> · <a>원문</a></div></div>""" for n in docs[:5])
pubs = collections.Counter(n["pub"] for n in docs)
foreign = sum(1 for n in docs if "한국" not in (n["country"] or "한국"))
ipage = f"""<div class="wrap"><div class="crumb">위키 › 이슈 › {esc(grp[FOCUS].split('|')[1])} › {esc(FOCUS)}</div>
<div class="page"><article class="main"><div class="slug">{esc(grp[FOCUS].split('|')[1])}</div>
<h1 class="title sf">{esc(FOCUS)}</h1><p class="sub">AI 연산 수요에 따른 데이터센터 증설과 그에 따른 전력·입지·자금 문제</p>
<div class="facts"><span>문서 <b>{len(docs)}건</b></span><span>해외 <b>{foreign}건</b></span><span>발행기관 <b>{len(pubs)}곳</b></span><span>수집 기간 <b>{min(n['date'] for n in docs)[:7].replace('-', '.')}~</b></span></div>
<h2 class="s2 plain" style="margin-top:22px">트렌드</h2><div class="tr">{trend}</div>
<p class="basisline">수집 문서 {len(docs)}건의 요약에서 정리했고, 줄마다 근거 문서를 적었습니다. 2026-11-22 기준.</p>
<h2 class="s2 plain">문서 {len(docs)}건</h2>{rows}<div class="cont"><a>나머지 {len(docs) - 5}건</a></div></article>
<aside class="aside">
<div class="blk"><h4>연결된 이슈와 그 정도</h4><ul>{lk}</ul><div class="fn">숫자는 두 이슈를 함께 다룬 문서 수</div></div>
<div class="blk"><h4>월별 문서 수</h4><div class="mon">{mon_html}</div></div>
<div class="blk"><h4>많이 낸 기관</h4><ul>{''.join(f'<li>{esc(k)}<b>{v}</b></li>' for k, v in pubs.most_common(6))}</ul></div>
<div class="blk"><a class="u">이슈 지도에서 보기</a></div></aside></div></div>"""
(OUT / "v2_issue.html").write_text(page(FOCUS + " — 이슈", "위키", ipage), encoding="utf-8")
print("v2 생성: home/brief/issue_map/issue | 이슈", len(issues), "| 지도 선", len(edges), "| 연결", linked[:4])
