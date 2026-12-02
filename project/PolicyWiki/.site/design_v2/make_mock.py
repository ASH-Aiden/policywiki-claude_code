# 홈페이지 개편 시안(정적 HTML) 생성 — 볼트는 읽기만 하고 .site/mockup 에만 쓴다.
# 실제 자료: R=2026-11-21 브리프(정책브리프 1 + 동향워치 2) + 26_11_20 데일리브리핑(수집 42건)
import datetime
import html
import json
import pathlib
import re
import sys
import unicodedata

ROOT = pathlib.Path(r"D:/Claude/LLM 위키/산업정책/PolicyWiki")
sys.path.insert(0, str(ROOT / "scripts"))
import build_watch_xlsx as X  # noqa: E402
from common import TAXONOMY  # noqa: E402

OUT = ROOT / ".site" / "mockup"
OUT.mkdir(parents=True, exist_ok=True)
R = "2026-11-21"
DAILY = "26_11_20 데일리브리핑"
DOC_STEM = "2026-11-19_Biodata Matters for the Genesis Mission"
WD = "월화수목금토일"


def nfc(s):
    return unicodedata.normalize("NFC", s)


def esc(s):
    return html.escape(str(s), quote=False)


def fm_of(text):
    m = re.search(r"^---\n(.*?)\n---\n?", text, re.S)
    d = {}
    if m:
        for ln in m.group(1).splitlines():
            mm = re.match(r'^(\w+):\s*"?(.*?)"?\s*$', ln)
            if mm:
                d[mm.group(1)] = mm.group(2).replace('\\"', '"')
    return d, (text[m.end():] if m else text)


def inline(s):
    s = esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a class="ex" href="\2">\1</a>', s)
    return s


def gaejo(lines):
    out, table = [], []

    def flush_table():
        if not table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table
                if not re.match(r"^\|[\s:\-|]+\|$", r.strip())]
        h = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
        b = "".join("<tr>" + "".join(f"<td>{inline(c).replace(' / ', '<br>')}</td>" for c in r) + "</tr>" for r in rows[1:])
        out.append(f'<table class="tb"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>')
        table.clear()

    for ln in lines:
        if ln.strip().startswith("|"):
            table.append(ln)
            continue
        flush_table()
        if not ln.strip() or ln.startswith("> "):
            continue
        m = re.match(r"^( {0,3})([□■ㅇ\-\*∙])\s+(.*)$", ln)
        if m and m.group(2) != "∙":
            lv = {"□": 1, "■": 1, "ㅇ": 2, "-": 3, "*": 4}[m.group(2)]
            body = inline(m.group(3))
            body = re.sub(r"^(\([^)]{1,24}\))", r'<b class="lb">\1</b>', body)
            out.append(f'<p class="l{lv}">{body}</p>')
        elif ln.startswith("<표"):
            out.append(f'<p class="cap">{inline(ln.strip())}</p>')
        elif ln.startswith("출처:"):
            out.append(f'<p class="srcnote">{inline(ln.strip())}</p>')
        elif m:
            out.append(f'<p class="ref">{inline(m.group(3))}</p>')
        else:
            out.append(f'<p class="l0">{inline(ln.strip())}</p>')
    flush_table()
    return "\n".join(out)


def sections(body):
    secs, cur = [], None
    for ln in body.splitlines():
        if ln.startswith("## "):
            cur = {"h": ln[3:].strip(), "lines": []}
            secs.append(cur)
        elif cur is not None:
            cur["lines"].append(ln)
    return secs


def parse_brief(path):
    fm, body = fm_of(path.read_text(encoding="utf-8"))
    title = fm.get("title", "")
    if not title:
        m = re.search(r"^# .*?—\s*(.+)$", body, re.M)
        title = m.group(1).strip() if m else path.stem
    return {"title": title, "src": fm.get("source_line", ""), "secs": sections(body)}


def parse_watch(path):
    _, body = fm_of(path.read_text(encoding="utf-8"))
    items, group, cur = [], "", None
    for ln in body.splitlines():
        if ln.startswith("# "):
            t = ln[2:].strip()
            if "동향워치" in t and "—" in t:
                continue
            group = t
            continue
        if ln.startswith("## "):
            h = ln[3:].strip()
            m = re.match(r"^(\d{2})\s+(.*?)\s*\(([^()]*)\)\s*$", h)
            if m:
                cur = {"no": m.group(1), "title": m.group(2), "org": m.group(3), "group": group, "lines": []}
                items.append(cur)
            else:
                cur = {"no": "", "title": h, "org": "", "group": "", "lines": []}
                if "참고문헌" not in h:
                    items.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(ln)
    return [i for i in items if i["no"]]


