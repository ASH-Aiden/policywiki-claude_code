# 이슈 위키 시안: 이슈 지도(이슈 간 연결 강도) + 이슈 쪽(수집 문서 근거 트렌드). issue_proto.json 을 읽어 .site/mockup 에만 쓴다.
import collections
import html
import json
import pathlib

ROOT = pathlib.Path(r"D:/Claude/LLM 위키/산업정책/PolicyWiki")
OUT = ROOT / ".site" / "mockup"
HERE = pathlib.Path(__file__).resolve().parent
CSS = (HERE / "mock.css").read_text(encoding="utf-8")
D = json.loads((HERE / "issue_proto.json").read_text(encoding="utf-8"))
esc = lambda s: html.escape(str(s), quote=False)  # noqa: E731
FOCUS = "AI 데이터센터·전력"
COLOR = {"AI·디지털": "#2457d6", "통상·경제안보": "#c2410c", "에너지·탄소": "#15803d", "주력산업": "#7c3aed", "과학기술·제도": "#475569"}

issues = D["issues"]
notes = D["notes"]
pairs = {(a, b): c for a, b, c in D["pairs"]}
grp = {i["name"]: i["group"] for i in issues}
cnt = {i["name"]: i["count"] for i in issues}


def link(a, b):
    return pairs.get((a, b)) or pairs.get((b, a)) or 0


EXTRA = """
.maphead{display:flex;gap:10px;align-items:baseline;margin:0 0 12px}
.mapwrap{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:16px;align-items:start}
.map{background:#fff;border:1px solid var(--line);border-radius:16px;overflow:hidden}
.map svg{display:block;width:100%;height:auto}
.legend{font-size:13px;color:var(--ink3);padding:10px 18px;border-top:1px solid var(--line);display:flex;gap:16px;flex-wrap:wrap}
.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.tgrid{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:32px;align-items:start}
.tmain{background:#fff;border:1px solid var(--line);border-radius:16px;padding:30px 38px 34px}
.def{font-size:15.5px;color:var(--ink2);margin:6px 0 0}
.stat{display:flex;gap:26px;margin:16px 0 22px;font-size:14px;color:var(--ink2)}
.stat b{display:block;font-size:22px;color:var(--ink);font-weight:800;letter-spacing:-.02em}
.tr h3{font-size:14px;font-weight:800;color:var(--navy);margin:16px 0 4px}
.tr p{font-size:15.5px;line-height:1.72;color:#1f2937;padding-left:15px;position:relative;margin:3px 0}
.tr p::before{content:"";position:absolute;left:2px;top:12px;width:5px;height:5px;border-radius:50%;background:#94a3b8}
.tr .s{font-size:12.5px;color:var(--accent);background:var(--accent-soft);border-radius:5px;padding:1px 6px;margin-left:5px;white-space:nowrap;font-weight:600}
.basisline{font-size:13px;color:var(--ink3);margin:14px 0 0;padding-top:12px;border-top:1px solid var(--line)}
.lk{display:grid;grid-template-columns:1fr 74px 26px;gap:8px;align-items:center;font-size:13.5px;margin:6px 0;color:#1f2937}
.lk i{display:block;height:8px;border-radius:4px}
.lk b{text-align:right;font-weight:700}
.mon{display:flex;align-items:flex-end;gap:10px;height:86px;margin-top:6px}
.mon div{flex:1;text-align:center;font-size:12px;color:var(--ink3)}
.mon i{display:block;background:var(--navy2);border-radius:4px 4px 0 0;margin:0 4px 4px}
.mon b{display:block;font-size:12px;color:var(--ink);font-weight:700}
.trow{display:grid;grid-template-columns:62px 1fr;gap:12px;padding:10px 0;border-bottom:1px solid var(--line)}
.trow .d{font-size:13.5px;color:var(--ink3);padding-top:2px}
.trow .t{font-size:16px;font-weight:700;letter-spacing:-.02em;line-height:1.45}
.trow .m{font-size:13px;color:var(--ink3)}
.gchip{display:inline-block;font-size:12.5px;font-weight:800;padding:4px 10px;border-radius:6px;color:#fff}
"""


