"""
site_pages.py - 웹사이트 전용 쪽을 만든다: 오늘(홈) · 브리프 · 수집 문서 · 위키(이슈 지도·이슈 쪽) (LLM 토큰 0)

2026-11-22 사용자 지시("홈페이지 전면 수정 … 브리프를 작성하는걸 오늘의 브리프라고 놓고 나머지 수집한건 아래로", "지금껀 너무 난잡",
시안 2판에 "그대로 하는데 '특수 상황:' 이 말은 빼")로 신설. 겉모양은 간행물·신문 지면 방식(.site/design_v2/mock2.css — 흰 바탕,
먹색 글자, 괘선, 명조 제목, □·ㅇ·-·* 개조식. 카드·둥근 모서리·그림자·알약 표지·색 단추를 쓰지 않는다).

- 볼트는 읽기만 한다. publish_site.py 가 볼트를 .site/src 로 옮긴 뒤 이 모듈의 build() 를 불러 사이트 전용 md(안에 HTML)를 더한다.
- 독자에게 보이는 화면에는 운영 용어(MOC·정밀요약·auto_rough)와 작성 메모를 드러내지 않는다.
- 쪽 구성:
    index.md                오늘 — 오늘의 브리프(정책브리프 1 + 동향워치 2) → 수집 문서(오늘의 종합 + 산업별) → 지난 브리프 → 이슈 색인
    brief/index.md          지난 브리프 전체
    brief/{R}.md            그날 브리프 전문(정책브리프 + 동향워치) + 받기(한글 파일·PDF) + 작성 근거
    brief/{R}-검증.md       그날 문장별 검증표(있을 때)
    docs/index.md           수집 문서 — 날짜별 목록과 산업별 들머리
    docs/{yy_mm_dd}.md      그날 수집 문서(오늘의 종합 + 산업별 묶음)
    wiki/index.md           이슈 지도(연결 정도) + 이슈 색인
    wiki/{이슈}.md          이슈 쪽 — 트렌드(config/issue_trends 에 글이 있을 때) + 문서 목록 + 연결된 이슈
"""
import collections
import datetime
import html
import json
import math
import os
import pathlib
import re
import unicodedata
import urllib.parse

import site_issues as SI
from common import TAXONOMY, vault

WD = "월화수목금토일"
# 홈 묶음의 이름(2026-11-22 밤 사용자 지시: '오늘의 브리프' → '오늘의 글로벌 산업기술정책 동향', 주 1회 국내 묶음은 '주간 국내 산업기술정책 동향')
TODAY_NAME = "오늘의 글로벌 산업기술정책 동향"
DOMESTIC_NAME = "주간 국내 산업기술정책 동향"
RED, INK = "#9b1c1c", "#141414"


def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=False)


def att(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def rel(cur: str, target: str) -> str:
    """cur(지금 쪽의 src 상대경로)에서 target(사이트 안 경로)으로 가는 상대 주소 — 한글·공백은 퍼센트 인코딩"""
    r = os.path.relpath(target, str(pathlib.PurePosixPath(cur).parent)).replace("\\", "/")
    return "/".join(urllib.parse.quote(seg) for seg in r.split("/"))


def page_of(md_rel: str) -> str:
    return re.sub(r"\.md$", ".html", md_rel)


def inline(s):
    s = esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", lambda m: pathlib.PurePosixPath(m.group(1)).name, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a class="ex" href="\2">\1</a>', s)
    s = re.sub(r"(?<![\"=>])(https?://[^\s<)]+)", r'<a class="ex" href="\1">\1</a>', s)
    return s


def gaejo(lines):
    """개조식 4단(□/ㅇ/-/*)·표·출처 줄을 지면 모양 HTML 로"""
    out, table = [], []

    def flush_table():
        if not table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table
                if not re.match(r"^\|[\s:\-|]+\|$", r.strip())]
        if rows:
            h = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
            b = "".join("<tr>" + "".join(f"<td>{inline(c).replace(' / ', '<br>')}</td>" for c in r) + "</tr>" for r in rows[1:])
            out.append(f'<table class="tb"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>')
        table.clear()

    for ln in lines:
        if ln.strip().startswith("|"):
            table.append(ln)
            continue
        flush_table()
        if not ln.strip() or ln.startswith(">"):
            continue
        m = re.match(r"^( {0,3})([□■ㅇ\-\*∙])\s+(.*)$", ln)
        if m and m.group(2) != "∙":
            lv = {"□": 1, "■": 1, "ㅇ": 2, "-": 3, "*": 4}[m.group(2)]
            body = inline(m.group(3))
            body = re.sub(r"^(\([^)]{1,24}\))", r'<b class="lb">\1</b>', body)
            out.append(f'<p class="l{lv}">{body}</p>')
        elif ln.startswith("<표"):
            out.append(f'<p class="cap">{inline(ln.strip())}</p>')
        elif ln.startswith(("출처:", "자료:")):
            out.append(f'<p class="srcnote">{inline(ln.strip())}</p>')
        elif m:
            out.append(f'<p class="ref">{inline(m.group(3))}</p>')
        else:
            out.append(f'<p class="l0">{inline(ln.strip())}</p>')
    flush_table()
    return "".join(out)


def fm_of(text):
    m = re.search(r"^---\n(.*?)\n---\n?", text, re.S)
    d = {}
    if m:
        for ln in m.group(1).splitlines():
            mm = re.match(r'^(\w+):\s*"?(.*?)"?\s*$', ln)
            if mm:
                d[mm.group(1)] = mm.group(2).replace('\\"', '"')
    return d, (text[m.end():] if m else text)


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
            cur = {"no": m.group(1), "title": m.group(2), "org": m.group(3), "group": group, "lines": []} if m else \
                  {"no": "", "title": h, "org": "", "group": "", "lines": []}
            items.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(ln)
    refs = [ln for i in items if "참고문헌" in i["title"] for ln in i["lines"] if ln.strip()]
    return [i for i in items if i["no"]], refs


def first_l1(lines):
    for ln in lines:
        m = re.match(r"^[□■]\s+(.*)$", ln)
        if m:
            return m.group(1).replace("*", "")
    return ""


def parse_daily(path):
    _, body = fm_of(path.read_text(encoding="utf-8"))
    m = re.search(r"## 오늘의 종합\n(.*?)\n?\*\*수집 (\d+)건\*\*", body, re.S)
    digest, total = (m.group(1).strip(), int(m.group(2))) if m else ("", 0)
    groups, cur = [], None
    for ln in body.splitlines():
        mh = re.match(r"^### (.+?)\s*(⭐)?\s*\((\d+)건\)", ln)
        if mh:
            cur = {"ind": mh.group(1).strip(), "n": int(mh.group(3)), "items": []}
            groups.append(cur)
            continue
        mi = re.match(r"^- \[\[(.+?)\]\]", ln)
        if mi and cur is not None:
            cur["items"].append(nfc(mi.group(1).split("|")[0]))
    return digest, total, groups


def mmdd(d):
    return f"{int(d[5:7])}.{int(d[8:10])}." if len(d or "") >= 10 else (d or "")


def kdate(d):
    dt = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(d)
    return f"{dt.year}년 {dt.month}월 {dt.day}일 {WD[dt.weekday()]}요일"


def vol_of(n):
    try:
        pg = int(str(n.get("pages") or 0))
    except ValueError:
        pg = 0
    return f"{pg}쪽" if pg >= 2 else "웹 본문"


def norm_url(u: str) -> str:
    """같은 원문인지 견주기 위한 주소 정규화(http/https·www·끝 빗금·물음표 뒤·# 뒤를 뗀다)"""
    u = re.sub(r"[#?].*$", "", (u or "").strip().lower())
    return re.sub(r"^https?://(?:www\.|wap\.|m\.)?", "", u).rstrip("/")


def model_of(entry) -> str:
    """Claude 쪽 브리프를 실제로 쓴 모델 이름(예: 'Opus 5.5') — 메일과 같은 규칙(send_brief_mail.claude_model)"""
    try:
        import send_brief_mail as SM
        return SM.claude_model(entry)
    except Exception:
        return ""


def md_page(title: str, body: str, cls: str = "") -> str:
    """사이트 전용 쪽 한 장(md 머리말 + HTML 한 덩어리). 빈 줄이 끼면 마크다운이 HTML 덩어리를 끊으므로 줄바꿈을 없앤다."""
    body = re.sub(r"\n\s*", "", body)
    return (f'---\ntitle: "{title}"\nhide:\n  - navigation\n  - toc\n---\n\n'
            f'<div class="pw {cls}">{body}</div>\n')