def first_l1(lines):
    for ln in lines:
        m = re.match(r"^[□■]\s+(.*)$", ln)
        if m:
            return re.sub(r"\*+$", "", m.group(1)).replace("*", "")
    return ""


def parse_daily(path):
    _, body = fm_of(path.read_text(encoding="utf-8"))
    m = re.search(r"## 오늘의 종합\n(.*?)\n\*\*수집 (\d+)건\*\*", body, re.S)
    digest, total = m.group(1).strip(), int(m.group(2))
    groups, cur = [], None
    for ln in body.splitlines():
        mh = re.match(r"^### (.+?)\s*(⭐)?\s*\((\d+)건\)", ln)
        if mh:
            cur = {"ind": mh.group(1).strip(), "star": bool(mh.group(2)), "n": int(mh.group(3)), "items": []}
            groups.append(cur)
            continue
        mi = re.match(r"^- \[\[(.+?)\]\]", ln)
        if mi and cur is not None:
            cur["items"].append(mi.group(1).split("|")[0])
    return digest, total, groups


NOTES = {nfc(p.stem): p for p in (ROOT / "20_Notes").glob("*.md")}


def note_of(stem):
    stem = nfc(stem)
    p = NOTES.get(stem)
    if p is None:
        c = [v for k, v in NOTES.items() if k.startswith(stem[:55]) or stem.startswith(k[:55])]
        if not c:
            return None
        p = c[0]
    n = X.parse_note(p)
    f = X.fields_of(n)
    f.update(one=X.one_line(n["body"]), ind=n["industry"], stem=n["stem"], body=n["body"], pages=n["pages"])
    return f


def mmdd(d):
    return f"{int(d[5:7])}.{int(d[8:10])}." if len(d) >= 10 else d


def vol_of(f):
    try:
        pg = int(str(f.get("pages") or 0))
    except ValueError:
        pg = 0
    return f"{pg}쪽" if pg >= 2 else "웹 본문"


def kdate(d):
    dt = datetime.date.fromisoformat(d)
    return f"{dt.year}년 {dt.month}월 {dt.day}일 {WD[dt.weekday()]}요일"


# ---------- 자료 읽기 ----------
log = json.loads((ROOT / "99_Logs" / "kiat_brief_log.json").read_text(encoding="utf-8"))
log = log if isinstance(log, list) else log.get("runs", [])
ok = sorted([e for e in log if e.get("status") == "ok"], key=lambda e: e["date"], reverse=True)


def manuscripts(e):
    ms = [ROOT / m for m in e.get("manuscripts", [])]
    if not ms:
        ms = sorted((ROOT / "40_Reports" / "KIAT브리프").glob(f"{e['date']}_*.md"))
    b = next((m for m in ms if "정책브리프" in m.name), None)
    w = next((m for m in ms if "동향워치" in m.name), None)
    return b, w


entry = next(e for e in ok if e["date"] == R)
bpath, wpath = manuscripts(entry)
brief = parse_brief(bpath)
watch = parse_watch(wpath)
digest, total, groups = parse_daily(ROOT / "40_Reports" / "데일리브리핑" / f"{DAILY}.md")
daily_date = "20" + DAILY[:8].replace("_", "-")

used = {}
for e in ok:
    for s in [e.get("brief_note", "")] + list(e.get("watch_notes", [])):
        if s:
            used[nfc(s)[:50]] = e["date"]


def used_in(stem):
    return used.get(nfc(stem)[:50], "")


past = []
for e in ok:
    if e["date"] >= R:
        continue
    b, w = manuscripts(e)
    if not b:
        continue
    past.append({"date": e["date"], "brief": parse_brief(b)["title"], "watch": [i["title"] for i in parse_watch(w)] if w else []})
past = past[:5]

ind_total, ind_week = {}, {}
since = (datetime.date.fromisoformat(R) - datetime.timedelta(days=6)).isoformat()
for p in NOTES.values():
    head = p.read_text(encoding="utf-8", errors="replace")[:1500]
    mi = re.search(r"industries:\n\s+- (.+)", head)
    ma = re.search(r"^added:\s*(\S+)", head, re.M)
    if not mi:
        continue
    k = mi.group(1).strip().strip('"')
    ind_total[k] = ind_total.get(k, 0) + 1
    if ma and ma.group(1) >= since:
        ind_week[k] = ind_week.get(k, 0) + 1
