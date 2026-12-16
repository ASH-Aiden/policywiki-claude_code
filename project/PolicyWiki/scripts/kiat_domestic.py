# -*- coding: utf-8 -*-
"""kiat_domestic.py - '주간 국내 산업기술정책 동향'(국내 동향워치, 주 1회 최대 10건)의 도구 (토큰 0, LLM 미사용)

2026-11-22 밤 사용자 지시:
  "주간 국내자료를 토대로 산업기술동향워치를 선정할 만한 것 중에 최대 10건 선정해서 만들고 … '주간 국내 산업기술정책 동향(Claude 모델명)'
   … 최대 10건을 나열할 때는 부처별로 … 매주 월요일에는 이거까지 같이 메일로 보내 — 파일명 KIAT_산업기술동향워치_국내_{기간}
   … gpt 에서 만드는 선정목록도 같이 참고 … gpt 선정목록에서 주제를 선정했을 경우 꼭 원문 링크 내 pdf 까지 모든 글을 다 읽고 작성"

  python scripts/kiat_domestic.py period [--date YYYY-MM-DD]
      이번에 만들 주(월~일)와 파일 이름, 이미 만들었는지를 알려 준다. 기준일(기본 오늘) 이전의 가장 가까운 일요일로 끝나는 7일.
  python scripts/kiat_domestic.py candidates [--date …]
      그 주에 수집해 정리를 마친 국내 자료를 부처·기관별로 나열하고, 그 주 GPT 선정목록의 국내 항목을 덧붙인다.
      GPT 가 자기 보고서에 이미 실은 주제('이번 호 채택')는 목록에서 빼고 끝에 따로 보여 준다 — 고르지 않는다(2026-12-03 사용자 지시).
      시작할 때 메일함에서 GPT 발행분을 새로 받는다(--no-gpt-sync 는 받아 둔 것으로만 대조 — 시험용).
  python scripts/kiat_domestic.py fetch "<노트 파일명 | 원문 주소>" [--also <주소> …] [--with-page] [--title … --org … --date …] [--force]
      원 기관 쪽과 **그 안의 첨부(보도자료·보고서 PDF)**를 받아 99_Logs/kiat_fulltext/src-<열쇠>.pdf 와 '원문 카드' src-<열쇠>.md 를 만든다.
      국내 보도자료는 볼트 원본이 400~1,400자 요약 본문뿐인 경우가 많아(KDI 정책정보 경유분) 원문 전체를 따로 받아야 쓸 수 있다.
      --with-page 는 첨부가 있어도 그 쪽의 글(웹 본문)을 앞에 싣는다(GPT 선정목록에서 고른 주제는 필수 — '원문 링크의 글과 그 안의 PDF 전부').
      --also 는 같은 주제의 다른 원문 주소(GPT 선정목록의 링크 등)를 한 카드에 합친다.
      받은 뒤에는 `read_source.py "src-<열쇠>" --by kiat`(읽기 — 열람 기록), `kiat_source_tool.py pages "src-<열쇠>" --pages …`(검증)로 연다.
  python scripts/kiat_domestic.py fit "<원고 md>"
      한 쪽에 2건씩 들어가는지(쪽 점유)와 제목 폭을 미리 본다.
  python scripts/kiat_domestic.py build --manuscript "<원고 md>" --selection "<선정 json>" --model <모델 ID> [--verify-model …] [--mode scheduled|manual]
      열람 기록(전 구간을 읽었는지)·분량·검증표를 점검하고 한글 파일(hwpx)과 PDF 를 만들어 99_Logs/kiat_domestic_log.json 에 적는다.
  python scripts/kiat_domestic.py list
      지금까지 만든 호의 기록

규칙 문서: config/KIAT_브리프_작성규칙.md §9 (주간 국내 동향워치)
"""
import argparse
import datetime
import hashlib
import html as htmllib
import io
import json
import pathlib
import re
import sys
import urllib.parse
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kiat_source_tool as K  # noqa: E402

FULL = ROOT / "99_Logs" / "kiat_fulltext"
LOG = pathlib.Path(__import__("os").environ.get("POLICYWIKI_DOMESTIC_LOG") or (ROOT / "99_Logs" / "kiat_domestic_log.json"))   # 환경변수는 시험용
OUT_DIR = ROOT / "40_Reports" / "KIAT브리프" / "국내"
EVID = ROOT / "99_Logs" / "kiat_evidence"
NAME = "주간 국내 산업기술정책 동향"
WD = "월화수목금토일"
MAX_ITEMS = 10
MAX_ATT = 40 * 1024 * 1024
ATT_RX = re.compile(r"callDownload\.do|/attach/down/|fileDown|filedown|FileDown|download\.do|downloadFile|atchFile|galleryDownload|\.pdf(?:\?|$)|\.hwpx(?:\?|$)", re.I)
MINISTRY_RX = re.compile(r"(부|처|청|위원회|원회)$")
FULL_RATIO = 0.98            # '전 구간을 읽었다'로 보는 열람 비율
LONG_PAGES = 60              # 이보다 긴 보고서(GPT 선정목록에서 고른 것은 제외)는 읽기 계획(요약·서론·결론 + 장마다 첫 구간)으로 40% 이상
LONG_RATIO = 0.40


def week_of(day: datetime.date) -> tuple[datetime.date, datetime.date]:
    """기준일 이전(당일 포함)의 가장 가까운 일요일로 끝나는 월~일 한 주"""
    end = day - datetime.timedelta(days=(day.weekday() + 1) % 7)
    return end - datetime.timedelta(days=6), end


def period_key(start: datetime.date, end: datetime.date) -> str:
    return f"{start:%Y%m%d}-{end:%m%d}"


def key_dates(key: str) -> tuple[datetime.date, datetime.date]:
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})", key)
    if not m:
        raise ValueError(f"기간 열쇠 형식이 아님: {key}")
    s = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    e = datetime.date(s.year + (1 if int(m.group(4)) < s.month else 0), int(m.group(4)), int(m.group(5)))
    return s, e


def file_stem(key: str) -> str:
    return f"KIAT_산업기술동향워치_국내_{key}"


def label_of(key: str) -> str:
    s, e = key_dates(key)
    return f"{s.month}.{s.day}.({WD[s.weekday()]})~{e.month}.{e.day}.({WD[e.weekday()]})"