class Site:
    def __init__(self, src: pathlib.Path, files: dict, today: datetime.date | None = None):
        self.src, self.files, self.v = src, files, vault()
        self.today = today or datetime.date.today()
        self.issues = SI.load_issues()
        self.notes = SI.load_notes()
        self.cnt, self.pair = SI.tag(self.notes, self.issues)
        self.by_stem = {n["stem"]: n for n in self.notes}
        self.note_page = {}
        for k, actual in files.items():
            if k.startswith("20_Notes/") and k.endswith(".md"):
                self.note_page[nfc(pathlib.PurePosixPath(k).stem)] = page_of(actual)
        log = []
        try:
            log = json.loads((self.v / "99_Logs" / "kiat_brief_log.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        self.entries = sorted([e for e in log if isinstance(e, dict) and e.get("status") == "ok" and self._ms(e)[0]],
                              key=lambda e: e["date"], reverse=True)
        self.used = {}
        for e in self.entries:
            for s in [e.get("brief_note", "")] + list(e.get("watch_notes", [])):
                if s:
                    self.used[nfc(s)[:50]] = e["date"]
        # GPT 에이전트 발행분(2026-11-22 밤 사용자 지시: 오늘의 브리프를 Claude 것 → GPT 것 순서로 싣는다. 겹치는 원문은 Claude 쪽 우선)
        try:
            import gpt_brief as GB
            self.GB, self.gpt = GB, GB.issues()
        except Exception as ex:
            print(f"  ! GPT 발행분 읽기 실패(사이트는 Claude 것만): {ex}")
            self.GB, self.gpt = None, []
        # 주간 국내 산업기술정책 동향(2026-11-22 밤 사용자 지시: 홈에서는 GPT 묶음 아래, 부처별로) — 만든 호 전부(최근 것이 앞)
        self.KD, self.dom = None, []
        try:
            import kiat_domestic as KD
            self.KD = KD
            self.dom = sorted([x for x in KD.load_log() if x.get("status") == "ok" and x.get("manuscript")
                               and (self.v / x["manuscript"]).exists()], key=lambda x: x.get("period", ""), reverse=True)
        except Exception as ex:
            print(f"  ! 주간 국내 동향 기록 읽기 실패(사이트에는 싣지 않는다): {ex}")
        self.claude_src = {}                          # 정규화한 원문 주소 → (발송일 R, 사이트 안 주소) — 겹침 판정용
        for e in self.entries:
            for k, s in enumerate([e.get("brief_note", "")] + list(e.get("watch_notes", []))):
                n = self.note(s) if s else None
                if n and n.get("url"):
                    self.claude_src.setdefault(norm_url(n["url"]), (e["date"], f"brief/{e['date']}.html" + (f"#w{k:02d}" if k else "")))
        self.dailies = sorted((self.v / "40_Reports" / "데일리브리핑").glob("*데일리브리핑.md"), reverse=True)
        self.pages = {"brief": [], "docs": [], "wiki": []}       # nav 용: [(제목, md 경로)]
        self._brief_cache = {}

    # ----- 자료 -----
    def _ms(self, e):
        ms = [self.v / m for m in e.get("manuscripts", [])]
        b = next((m for m in ms if "정책브리프" in m.name and m.exists()), None)
        w = next((m for m in ms if "동향워치" in m.name and m.exists()), None)
        return b, w

    def brief_of(self, e):
        if e["date"] not in self._brief_cache:
            b, w = self._ms(e)
            items, refs = parse_watch(w) if w else ([], [])
            self._brief_cache[e["date"]] = (parse_brief(b), items, refs)
        return self._brief_cache[e["date"]]

    def note(self, stem):
        stem = nfc(stem)
        n = self.by_stem.get(stem)
        if n is None:
            n = next((v for k, v in self.by_stem.items() if k.startswith(stem[:55]) or stem.startswith(k[:55])), None)
        return n

    def write(self, rel_md: str, text: str):
        p = self.src / rel_md
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    # ----- 조각 -----
    def row(self, n, cur, clamp=True):
        """문서 한 줄: 기관·나라·날짜·분량 | 제목 + 한줄요약 | 요약·원문"""
        u = self.used.get(n["stem"][:50], "")
        mark = f'<span class="mark">{mmdd(u)} 브리프 수록</span>' if u else ""
        pg = self.note_page.get(n["stem"])
        title = f'<a href="{rel(cur, pg)}">{esc(n["ko"])}</a>' if pg else esc(n["ko"])
        acts = []
        if pg:
            acts.append(f'<a href="{rel(cur, pg)}">요약</a>')
        if n.get("url"):
            acts.append(f'<a class="ex" href="{att(n["url"])}">원문</a>')
        meta = " · ".join(x for x in (n.get("country"), mmdd(n.get("date", "")), vol_of(n)) if x)
        one = f'<p class="s">{esc(n["one"])}</p>' if n.get("one") else ""
        return (f'<div class="row"><div class="src">{esc(n["pub"])}<span>{esc(meta)}</span></div>'
                f'<div><div class="t">{title}{mark}</div>{one if clamp else one.replace("class=\"s\"", "class=\"s full\"")}</div>'
                f'<div class="act">{" · ".join(acts)}</div></div>')

    def digest_html(self, digest: str) -> str:
        """'오늘의 종합' — 새 형식(- 한 줄 한 문장, 끝에 (발행기관))은 목록으로, 예전 문단은 그대로"""
        if not digest:
            return ""
        lines = [ln[2:].strip() for ln in digest.splitlines() if ln.startswith("- ")]
        if lines:
            items = []
            for ln in lines:
                m = re.match(r"^(.*?)\s*\(([^()]{2,40})\)\s*$", ln)
                items.append(f"<li>{inline(m.group(1))} <em>({esc(m.group(2))})</em></li>" if m else f"<li>{inline(ln)}</li>")
            return "<ul>" + "".join(items) + "</ul>"
        return f'<p class="para">{inline(re.sub(r"\s+", " ", digest))}</p>'

    def idx_html(self, cur):
        """이슈 색인 — 산업별 묶음 먼저, 이어서 산업을 가로지르는 묶음(화면에 '특수 상황'이라는 말은 쓰지 않는다)"""
        by = collections.OrderedDict()
        for i in self.issues:
            by.setdefault((i["kind"], i["group"]), []).append(i)
        out = []
        for kind in ("산업", "상황"):
            blocks = ""
            for (k, g), v in by.items():
                if k != kind:
                    continue
                blocks += f'<div class="g"><h4>{esc(g)}</h4>' + "".join(
                    f'<div><a href="{rel(cur, "wiki/" + x["slug"] + ".html")}">{esc(x["name"])}</a><i></i><b>{self.cnt[x["name"]]}</b></div>' for x in v) + "</div>"
            out.append(f'<div class="idx{" idx2" if kind == "상황" else ""}">{blocks}</div>')
        return "".join(out)

    # ----- 1) 오늘(홈) -----
    def home(self):
        cur = "index.md"
        lead = ""
        if self.entries:
            e = self.entries[0]
            b, items, _refs = self.brief_of(e)
            summ = next((s["lines"] for s in b["secs"] if s["h"].startswith("요약")), [])
            points = "".join(f"<li>{inline(re.sub(r'^[□■]\s+', '', ln))}</li>" for ln in summ if re.match(r"^[□■]\s", ln))
            bp = rel(cur, f"brief/{e['date']}.html")
            links = [f'<a href="{bp}">전문 읽기</a>']
            hw = nfc(str(e.get("out", "")))
            if hw in self.files:
                links.append(f'<a href="{rel(cur, self.files[hw])}">한글 파일</a>')
            pdf = re.sub(r"\.hwpx$", ".pdf", hw)
            if pdf in self.files:
                links.append(f'<a href="{rel(cur, self.files[pdf])}">PDF</a>')
            when = "" if e["date"] == self.today.isoformat() else f'<span class="basis">{kdate(e["date"])} 발송분</span>'
            side = ""
            for i in items[:3]:
                side += (f'<article><div class="n">{esc(i["no"])}<span>{esc(i["group"])}</span></div>'
                         f'<h2 class="sf"><a href="{bp}#w{esc(i["no"])}">{esc(i["title"])}</a></h2><div class="org">{esc(i["org"])}</div>'
                         f'<p class="d">{inline(first_l1(i["lines"]))}</p><a class="go" href="{bp}#w{esc(i["no"])}">읽기</a></article>')
            cm = model_of(e)                       # 실제로 쓴 모델(기록에서) — 사용자 지시 "오늘의 브리프(Claude-실제 사용한 모델명)"
            kick = f"{TODAY_NAME}(Claude-{cm})" if cm else f"{TODAY_NAME}(Claude)"
            lead = (f'<div class="kick">{esc(kick)}</div><section class="lead"><article class="main"><div class="slug">정책브리프</div>'
                    f'<h1 class="sf"><a href="{bp}">{esc(b["title"])}</a></h1><p class="stand">{esc(b["src"])}</p><ul class="points">{points}</ul>'
                    f'<div class="links">{"".join(links)}{when}</div></article>'
                    f'<aside class="side"><div class="slug">동향워치</div>{side}</aside></section>')
        lead += self.gpt_lead(cur)                 # 둘째 묶음: 오늘의 글로벌 산업기술정책 동향(GPT-…)
        lead += self.dom_lead(cur)                 # 셋째 묶음: 주간 국내 산업기술정책 동향(Claude-…) — 그 뒤에 수집 문서가 온다
        # 수집 문서 — 문서가 있는 가장 최근 날
        docs = ""
        for p in self.dailies:
            digest, total, groups = parse_daily(p)
            if not total:
                continue
            d = "20" + p.name[:8].replace("_", "-")
            dp = rel(cur, f"docs/{p.name[:8]}.html")
            cnts = "".join(f'<div><span>{esc(g["ind"])}</span><i></i><b>{g["n"]}</b></div>' for g in sorted(groups, key=lambda g: -g["n"]))
            dg = self.digest_html(digest)
            dig = (f'<div class="dig"><div class="l"><div class="lab">오늘의 종합</div>{dg}</div>' if dg else '<div class="dig one"><div class="l"></div>') + \
                  f'<div class="r"><div class="lab">산업별 건수</div><div class="cnt">{cnts}</div></div></div>'
            glist, shown = "", 0
            for gi, g in enumerate(groups):
                k = {0: 4, 1: 3}.get(gi, 0) if total > 8 else g["n"]
                if not k:
                    continue
                rows = "".join(self.row(n, cur) for n in (self.note(s) for s in g["items"][:k]) if n)
                glist += f'<h3 class="grp">{esc(g["ind"])}<span>{g["n"]}건</span></h3>{rows}'
                shown += 1
                if g["n"] > k:
                    glist += f'<div class="cont"><a href="{dp}">{esc(g["ind"])} 나머지 {g["n"] - k}건</a></div>'
            rest = groups[shown:]
            if rest:
                glist += '<div class="cont">이어서 ' + "".join(f'<a href="{dp}">{esc(g["ind"])} {g["n"]}</a>' for g in rest) + "</div>"
            docs = (f'<section class="sec"><div class="sec-h"><h2 class="sf">수집 문서</h2><span>{int(d[5:7])}월 {int(d[8:10])}일 도착 {total}건</span>'
                    f'<a href="{rel(cur, "docs/index.html")}">날짜별 보기</a></div>{dig}{glist}</section>')
            break
        past = ""
        for e in self.entries[1:6]:
            b, items, _ = self.brief_of(e)
            dt = datetime.date.fromisoformat(e["date"])
            past += (f"<tr><td class='d'>{mmdd(e['date'])} ({WD[dt.weekday()]})</td><td class='b'><a href=\"{rel(cur, 'brief/' + e['date'] + '.html')}\">{esc(b['title'])}</a></td>"
                     f"<td class='w'>{'<br>'.join(esc(i['title']) for i in items)}</td></tr>")
        past_sec = (f'<section class="sec"><div class="sec-h"><h2 class="sf">지난 브리프</h2><a href="{rel(cur, "brief/index.html")}">전체 보기</a></div>'
                    f'<table class="past"><tr><th>날짜</th><th>정책브리프</th><th>동향워치</th></tr>{past}</table></section>') if past else ""
        tagged = sum(1 for n in self.notes if n["issues"])
        issue_sec = (f'<section class="sec"><div class="sec-h"><h2 class="sf">이슈</h2><span>이슈 {len(self.issues)}개 · 숫자는 문서 수</span>'
                     f'<a href="{rel(cur, "wiki/index.html")}">이슈 지도</a></div>{self.idx_html(cur)}</section>')
        # 검색칸은 윗줄(모든 쪽 공통, pw.js)에 하나만 둔다 — 홈에 한 줄 더 두었더니 같은 칸이 둘이라 어수선했다(2026-11-22)
        top = (f'<div class="dateline"><span>{kdate(self.today)}</span><span>수집 문서 {len(self.notes):,}건 · 이슈에 이어진 문서 {tagged:,}건</span></div>')
        self.write(cur, md_page("오늘", top + lead + docs + past_sec + issue_sec, "pw-home"))

    # ----- 주간 국내 산업기술정책 동향(2026-11-22 밤 사용자 지시 — 홈에서는 GPT 묶음 아래, 부처별로 나열) -----
    def dom_view(self, e) -> dict:
        """한 호 → 화면용 자료. 본문은 원고 md, 항목별 원문 주소·열람 범위는 기록(kiat_domestic_log.json)에서."""
        items, refs = parse_watch(self.v / e["manuscript"])
        meta = {str(i.get("no")): i for i in e.get("items", [])}
        groups = []
        for it in items:
            m = meta.get(it["no"], {})
            it["url"], it["read"], it["gpt"] = m.get("url", ""), m.get("read", ""), m.get("gpt", "")
            it["note_page"] = self.note_page.get(nfc(m.get("note", ""))) if m.get("note") else None
            if not groups or groups[-1][0] != it["group"]:
                groups.append((it["group"], []))
            groups[-1][1].append(it)
        files = {}
        for kind in ("hwpx", "pdf"):
            k = nfc(str(e.get(kind) or ""))
            if k in self.files:
                files[kind] = self.files[k]
        key = e["period"]
        try:
            label = e.get("label") or self.KD.label_of(key)
        except Exception:
            label = key
        return {"key": key, "label": label, "model": model_of(e), "items": items, "groups": groups, "refs": refs, "files": files,
                "page": f"brief/domestic-{key}.html", "entry": e}

    def dom_lead(self, cur) -> str:
        """홈의 셋째 묶음 — 주간 국내 산업기술정책 동향(Claude-모델명): 가장 최근 호, 부처별"""
        if not self.dom:
            return ""
        try:
            v = self.dom_view(self.dom[0])
        except Exception as ex:
            print(f"  ! 주간 국내 동향 묶음 실패(홈에서 뺀다): {ex}")
            return ""
        if not v["items"]:
            return ""
        dp = rel(cur, v["page"])
        cols = ""
        for g, its in v["groups"]:
            arts = ""
            for i in its:
                arts += (f'<article><div class="n">{esc(i["no"])}</div><div><h2 class="sf"><a href="{dp}#w{esc(i["no"])}">{esc(i["title"])}</a></h2>'
                         f'<div class="org">{esc(i["org"])}</div><p class="d">{inline(first_l1(i["lines"]))}</p></div></article>')
            cols += f'<div class="grp"><div class="slug">{esc(g)}</div>{arts}</div>'
        links = [f'<a href="{dp}">전문 읽기</a>']
        for kind, name in (("hwpx", "한글 파일"), ("pdf", "PDF")):
            if kind in v["files"]:
                links.append(f'<a href="{rel(cur, v["files"][kind])}">{name}</a>')
        vl = self.dom_verify_page(v["entry"])
        if vl:
            links.append(f'<a href="{rel(cur, vl)}">문장별 검증</a>')
        kick = f"{DOMESTIC_NAME}(Claude-{v['model']})" if v["model"] else f"{DOMESTIC_NAME}(Claude)"
        return (f'<div class="kick">{esc(kick)}</div><section class="dom"><div class="cols">{cols}</div>'
                f'<div class="links">{"".join(links)}<span class="basis">{esc(v["label"])} 수집분 · {len(v["items"])}건 · 부처별</span></div></section>')

    def dom_verify_page(self, e) -> str:
        """그 호의 문장별 검증표를 사이트 쪽으로. 돌려주는 값은 사이트 안 경로(.html)"""
        try:
            import build_watch_md as BW
            import kiat_source_tool as K
        except Exception:
            return ""
        evs = e.get("evidence") or []
        evs = [evs] if isinstance(evs, str) else list(evs)
        ev = [self.v / str(p) for p in evs if p]
        ev = [p for p in ev if p.is_file() and K.V_HEAD in p.read_text(encoding="utf-8")]
        if not ev:
            return ""
        try:
            lines = BW.evidence_lines(ev, {"sentences": 0, "fixed": 0, "problems": 0})
        except BaseException:
            return ""
        key = e["period"]
        cur = f"brief/domestic-{key}-검증.md"
        label = e.get("label") or key
        text = (f'---\ntitle: "주간 국내 동향 {label} 문장별 검증표"\nhide:\n  - navigation\n---\n\n# {DOMESTIC_NAME} {label} — 문장별 검증표\n\n'
                f'[전문으로 돌아가기](domestic-{key}.md)\n\n' + "\n".join(lines) + "\n")
        self.write(cur, text)
        return page_of(cur)

    def dom_pages(self) -> str:
        """호마다 전문 쪽(brief/domestic-{기간}.md)을 만들고 브리프 목록에 넣을 표의 행을 돌려준다"""
        rows = ""
        for e in self.dom:
            try:
                v = self.dom_view(e)
            except Exception as ex:
                print(f"  ! 주간 국내 동향 {e.get('period')} 쪽 실패: {ex}")
                continue
            if not v["items"]:
                continue
            key = v["key"]
            cur = f"brief/domestic-{key}.md"
            art, toc = "", ""
            for g, its in v["groups"]:
                art += f'<div class="slug wslug">{esc(g)}</div>'
                toc += f'<li class="g">{esc(g)}</li>'
                for i in its:
                    more = []
                    if i.get("url"):
                        more.append(f'<a class="u" href="{att(i["url"])}" target="_blank" rel="noopener">원문</a>')
                    if i.get("note_page"):
                        more.append(f'<a class="u" href="{rel(cur, i["note_page"])}">수집 문서 요약</a>')
                    art += (f'<h2 class="s2" id="w{esc(i["no"])}"><b>{esc(i["no"])}</b>{esc(i["title"])}</h2>'
                            f'<p class="sub">{esc(i["org"])}{(" · " + " · ".join(more)) if more else ""}</p><div class="g">{gaejo(i["lines"])}</div>')
                    toc += f'<li><span>{esc(i["no"])}</span><a href="#w{esc(i["no"])}">{esc(i["title"])}</a></li>'
            if v["refs"]:
                art += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(v["refs"])}</div>'
            get = ""
            for kind, name in (("hwpx", "한글 파일"), ("pdf", "PDF")):
                if kind in v["files"]:
                    get += f'<a class="u" href="{rel(cur, v["files"][kind])}">{name}</a>'
            who = v["model"]
            if who and e.get("verify_model") and e.get("verify_model") != e.get("model"):
                try:
                    import send_brief_mail as SM
                    who += f" (문장별 검증은 {SM.model_label(str(e['verify_model']))})"
                except Exception:
                    pass
            basis = ""
            full = sum(1 for i in e.get("items", []) if i.get("read_full", i.get("read_ok")))
            gpt_n = sum(1 for i in e.get("items", []) if i.get("gpt"))
            for k, val in (("작성", ("Claude " + who) if who else ""),
                           ("대상", f'{v["label"]} 수집분에서 고른 {len(v["items"])}건'),
                           ("원문 열람", (f'{full}건 모두 원 기관의 원문(첨부 PDF 포함)을 처음부터 끝까지 읽음' if full == len(e.get("items", []))
                                        else f'{len(e.get("items", []))}건 중 {full}건은 원 기관의 원문(첨부 PDF 포함)을 처음부터 끝까지, 나머지는 요약·서론·결론과 장별 첫 부분을 읽음')
                            if e.get("items") else ""),
                           ("GPT 선정목록", f"{gpt_n}건은 GPT 선정목록에도 있는 주제 — 그 원문 링크의 글과 PDF 를 모두 읽음" if gpt_n else "")):
                if val:
                    basis += f"<dt>{k}</dt><dd>{esc(val)}</dd>"
            vl = self.dom_verify_page(e)
            if vl:
                basis += f'<dt>문장 검증</dt><dd><a class="u" href="{rel(cur, vl)}">문장별 검증표</a></dd>'
            aside = (f'<div class="blk"><h4>받기</h4>{get}</div>' if get else "") + f'<div class="blk"><h4>차례</h4><ul class="domtoc">{toc}</ul></div>'
            if basis:
                aside += f'<div class="blk"><h4>작성 근거</h4><dl>{basis}</dl></div>'
            body = (f'<div class="crumb"><a href="{rel(cur, "brief/index.html")}">브리프</a> › 주간 국내 동향 {esc(v["label"])}</div>'
                    f'<div class="page"><article class="main"><div class="slug">{DOMESTIC_NAME}</div>'
                    f'<h1 class="title sf">{DOMESTIC_NAME} <span class="nb">{esc(v["label"])}</span></h1>'
                    f'<p class="sub">그 주에 수집한 국내 자료에서 고른 {len(v["items"])}건을 부처별로 실었습니다.</p>{art}</article>'
                    f'<aside class="aside">{aside}</aside></div>')
            self.write(cur, md_page(f"주간 국내 동향 {v['label']}", body, "pw-brief"))
            self.pages["brief"].append((f"주간 국내 동향 {v['label']}"[:60], cur))
            by = "<br>".join(f'<b>{esc(g)}</b> ' + " · ".join(esc(i["title"]) for i in its) for g, its in v["groups"])
            rows += (f"<tr><td class='d'>{esc(v['label'])}</td><td class='w'><a class='t' href=\"{rel('brief/index.md', page_of(cur))}\">{len(v['items'])}건 전문</a><br>{by}</td></tr>")
        return rows

    # ----- GPT 에이전트 발행분 -----
    def gpt_view(self, g) -> dict:
        """GPT 발행분 하나 → 화면용 자료. 원고 md(2026-11-22 규격부터 메일에 붙는다)가 있으면 Claude 것과 같은 방식으로 읽고,
        없으면 선정목록의 '이번 호 채택' 표와 판독 노트로 요지만 싣는다(전문은 PDF·한글 파일)."""
        GB = self.GB
        v = {"run": g["run_id"], "label": GB.label_of(g), "model": g.get("model") or GB.MODEL, "full": False, "brief": None,
             "watch_items": [], "refs": [], "title": "", "stand": "", "points": [], "side": [], "brief_url": "", "files": {}}
        for kind in ("hwpx", "pdf", "list"):
            p = GB.file_of(g, kind)
            if p:
                key = nfc(str(p.relative_to(self.v)).replace("\\", "/"))
                if key in self.files:
                    v["files"][kind] = self.files[key]
        bmd, wmd = GB.file_of(g, "brief"), GB.file_of(g, "watch")
        ad = GB.adopted(g)
        ad_b = next((a for a in ad if a["kind"] == "brief"), None)
        ad_w = [a for a in ad if a["kind"] == "watch"]
        if bmd:
            try:
                fm, _ = fm_of(bmd.read_text(encoding="utf-8"))
                b = parse_brief(bmd)
                items, refs = parse_watch(wmd) if wmd else ([], [])
                wurls = []
                if wmd:
                    wfm, _ = fm_of(wmd.read_text(encoding="utf-8"))
                    wurls = [u.strip() for u in re.split(r"\s*\|\s*", wfm.get("source_urls", "")) if u.strip()]
                summ = next((s["lines"] for s in b["secs"] if s["h"].startswith("요약")), [])
                v.update(full=True, brief=b, watch_items=items, refs=refs, title=b["title"], stand=b["src"],
                         points=[re.sub(r"^[□■]\s+", "", ln) for ln in summ if re.match(r"^[□■]\s", ln)],
                         brief_url=fm.get("source_url", "") or (ad_b or {}).get("url", ""))
                for k, i in enumerate(items):
                    url = wurls[k] if k < len(wurls) else (ad_w[k]["url"] if k < len(ad_w) else "")
                    v["side"].append({"no": i["no"], "group": i["group"], "title": i["title"], "org": i["org"], "gist": first_l1(i["lines"]), "url": url})
            except Exception as ex:
                print(f"  ! GPT 원고 md 읽기 실패({g['run_id']}) — 요지만 싣는다: {ex}")
                v["full"] = False
        if not v["full"]:
            bt, wt = GB.titles(g)
            v["title"] = (ad_b or {}).get("title") or bt
            org = ((ad_b or {}).get("org") or "").split(" | ")[0]
            v["stand"] = " · ".join(x for x in (v["label"], org) if x)
            sm = (ad_b or {}).get("summary") or (ad_b or {}).get("gist") or ""
            v["points"] = [s.strip() for s in re.split(r"(?<=다\.)\s+", sm) if s.strip()][:4]
            v["brief_url"] = (ad_b or {}).get("url", "")
            src = ad_w or [{"title": t, "org": "", "gist": "", "url": "", "summary": "", "orig": ""} for t in wt]
            for k, a in enumerate(src, 1):
                v["side"].append({"no": f"{k:02d}", "group": "", "title": a["title"], "org": (a.get("org") or "").split(" | ")[0], "gist": a.get("gist", ""),
                                  "url": a.get("url", ""), "summary": a.get("summary", ""), "orig": a.get("orig", "")})
            v["adopted_brief"] = ad_b
        # 겹침: 같은 원문을 Claude 브리프가 다뤘으면 그쪽을 우선한다(사용자 지시 "겹치는 건 네가 한 걸 우선")
        v["brief_dup"] = self.claude_src.get(norm_url(v["brief_url"])) if v["brief_url"] else None
        for s in v["side"]:
            s["dup"] = self.claude_src.get(norm_url(s["url"])) if s.get("url") else None
        return v

    def gpt_lead(self, cur) -> str:
        """홈의 둘째 묶음 — 오늘의 브리프(GPT-…): 가장 최근 GPT 발행분"""
        if not (self.GB and self.gpt):
            return ""
        v = self.gpt_view(self.gpt[0])
        gp = rel(cur, f"brief/gpt-{v['run']}.html")
        links = [f'<a href="{gp}">{"전문 읽기" if v["full"] else "요지·전문 보기"}</a>']
        for kind, name in (("hwpx", "한글 파일"), ("pdf", "PDF")):
            if kind in v["files"]:
                links.append(f'<a href="{rel(cur, v["files"][kind])}">{name}</a>')
        if "list" in v["files"]:
            links.append(f'<a href="{rel(cur, page_of(v["files"]["list"]))}">선정목록·검증</a>')
        dupnote = ""
        if v["brief_dup"]:
            dupnote = f' <span class="mark">Claude {mmdd(v["brief_dup"][0])} 브리프와 같은 원문</span>'
        points = "".join(f"<li>{inline(p)}</li>" for p in v["points"])
        side = ""
        for s in v["side"][:3]:
            if s["dup"]:                          # 겹치는 원문은 Claude 쪽으로 보낸다
                side += (f'<article><div class="n">{esc(s["no"])}<span>{esc(s["group"])}</span></div><h2 class="sf">{esc(s["title"])}</h2>'
                         f'<div class="org">{esc(s["org"])}</div><p class="d dup">Claude {mmdd(s["dup"][0])} 브리프가 같은 원문을 다뤘습니다.</p>'
                         f'<a class="go" href="{rel(cur, s["dup"][1])}">Claude 브리프에서 읽기</a></article>')
            else:
                side += (f'<article><div class="n">{esc(s["no"])}<span>{esc(s["group"])}</span></div>'
                         f'<h2 class="sf"><a href="{gp}#w{esc(s["no"])}">{esc(s["title"])}</a></h2><div class="org">{esc(s["org"])}</div>'
                         f'<p class="d">{inline(s["gist"])}</p><a class="go" href="{gp}#w{esc(s["no"])}">읽기</a></article>')
        return (f'<div class="kick">{TODAY_NAME}({esc(v["model"])})</div><section class="lead"><article class="main"><div class="slug">정책브리프</div>'
                f'<h1 class="sf"><a href="{gp}">{esc(v["title"])}</a>{dupnote}</h1><p class="stand">{esc(v["stand"])}</p><ul class="points">{points}</ul>'
                f'<div class="links">{"".join(links)}<span class="basis">{esc(v["label"])}</span></div></article>'
                f'<aside class="side"><div class="slug">동향워치</div>{side}</aside></section>')

    def gpt_pages(self) -> str:
        """GPT 발행분마다 쪽(brief/gpt-{run_id}.md)을 만들고, 브리프 목록 쪽에 넣을 표의 행을 돌려준다."""
        rows = ""
        for g in (self.gpt if self.GB else []):
            v = self.gpt_view(g)
            cur = f"brief/gpt-{v['run']}.md"
            get = ""
            for kind, name in (("hwpx", "한글 파일"), ("pdf", "PDF")):
                if kind in v["files"]:
                    get += f'<a class="u" href="{rel(cur, v["files"][kind])}">{name}</a>'
            lst = f'<a class="u" href="{rel(cur, page_of(v["files"]["list"]))}">선정목록·문장별 검증</a>' if "list" in v["files"] else ""
            p = self.GB.parts(g)
            toc = wl = art = watch = ""
            if v["full"]:
                for s in v["brief"]["secs"]:
                    h = s["h"]
                    if h.startswith("요약"):
                        art += f'<div class="sum"><h3>요약</h3><div class="g">{gaejo(s["lines"])}</div></div>'
                        continue
                    m = re.match(r"^(\d{2})\s+(.*)$", h)
                    if m:
                        toc += f'<li><span>{m.group(1)}</span><a href="#s{m.group(1)}">{esc(m.group(2))}</a></li>'
                        art += f'<h2 class="s2" id="s{m.group(1)}"><b>{m.group(1)}</b>{esc(m.group(2))}</h2><div class="g">{gaejo(s["lines"])}</div>'
                    elif h.startswith("붙임"):
                        art += f'<h2 class="s2 plain" id="app">붙임 · {esc(h[2:].strip())}</h2><div class="g">{gaejo(s["lines"])}</div>'
                    elif "참고문헌" in h:
                        art += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(s["lines"])}</div>'
                for i, s in zip(v["watch_items"], v["side"]):
                    wl += f'<li><span>{esc(i["no"])}</span><a href="#w{esc(i["no"])}">{esc(i["title"])}</a></li>'
                    dup = (f'<p class="dupnote">같은 원문을 Claude {mmdd(s["dup"][0])} 브리프가 다뤘습니다 — <a href="{rel(cur, s["dup"][1])}">Claude 브리프에서 읽기</a></p>'
                           if s["dup"] else "")
                    watch += (f'<h2 class="s2" id="w{esc(i["no"])}"><b>{esc(i["no"])}</b>{esc(i["title"])}</h2><p class="sub">{esc(i["group"])} · {esc(i["org"])}</p>'
                              f'{dup}<div class="g">{gaejo(i["lines"])}</div>')
                if v["refs"]:
                    watch += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(v["refs"])}</div>'
            else:                                  # 원고 md 가 없는 발행분: 요지 + PDF
                ab = v.get("adopted_brief") or {}
                note = re.split(r"\.\s", p["brief"], maxsplit=1)[1] if ". " in p["brief"] else ""
                sm = "".join(f'<p class="l1">{inline(x)}</p>' for x in v["points"])
                extra = f'<p class="l2">{inline(note)}</p>' if note else ""
                orig = f'<p class="sub">원제: {esc(ab.get("orig", ""))}</p>' if ab.get("orig") else ""
                src = f'<p class="ref">원문: <a class="ex" href="{att(v["brief_url"])}">{esc(v["brief_url"])}</a></p>' if v["brief_url"] else ""
                art = f'{orig}<div class="sum"><h3>요지</h3><div class="g">{sm}{extra}{src}</div></div>'
                for s in v["side"]:
                    wl += f'<li><span>{esc(s["no"])}</span><a href="#w{esc(s["no"])}">{esc(s["title"])}</a></li>'
                    dup = (f'<p class="dupnote">같은 원문을 Claude {mmdd(s["dup"][0])} 브리프가 다뤘습니다 — <a href="{rel(cur, s["dup"][1])}">Claude 브리프에서 읽기</a></p>'
                           if s["dup"] else "")
                    body = "".join(f'<p class="l1">{inline(x)}</p>' for x in [s.get("gist", "")] if x)
                    body += "".join(f'<p class="l2">{inline(x)}</p>' for x in re.split(r"(?<=다\.)\s+", s.get("summary", "")) if x.strip())
                    if s.get("url"):
                        body += f'<p class="ref">원문: <a class="ex" href="{att(s["url"])}">{esc(s["url"])}</a></p>'
                    o = f' · 원제: {esc(s["orig"])}' if s.get("orig") else ""
                    watch += (f'<h2 class="s2" id="w{esc(s["no"])}"><b>{esc(s["no"])}</b>{esc(s["title"])}</h2><p class="sub">{esc(s["org"])}{o}</p>'
                              f'{dup}<div class="g">{body}</div>')
                if "pdf" in v["files"]:
                    pdf = rel(cur, v["files"]["pdf"])
                    watch += (f'<h2 class="s2 plain" id="full">전문</h2><p class="basisline">이 발행분은 글로 된 원고가 함께 오지 않아 요지만 옮겼습니다. 전문은 아래 PDF 나 한글 파일로 보십시오.</p>'
                              f'<object class="pdfbox" data="{pdf}" type="application/pdf"><p class="basisline"><a class="u" href="{pdf}">PDF 열기</a></p></object>')
            if watch:
                watch = f'<div class="slug wslug">동향워치</div>{watch}'
            aside = ""
            if get or lst:
                aside += f'<div class="blk"><h4>받기</h4>{get}{lst}</div>'
            if toc:
                aside += f'<div class="blk"><h4>차례</h4><ul>{toc}</ul></div>'
            if wl:
                aside += f'<div class="blk"><h4>동향워치</h4><ul>{wl}</ul></div>'
            basis = ""
            for k, t in (("발행분", v["label"]), ("작성", v["model"]), ("수집 현황", p["status"])):
                if t:
                    basis += f"<dt>{k}</dt><dd>{esc(t)}</dd>"
            aside += f'<div class="blk"><h4>발행 정보</h4><dl>{basis}</dl><div class="fn">GPT 에이전트가 만들어 보낸 발행분을 그대로 실었습니다.</div></div>'
            dupb = (f'<p class="dupnote">같은 원문을 Claude {mmdd(v["brief_dup"][0])} 브리프가 다뤘습니다 — <a href="{rel(cur, v["brief_dup"][1])}">Claude 브리프에서 읽기</a></p>'
                    if v["brief_dup"] else "")
            body = (f'<div class="crumb"><a href="{rel(cur, "brief/index.html")}">브리프</a> › GPT › {esc(v["label"])}</div>'
                    f'<div class="page"><article class="main"><div class="slug">정책브리프 · {esc(v["model"])}</div><h1 class="title sf">{esc(v["title"])}</h1>'
                    f'<p class="sub">{esc(v["stand"])}</p>{dupb}{art}{watch}</article><aside class="aside">{aside}</aside></div>')
            self.write(cur, md_page(f"GPT {v['label']} {v['title']}", body, "pw-brief"))
            self.pages["brief"].append((f"GPT {g['date'][5:7]}.{g['date'][8:10]}. {v['title']}"[:60], cur))
            d = g["date"]
            rows += (f"<tr><td class='d'>{d[:4]}.{mmdd(d)}</td><td class='b'><a href=\"{rel('brief/index.md', page_of(cur))}\">{esc(v['title'])}</a></td>"
                     f"<td class='w'>{'<br>'.join(esc(s['title']) for s in v['side'])}</td></tr>")
        return rows

    # ----- 2) 브리프 -----
    def briefs(self):
        rows = ""
        for e in self.entries:
            b, items, refs = self.brief_of(e)
            R = e["date"]
            cur = f"brief/{R}.md"
            dt = datetime.date.fromisoformat(R)
            rows += (f"<tr><td class='d'>{R[:4]}.{mmdd(R)} ({WD[dt.weekday()]})</td><td class='b'><a href=\"{rel('brief/index.md', page_of(cur))}\">{esc(b['title'])}</a></td>"
                     f"<td class='w'>{'<br>'.join(esc(i['title']) for i in items)}</td></tr>")
            toc, art = "", ""
            for s in b["secs"]:
                h = s["h"]
                if h.startswith("요약"):
                    art += f'<div class="sum"><h3>요약</h3><div class="g">{gaejo(s["lines"])}</div></div>'
                    continue
                m = re.match(r"^(\d{2})\s+(.*)$", h)
                if m:
                    toc += f'<li><span>{m.group(1)}</span><a href="#s{m.group(1)}">{esc(m.group(2))}</a></li>'
                    art += f'<h2 class="s2" id="s{m.group(1)}"><b>{m.group(1)}</b>{esc(m.group(2))}</h2><div class="g">{gaejo(s["lines"])}</div>'
                elif h.startswith("붙임"):
                    toc += f'<li><span>붙임</span><a href="#app">{esc(h[2:].strip())}</a></li>'
                    art += f'<h2 class="s2 plain" id="app">붙임 · {esc(h[2:].strip())}</h2><div class="g">{gaejo(s["lines"])}</div>'
                elif "참고문헌" in h:
                    art += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(s["lines"])}</div>'
            watch, wl = "", ""
            for i in items:
                wl += f'<li><span>{esc(i["no"])}</span><a href="#w{esc(i["no"])}">{esc(i["title"])}</a></li>'
                watch += (f'<h2 class="s2" id="w{esc(i["no"])}"><b>{esc(i["no"])}</b>{esc(i["title"])}</h2><p class="sub">{esc(i["group"])} · {esc(i["org"])}</p>'
                          f'<div class="g">{gaejo(i["lines"])}</div>')
            if watch:
                watch = f'<div class="slug wslug">동향워치</div>{watch}'
                if refs:
                    watch += f'<h2 class="s2 plain">참고문헌</h2><div class="g">{gaejo(refs)}</div>'
            get = ""
            hw = nfc(str(e.get("out", "")))
            if hw in self.files:
                get += f'<a class="u" href="{rel(cur, self.files[hw])}">한글 파일</a>'
            pdf = re.sub(r"\.hwpx$", ".pdf", hw)
            if pdf in self.files:
                get += f'<a class="u" href="{rel(cur, self.files[pdf])}">PDF</a>'
            sel = e.get("selection") if isinstance(e.get("selection"), dict) else {}
            sr = e.get("source_read") if isinstance(e.get("source_read"), dict) else {}
            ck = e.get("check") if isinstance(e.get("check"), dict) else {}
            basis = ""
            who = model_of(e)
            if who and e.get("verify_model") and e.get("verify_model") != e.get("model"):
                try:
                    import send_brief_mail as SM
                    who += f" (문장별 검증은 {SM.model_label(str(e['verify_model']))})"
                except Exception:
                    pass
            for k, v in (("작성", ("Claude " + who) if who else ""), ("원문 열람", re.sub(r"^[✔△✖]\s*", "", str(sr.get("brief", "")))),
                         ("수치 대조", ck.get("brief", "")), ("선정 사유", sel.get("brief", ""))):
                if v:
                    basis += f"<dt>{k}</dt><dd>{esc(v)}</dd>"
            vlink = self.verify_page(e)
            if vlink:
                basis += f'<dt>문장 검증</dt><dd><a class="u" href="{rel(cur, vlink)}">문장별 검증표</a></dd>'
            aside = ""
            if get:
                aside += f'<div class="blk"><h4>받기</h4>{get}</div>'
            aside += f'<div class="blk"><h4>차례</h4><ul>{toc}</ul></div>'
            if wl:
                aside += f'<div class="blk"><h4>동향워치</h4><ul>{wl}</ul></div>'
            if basis:
                aside += f'<div class="blk"><h4>작성 근거</h4><dl>{basis}</dl></div>'
            body = (f'<div class="crumb"><a href="{rel(cur, "brief/index.html")}">브리프</a> › {kdate(R)}</div>'
                    f'<div class="page"><article class="main"><div class="slug">정책브리프</div><h1 class="title sf">{esc(b["title"])}</h1>'
                    f'<p class="sub">{esc(b["src"])}</p>{art}{watch}</article><aside class="aside">{aside}</aside></div>')
            self.write(cur, md_page(f"{mmdd(R)} {b['title']}", body, "pw-brief"))
            self.pages["brief"].append((f"{R[5:7]}.{R[8:10]}. {b['title']}"[:60], cur))
        gpt_rows = self.gpt_pages()
        gm = (self.gpt[0].get("model") if self.gpt else "") or (self.GB.MODEL if self.GB else "GPT")
        gpt_tbl = (f'<h3 class="grp">{esc(gm)}<span>GPT 에이전트 발행분 {len(self.gpt)}회 — 같은 원문은 Claude 쪽을 우선해 보여 줍니다</span></h3>'
                   f'<table class="past"><tr><th>자료 날짜</th><th>정책브리프</th><th>동향워치</th></tr>{gpt_rows}</table>') if gpt_rows else ""
        body = (f'<div class="sec-h first"><h1 class="title sf">브리프</h1><span>정책브리프 1편과 동향워치 2편 · Claude {len(self.entries)}회'
                + (f' · GPT {len(self.gpt)}회' if gpt_rows else "") + '</span></div>'
                f'<h3 class="grp">Claude<span>새벽 작업이 쓴 발행분</span></h3>'
                f'<table class="past"><tr><th>날짜</th><th>정책브리프</th><th>동향워치</th></tr>{rows}</table>{gpt_tbl}')
        dom_rows = self.dom_pages()
        if dom_rows:
            body += (f'<h3 class="grp">{DOMESTIC_NAME}<span>주 1회 · 국내 자료 최대 10건 · 부처별 — {len(self.dom)}회</span></h3>'
                     f'<table class="past dom"><tr><th>기간</th><th>항목</th></tr>{dom_rows}</table>')
        self.write("brief/index.md", md_page("브리프", body, "pw-list"))

    def verify_page(self, e) -> str:
        """그날 문장별 검증표를 사이트 쪽으로(새 형식 검증표가 있을 때만). 돌려주는 값은 사이트 안 경로(.html)"""
        try:
            import build_watch_md as BW
            import kiat_source_tool as K
        except Exception:
            return ""
        ev = [self.v / str(p) for p in (e.get("evidence") or [])]
        ev = [p for p in ev if p.is_file() and K.V_HEAD in p.read_text(encoding="utf-8")]
        if not ev:
            return ""
        try:
            lines = BW.evidence_lines(ev, {"sentences": 0, "fixed": 0, "problems": 0})
        except BaseException:
            return ""
        R = e["date"]
        cur = f"brief/{R}-검증.md"
        text = (f'---\ntitle: "{mmdd(R)} 문장별 검증표"\nhide:\n  - navigation\n---\n\n# {kdate(R)} 브리프 — 문장별 검증표\n\n'
                f'[브리프로 돌아가기]({urllib.parse.quote(R)}.md)\n\n' + "\n".join(lines) + "\n")
        self.write(cur, text)
        return page_of(cur)

    # ----- 3) 수집 문서 -----
    def docs(self):
        idx_rows = ""
        for p in self.dailies:
            digest, total, groups = parse_daily(p)
            if not total:
                continue
            key = p.name[:8]
            d = "20" + key.replace("_", "-")
            cur = f"docs/{key}.md"
            dt = datetime.date.fromisoformat(d)
            glist = ""
            for g in groups:
                rows = "".join(self.row(n, cur, clamp=False) for n in (self.note(s) for s in g["items"]) if n)
                glist += f'<h3 class="grp">{esc(g["ind"])}<span>{g["n"]}건</span></h3>{rows}'
            dg = self.digest_html(digest)
            dig = f'<div class="digone"><div class="lab">오늘의 종합</div>{dg}</div>' if dg else ""
            body = (f'<div class="crumb"><a href="{rel(cur, "docs/index.html")}">수집 문서</a> › {kdate(d)}</div>'
                    f'<div class="sec-h first"><h1 class="title sf">{dt.month}월 {dt.day}일 수집 문서</h1><span>{total}건</span></div>{dig}{glist}')
            self.write(cur, md_page(f"{dt.month}월 {dt.day}일 수집 문서", body, "pw-list"))
            self.pages["docs"].append((f"{d[5:7]}.{d[8:10]}. ({WD[dt.weekday()]}) {total}건", cur))
            inds = " · ".join(f'{esc(g["ind"])} {g["n"]}' for g in sorted(groups, key=lambda g: -g["n"])[:5])
            idx_rows += (f"<tr><td class='d'>{d[:4]}.{mmdd(d)} ({WD[dt.weekday()]})</td><td class='b n'><a href=\"{rel('docs/index.md', page_of(cur))}\">{total}건</a></td>"
                         f"<td class='w'>{inds}</td></tr>")
        ind_cnt = collections.Counter(n["ind"] for n in self.notes)
        moc = ""
        for k in TAXONOMY["industries"].keys():
            f = self.files.get(nfc(f"30_Industries/{k}.md"))
            if f and ind_cnt.get(k):
                moc += f'<div><a href="{rel("docs/index.md", page_of(f))}">{esc(k)}</a><i></i><b>{ind_cnt[k]}</b></div>'
        body = (f'<div class="sec-h first"><h1 class="title sf">수집 문서</h1><span>전체 {len(self.notes):,}건</span></div>'
                f'<div class="page wide"><div class="main"><div class="lab">날짜별</div><table class="past"><tr><th>도착일</th><th>건수</th><th>산업별</th></tr>{idx_rows}</table></div>'
                f'<aside class="aside"><div class="blk"><h4>산업별</h4><div class="cnt">{moc}</div><div class="fn">숫자는 문서 수</div></div></aside></div>')
        self.write("docs/index.md", md_page("수집 문서", body, "pw-list"))

    # ----- 4) 위키 -----
    def link_of(self, a, b):
        return self.pair.get((a, b)) or self.pair.get((b, a)) or 0

    def map_svg(self, cur, min_edge=8):
        nodes = [{"id": i["name"], "g": i["group"], "n": self.cnt[i["name"]], "k": i["kind"], "slug": i["slug"]} for i in self.issues]
        edges = [{"s": a, "t": b, "w": c} for (a, b), c in self.pair.items() if c >= min_edge]
        W, H = 1000, 760
        seed = [5]

        def rnd():
            seed[0] = (seed[0] * 16807) % 2147483647
            return seed[0] / 2147483647
        G = list(dict.fromkeys(n["g"] for n in nodes))
        P = {}
        for n in nodes:
            a = 2 * math.pi * G.index(n["g"]) / len(G) - math.pi / 2 + (rnd() - .5) * .5
            d = 170 + rnd() * 150
            P[n["id"]] = {"x": W / 2 + math.cos(a) * d * 1.18, "y": H / 2 + math.sin(a) * d * 0.86, "vx": 0.0, "vy": 0.0, "r": 6 + math.sqrt(max(1, n["n"])) * 1.6}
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
        sv = []
        for e in sorted(edges, key=lambda e: e["w"]):
            p, q = P[e["s"]], P[e["t"]]
            strong = e["w"] >= 15
            sv.append(f'<line x1="{p["x"]:.1f}" y1="{p["y"]:.1f}" x2="{q["x"]:.1f}" y2="{q["y"]:.1f}" stroke="{"#8a8a84" if strong else "#cfcfca"}" '
                      f'stroke-width="{min(8, 0.7 + e["w"] * 0.18):.1f}" stroke-linecap="round"><title>{esc(e["s"])} ↔ {esc(e["t"])}: 함께 다룬 문서 {e["w"]}건</title></line>')
        for e in edges:
            if e["w"] >= 15:
                p, q = P[e["s"]], P[e["t"]]
                x, y = (p["x"] + q["x"]) / 2, (p["y"] + q["y"]) / 2
                sv.append(f'<rect x="{x - 10:.1f}" y="{y - 8:.1f}" width="20" height="16" fill="#fff" stroke="#8a8a84" stroke-width="1"/>'
                          f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" fill="{INK}">{e["w"]}</text>')
        for n in nodes:
            p = P[n["id"]]
            fill = "#fff" if n["k"] == "산업" else INK
            sv.append(f'<a href="{rel(cur, "wiki/" + n["slug"] + ".html")}"><circle cx="{p["x"]:.1f}" cy="{p["y"]:.1f}" r="{p["r"]:.1f}" fill="{fill}" stroke="{INK}" stroke-width="1.6">'
                      f'<title>{esc(n["id"])} — 문서 {n["n"]}건</title></circle>'
                      f'<text x="{p["x"]:.1f}" y="{p["y"] + p["r"] + 14:.1f}" text-anchor="middle" font-size="12" font-weight="600" fill="{INK}" paint-order="stroke" stroke="#fff" stroke-width="3.5">{esc(n["id"])}</text></a>')
        return f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="이슈 지도">{"".join(sv)}</svg>', len(edges)

    def trend_html(self, issue) -> tuple[str, str]:
        """config/issue_trends/{slug}.md → (HTML, 기준일). 형식: '## 지금' 같은 소제목 아래 '- 문장 (근거 기관 M.D.)' 줄, 맨 끝 '기준: YYYY-MM-DD'"""
        t = SI.trend_of(issue)
        if not t.strip():
            return "", ""
        out, asof = [], ""
        for ln in t.splitlines():
            s = ln.strip()
            m = re.match(r"^기준\s*:\s*(\S+)", s)
            if m:
                asof = m.group(1)
            elif s.startswith("## "):
                out.append(f"<h3>{esc(s[3:].strip())}</h3>")
            elif s.startswith("- "):
                body = inline(s[2:].strip())
                body = re.sub(r"\(([^()]{2,60}\d{1,2}\.\d{1,2}\.)\)", r"<cite>(\1)</cite>", body)
                out.append(f"<p>{body}</p>")
        return "".join(out), asof

    def wiki(self):
        cur = "wiki/index.md"
        svg, n_edge = self.map_svg(cur)
        tagged = sum(1 for n in self.notes if n["issues"])
        strongest = sorted(self.pair.items(), key=lambda x: -x[1])[:8]
        by_name = {i["name"]: i for i in self.issues}
        st = "".join(f'<li><a href="{rel(cur, "wiki/" + by_name[a]["slug"] + ".html")}">{esc(a)}</a> ↔ <a href="{rel(cur, "wiki/" + by_name[b]["slug"] + ".html")}">{esc(b)}</a><b>{c}</b></li>'
                     for (a, b), c in strongest)
        body = (f'<div class="sec-h first"><h1 class="title sf">이슈 지도</h1><span>이슈 {len(self.issues)}개 · 문서 {tagged:,}건 연결</span></div>'
                f'<div class="page"><div class="main"><div class="mapbox">{svg}</div>'
                f'<div class="legend"><span><i style="background:#fff"></i>산업별 이슈</span><span><i style="background:#141414"></i>산업을 가로지르는 이슈</span>'
                f'<span>원이 클수록 문서가 많고, 선이 굵을수록 두 이슈를 함께 다룬 문서가 많습니다(8건 이상만 그렸고, 숫자는 15건 이상인 연결의 문서 수). 원을 누르면 이슈 쪽이 열립니다.</span></div></div>'
                f'<aside class="aside"><div class="blk"><h4>가장 강한 연결</h4><ul class="pairs">{st}</ul><div class="fn">숫자는 두 이슈를 함께 다룬 문서 수</div></div></aside></div>'
                f'<section class="sec"><div class="sec-h"><h2 class="sf">이슈 색인</h2><span>숫자는 문서 수</span></div>{self.idx_html(cur)}</section>')
        self.write(cur, md_page("위키", body, "pw-wiki"))
        for i in self.issues:
            cur = f"wiki/{i['slug']}.md"
            docs = sorted([n for n in self.notes if i["name"] in n["issues"]], key=lambda n: n["date"], reverse=True)
            linked = sorted(((o["name"], self.link_of(i["name"], o["name"])) for o in self.issues if o["name"] != i["name"]), key=lambda x: -x[1])
            linked = [x for x in linked if x[1] >= 3][:9]
            lk = "".join(f'<li><a href="{rel(cur, "wiki/" + by_name[n]["slug"] + ".html")}">{esc(n)}</a><b>{c}</b></li>' for n, c in linked)
            mon = collections.Counter(n["date"][:7] for n in docs if len(n["date"]) >= 7)
            months = sorted(mon)[-4:]
            mmx = max([mon[m] for m in months] or [1])
            mon_html = "".join(f'<div><b>{mon[m]}</b><i style="height:{max(3, round(mon[m] / mmx * 44))}px"></i>{int(m[5:7])}월</div>' for m in months)
            pubs = collections.Counter(n["pub"] for n in docs if n["pub"])
            foreign = sum(1 for n in docs if "한국" not in (n["country"] or "한국"))
            first = min((n["date"] for n in docs if n["date"]), default="")
            trend, asof = self.trend_html(i)
            tr = (f'<h2 class="s2 plain">트렌드</h2><div class="tr">{trend}</div>'
                  f'<p class="basisline">수집 문서의 요약에서 정리했고, 줄마다 근거 문서를 적었습니다.{(" " + esc(asof) + " 기준.") if asof else ""}</p>') if trend else ""
            head, more = docs[:12], docs[12:]
            rows = "".join(self.row(n, cur) for n in head)
            if more:
                rows += f'<details class="more"><summary>나머지 {len(more)}건</summary>{"".join(self.row(n, cur) for n in more)}</details>'
            facts = (f'<div class="facts"><span>문서 <b>{len(docs)}건</b></span><span>해외 <b>{foreign}건</b></span><span>발행기관 <b>{len(pubs)}곳</b></span>'
                     + (f'<span>수집 기간 <b>{first[:7].replace("-", ".")}~</b></span>' if first else "") + "</div>")
            aside = ""
            if lk:
                aside += f'<div class="blk"><h4>연결된 이슈와 그 정도</h4><ul>{lk}</ul><div class="fn">숫자는 두 이슈를 함께 다룬 문서 수</div></div>'
            if mon_html:
                aside += f'<div class="blk"><h4>월별 문서 수</h4><div class="mon">{mon_html}</div></div>'
            if pubs:
                aside += f'<div class="blk"><h4>많이 낸 기관</h4><ul>{"".join(f"<li>{esc(k)}<b>{v}</b></li>" for k, v in pubs.most_common(6))}</ul></div>'
            aside += f'<div class="blk"><a class="u" href="{rel(cur, "wiki/index.html")}">이슈 지도에서 보기</a></div>'
            body = (f'<div class="crumb"><a href="{rel(cur, "wiki/index.html")}">위키</a> › {esc(i["group"])} › {esc(i["name"])}</div>'
                    f'<div class="page"><article class="main"><div class="slug">{esc(i["group"])}</div><h1 class="title sf">{esc(i["name"])}</h1>'
                    f'<p class="sub">{esc(i["desc"])}</p>{facts}{tr}<h2 class="s2 plain">문서 {len(docs)}건</h2>{rows}</article>'
                    f'<aside class="aside">{aside}</aside></div>')
            self.write(cur, md_page(i["name"], body, "pw-issue"))
            self.pages["wiki"].append((i["name"], cur))

    # ----- 5) 검색 -----
    def search(self):
        """검색 쪽(search.md)과 그 자료(assets/search_meta.json·search_body.json).
        머티리얼 내장 검색(색인 23MB·영어 설정·원문 사본과 옛 브리핑까지 섞임)을 대신한다 — 문서 요약과 우리가 쓴 브리프만 담는다."""
        idx = {i["name"]: k for k, i in enumerate(self.issues)}
        docs, bodies = [], []
        for n in sorted(self.notes, key=lambda n: (n["date"], n["stem"]), reverse=True):
            pg = self.note_page.get(n["stem"])
            if not pg:
                continue
            u = self.used.get(n["stem"][:50], "")
            docs.append({"t": n["ko"], "o": n["orig"] if n["orig"] != n["ko"] else "", "g": n["pub"], "c": n["country"], "d": n["date"][:10],
                         "a": n["added"][:10], "n": n["ind"], "i": [idx[x] for x in n["issues"]], "k": n["kw"], "s": n["one"], "p": pg,
                         "u": n["url"], "v": vol_of(n), "w": mmdd(u) if u else ""})
            bodies.append(n["body"][:6000])
        n_notes = len(docs)
        for e in self.entries:                                   # 우리가 쓴 브리프도 찾을 수 있게
            b, items, _refs = self.brief_of(e)
            R = e["date"]
            text = " ".join(re.sub(r"^\s*[□■ㅇ\-\*]\s*", "", ln).strip() for s in b["secs"] if "참고문헌" not in s["h"]
                            for ln in s["lines"] if ln.strip() and not ln.strip().startswith(("|", ">", "<표", "출처:")))
            summ = next((s["lines"] for s in b["secs"] if s["h"].startswith("요약")), [])
            docs.append({"y": "b", "t": b["title"], "o": "", "g": "정책브리프", "c": "", "d": R, "a": R, "n": "브리프", "i": [], "k": "",
                         "s": first_l1(summ), "p": f"brief/{R}.html", "u": "", "v": "", "w": ""})
            bodies.append(text[:8000])
            for it in items:
                docs.append({"y": "b", "t": it["title"], "o": "", "g": "동향워치 · " + it["org"], "c": "", "d": R, "a": R, "n": "브리프", "i": [], "k": "",
                             "s": first_l1(it["lines"]), "p": f"brief/{R}.html#w{it['no']}", "u": "", "v": "", "w": ""})
                bodies.append(" ".join(re.sub(r"^\s*[□■ㅇ\-\*]\s*", "", ln).strip() for ln in it["lines"] if ln.strip())[:3000])
        for g in (self.gpt if self.GB else []):                  # GPT 발행분도 찾을 수 있게
            try:
                v = self.gpt_view(g)
            except Exception:
                continue
            pg = f"brief/gpt-{v['run']}.html"
            btext = " ".join(v["points"])
            if v["full"]:
                btext = " ".join(re.sub(r"^\s*[□■ㅇ\-\*]\s*", "", ln).strip() for s in v["brief"]["secs"] if "참고문헌" not in s["h"]
                                 for ln in s["lines"] if ln.strip() and not ln.strip().startswith(("|", ">", "<표", "출처:")))
            docs.append({"y": "b", "t": v["title"], "o": "", "g": "정책브리프 · " + v["model"], "c": "", "d": g["date"], "a": g["date"], "n": "브리프", "i": [],
                         "k": "", "s": (v["points"][0] if v["points"] else ""), "p": pg, "u": "", "v": "", "w": ""})
            bodies.append(btext[:8000])
            for s in v["side"]:
                docs.append({"y": "b", "t": s["title"], "o": "", "g": "동향워치 · " + v["model"], "c": "", "d": g["date"], "a": g["date"], "n": "브리프", "i": [],
                             "k": "", "s": s.get("gist", ""), "p": pg + "#w" + s["no"], "u": "", "v": "", "w": ""})
                bodies.append((s.get("summary") or s.get("gist") or "")[:3000])
        for e in self.dom:                                       # 주간 국내 동향의 항목도 찾을 수 있게
            try:
                v = self.dom_view(e)
            except Exception:
                continue
            day = str(e.get("mail_date") or e.get("end") or "")[:10]
            for it in v["items"]:
                docs.append({"y": "b", "t": it["title"], "o": "", "g": "국내 동향워치 · " + it["org"], "c": "한국", "d": day, "a": day, "n": "브리프",
                             "i": [], "k": it["group"], "s": first_l1(it["lines"]), "p": v["page"] + "#w" + it["no"], "u": "", "v": "", "w": ""})
                bodies.append(" ".join(re.sub(r"^\s*[□■ㅇ\-\*]\s*", "", ln).strip() for ln in it["lines"] if ln.strip())[:3000])
        meta = {"gen": self.today.isoformat(),
                "issues": [{"n": i["name"], "s": i["slug"], "g": i["group"], "c": self.cnt[i["name"]], "rx": i["rx"].pattern} for i in self.issues],
                "docs": docs}
        (self.src / "assets").mkdir(exist_ok=True)
        (self.src / "assets" / "search_meta.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (self.src / "assets" / "search_body.json").write_text(json.dumps(bodies, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        body = (f'<div id="pwq-root"><div class="sec-h first"><h1 class="title sf">검색</h1><span>문서 요약 {n_notes:,}건 · 브리프 {len(docs) - n_notes}편</span></div>'
                '<div class="sq"><form id="pwq-form"><input id="pwq" type="search" placeholder="찾을 말을 넣으세요 — 제목·기관·키워드·내용" autocomplete="off" maxlength="200">'
                '<button type="submit">찾기</button><button type="button" id="pwq-ai" class="ai">AI에게 묻기</button></form>'
                '<p class="help">여러 낱말을 넣으면 모두 들어간 문서를 찾습니다. 띄어쓰기는 가리지 않고(수출 통제 = 수출통제) 낱말의 일부로도 찾으며, '
                '"따옴표" 안은 그대로 찾습니다. ‘AI에게 묻기’는 찾은 문서의 요약을 근거로 답을 씁니다.</p></div>'
                '<div id="pwq-aiout" class="aiout" hidden></div>'
                '<div class="page wide"><div class="main"><div id="pwq-issue" class="qissue"></div><div id="pwq-sum" class="qsum">검색 자료를 불러오는 중입니다.</div>'
                '<div id="pwq-list"></div><div id="pwq-more" class="cont qmore"></div></div>'
                '<aside class="aside">'
                '<div class="blk"><h4>기간</h4><div id="pwq-period" class="filt"><a href="#" data-f="period" data-v="all" class="on">전체</a>'
                '<a href="#" data-f="period" data-v="30">최근 30일</a><a href="#" data-f="period" data-v="90">최근 90일</a><a href="#" data-f="period" data-v="y">올해</a></div></div>'
                '<div class="blk"><h4>정렬</h4><div id="pwq-sort" class="filt"><a href="#" data-f="sort" data-v="rel" class="on">관련도순</a>'
                '<a href="#" data-f="sort" data-v="new">최신순</a></div></div>'
                '<div class="blk"><h4>산업</h4><div id="pwq-ind" class="cnt"></div></div>'
                '<div class="blk"><h4>기관</h4><div id="pwq-org" class="cnt"></div></div>'
                '</aside></div></div>')
        self.write("search.md", md_page("검색", body, "pw-search"))
        return n_notes, len(docs) - n_notes

    def issue_line(self, stem: str, cur: str) -> str:
        """노트 쪽 머리에 붙일 '이슈: …' 한 줄(마크다운)"""
        n = self.by_stem.get(nfc(stem))
        if not n or not n.get("issues"):
            return ""
        by_name = {i["name"]: i for i in self.issues}
        # 마크다운 링크는 .md 를 가리켜야 mkdocs 가 주소를 바꿔 주고 경고도 내지 않는다(HTML 덩어리 안의 링크만 .html 을 직접 쓴다)
        return "> 이슈: " + " · ".join(f"[{nm}]({rel(cur, 'wiki/' + by_name[nm]['slug'] + '.md')})" for nm in n["issues"]) + "\n"


def build(src: pathlib.Path, files: dict, today: datetime.date | None = None) -> Site:
    s = Site(src, files, today)
    s.briefs()          # 검증 쪽 경로를 홈보다 먼저 만든다
    s.docs()
    s.wiki()
    s.search()
    s.home()
    print(f"  사이트 전용 쪽: 브리프 {len(s.pages['brief'])} · 수집 문서 {len(s.pages['docs'])}일 · 이슈 {len(s.pages['wiki'])}")
    return s