inds = [k for k in TAXONOMY["industries"].keys() if k in ind_total]

sr, ck = entry.get("source_read", {}), entry.get("check", {})
m = re.search(r"(\d+)쪽", sr.get("brief", ""))
bp = m.group(1) if m else ""
m = re.search(r"대조 (\d+)개 중 (\d+)개", ck.get("brief", ""))
bc = (m.group(2), m.group(1)) if m else ("", "")
basis = (f"원문 {bp}쪽 전체를 읽고 작성" if "전체" in sr.get("brief", "") else "원문 일부를 읽고 작성") + (f" · 수치 {bc[1]}개 원문 대조 일치" if bc[0] and bc[0] == bc[1] else "")
hwpx_name = pathlib.PurePosixPath(entry.get("out", "")).name

# ---------- 공통 틀 ----------
CSS = (pathlib.Path(__file__).parent / "mock.css").read_text(encoding="utf-8")


def page(title, active, body):
    tabs = [("오늘", "home"), ("브리프", "brief"), ("수집 문서", "docs"), ("산업별", "ind"), ("주간브리핑", "week")]
    t = "".join(f'<a class="{"on" if k == active else ""}">{esc(n)}</a>' for n, k in tabs)
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head><body>
<header class="top"><div class="wrap">
<div class="brand">PolicyWiki<span>산업정책</span></div>
<nav class="tabs">{t}</nav>
<div class="search"><div class="box">제목·기관·키워드 검색</div><div class="ai">AI 검색</div></div>
</div></header>
{body}
<footer class="foot"><div class="wrap"><span>마지막 갱신 {R} 03:52</span><span>전체 문서 {sum(ind_total.values()):,}건</span><span>화면 밝기 전환</span></div></footer>
</body></html>"""


# ---------- 1) 홈 ----------
summ = [ln for ln in next(s for s in brief["secs"] if s["h"].startswith("요약"))["lines"] if re.match(r"^[□■]\s", ln)]
summ_html = "".join(f"<li>{inline(re.sub(r'^[□■]\s+', '', ln))}</li>" for ln in summ)
wcards = ""
for i in watch[:2]:
    subs = [re.sub(r"^ ㅇ\s+", "", ln) for ln in i["lines"] if re.match(r"^ ㅇ\s", ln)][:2]
    subs_html = "".join("<li>" + re.sub(r"^(\([^)]{1,24}\))", r"<b>\1</b>", inline(s)) + "</li>" for s in subs)
    wcards += f"""<article class="w"><div class="k">동향워치 {esc(i['no'])} <span>{esc(i['group'])}</span></div>
<h2>{esc(i['title'])}</h2><div class="org">{esc(i['org'])}</div>
<p>{inline(first_l1(i['lines']))}</p><ul>{subs_html}</ul><div class="more">읽기 →</div></article>"""

mx = max(g["n"] for g in groups)
bars = "".join(f'<div class="bar"><span>{esc(g["ind"])}</span><i style="width:{max(6, round(g["n"] / mx * 100))}%"></i><b>{g["n"]}</b></div>' for g in sorted(groups, key=lambda g: -g["n"]))


def doc_row(stem):
    f = note_of(stem)
    if not f:
        return f'<div class="doc"><div><div class="t">{esc(stem)}</div></div></div>'
    u = used_in(f["stem"])
    badge = f'<span class="badge">{mmdd(u)} 브리프에 수록</span>' if u else ""
    meta = " · ".join(x for x in [f["pub"], f["country"], f"{mmdd(f['date'])} 발행", vol_of(f)] if x)
    return f"""<div class="doc"><div><div class="t">{esc(f['ko'])}{badge}</div>