def load_log() -> list:
    try:
        d = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
        return [e for e in d if isinstance(e, dict)]
    except Exception:
        return []


def save_log(entries: list):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def latest() -> dict | None:
    """가장 최근에 만든 호(status ok, 한글 파일이 실제로 있는 것)"""
    ok = [e for e in load_log() if e.get("status") == "ok" and e.get("hwpx") and (ROOT / e["hwpx"]).exists()]
    return max(ok, key=lambda e: e.get("period", "")) if ok else None


def issue_for_mail(brief_day: datetime.date, stem: str):
    """이 데일리브리핑 메일에 실을 호 → (호, 'new'|'same') 또는 (None, 사유).
    사용자 지시 '매주 월요일에는 이거까지 같이 메일로' — 기간 마지막 날(일요일) 이후의 첫 메일(= 월요일 새벽 메일)에 한 번 싣는다.
    그 메일을 다시 보낼 때는 같이 다시 싣고, 월요일에 못 실었으면(작업이 늦음) 그다음 메일에 싣는다. 지난 브리핑의 뒤늦은 발송에는 싣지 않는다."""
    e = latest()
    if not e:
        return None, "none"
    if e.get("mailed_with") == stem:
        return e, "same"
    if e.get("mailed_with"):
        return None, "done"
    _s, end = key_dates(e["period"])
    if brief_day >= end:
        return e, "new"
    return None, "early"


def mark_mailed(period: str, stem: str):
    entries = load_log()
    for e in entries:
        if e.get("period") == period and e.get("status") == "ok":
            e["mailed_with"] = stem
            e["mailed"] = datetime.datetime.now().isoformat(timespec="seconds")
    save_log(entries)


def norm_url(u: str) -> str:
    u = re.sub(r"[#].*$", "", (u or "").strip().lower())
    return re.sub(r"^https?://(?:www\.|wap\.|m\.)?", "", u).rstrip("/")


def is_kr(url: str) -> bool:
    host = urllib.parse.urlparse(url or "").netloc.lower()
    return host.endswith(".kr")


def clean_org(s: str) -> str:
    """출처 표기에서 기관 이름만: 'email:대외경제정책연구원 <주소>' → '대외경제정책연구원', '산업통상부 보도자료' → '산업통상부'"""
    s = re.sub(r"^email:\s*", "", (s or "").strip())
    s = re.sub(r"\s*<[^>]*>", "", s).strip(" \"'")
    return re.sub(r"\s*보도자료$", "", s).strip()


def pub_name(p: str) -> str:
    p = re.sub(r"\s*보도자료$", "", (p or "").strip())
    return {"kdi 한국개발연구원": "한국개발연구원(KDI)"}.get(p, p) or "(기관 미상)"


# ───────────────────────── 후보 ─────────────────────────
def window_notes(start: datetime.date, end: datetime.date) -> tuple[list, int]:
    """그 주의 국내 후보 노트. 수집일(added)이 [시작 전날(일), 끝]이고 정리를 마친(detailed) 국내 자료 중 지난 호가 이미 검토한 것은 뺀다.
    시작 전날을 넣는 까닭: 일요일 새벽에 수집된 자료는 그 주 호를 만들 때 아직 정리 전이라 다음 호 후보가 된다."""
    import site_issues as SI
    lo = (start - datetime.timedelta(days=1)).isoformat()
    seen = set()
    for x in load_log():
        if x.get("period", "") < period_key(start, end):
            seen.update(x.get("considered") or [])
            seen.update(i.get("note") for i in x.get("items", []) if i.get("note"))
    allw = [n for n in SI.load_notes() if lo <= (n["added"][:10] or n["date"][:10]) <= end.isoformat()]
    dom = [n for n in allw if "한국" in (n["country"] or "") and (not n["url"] or is_kr(n["url"]))
           and n.get("status") == "detailed" and n["stem"] not in seen]
    return dom, len(allw)


def _period_args(a):
    if getattr(a, "start", None) and getattr(a, "end", None):
        return datetime.date.fromisoformat(a.start), datetime.date.fromisoformat(a.end)
    return week_of(datetime.date.fromisoformat(a.date) if getattr(a, "date", None) else datetime.date.today())


def cmd_period(a):
    s, e = _period_args(a)
    key = period_key(s, e)
    done = next((x for x in load_log() if x.get("period") == key and x.get("status") == "ok" and (ROOT / x.get("hwpx", "-")).exists()), None)
    mon = e + datetime.timedelta(days=1)
    print(f"기간: {s} ({WD[s.weekday()]}) ~ {e} ({WD[e.weekday()]})")
    print(f"열쇠: {key}")
    print(f"원고: 40_Reports/KIAT브리프/국내/{mon}_동향워치_국내_{key}.md")
    print(f"작업 폴더(원고 조각 A.md·B.md, 선정 selection.json): 99_Logs/kiat_domestic/{key}/ → `merge` 로 합친다")
    print(f"검증표(검증자별): 99_Logs/kiat_evidence/국내_{key}_동향워치_1.md · 국내_{key}_동향워치_2.md")
    print(f"산출: {OUT_DIR.relative_to(ROOT).as_posix()}/{file_stem(key)}.hwpx (+ .pdf) — 표지 날짜는 메일이 나가는 월요일 {mon}")
    print("상태: " + (f"이미 만들었다({done.get('created', '')}, 항목 {len(done.get('items', []))}건) — 다시 만들지 않는다" if done else "아직 없음"))