def page(title, body):
    tabs = [("오늘", 0), ("브리프", 0), ("수집 문서", 0), ("위키", 1), ("주간브리핑", 0)]
    t = "".join(f'<a class="{"on" if on else ""}">{esc(n)}</a>' for n, on in tabs)
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{esc(title)}</title><style>{CSS}{EXTRA}</style></head><body>
<header class="top"><div class="wrap"><div class="brand">PolicyWiki<span>산업정책</span></div><nav class="tabs">{t}</nav>
<div class="search"><div class="box">제목·기관·키워드 검색</div><div class="ai">AI 검색</div></div></div></header>
{body}
<footer class="foot"><div class="wrap"><span>전체 문서 {len(notes):,}건</span><span>이슈 목록은 초안입니다</span></div></footer></body></html>"""


docs = sorted([n for n in notes if FOCUS in n["issues"]], key=lambda n: n["date"], reverse=True)
linked = sorted(((i["name"], link(FOCUS, i["name"])) for i in issues if i["name"] != FOCUS), key=lambda x: -x[1])
linked = [x for x in linked if x[1] >= 3][:8]
mx = linked[0][1]
lk_html = "".join(f'<div class="lk"><span>{esc(n)}</span><i style="width:{max(8, round(c / mx * 100))}%;background:{COLOR[grp[n]]}"></i><b>{c}</b></div>' for n, c in linked)

# ---------- 이슈 지도 ----------
MIN_EDGE = 8
nodes = [{"id": i["name"], "g": i["group"], "n": i["count"], "c": COLOR[i["group"]]} for i in issues]
edges = [{"s": a, "t": b, "w": c} for (a, b), c in pairs.items() if c >= MIN_EDGE or (FOCUS in (a, b) and c >= 5)]
connected = sum(1 for n in notes if n["issues"])
recent = "".join(f"<li>{esc(n['ko'][:42])}</li>" for n in docs[:5])
legend = "".join(f'<span><i style="background:{c}"></i>{esc(g)}</span>' for g, c in COLOR.items())

import math


def layout(nodes, edges, W=1000, H=780):
    seed = [11]

    def rnd():
        seed[0] = (seed[0] * 16807) % 2147483647
        return seed[0] / 2147483647
    G = list(dict.fromkeys(n["g"] for n in nodes))
    P = {}
    for n in nodes:
        a = 2 * math.pi * G.index(n["g"]) / len(G) - math.pi / 2 + (rnd() - .5) * 1.0
        d = 150 + rnd() * 170
        P[n["id"]] = {"x": W / 2 + math.cos(a) * d * 1.15, "y": H / 2 + math.sin(a) * d * 0.85, "vx": 0.0, "vy": 0.0,
                      "r": 7 + math.sqrt(n["n"]) * 1.75}
    ids = [n["id"] for n in nodes]
    for it in range(1400):
        al = 1 - it / 1400
        for a in range(len(ids)):
            p = P[ids[a]]
            for b in range(a + 1, len(ids)):
                q = P[ids[b]]
                dx, dy = q["x"] - p["x"], q["y"] - p["y"]
                d = math.hypot(dx, dy) or 1
                mn = p["r"] + q["r"] + 92
                f = ((mn - d) * 0.45 if d < mn else 0) + 16000 / (d * d)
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
            n["x"] = max(86, min(W - 86, n["x"])); n["y"] = max(30, min(H - 42, n["y"]))
    return P


P = layout(nodes, edges)
sv = []
for e in edges:
    if FOCUS in (e["s"], e["t"]):
        continue
    p, q = P[e["s"]], P[e["t"]]
    sv.append(f'<line x1="{p["x"]:.1f}" y1="{p["y"]:.1f}" x2="{q["x"]:.1f}" y2="{q["y"]:.1f}" stroke="#cfd6e0" stroke-width="{min(9, 0.8 + e["w"] * 0.2):.1f}" stroke-linecap="round"/>')
hot = [e for e in edges if FOCUS in (e["s"], e["t"])]
for e in hot:
    p, q = P[e["s"]], P[e["t"]]
    sv.append(f'<line x1="{p["x"]:.1f}" y1="{p["y"]:.1f}" x2="{q["x"]:.1f}" y2="{q["y"]:.1f}" stroke="#f0b429" stroke-width="{min(9, 1.2 + e["w"] * 0.3):.1f}" stroke-linecap="round"/>')
for n in nodes:
    p = P[n["id"]]
    h = n["id"] == FOCUS
    if h:
        sv.append(f'<circle cx="{p["x"]:.1f}" cy="{p["y"]:.1f}" r="{p["r"] + 6:.1f}" fill="none" stroke="#f0b429" stroke-width="3"/>')
    sv.append(f'<circle cx="{p["x"]:.1f}" cy="{p["y"]:.1f}" r="{p["r"]:.1f}" fill="{n["c"]}" fill-opacity=".92" stroke="#fff" stroke-width="2"/>')
    sv.append(f'<text x="{p["x"]:.1f}" y="{p["y"] + p["r"] + 14:.1f}" text-anchor="middle" font-size="{13.5 if h else 12}" font-weight="{800 if h else 600}" fill="#1f2937" paint-order="stroke" stroke="#fff" stroke-width="3.5">{esc(n["id"])}</text>')
for e in hot:
    p, q = P[e["s"]], P[e["t"]]
    f0, o = (p, q) if e["s"] == FOCUS else (q, p)
    x, y = f0["x"] + (o["x"] - f0["x"]) * 0.4, f0["y"] + (o["y"] - f0["y"]) * 0.4
    sv.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="#fff" stroke="#f0b429" stroke-width="1.5"/><text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" fill="#7a5200">{e["w"]}</text>')
svg_body = "".join(sv)
map_html = f"""<main class="wrap"><div class="crumb">위키 › 이슈 지도</div>
<div class="maphead"><h2 style="font-size:24px;font-weight:800;letter-spacing:-.03em">이슈 지도</h2>
<span style="color:var(--ink2);font-size:15px">이슈 {len(issues)}개 · 문서 {connected:,}건 연결 · 선이 굵을수록 두 이슈를 함께 다룬 문서가 많음</span></div>
<div class="mapwrap"><div class="map"><svg id="g" viewBox="0 0 1000 780" xmlns="http://www.w3.org/2000/svg">{svg_body}</svg>
<div class="legend">{legend}<span>원이 클수록 문서가 많음 · 숫자는 함께 다룬 문서 수</span></div></div>
<aside class="side"><div class="card hl"><h4>선택한 이슈</h4><div style="font-size:20px;font-weight:800;letter-spacing:-.02em">{esc(FOCUS)}</div>
<p style="margin-top:4px">문서 {cnt[FOCUS]}건</p><a class="link">이슈 쪽 열기 →</a></div>
<div class="card"><h4>연결된 이슈와 그 정도</h4>{lk_html}</div>
<div class="card"><h4>최근 문서</h4><ul class="toc plain">{recent}</ul></div></aside></div></main>
"""
(OUT / "issue_map.html").write_text(page("이슈 지도 — 위키", map_html), encoding="utf-8")
(OUT / "_map_only.html").write_text("<!doctype html><meta charset=utf-8><body style=\"margin:0;font-family:'Noto Sans KR','Malgun Gothic',sans-serif\"><svg viewBox=\"0 0 1000 780\" width=\"1000\" height=\"780\" xmlns=\"http://www.w3.org/2000/svg\">" + svg_body + "</svg>", encoding="utf-8")

# ---------- 이슈 쪽 ----------
S = lambda t: f'<span class="s">{esc(t)}</span>'  # noqa: E731
trend = f"""
<h3>지금</h3>
<p>미국에서 데이터센터 증설이 전력·인허가·주민 반대에 막히기 시작. 지역 반대로 취소된 투자가 2026년에만 2,600억 달러{S('ITIF 10.18.')}, 거주지 안 신설 반대 여론은 1년 새 42%에서 75%로 상승{S('한국은행 10.28.')}</p>
<p>중간선거 뒤 건설 일시중단 등 규제론 확산{S('Brookings 11.4.')}{S('일본총합연구소 11.11.')}, 텍사스주는 종합 감사와 신규 인허가 절차 중단{S('JETRO 11.20.')}</p>
<h3>흐름</h3>
<p>8~9월 — 투자 급증과 자금 구조에 대한 경고가 먼저 등장. 엔비디아·오픈AI를 둘러싼 순환금융{S('국제금융센터 8.26.')}, 미 빅테크 5개사 자본지출 2025년 4,115억 달러(+72.1%){S('한국은행 9.10.')}</p>
<p>10월 — 병목이 반도체에서 전력설비·입지로 이동. 변압기 납기 160주 초과{S('일본산업기계공업회 10.26.')}</p>
<p>11월 — 전력설비 220종의 공급망 취약성 평가{S('RAND 11.17.')}, 2025~32년 미국 구축비 약 10.3조 달러 추계{S('Brookings 11.17.')}</p>
<h3>위험 신호</h3>
<p>자금 구조: 데이터센터 수명은 15~20년인데 GPU는 4~6년이라 부채 만기와 어긋나고, 순환금융은 닷컴버블 때의 벤더금융과 유사{S('한국은행 10.28.')} 4대 하이퍼스케일러의 장부 밖 부채 2.4조 달러{S('Brookings 11.17.')}</p>
<p>투자 조정: AI 투자 수익성 우려로 빅테크 투자가 줄면 반도체 경기가 꺾이는 시나리오{S('한국은행 8.29.')}, 규제가 확정될 때까지 투자를 미룰 가능성{S('일본총합연구소 11.13.')}</p>
<p>엇갈리는 견해: 전기요금 상승의 주원인은 데이터센터가 아니라 연료비·용량시장·송배전 투자라는 반론{S('ITIF 11.18.')}</p>
<h3>한국</h3>
<p>AI 데이터센터 특별법 하위법령 입법예고, 비수도권 50MW 이하는 전력계통영향평가 면제{S('과학기술정보통신부 11.20.')} 민간 18.4GW 구축 계획과 2027년 예산안 0.5조 원{S('국회예산정책처 10.31.')}</p>
<div class="basisline">수집 문서 {len(docs)}건(해외 {sum(1 for n in docs if '한국' not in (n['country'] or '한국'))}건)의 요약에서 정리 · 줄마다 근거 문서 표시 · 2026-11-22 기준</div>"""
mon = collections.Counter(n["date"][:7] for n in docs)
months = sorted(mon)[-5:]
mmx = max(mon[m] for m in months)
mon_html = "".join(f'<div><b>{mon[m]}</b><i style="height:{max(4, round(mon[m] / mmx * 52))}px"></i>{int(m[5:7])}월</div>' for m in months)
rows = "".join(f"""<div class="trow"><div class="d">{int(n['date'][5:7])}.{int(n['date'][8:10])}.</div><div><div class="t">{esc(n['ko'])}</div>
<div class="m">{esc(n['pub'])} · {esc(n['country'])}</div></div></div>""" for n in docs[:5])
pubs = collections.Counter(n["pub"] for n in docs)
issue_html = f"""<main class="wrap"><div class="crumb">위키 › 이슈 › {esc(FOCUS)}</div>
<div class="tgrid"><div class="tmain"><span class="gchip" style="background:{COLOR[grp[FOCUS]]}">{esc(grp[FOCUS])}</span>
<h1 class="at" style="margin-bottom:0">{esc(FOCUS)}</h1>
<p class="def">AI 연산 수요에 따른 데이터센터 증설과 그에 따른 전력·입지·자금 문제</p>
<div class="stat"><span><b>{len(docs)}건</b>문서</span><span><b>{len(pubs)}곳</b>발행기관</span><span><b>{min(n['date'] for n in docs)[:7].replace('-', '.')}~</b>수집 기간</span></div>
<h2 class="h sm2" style="margin-top:0">트렌드</h2>
<div class="tr">{trend}</div>
<h2 class="h sm2">문서 {len(docs)}건 <span class="srctag">최신순</span></h2>
{rows}
<div class="more-row" style="margin:0 -38px -34px;border-radius:0 0 16px 16px;padding-left:38px">나머지 {len(docs) - 5}건 더 보기 ▾</div></div>
<aside class="side">
<div class="card"><h4>연결된 이슈와 그 정도</h4>{lk_html}<p style="font-size:12.5px;color:var(--ink3);margin:8px 0 0">숫자는 두 이슈를 함께 다룬 문서 수</p></div>
<div class="card"><h4>월별 문서 수</h4><div class="mon">{mon_html}</div></div>
<div class="card"><h4>많이 낸 기관</h4><div class="kws" style="margin-top:0">{''.join(f'<span>{esc(k)} {v}</span>' for k, v in pubs.most_common(6))}</div></div>
<div class="card"><a class="btn wide">이슈 지도에서 보기</a></div></aside></div></main>"""
(OUT / "issue_page.html").write_text(page(FOCUS + " — 이슈", issue_html), encoding="utf-8")
print("지도:", len(nodes), "점", len(edges), "선 | 이슈 쪽 문서", len(docs), "| 연결:", linked[:5], "| 월별:", dict(sorted(mon.items())))