<div class="m">{esc(meta)}</div><p class="s">{esc(f['one'])}</p></div>
<div class="a"><a>요약</a><a>원문 ↗</a></div></div>"""


glist = ""
OPEN = 2
for gi, g in enumerate(groups):
    if gi < OPEN:
        show = g["items"][:5]
        rows = "".join(doc_row(s) for s in show)
        more = f'<div class="more-row">{g["ind"]} 문서 {g["n"] - len(show)}건 더 보기 ▾</div>' if g["n"] > len(show) else ""
        glist += f'<section class="group"><h3>{esc(g["ind"])} <span>{g["n"]}건</span></h3>{rows}{more}</section>'
rest = "".join(f'<div class="fold"><b>{esc(g["ind"])}</b> <span>{g["n"]}건</span><i>▸</i></div>' for g in groups[OPEN:])
glist += f'<div class="folds">{rest}</div>'

prow = "".join(f"""<div class="prow"><div class="d">{mmdd(p['date'])} ({WD[datetime.date.fromisoformat(p['date']).weekday()]})</div>
<div class="p">{esc(p['brief'])}</div><div class="w2">{'<br>'.join(esc(w) for w in p['watch'])}</div></div>""" for p in past)
tiles = "".join(f'<div class="ind"><div class="n">{esc(k)}</div><div class="c">{ind_total[k]}건' + (f' · <b>이번 주 +{ind_week[k]}</b>' if ind_week.get(k) else "") + "</div></div>" for k in inds)

home = f"""
<section class="hero"><div class="wrap">
<div class="hero-head"><h1>오늘의 브리프</h1><span class="hero-date">{kdate(R)}</span><span class="sp"></span>
<a class="btn-ghost">한글 파일 받기 (.hwpx)</a><a class="btn-ghost">지난 브리프</a></div>
<div class="hero-grid">
<article class="pb"><span class="chip">정책브리프</span>
<h2>{esc(brief['title'])}</h2><p class="src">{esc(brief['src'])}</p>
<ul>{summ_html}</ul>
<div class="pbtoc"><span>차례</span><ol>{''.join(f"<li><b>{mm.group(1)}</b>{esc(mm.group(2))}</li>" for mm in (re.match(r"^(\d{2})\s+(.*)$", s["h"]) for s in brief["secs"]) if mm)}</ol></div>
<div class="pbfoot"><a class="btn">전문 읽기 →</a><span class="basis">{esc(basis)}</span></div></article>
<div class="watch">{wcards}</div>
</div></div></section>

<main class="wrap">
<section class="sec"><div class="sec-head"><h2>수집 문서</h2><span class="cnt">{int(daily_date[5:7])}월 {int(daily_date[8:10])}일 도착 {total}건</span><span class="sp"></span><a class="link">날짜별로 보기 →</a></div>
<div class="digest"><div class="txt"><h3>한눈에 보기</h3><p>{inline(digest)}</p></div>
<div class="bars"><h3>산업별 건수</h3>{bars}</div></div>
{glist}
</section>

<section class="sec"><div class="sec-head"><h2>지난 브리프</h2><span class="sp"></span><a class="link">전체 보기 →</a></div>
<div class="past"><div class="prow ph"><div>날짜</div><div>정책브리프</div><div>동향워치</div></div>{prow}</div></section>