def cmd_candidates(a):
    import gpt_brief as GB
    import site_issues as SI
    s, e = _period_args(a)
    dom, total = window_notes(s, e)
    # GPT 에이전트가 자기 보고서에 이미 실은 주제는 고르지 않는다(2026-12-03 사용자 지시 "걔가 선정한 주제들은 빼고 주제를 선정해
    # 보고서를 작성") — 같은 문서는 후보에서 빼고 따로 보여 준다. GPT 선정목록에 후보·보조자료로만 오른(실리지 않은) 국내 항목은
    # 종전대로 후보다(2026-11-22 지시 "gpt 선정목록도 같이 참고"). 메일함에서 새 발행분을 먼저 받아 온다(실패해도 계속).
    _, gpt_items, gpt_notes = K._gpt_adopted(max(e, datetime.date.today()), getattr(a, "no_gpt_sync", False))
    gone = []
    if gpt_items:
        keep = []
        for n in dom:
            try:
                hit = GB.match_adopted(n.get("url", ""), n["ko"] + (f" ({n['orig']})" if n.get("orig") else ""), n.get("date", ""), gpt_items)
            except Exception:
                hit = None
            if hit:
                gone.append((n, hit[0], hit[1]))
            else:
                keep.append(n)
        dom = keep
    by = {}
    for n in dom:
        by.setdefault(pub_name(n["pub"]), []).append(n)
    order = sorted(by, key=lambda k: (0 if MINISTRY_RX.search(k) else 1, -len(by[k]), k))
    print(f"# 주간 국내 자료 — {s}({WD[s.weekday()]}) ~ {e}({WD[e.weekday()]}) 수집·정리분 {len(dom)}건(그 주 전체 {total}건 중"
          f"{f' · GPT 가 실은 자료와 같은 문서 {len(gone)}건 제외' if gone else ''}) · 열쇠 {period_key(s, e)}")
    print("# 부처(앞)·기관(뒤) 순. '요약본'은 볼트 원본이 요약 본문뿐 — 어느 자료든 고르면 `fetch` 로 원문 전체(첨부 PDF)를 받아 전 구간을 읽는다. 선정 기준은 규칙 문서 §9.")
    for pub in order:
        print(f"\n[{pub}] {len(by[pub])}건")
        for n in sorted(by[pub], key=lambda n: n["date"], reverse=True):
            raw = ROOT / n["file"] if n.get("file") else None
            thin = "요약본" if (raw and raw.exists() and raw.suffix.lower() != ".pdf" and raw.stat().st_size < 6000) else f"{n.get('pages') or '?'}쪽"
            old = (" | ⚠ 옛 자료(발행이 그 주보다 한 달 넘게 앞섬 — 싣지 않는다)"
                   if n["date"][:10] and n["date"][:10] < (s - datetime.timedelta(days=30)).isoformat() else "")
            print(f"  발행 {n['date'][:10]} · 수집 {n['added'][5:10]} | {n['ind']} | {thin}{old}\n     노트: {n['stem']}.md\n     {n['one'][:150]}")
    vault_urls = {norm_url(n["url"]): n["stem"] for n in SI.load_notes() if n.get("url")}
    shown = 0
    for g in GB.issues():
        if not ((s - datetime.timedelta(days=1)).isoformat() <= g.get("date", "") <= (e + datetime.timedelta(days=1)).isoformat()):
            continue
        lf = GB.file_of(g, "list")
        if not lf:
            continue
        rows = []
        took = {it["id"] for it in gpt_items if it["run_id"] == g.get("run_id")}       # 그 호가 자기 보고서에 실은 항목(B01·W01 …)
        for ln in lf.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) < 5 or not re.fullmatch(r"[BWS]\d\d", cells[0]):
                continue
            m = re.search(r"\((https?://[^)\s]+)\)", cells[4])
            if not m or not is_kr(m.group(1)):
                continue
            if cells[0] in took:
                continue                                                               # GPT 가 실은 주제 — 아래에 따로 보여 준다(고르지 않는다)
            try:
                if gpt_items and GB.match_adopted(m.group(1), "", g.get("date", ""), gpt_items):
                    continue                                                           # 다른 호가 실은 자료와 같은 문서
            except Exception:
                pass
            rows.append((cells[0], GB._strip_md(cells[1]), GB._strip_md(cells[2]), m.group(1)))
        if rows:
            print(f"\n[GPT 선정목록 {g['run_id']} 의 국내 항목] {len(rows)}건 — 여기 있는 주제를 고르면 그 '원문' 주소를 "
                  f"`fetch \"<주소>\" --with-page`(볼트에 같은 자료가 있으면 `fetch \"<노트>\" --also \"<주소>\" --with-page`)로 받아 **글과 그 안의 PDF 를 전 구간** 읽고 쓴다")
            for rid, title, gist, url in rows:
                hit = vault_urls.get(norm_url(url))
                print(f"  {rid} | {title}\n     {gist[:150]}\n     원문: {url}" + (f"\n     (볼트의 같은 주소: {hit}.md)" if hit else ""))
            shown += len(rows)
    if not shown:
        print("\n[GPT 선정목록] 그 주의 발행분에 (GPT 가 싣지 않은) 국내 항목이 없거나 받아 둔 발행분이 없다")
    # GPT 가 자기 보고서에 실은 국내 주제 — 고르지 않는다(2026-12-03 사용자 지시)
    try:
        lo, hi = (s - datetime.timedelta(days=1)).isoformat(), (e + datetime.timedelta(days=1)).isoformat()
        week = [it for it in gpt_items if lo <= it["date"] <= hi and (not it["url"] or is_kr(it["url"]))]
        if week or gone:
            print(f"\n[GPT 가 자기 보고서에 이미 실은 국내 주제 — 고르지 않는다] 그 주 호 {len(week)}건"
                  + (f" · 볼트의 같은 문서 {len(gone)}건은 위 목록에서 뺐다" if gone else ""))
            for it in week:
                print(f"  {it['date'][5:]} 호 {it['id']} | {it['title']}" + (f" | {it['org'][:40]}" if it["org"] else "")
                      + (f"\n     원문: {it['url']}" if it["url"] else "\n     (주소 없음 — 국내 주제인지는 제목으로 판단한다)"))
            for n, it, how in gone:
                print(f"  뺀 노트: {n['stem']}.md ← {GB.adopted_line(it)} ({it['run_id']} {it['id']}) · {how}")
            print("  같은 사안을 다룬 다른 자료(같은 발표의 다른 부처 보도자료 등)도 고르지 않는다 — 규칙 §9.2")
        else:
            print("\n[GPT 가 자기 보고서에 이미 실은 국내 주제] 그 주 호에는 없다")
        for ln in gpt_notes:
            print(ln)
        GB.save_overlap("domestic", period_key(s, e), [{"note": n["stem"], "title": n["ko"], "gpt": f"{it['run_id']}/{it['id']}",
                                                        "label": GB.adopted_line(it), "how": how} for n, it, how in gone])
    except Exception as ex:
        print(f"# ! GPT 채택 주제 안내 실패({type(ex).__name__}: {ex}) — 위 후보 목록은 그대로 쓴다")
    print(f"\n# 최대 {MAX_ITEMS}건 — 채울 만한 것이 모자라면 적게 싣는다. 지난 호가 이미 검토한 자료는 위 목록에서 빠져 있다.")
    try:                                                         # 채점표(2026-12-16 — 규칙 §9.2, 일간과 같은 배점에서 국내 시사점만 뺀다)
        import kiat_select as KS
        v = KS.vault_view(datetime.date.today())
        old = (s - datetime.timedelta(days=30)).isoformat()
        rs = []
        for n in dom:
            if n["date"][:10] and n["date"][:10] < old:
                continue
            pg = int(n["pages"]) if str(n.get("pages") or "").isdigit() else 0
            r = dict(stem=n["stem"], pages=pg, pdf=str(n.get("file", "")).lower().endswith(".pdf"), date=n["date"])
            b = KS.brief_of(n["stem"], v)
            up = 10 * ("산업통상" in b["org"]) - 25 * bool(re.search(r"참석|개최|방문|간담회|협약|모집|양성|점검|개소|축사|면담|회의|발족|출범|시상|캠페인|행사|설명회|채용|격려|모색", b["title"]))
            rs.append((KS.pre_score(dict(pages=pg, chars=0, kr=0, age=0), b) + up, n["date"], r))        # 예비 순서일 뿐 — 점수는 Claude 가 매긴다
        rs.sort(key=lambda x: (x[0], x[1]), reverse=True)            # 예비 순서 → 최근 것
        if rs:
            KS.make_sheet(period_key(s, e), [r for _, _, r in rs], kind="domestic")
    except Exception as ex:
        print(f"# ! 채점표를 만들지 못했다({type(ex).__name__}: {ex}) — 규칙 §9.2 로 직접 견줘 고른다")