<section class="sec"><div class="sec-head"><h2>산업별</h2><span class="cnt">산업을 누르면 흐름 정리와 문서 목록으로 이동</span></div>
<div class="inds">{tiles}</div></section>
</main>
"""
(OUT / "home.html").write_text(page("오늘의 브리프 — PolicyWiki", "home", home), encoding="utf-8")

# ---------- 2) 브리프 전문 ----------
toc, art = "", ""
for s in brief["secs"]:
    h = s["h"]
    if h.startswith("요약"):
        art += f'<div class="sumbox"><h3>요약</h3><div class="g">{gaejo(s["lines"])}</div></div>'
        continue
    m = re.match(r"^(\d{2})\s+(.*)$", h)
    if m:
        toc += f'<li><span>{m.group(1)}</span>{esc(m.group(2))}</li>'
        art += f'<h2 class="h"><span class="no">{m.group(1)}</span>{esc(m.group(2))}</h2><div class="g">{gaejo(s["lines"])}</div>'
    elif h.startswith("붙임"):
        toc += f'<li><span>붙임</span>{esc(h[2:].strip())}</li>'
        art += f'<h2 class="h"><span class="no alt">붙임</span>{esc(h[2:].strip())}</h2><div class="g">{gaejo(s["lines"])}</div>'
    elif "참고문헌" in h:
        art += f'<h2 class="h sm">참고문헌</h2><div class="g">{gaejo(s["lines"])}</div>'
wlinks = "".join(f'<li><span>{esc(i["no"])}</span>{esc(i["title"])}</li>' for i in watch[:2])
sel = entry.get("selection", {})
brief_html = f"""
<main class="wrap"><div class="crumb">브리프 › {kdate(R)}</div>
<div class="article"><article>
<span class="chip">정책브리프</span>
<h1 class="at">{esc(brief['title'])}</h1>
<div class="srcbox">{esc(brief['src'])}</div>
{art}
</article>
<aside class="side">
<div class="card"><a class="btn wide">한글 파일 받기 (.hwpx)</a><div class="fname">{esc(hwpx_name)}</div></div>
<div class="card"><h4>이 브리프의 차례</h4><ul class="toc">{toc}</ul></div>
<div class="card"><h4>같은 날 동향워치</h4><ul class="toc">{wlinks}</ul></div>
<div class="card"><h4>작성 근거</h4><dl class="kv">
<dt>원문 열람</dt><dd>{esc(re.sub(r"\s*\(.*?\)\s*$", "", sr.get('brief', '')))}</dd>
<dt>수치 대조</dt><dd>{esc(ck.get('brief', ''))}</dd>
<dt>선정 사유</dt><dd>{esc(sel.get('brief', ''))}</dd></dl></div>
</aside></div></main>
"""
(OUT / "brief.html").write_text(page(brief["title"] + " — 브리프", "brief", brief_html), encoding="utf-8")

# ---------- 3) 문서 요약 ----------
f = note_of(DOC_STEM)
secs = {s["h"]: s["lines"] for s in sections(f["body"])}
one = " ".join(x.strip() for x in secs.get("한줄요약", []) if x.strip())
kwl = []
for ln in secs.get("키워드", []):
    if ln.strip().startswith(("---", ">")):
        break
    kwl.append(ln)
kws = [k.strip() for k in re.split(r"[,，]", " ".join(kwl)) if k.strip()]
u = used_in(f["stem"])
try:  # 원문 열람 범위는 읽기 도구 기록 그대로(지어내지 않는다)
    import build_watch_md as M
    import read_source as RS
    readcell = M.read_cell(X.parse_note(NOTES[nfc(f["stem"])]), RS.read_log())
except Exception as ex:  # noqa: BLE001
    readcell = f"(기록 조회 실패: {ex})"
print("문서 원문 열람:", readcell)
doc_html = f"""
<main class="wrap"><div class="crumb">수집 문서 › {int(daily_date[5:7])}월 {int(daily_date[8:10])}일 › {esc(f['ind'])}</div>
<div class="article"><article>
<span class="chip soft">{esc(f['ind'])}</span>
<h1 class="at">{esc(f['ko'])}</h1>
<div class="orig">{esc(f['orig'])}</div>
<div class="sumbox"><h3>한줄요약</h3><p class="one">{inline(one)}</p></div>
<h2 class="h sm2">핵심 내용 <span class="srctag">원문 요약</span></h2><div class="g">{gaejo(secs.get('핵심내용', []))}</div>
<div class="aibox"><h2 class="h sm2">정책적 시사점 <span class="aitag">AI 해석 · 원문에 없는 내용이 섞여 있음</span></h2><div class="g">{gaejo(secs.get('정책적 시사점', []))}</div></div>
<div class="kws">{''.join(f'<span>{esc(k)}</span>' for k in kws)}</div>
</article>
<aside class="side">
<div class="card"><a class="btn wide">원문 보기 ↗</a><div class="fname">{esc(f['url'][:60])}</div></div>
<div class="card"><h4>문서 정보</h4><dl class="kv">
<dt>발행기관</dt><dd>{esc(f['pub'])}</dd><dt>대상 국가</dt><dd>{esc(f['country'])}</dd>
<dt>발행일</dt><dd>{esc(f['date'])}</dd><dt>분량</dt><dd>{esc(vol_of(f))}</dd>
<dt>유형</dt><dd>{esc(f['kind'])}</dd><dt>원문 열람</dt><dd>{esc(readcell)}</dd></dl></div>
{f'<div class="card hl"><h4>브리프에 수록</h4><p>{mmdd(u)} 동향워치에 실린 자료입니다.</p><a class="link">그날 브리프 보기 →</a></div>' if u else ''}
<div class="card"><h4>같은 산업의 최근 문서</h4><ul class="toc plain"><li>AI 시대의 경쟁: 마이크로데이터 초기 증거</li><li>AI 에너지 준비도: AI 야심과 전력 체계의 정렬</li><li>AI 과세의 대안적 접근법</li></ul></div>
</aside></div></main>
"""
(OUT / "doc.html").write_text(page(f["ko"] + " — 수집 문서", "docs", doc_html), encoding="utf-8")
print("home/brief/doc 생성:", OUT)
print("브리프:", brief["title"], "| 동향워치:", [i["title"] for i in watch], "| 수집", total, "건 | 근거:", basis)
print("지난 브리프:", [(p["date"], p["brief"][:20]) for p in past])