# ───────────────────────── 원문 전체 받기 ─────────────────────────
def _cd_name(resp, fallback: str) -> str:
    cd = resp.headers.get("Content-Disposition", "") or ""
    m = re.search(r"filename\*=(?:UTF-8'')?([^;]+)", cd, re.I) or re.search(r'filename="?([^";]+)"?', cd, re.I)
    name = urllib.parse.unquote(m.group(1).strip().strip('"')) if m else fallback
    try:
        name = name.encode("latin-1").decode("utf-8")
    except Exception:
        pass
    return re.sub(r"[\x00-\x1f<>:\"|?*\\/]", "_", name)[:120]


def _hwpx_text(b: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(b))
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r"Contents/section\d+\.xml", x)):
        x = z.read(n).decode("utf-8", "replace")
        x = re.sub(r"</hp:p>", "\n", x)
        out.append(htmllib.unescape(re.sub(r"<[^>]+>", "", x)))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _html_text(h: str) -> str:
    """웹 쪽의 본문 글. 차림표·바닥글 같은 틀을 걷어 낸 뒤, 긴 글 덩이(50자 이상)의 80% 이상을 담은 가장 안쪽 상자를 본문으로 본다
    (eiec·정책브리핑·부처 게시판은 본문보다 차림표 글이 훨씬 많다 — 2026-11-22 실측: 통째로 받으면 8쪽, 본문만은 1쪽)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(h, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "select", "button", "iframe"]):
        tag.decompose()
    body = soup.body or soup

    def mass(el) -> int:
        return sum(len(s.strip()) for s in el.find_all(string=True) if len(s.strip()) >= 50)

    total = mass(body)
    el = body
    while total:
        nxt = next((c for c in el.find_all(recursive=False) if getattr(c, "name", None) and mass(c) >= total * 0.8), None)
        if nxt is None:
            break
        el = nxt
    t = el.get_text("\n", strip=True)
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def _text_pdf(title: str, text: str):
    """글을 PDF 쪽으로(읽기·검증 도구가 '쪽'으로 다루게). PyMuPDF 내장 한글 글꼴. 한 쪽에 약 1,800자."""
    import pymupdf
    doc = pymupdf.open()
    body = f"[{title}]\n" + "\n".join(p.strip() for p in text.split("\n") if p.strip())
    pos = 0
    while pos < len(body):
        end = min(len(body), pos + 1800)
        if end < len(body):
            cut = body.rfind("\n", pos + 900, end)
            end = cut + 1 if cut > 0 else end
        chunk = body[pos:end]
        while True:
            page = doc.new_page(width=595, height=842)
            rc = page.insert_textbox(pymupdf.Rect(45, 45, 550, 800), chunk, fontname="korea", fontsize=9.5, lineheight=1.45)
            if rc >= 0 or len(chunk) < 200:
                break
            doc.delete_page(len(doc) - 1)             # 다 안 들어가면 양을 줄여 다시
            chunk = chunk[:int(len(chunk) * 0.8)]
        pos += len(chunk)
    return doc


def _fetch_one(W, url: str, fails: list):
    """한 주소 → (쪽 제목, 웹 본문 글, [(이름, PDF 바이트)], [(이름, hwpx 바이트)])"""
    try:
        r = W.http_get(url, timeout=60)
    except Exception as ex:
        fails.append(f"{url[:80]} ({type(ex).__name__})")
        return "", "", [], []
    body = r.content
    if body[:5] == b"%PDF-":
        return "", "", [(_cd_name(r, pathlib.PurePosixPath(urllib.parse.urlparse(url).path).name or "원문.pdf"), body)], []
    page_html = W.smart_text(r)
    cand = []
    for h in re.findall(r'href=["\']([^"\']+)["\']', page_html):
        h = htmllib.unescape(h)
        if ATT_RX.search(h):
            cand.append(urllib.parse.urljoin(url, h))
    try:
        cand += [str(x) for x in W.page_pdf_links(url, page_html)]
    except Exception:
        pass
    seen = set()
    cand = [c for c in cand if c.startswith("http") and not (c in seen or seen.add(c))]
    host = urllib.parse.urlparse(url).netloc
    cand = [c for c in cand if urllib.parse.urlparse(c).netloc == host or W.same_org(url, c)][:8]
    pdfs, hwpxs = [], []
    for c in cand:
        try:
            rr = W.http_get(c, timeout=90, headers=dict(W.HEADERS, Referer=url))
            b = rr.content
            if not b or len(b) > MAX_ATT:
                continue
            name = _cd_name(rr, pathlib.PurePosixPath(urllib.parse.urlparse(c).path).name or "첨부")
            if b[:5] == b"%PDF-":
                pdfs.append((name, b))
            elif b[:2] == b"PK" and (b"Contents/section0.xml" in b[:4000] or b"hwp+zip" in b[:200] or name.lower().endswith(".hwpx")):
                hwpxs.append((name, b))
        except Exception as ex:
            fails.append(f"{c[:80]} ({type(ex).__name__})")
    mt = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.S | re.I)
    return (htmllib.unescape(mt.group(1)).strip() if mt else ""), _html_text(page_html), pdfs, hwpxs


def cmd_fetch(a):
    import pymupdf
    import ingest_web as W
    tgt = a.target.strip()
    note, fm = None, {}
    if re.match(r"https?://", tgt):
        url = tgt
    else:
        note = K.find_note(tgt)
        fm = K.front(note)
        url = fm.get("source_url", "")
        if not url:
            sys.exit(f"이 노트에는 원문 주소(source_url)가 없다: {note.name}")
    urls = [url] + [u for u in (a.also or []) if norm_url(u) != norm_url(url)]
    key = "src-" + hashlib.sha1(norm_url(url).encode("utf-8")).hexdigest()[:10]
    card = FULL / f"{key}.md"
    if card.exists() and not a.force:
        cf = K.front(card)
        print(f"이미 받아 둔 원문: {key} — {cf.get('title', '')[:60]} ({cf.get('pages', '?')}쪽). 다시 받으려면 --force")
        print(f"읽는 방법: python scripts/read_source.py \"{key}\" --by kiat")
        return
    FULL.mkdir(parents=True, exist_ok=True)
    fails, got, doc, seenh, page_title, has_pdf = [], [], pymupdf.open(), set(), "", False
    for u in urls:
        ptitle, text, pdfs, hwpxs = _fetch_one(W, u, fails)
        page_title = page_title or ptitle
        host = urllib.parse.urlparse(u).netloc
        if not pdfs and hwpxs:                              # PDF 는 없고 한글 파일만 붙은 쪽 — 한글 파일의 글을 싣는다
            d = _text_pdf(f"첨부 한글 파일의 글 — {host}", "\n\n".join(f"[첨부 {n}]\n{_hwpx_text(b)}" for n, b in hwpxs))
            got.append(f"첨부 한글 파일 {len(hwpxs)}개의 글({len(d)}쪽)")
            doc.insert_pdf(d)
            d.close()
            has_pdf = True
        if text and (a.with_page or not (pdfs or hwpxs)):  # 웹 본문: 첨부가 없으면 그것이 원문, --with-page 면 첨부가 있어도 싣는다
            d = _text_pdf(f"웹 본문 — {u}", text)
            got.append(f"웹 본문 {host}({len(d)}쪽)")
            doc.insert_pdf(d)
            d.close()
        for name, b in pdfs:
            hsh = hashlib.sha1(b).hexdigest()
            if hsh in seenh:
                continue
            seenh.add(hsh)
            try:
                d = pymupdf.open("pdf", b)
                doc.insert_pdf(d)
                got.append(f"{name}({len(d)}쪽)")
                d.close()
                has_pdf = True
            except Exception as ex:
                fails.append(f"{name} PDF 열기 실패({type(ex).__name__})")
    if len(doc) == 0:
        sys.exit("원문을 받지 못했다: " + ("; ".join(fails) or "빈 응답"))
    out = FULL / f"{key}.pdf"
    doc.save(str(out), garbage=3, deflate=True)
    doc.close()
    pages = K.pdf_pages(out)
    total = sum(len(t) for t in pages)
    title = (a.title or fm.get("title") or page_title or url)[:200]
    org = clean_org(a.org or fm.get("series") or fm.get("source") or "") or urllib.parse.urlparse(url).netloc
    date = a.date or fm.get("date", "")
    q = lambda s: str(s).replace("\\", "/").replace('"', "'")  # noqa: E731
    card.write_text("---\n"
                    f'title: "{q(title)}"\n'
                    f'date: {q(date)}\n'
                    f'source: "{q(org)}"\n'
                    f'source_url: "{q(url)}"\n'
                    f'file: "{out.relative_to(ROOT).as_posix()}"\n'
                    f'series: "{q(org)}"\n'
                    f'pages: {len(pages)}\n'
                    f'note: "{q(note.stem if note else "")}"\n'
                    f'also: "{q(" ".join(urls[1:]))}"\n'
                    f'fetched: {datetime.datetime.now().isoformat(timespec="seconds")}\n'
                    "---\n\n"
                    f"# 원문 카드 — {title}\n\n- 받은 것: {' + '.join(got)}\n- 분량: {len(pages)}쪽·{total:,}자\n"
                    + (f"- 받지 못한 것: {'; '.join(fails)}\n" if fails else ""), encoding="utf-8", newline="\n")
    low = sum(1 for t in pages if len(t) < 40)
    print(f"원문 카드: {key} — {title[:60]}")
    print(f"받은 것: {' + '.join(got)}")
    print(f"분량: {len(pages)}쪽 · {total:,}자" + (f" · 글자층 없는 쪽 {low}" if low else ""))
    if fails:
        print("받지 못한 것: " + "; ".join(fails))
    if not has_pdf:
        print("⚠ 첨부(보도자료·보고서 PDF)를 찾지 못해 웹 본문만 받았다 — 1,500자 미만이면 항목 하나를 채우기 어렵다(다른 후보로)")
    elif total < 1200:
        print("⚠ 원문 분량이 매우 적다(1,200자 미만) — 항목 하나를 채우기 어렵다. 다른 후보를 검토한다")
    if low > len(pages) * 0.5:
        print("⚠ 이미지형 PDF(글자층 거의 없음) — `kiat_source_tool.py png` 로 쪽 그림을 만들어 읽는다")
    print(f"읽는 방법: python scripts/read_source.py \"{key}\" --by kiat (+ --part 2 …) — 전 구간을 읽는다. 검증 때는 kiat_source_tool.py pages \"{key}\" --pages 1-{len(pages)}")


# ───────────────────────── 조립 ─────────────────────────
def evidence_files(key: str) -> list[pathlib.Path]:
    """그 호의 문장별 검증표(검증자 2명이 나눠 맡아 _1·_2 두 파일) — 근거 메모는 뺀다"""
    return sorted(p for p in EVID.glob(f"국내_{key}_동향워치*.md") if "근거메모" not in p.name)


def cmd_merge(a):
    """작성자들이 쓴 원고 조각(각각 그룹 줄 `# 부처`, 항목 `## NN 제목 (기관, 날짜)`, `## 참고문헌`)을 한 원고로 합친다.
    항목 번호를 01 부터 다시 매기고, 조각 경계에서 같은 부처 그룹이 이어지면 그룹 줄을 한 번만 둔다."""
    out = pathlib.Path(a.out)
    if not out.is_absolute():
        out = ROOT / out
    m = re.search(r"(\d{8}-\d{4})", out.name)
    if not m:
        sys.exit("원고 파일 이름에 기간 열쇠(YYYYMMDD-MMDD)가 없다 — `period` 가 알려 준 이름을 쓴다")
    key = m.group(1)
    start, end = key_dates(key)
    mon = end + datetime.timedelta(days=1)
    body, refs, last_group, n = [], [], None, 0
    for part in a.parts:
        p = pathlib.Path(part)
        if not p.exists():
            sys.exit(f"원고 조각 없음: {p}")
        raw = p.read_text(encoding="utf-8")
        if raw.startswith("---"):
            raw = raw[raw.find("\n---", 3) + 4:]
        mode = "body"
        for ln in raw.splitlines():
            s = ln.rstrip()
            if s.lstrip().startswith(">"):
                continue
            h = re.match(r"^(#{1,2})\s+(.*)$", s)
            if h and h.group(2).strip().startswith("참고문헌"):
                mode = "refs"
                continue
            if mode == "refs":
                if s.strip():
                    refs.append(s.strip() if s.strip().startswith("∙") else "∙ " + s.strip().lstrip("-*· "))
                continue
            if h and len(h.group(1)) == 1:
                g = h.group(2).strip()
                if "—" in g or "동향워치" in g:                 # 조각의 제목 줄은 버린다
                    continue
                if g != last_group:
                    body += ["", f"# {g}", ""]
                    last_group = g
                continue
            if h:
                n += 1
                title = re.sub(r"^\d{1,2}[.)]?\s+", "", h.group(2).strip())
                body += ["", f"## {n:02d} {title}", ""]
                continue
            if s.strip():
                body.append(s)
    if not n:
        sys.exit("조각에서 항목(## NN 제목)을 찾지 못했다")
    if n > MAX_ITEMS:
        sys.exit(f"항목 {n}건 — 최대 {MAX_ITEMS}건")
    memo = ""
    if a.selection:
        try:
            sel = json.loads(pathlib.Path(a.selection).read_text(encoding="utf-8"))
            bits = []
            for i, s in enumerate(sel, 1):
                note = str(s.get("note") or "")
                link = f" [[{note}]]" if note and (ROOT / "20_Notes" / f"{note}.md").exists() else ""
                bits.append(f"{i:02d} 원문 {s.get('src', '')}{link}" + (f"(GPT 선정목록 {s['gpt']})" if s.get("gpt") else ""))
            memo = "> 작성 메모: 항목마다 원 기관의 쪽과 첨부 PDF 를 받아(`kiat_domestic.py fetch`) 읽고 썼다. " + " · ".join(bits)
        except Exception as ex:
            print(f"(선정 json 을 읽지 못해 작성 메모를 비운다: {ex})")
    text = ("---\ntype: report\ntopic: \"KIAT브리프\"\n"
            f"created: {mon.isoformat()}\nsources: {n}\ngroup_by: 부처\nperiod: \"{key}\"\n---\n\n"
            f"# 주간 국내 산업기술 동향워치 — {start.year}.{start.month}.{start.day}.~{end.month}.{end.day}.\n\n"
            + (memo + "\n" if memo else "")
            + "\n".join(body).rstrip() + "\n\n## 참고문헌\n\n" + "\n".join(refs) + "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"원고: {out.relative_to(ROOT).as_posix()} — 항목 {n}건, 참고문헌 {len(refs)}건")
    if len(refs) != n:
        print(f"⚠ 참고문헌 {len(refs)}건이 항목 수 {n}건과 다르다 — 항목마다 한 줄(∙ 기관 (’YY.M.D.). 제목. URL)")


ITEM_BUDGET = 14.2           # 항목 하나의 점유(줄 수 + 문단 수 × 0.18) 권고 한도 — 두 항목이 한 쪽(29.5)에 들어가게


def cmd_fit(a):
    """합친 원고: 쪽(2건)마다 쪽 점유를 판정. 작성자의 원고 조각(머리말 없음): 항목별 점유만 본다(짝은 합친 뒤에 정해진다)."""
    import os
    import tempfile
    import build_kiat_hwpx as B
    src = pathlib.Path(a.manuscript)
    raw = src.read_text(encoding="utf-8")
    part = not raw.startswith("---")
    if part:                                   # 조각에는 머리말이 없다 — 그룹 줄을 읽게 임시로 붙여서 본다
        fd, tmp = tempfile.mkstemp(prefix="kiat_dom_fit_", suffix=".md")
        os.close(fd)
        pathlib.Path(tmp).write_text("---\ngroup_by: 부처\n---\n\n" + raw, encoding="utf-8")
        try:
            d = B.parse_md(pathlib.Path(tmp))
        finally:
            os.unlink(tmp)
    else:
        d = B.parse_md(src)
    n = sum(len(e) for _g, e in d.groups)
    if not d.groups:
        sys.exit("그룹(# 부처 이름)·항목(## 01 …)을 찾지 못했다 — 합친 원고라면 머리말에 `group_by: 부처` 가 있는지 본다")
    for ln in B.length_report_pairs(d.groups):
        if part and "쪽 점유" in ln:
            continue
        m = re.search(r"점유 (\d+(?:\.\d+)?)\)", ln) if part else None
        if m and float(m.group(1)) > ITEM_BUDGET and not ln.startswith("⚠"):
            ln = f"⚠ {ln} — 항목 점유 {m.group(1)} > {ITEM_BUDGET}: `-`·`*` 줄을 덜어낸다"
        print(ln)
    if part:
        print(f"(원고 조각: 항목마다 점유 {ITEM_BUDGET} 이하면 두 건이 한 쪽에 들어간다. 쪽별 판정은 합친 뒤 주 작업이 한다)")
    if n > MAX_ITEMS:
        print(f"⚠ 항목 {n}건 — 최대 {MAX_ITEMS}건")


def read_state(src: str, gpt: bool) -> tuple[bool, str]:
    """원문 카드의 열람 상태 → (충분한가, 문구)"""
    import read_source as RS
    cov = RS.coverage(RS.read_log().get(RS.nfc(src), []))
    cf = K.front(K.find_note(src))
    pages = int(cf.get("pages") or 0)
    need = FULL_RATIO if (gpt or pages <= LONG_PAGES) else LONG_RATIO
    if not cov:
        return False, f"열람 기록 없음({pages}쪽)"
    ratio = cov.get("ratio") or 0.0
    txt = RS.describe(cov) or f"{ratio:.0%}"
    ok = ratio >= need
    if not ok:
        try:
            allp = set(range(1, int(cov.get("parts") or 0) + 1))
            rest = sorted(allp - {int(x) for x in (cov.get("parts_read") or [])})
        except Exception:
            rest = []
        txt += f" — 남은 구간 {rest}" if rest else ""
    return ok, txt


def cmd_build(a):
    import build_kiat_hwpx as B
    import build_kiat_pdf as P
    md = pathlib.Path(a.manuscript)
    if not md.is_absolute():
        md = ROOT / md
    if not md.exists():
        sys.exit(f"원고 없음: {md}")
    m = re.search(r"(\d{8}-\d{4})", md.name)
    if not m:
        sys.exit("원고 파일 이름에 기간 열쇠(YYYYMMDD-MMDD)가 없다 — `period` 가 알려 준 이름을 쓴다")
    key = m.group(1)
    start, end = key_dates(key)
    mon = end + datetime.timedelta(days=1)
    d = B.parse_md(md)
    flat = [(g, t, tag, blocks) for g, entries in d.groups for (t, tag, blocks) in entries]
    if not flat:
        sys.exit("항목이 없다 — 머리말 `group_by: 부처`, 그룹 `# 부처 이름`, 항목 `## 01 제목 (기관, ’YY.M.D.)` 형식을 본다")
    if len(flat) > MAX_ITEMS:
        sys.exit(f"항목 {len(flat)}건 — 최대 {MAX_ITEMS}건")
    try:
        sel = json.loads(pathlib.Path(a.selection).read_text(encoding="utf-8"))
        assert isinstance(sel, list)
    except Exception as ex:
        sys.exit(f"선정 json 을 읽지 못했다: {ex}")
    if len(sel) != len(flat):
        sys.exit(f"선정 json 의 항목 수({len(sel)})가 원고의 항목 수({len(flat)})와 다르다")
    bad = 0
    items = []
    for i, ((g, t, tag, blocks), s) in enumerate(zip(flat, sel), 1):
        src = str(s.get("src") or "")
        is_card = bool(re.fullmatch(r"src-[0-9a-f]{10}", src)) and (FULL / f"{src}.md").exists()
        vault = None
        if not is_card and src:
            # 볼트 노트의 원본이 보고서 전체(30쪽 이상 PDF)면 원문 카드 없이 그 노트를 원문으로 쓴다(2026-11-24 —
            # 국회미래연구원 124쪽 보고서: 원 기관 쪽의 첨부 주소가 fetch 규칙에 걸리지 않아 카드에는 웹 본문 168자만 들어왔다).
            # 요약 본문뿐인 볼트 원본(보도자료류)은 여전히 fetch 로 받은 카드가 있어야 한다.
            try:
                vn = K.find_note(src)
                vf = K.front(vn)
                if vn.parent.name == "20_Notes" and int(vf.get("pages") or 0) >= 30 and str(vf.get("file", "")).lower().endswith(".pdf"):
                    vault = vn
            except (SystemExit, Exception):
                vault = None
        if not is_card and vault is None:
            print(f"✖ {i:02d} 원문 카드가 없다: {src!r} — `fetch` 로 원문을 받고 읽은 뒤 쓴다")
            bad += 1
            continue
        cf = K.front(FULL / f"{src}.md") if is_card else K.front(vault)
        ok, rd = read_state(src, bool(s.get("gpt")))
        print(f"{'✔' if ok else '✖'} {i:02d} {B.clean(t)[:30]} — 원문 열람: {rd}" + (f" · GPT 선정목록 {s.get('gpt')}" if s.get("gpt") else ""))
        if not ok:
            bad += 1
        gist = next((str(b[2]) for b in blocks if b[0] == "line" and len(b) > 2 and b[1] == 0), "")   # 첫 □ 줄(항목의 한 문장 소개)
        gist = re.sub(r"^\s*[□■]\s*", "", gist).replace("*", "")
        items.append({"no": f"{i:02d}", "group": g, "title": B.clean(t), "tag": tag or "", "src": src, "note": str(s.get("note") or ""),
                      "gpt": str(s.get("gpt") or ""), "url": cf.get("source_url", ""), "org": str(s.get("org") or "") or clean_org(cf.get("series") or cf.get("source", "")),
                      "date": cf.get("date", "")[:10], "pages": int(cf.get("pages") or 0), "read": rd, "read_ok": ok, "read_full": rd.lstrip().startswith("✔"),
                      "reason": str(s.get("reason") or ""), "gist": B.clean(gist)[:200]})
    if bad and not a.force:
        sys.exit(f"원문을 다 읽지 않은 항목 {bad}건 — 남은 구간을 `read_source.py \"src-…\" --by kiat --part N` 으로 읽고 원고를 보완한 뒤 다시 돌린다"
                 "(GPT 선정목록에서 고른 주제와 60쪽 이하 원문은 전 구간, 그보다 긴 보고서는 40% 이상)")
    rep = B.length_report_pairs(d.groups)
    for ln in rep:
        print("  " + ln)
    if any(ln.startswith("⚠") for ln in rep) and not a.force:
        sys.exit("분량이 넘친다(⚠) — 덜 중요한 `-`·`*` 줄을 덜어내거나 제목을 줄인 뒤 다시 돌린다")
    evids = evidence_files(key)
    vsum, vbad = [], 0
    for evid in evids:
        for r in K.verify_file(evid):
            vsum.append(f"[{r['id']}] {K.verify_summary(r)}")
            vbad += len(r["problems"])
    if evids:
        miss = len(flat) - len(vsum)
        print(f"문장별 검증표: 묶음 {len(vsum)}개 · " + ("기계 점검 통과" if not vbad else f"점검에서 걸린 것 {vbad}건(그대로 기록된다)")
              + (f" · 검증표가 없는 항목 {miss}건" if miss > 0 else ""))
    else:
        print("문장별 검증표 없음 — 검증 없이 만든다(기록에 남는다)")
    ev_line = ""
    try:                                        # 편집 평가(규칙 문서 §10) 기록 — 없으면 없다고 남긴다
        import kiat_eval as KE
        ev_line = KE.summary(f"국내_{key}")["line"]
    except Exception as ex:
        print(f"  ! 편집 평가 기록 읽기 실패: {ex}")
    print("편집 평가: " + (ev_line or "기록 없음 — 평가 없이 만든다(기록에 남는다)"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    hw = OUT_DIR / f"{file_stem(key)}.hwpx"
    date_str = f"’{mon:%y}.{mon.month}.{mon.day}."
    B.build_watch_only(B.TEMPLATE, [md], hw, date_str, f"{mon.year}년 {mon.month}월", ("산업기술 동향워치", "주간 국내 동향"))
    pdf, npages, perr = OUT_DIR / f"{file_stem(key)}.pdf", 0, ""
    try:
        P.convert_hwpx(hw, pdf)
        import pymupdf
        with pymupdf.open(str(pdf)) as dd:
            npages = len(dd)
        print(f"[PDF] {pdf.name} — {npages}쪽")
    except Exception as ex:
        perr = f"{type(ex).__name__}: {str(ex)[:150]}"
        print(f"⚠ PDF 변환 실패 — 한글 파일만 남긴다: {perr}")
    dom, _total = window_notes(start, end)
    logs = load_log()
    old = next((e for e in logs if e.get("period") == key), {})
    entries = [e for e in logs if e.get("period") != key]
    entries.append({"period": key, "start": start.isoformat(), "end": end.isoformat(), "label": label_of(key), "mail_date": mon.isoformat(),
                    "created": datetime.datetime.now().isoformat(timespec="seconds"), "status": "ok", "mode": a.mode,
                    "model": a.model, "verify_model": a.verify_model or "",
                    "manuscript": md.relative_to(ROOT).as_posix(), "evidence": [p.relative_to(ROOT).as_posix() for p in evids],
                    "hwpx": hw.relative_to(ROOT).as_posix(), "pdf": pdf.relative_to(ROOT).as_posix() if npages else "", "pdf_pages": npages,
                    "pdf_error": perr, "items": items, "eval": ev_line, "verify": vsum, "verify_problems": vbad,
                    "considered": sorted({n["stem"] for n in dom} | set(old.get("considered") or [])),
                    "mailed_with": old.get("mailed_with", ""), "mailed": old.get("mailed", "")})
    entries.sort(key=lambda e: e.get("period", ""))
    save_log(entries)
    print(f"[기록] {LOG.name} — {key} · 항목 {len(items)}건 · 그룹 {len(d.groups)}개")
    print(f"다음: 한글 열림 확인 `powershell -ExecutionPolicy Bypass -File scripts/hwpx_verify/probe.ps1 -FileList \"{hw}\"`")


def cmd_list(a):
    for e in load_log():
        print(f"{e.get('period')} | {e.get('status')} | 만든 때 {e.get('created', '')} | 항목 {len(e.get('items', []))}건 | 모델 {e.get('model', '-')} | "
              f"메일 {e.get('mailed_with') or '아직'}")
        for it in e.get("items", []):
            print(f"   {it.get('no', '')} [{it.get('group', '')}] {it.get('title', '')} {it.get('tag', '')} — {it.get('read', '')}")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="주간 국내 산업기술정책 동향(국내 동향워치) 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("period", cmd_period), ("candidates", cmd_candidates)):
        p = sub.add_parser(name)
        p.add_argument("--date", default=None)
        p.add_argument("--start", default=None)
        p.add_argument("--end", default=None)
        if name == "candidates":
            p.add_argument("--no-gpt-sync", action="store_true")      # 메일함에서 GPT 발행분을 새로 받지 않고 받아 둔 것으로만 대조(시험용)
        p.set_defaults(fn=fn)
    f = sub.add_parser("fetch")
    f.add_argument("target")
    f.add_argument("--also", action="append", default=[])
    f.add_argument("--with-page", action="store_true")
    f.add_argument("--title", default="")
    f.add_argument("--org", default="")
    f.add_argument("--date", default="")
    f.add_argument("--force", action="store_true")
    f.set_defaults(fn=cmd_fetch)
    mg = sub.add_parser("merge")
    mg.add_argument("--parts", nargs="+", required=True)
    mg.add_argument("--out", required=True)
    mg.add_argument("--selection", default="")
    mg.set_defaults(fn=cmd_merge)
    ft = sub.add_parser("fit")
    ft.add_argument("manuscript")
    ft.set_defaults(fn=cmd_fit)
    b = sub.add_parser("build")
    b.add_argument("--manuscript", required=True)
    b.add_argument("--selection", required=True)
    b.add_argument("--model", required=True)
    b.add_argument("--verify-model", default="")
    b.add_argument("--mode", default="scheduled", choices=["scheduled", "manual"])
    b.add_argument("--force", action="store_true", help="열람·분량 점검에 걸려도 만든다(걸린 내용은 기록에 남는다)")
    b.set_defaults(fn=cmd_build)
    li = sub.add_parser("list")
    li.set_defaults(fn=cmd_list)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
