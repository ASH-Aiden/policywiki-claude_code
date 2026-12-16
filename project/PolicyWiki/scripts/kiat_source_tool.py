# -*- coding: utf-8 -*-
"""KIAT 브리프 원문 분석 도구 (토큰 0, LLM 미사용) — 2026-11-16 사용자 지시
"수집한 원문은 반드시 단순 요약 내용을 보는 것이 아닌 원문 PDF 를 분석" 을 기계적으로 뒷받침한다.

  python scripts/kiat_source_tool.py extract "<노트 경로 또는 파일명 앞부분>" --out <폴더>
      노트 frontmatter 의 file: 원본(PDF·HTML 사본 md)을 **쪽 표시(===== p.N =====)가 있는 전체 텍스트**로 뽑는다.
      쪽수·글자수·글자층 없는 쪽 수와 '읽기 계획'을 출력한다. 원고 작성자는 이 파일을 읽고 쓴다(요약 노트가 아니라).
  python scripts/kiat_source_tool.py png "<원본 PDF 경로>" --pages 3,7-9 --out <폴더>
      도표·그림이 중요한 쪽, 글자층이 없는 쪽을 PNG 로 만들어 눈으로 확인한다.
  python scripts/kiat_source_tool.py check "<원고 md>" "<원문 txt>" ["<원문 txt2>" ...] [--item N]
      원고에 쓴 수치가 원문 텍스트에 실제로 있는지 대조한다(유효숫자 비교: 1,942억 ↔ 194.2 billion 일치로 봄).
      '원문 미확인 수치' 목록이 나오면 작성자가 원문에서 직접 찾아 확인하거나 고친다. --item 은 동향워치 md 의 N번째 항목만.

규칙 문서: config/KIAT_브리프_작성규칙.md (§3 원문 분석 절차)
"""
import collections
import argparse
import hashlib
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def sig(tok: str) -> str:
    """유효숫자 문자열: 쉼표·소수점 제거, 앞뒤 0 제거 (1,942 = 194.2 = 1942 → '1942', 4,000 = 400 → '4')"""
    return tok.replace(",", "").replace(".", "").strip("0")


def find_note(arg: str) -> pathlib.Path:
    p = pathlib.Path(arg)
    if p.suffix == ".md" and p.exists():
        return p
    # 원문 카드(2026-11-22 주간 국내 동향워치): kiat_domestic.py fetch 가 받아 둔 원문 전체 — 'src-<10자>' 로 부른다.
    # 카드의 머리말(title·date·source_url·file …)이 노트와 같아서 read_source·pages·verify 가 그대로 쓴다.
    m = re.fullmatch(r"(src-[0-9a-f]{10})(?:[.]md)?", p.name)
    if m:
        card = ROOT / "99_Logs" / "kiat_fulltext" / (m.group(1) + ".md")
        if not card.exists():
            sys.exit(f"원문 카드 없음: {m.group(1)} — 먼저 `python scripts/kiat_domestic.py fetch` 로 원문을 받는다")
        return card
    stem = p.name[:-3] if p.name.endswith(".md") else p.name
    exact = ROOT / "20_Notes" / (stem + ".md")
    if exact.exists():                      # 정확한 파일명이 있으면 그것(다른 노트의 앞부분과 겹쳐도 헷갈리지 않게)
        return exact
    hits = sorted((ROOT / "20_Notes").glob(stem.replace("[", "?").replace("]", "?") + "*.md"))
    if not hits:
        hits = [h for h in (ROOT / "20_Notes").glob("*.md") if stem in h.name]
    if len(hits) != 1:
        sys.exit(f"노트를 하나로 특정하지 못함({len(hits)}건): {arg}")
    return hits[0]


def front(note: pathlib.Path) -> dict:
    raw = note.read_text(encoding="utf-8")
    end = raw.find("\n---", 3)
    fm = raw[:end] if raw.startswith("---") and end > 0 else ""
    out = {}
    for key in ("title", "date", "source", "source_url", "file", "series", "pages", "status", "industries"):
        m = re.search(r"^%s:\s*(.*)$" % key, fm, flags=re.M)
        if m:
            out[key] = m.group(1).strip().strip('"').strip("'")
    return out


def pdf_pages(path: pathlib.Path) -> list[str]:
    import pymupdf
    doc = pymupdf.open(path)
    return [re.sub(r"[ \t]+\n", "\n", pg.get_text("text")).strip() for pg in doc]


def cmd_extract(a):
    note = find_note(a.note)
    fm = front(note)
    rel = fm.get("file", "")
    src = (ROOT / rel) if rel else None
    if not src or not src.exists():
        sys.exit(f"원본 파일 없음: file: {rel!r} (노트 {note.name})")
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    slug = hashlib.sha1(note.name.encode("utf-8")).hexdigest()[:10]
    dst = out / f"src_{slug}.txt"
    if src.suffix.lower() == ".pdf":
        pages = pdf_pages(src)
    else:                                   # HTML 본문 md 사본·txt 등: 3,000자 단위로 '쪽' 을 나눠 근거 위치를 적을 수 있게 한다
        text = src.read_text(encoding="utf-8", errors="replace")
        pages = [text[i:i + 3000] for i in range(0, max(len(text), 1), 3000)]
    low = [i for i, t in enumerate(pages, 1) if len(t) < 40]
    total = sum(len(t) for t in pages)
    head = (f"# 원문 전체 텍스트 — {fm.get('title', note.stem)}\n# 노트: {note.name}\n# 원본: {rel}\n"
            f"# 원문 URL: {fm.get('source_url', '')}\n# 발행: {fm.get('series') or fm.get('source', '')} / {fm.get('date', '')}\n"
            f"# 쪽수 {len(pages)}, 글자수 {total:,}, 글자층 없는 쪽 {len(low)}\n")
    dst.write_text(head + "".join(f"\n===== p.{i} =====\n{t}\n" for i, t in enumerate(pages, 1)), encoding="utf-8", newline="\n")
    n = len(pages)
    if src.suffix.lower() != ".pdf":
        plan = "웹 본문(짧음) — 전부 읽는다"
    elif n <= 60:
        plan = f"{n}쪽 — 처음부터 끝까지 전부 읽는다"
    elif n <= 150:
        plan = (f"{n}쪽 — 요약·목차·서론·결론/권고는 전부, 본론은 장마다 첫 2쪽과 핵심 도표 쪽을 읽고 "
                "원고에 쓸 수치·사례가 있는 쪽은 Grep 으로 찾아 원문 문장을 확인한다(최소 40쪽)")
    else:
        plan = (f"{n}쪽(초장문) — 요약(Executive summary)·목차·결론/권고 전부 + 원고에 쓸 주제어를 Grep 으로 찾아 "
                "해당 절을 읽는다(최소 40쪽). 요약에만 의존하지 않는다")
    print(f"원문 텍스트: {dst}")
    print(f"원본 파일: {src}")
    print(f"쪽수 {n} · 글자수 {total:,} · 글자층 없는 쪽 {len(low)}{(' ' + str(low[:12])) if low else ''}")
    if n and len(low) > n * 0.5:
        print("⚠ 이미지형 PDF(글자층 거의 없음) — `png` 명령으로 쪽 이미지를 만들어 Read 로 읽는다")
    elif total < 5000:
        print("⚠ 원문 분량이 매우 적다(5,000자 미만) — 단신·초록·예고 쪽일 수 있다. 다른 후보로 바꾼다")
    print(f"읽기 계획: {plan}")
    print(f"읽는 방법: python scripts/read_source.py \"{note.name}\" --by kiat (+ --part 2 …) — 출력된 구간만 열람 기록에 남는다. "
          "위 txt 는 Grep·check 용(2026-11-18)")
    print(f"발행 정보: {fm.get('series') or fm.get('source', '')} / {fm.get('date', '')} / {fm.get('source_url', '')}")


def cmd_png(a):
    import pymupdf
    doc = pymupdf.open(a.pdf)
    want = set()
    for part in a.pages.split(","):
        part = part.strip()
        if not part:
            continue
        lo, _, hi = part.partition("-")
        want.update(range(int(lo), int(hi or lo) + 1))
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for n in sorted(want):
        if not 1 <= n <= len(doc):
            continue
        page = doc[n - 1]; r = page.rect
        k = max(1, round(r.height / r.width / 0.75))     # 세로로 긴 쪽은 위·아래로 나눠 글자가 읽히게
        for i in range(k):
            clip = pymupdf.Rect(r.x0, r.y0 + r.height * i / k, r.x1, r.y0 + r.height * (i + 1) / k)
            pm = page.get_pixmap(matrix=pymupdf.Matrix(1500 / r.width, 1500 / r.width), clip=clip)
            f = out / f"p{n:03d}_{i + 1}.png"; pm.save(f); print(f)


def body_lines(md: pathlib.Path, item: int | None) -> list[str]:
    raw = md.read_text(encoding="utf-8")
    if raw.startswith("---"):
        raw = raw[raw.find("\n---", 3) + 4:]
    lines, entry, skip = [], 0, False
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s.startswith(">"):
            continue
        m = re.match(r"^(#{1,6})\s*(.*)$", s)
        if m:
            text = m.group(2)
            skip = text.startswith("참고문헌")
            if len(m.group(1)) >= 2 and not skip and not text.startswith(("요약문",)):
                entry += 1
            if item and len(m.group(1)) == 1:
                continue
            if not skip and (not item or entry == item):
                lines.append(re.sub(r"\(([^()]*?)’\d\d\.[\d.]*\)\s*$", r"(\1)", text))   # 제목의 출처 괄호 날짜 제외
            continue
        if skip or (item and entry != item):
            continue
        if s.startswith(("출처:", "자료:")):
            continue
        lines.append(s)
    return lines


def tokens(line: str, every: bool = False) -> list[str]:
    """대조 대상 수치: 연도·날짜·절 번호·한 자리 수(0 을 뗀 유효숫자 1자리)는 제외. every=True 면 한 자리·어림수도 포함(밀도 계산용)"""
    t = re.sub(r"[’‘']\d{2}(?:[.~∼\-–/]\d{1,2}){0,2}\.?(?:월|일)?", " ", line)      # ’26, ’26.9.10., ’25~’30
    t = re.sub(r"(?<!\d)(?:19|20)\d{2}(?:년|[.\-/]\d{1,2}(?:[.\-/]\d{1,2})?\.?)?(?![\d,])", " ", t)   # 2030, 2026.9.10
    t = re.sub(r"\d{1,2}월(?:\s*\d{1,2}일)?|\d{1,2}일", " ", t)
    t = re.sub(r"^(?:#+\s*)?\d{1,2}[.)]?\s", " ", t)
    out = []
    for m in NUM.finditer(t):
        tok = m.group(0); s = sig(tok)
        if every or len(s) >= 2 or "." in tok:
            out.append(tok)
    return out


# ───────────────────────── 소재 후보 목록 ─────────────────────────
THINK = ("RAND", "CSIS", "CSET", "ITIF", "Brookings", "브루킹스", "PIIE", "OECD", "WEF", "IEA", "McKinsey", "Kearney", "BCG",
         "JRI", "일본총합연구소", "日本総合研究所", "NRI", "노무라", "CRIEPI", "전력중앙연구소", "JSIM", "산업기계공업회", "JETRO",
         "CAICT", "Hoover", "Carnegie", "Bruegel", "IMF", "World Bank", "WTO", "IRENA", "KIEP", "KIET")
GOV = ("White House", "백악관", "DOE", "Commerce", "상무부", "USTR", "CRS", "의회", "Parliament", "Commission", "집행위", "EC ", "EU",
       "METI", "경산성", "経済産業省", "MIIT", "공업정보화부", "工业和信息化部", "国务院", "국무원", "DSIT", "DBT", "gov.uk", "BMWK", "NDRC")


def _note_info(note: pathlib.Path, ref: "datetime.date") -> dict:
    import datetime
    fm = front(note)
    body = note.read_text(encoding="utf-8")
    m = re.search(r"^##\s*한줄요약\s*\n+(.+)$", body, flags=re.M)
    info = dict(stem=note.stem, title=fm.get("title", note.stem), src=(fm.get("series") or fm.get("source") or ""),
                url=fm.get("source_url", ""), date=fm.get("date", ""), ind=(re.search(r"^\s+-\s*(.+)$", body[:1500], flags=re.M) or [None, ""])[1],
                one=(m.group(1).strip() if m else "")[:150], pages=0, chars=0, flags=[])
    raw = ROOT / fm.get("file", "") if fm.get("file") else None
    host = re.sub(r"^https?://([^/]+).*$", r"\1", info["url"])
    info.update(kr=0, age=None, pdf=bool(raw and raw.suffix.lower() == ".pdf"))
    if not raw or not raw.exists():
        info["flags"].append("원본없음")
    elif host.endswith(".kr"):                                   # 국내 자료는 일간 후보가 아니다 — 원문을 열지 않는다
        info["pages"] = int(fm.get("pages") or 0) if str(fm.get("pages") or "").isdigit() else 0
    elif raw.suffix.lower() == ".pdf":
        try:
            pg = pdf_pages(raw); info["pages"] = len(pg); info["chars"] = sum(len(t) for t in pg)
            info["kr"] = sum(bool(re.search(r"Korea|韓国|韩国|한국", t)) for t in pg)
            if pg and info["chars"] / len(pg) < 100:
                info["flags"].append("이미지PDF")
        except Exception as e:                                   # 깨진 PDF
            info["flags"].append(f"PDF오류")
    else:
        info["chars"] = len(raw.read_text(encoding="utf-8", errors="replace")); info["pages"] = max(1, round(info["chars"] / 1800))
    if host.endswith(".kr"):
        info["flags"].append("국내기관")
    if info["chars"] and info["chars"] < 5000 or "/biznews/" in info["url"]:
        info["flags"].append("단신")
    age = None
    try:
        age = (ref - datetime.date.fromisoformat(info["date"][:10])).days
        if age > 60:
            info["flags"].append("60일 지남")
    except ValueError:
        info["flags"].append("발행일 모름")
    info["age"] = age
    info["score"] = 0                                            # 순서는 cmd_candidates 가 kiat_select.pre_score 로 매긴다(2026-12-16)
    return info


FAIL = ("국내기관", "원본없음", "PDF오류", "단신", "60일 지남", "발행일 모름")      # 규칙 §2.2 — 도구가 보는 조건
WIDEN, ENOUGH = 28, 8                                             # 조건을 지킨 후보가 8건이 안 되면 R-29 까지 거슬러 올라간다


def _gpt_adopted(R, no_sync: bool):
    """GPT 에이전트가 이미 실은 자료(2026-12-03 사용자 지시 "걔가 선정한 주제들은 빼고 주제를 선정해 보고서를 작성") —
    (gpt_brief 모듈 또는 None, 채택 항목들, 안내 줄들). 먼저 메일함에서 새 발행분을 받아 온다(03:02 실행은 메일·사이트 작업보다
    앞이라 여기서 받지 않으면 그날 온 발행분을 모른다). 어떤 실패도 후보 나열을 막지 않는다."""
    notes = []
    try:
        import contextlib
        import io
        import gpt_brief as GB
    except Exception as e:
        return None, [], [f"# ! GPT 발행분 확인 실패({type(e).__name__}: {e}) — GPT 가 실은 주제와 대조하지 못하고 나열한다"]
    if not no_sync:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                GB.sync()
        except Exception as e:
            buf.write(f"\n[GPT브리프] 새 발행분 받기 실패: {type(e).__name__}")
        notes += [f"# {ln.strip()}" for ln in buf.getvalue().splitlines() if ln.strip()]
    try:
        items = GB.adopted_recent(ref=R)
    except Exception as e:
        return GB, [], notes + [f"# ! GPT 채택 자료 읽기 실패({type(e).__name__}) — 대조하지 못하고 나열한다"]
    return GB, items, notes


def cmd_candidates(a):
    """R-2 … R-(1+days) 데일리브리핑 수록 노트 중 아직 KIAT 브리프에 쓰지 않은 것을 원문 실측치와 함께 나열(선정은 Claude 가 §2 로 판단).
    GPT 에이전트가 이미 실은 자료와 같은 문서는 후보에서 빼고, GPT 가 최근에 실은 주제를 끝에 보여 준다(2026-12-03)."""
    import datetime, json
    R = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today()
    GB, gpt_items, gpt_notes = _gpt_adopted(R, getattr(a, "no_gpt_sync", False))
    gpt_out = []
    used = set()
    logf = ROOT / "99_Logs" / "kiat_brief_log.json"
    recent = []
    if logf.exists():
        for e in json.loads(logf.read_text(encoding="utf-8")):
            for s in [e.get("brief_note", "")] + list(e.get("watch_notes", [])):
                if s:
                    used.add(s)
            recent.append((e.get("date", ""), e.get("brief_note", "")[:50], [w[:40] for w in e.get("watch_notes", [])]))
    rows, seen, nused = [], set(), 0
    bdir = ROOT / "40_Reports" / "데일리브리핑"
    plan = []                                                    # (브리핑 파일, 표시, 며칠 전 수집분인가, 보충 풀인가)
    for k in range(2, 2 + max(a.days, WIDEN)):
        d = R - datetime.timedelta(days=k)
        plan.append((bdir / f"{d:%y_%m_%d} 데일리브리핑.md", f"{d:%m-%d}", k, False))
    # 보충 호(--backfill, 2026-12-08 사용자 지시 "필요해 만들어" — 컴퓨터가 꺼져 있던 날의 호를 뒤늦게 만들 때):
    # R-2 뒤에 만들어진 브리핑에 실렸더라도 발행일이 R-2 이하인 노트는 후보에 넣는다(그때 켜져 있었다면 R-2 까지 수집됐을 자료).
    cut = R - datetime.timedelta(days=2)
    nlate = 0
    if getattr(a, "backfill", False):
        for bf in sorted(bdir.glob("*데일리브리핑.md")):
            m = re.match(r"(\d\d)_(\d\d)_(\d\d) ", bf.name)
            if not m:
                continue
            try:
                bd = datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
            if bd > cut:
                plan.append((bf, f"{bd:%m-%d}+", 2, True))
    plan.sort(key=lambda x: not x[3])                            # 보충 풀(+)을 먼저 본다
    far = 1 + a.days
    import kiat_select as KS
    try:
        view = KS.vault_view(R)
    except Exception as e:
        view = None; print(f"# ! 이슈별 국내 자료 수를 세지 못했다({type(e).__name__}) — 4번 점수는 0으로 나온다")
    fails = collections.Counter()
    for bf, label, k, late in plan:
        if not late and k > 1 + a.days:
            if len(rows) >= ENOUGH:
                break
            far = k
        if not bf.exists():
            continue
        for stem in re.findall(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", bf.read_text(encoding="utf-8")):
            if stem in seen:
                continue
            seen.add(stem)
            if any(stem.startswith(u) or u.startswith(stem) for u in used):
                nused += 1; continue
            note = ROOT / "20_Notes" / (stem + ".md")
            if not note.exists():
                continue
            info = _note_info(note, R); info["brief"] = label; info["lag"] = k
            if late:                                             # 보충 풀: 발행일이 R-2 이하이고 정밀요약을 마친 노트만
                try:
                    pub = datetime.date.fromisoformat(info["date"][:10])
                except ValueError:
                    continue
                if pub > cut or front(note).get("status") != "detailed":
                    continue
                nlate += 1
            miss = [f for f in info["flags"] if f in FAIL]
            if miss:
                fails[miss[0]] += 1; continue
            info["b"] = KS.brief_of(stem, view) if view else dict(title=info["title"], one=info["one"], demand=0, ind=info["ind"], country="", issue="")
            info["score"] = KS.pre_score(info, info["b"])
            hit = None
            if gpt_items:                                        # GPT 가 이미 실은 자료와 같은 문서 — 후보에서 뺀다
                try:
                    hit = GB.match_adopted(info["url"], info["title"], info["date"], gpt_items)
                except Exception:
                    hit = None
            if hit:
                gpt_out.append((info, hit[0], hit[1])); continue
            rows.append(info)
    rows.sort(key=lambda r: (-r["score"], r["lag"], -r["pages"]))
    print(f"# KIAT 브리프 소재 후보 — 실행일 R={R}, 대상 브리핑 R-2~R-{far}, 조건을 지킨 후보 {len(rows)}건(이미 쓴 노트 {nused}건"
          f"{f' · GPT 가 실은 자료와 같은 문서 {len(gpt_out)}건' if gpt_out else ''} 제외)")
    if getattr(a, "backfill", False):
        print(f"# 보충 호: R-2({cut}) 뒤에 만들어진 브리핑에서 발행일이 {cut} 이하인 노트 {nlate}건을 함께 본다(브리핑 표시 끝의 '+'). "
              "여기 나열되지 않은 노트는 고르지 않는다.")
    if fails:
        print("# 조건 미달로 뺀 것: " + " · ".join(f"{k} {n}건" for k, n in fails.most_common()))
    print("# 대괄호 안은 채점표에 올릴 순서를 정하는 예비 점수다(낱말·분량·시점). 실제 점수는 규칙 §2.3 의 질문에 원문을 보고 답해 매긴다.")
    for r in rows[: a.top]:
        print(f"[{r['score']:>2}] {r['brief']} | {r['pages']:>3}쪽 {r['chars']:>7,}자 | 발행 {r['date'][:10]} | {r['src'][:18]} | {r['ind']} | {r['b'].get('country') or '-'}"
              f"{(' | ' + '·'.join(r['flags'])) if r['flags'] else ''}\n     노트: {r['stem']}\n     {r['one']}")
    # GPT 에이전트가 이미 실은 주제(2026-12-03 사용자 지시) — 같은 문서는 위에서 뺐고, 같은 사안을 다룬 다른 자료는 선정할 때 직접 뺀다
    for ln in gpt_notes:
        print(ln)
    if GB is not None:
        try:
            if gpt_out:
                print(f"# GPT 가 이미 실은 자료와 같은 문서라 후보에서 뺀 것 {len(gpt_out)}건 — 고르지 않는다:")
                for info, it, how in gpt_out:
                    print(f"#   노트: {info['stem']}\n#      ← {GB.adopted_line(it)} ({it['run_id']} {it['id']}) · {how}")
            lo = (R - datetime.timedelta(days=GB.TOPIC_DAYS)).isoformat()
            topics = [it for it in gpt_items if it["date"] >= lo]
            if topics:
                print(f"# GPT 가 최근 {GB.TOPIC_DAYS}일 호에 실은 주제 {len(topics)}건 — 같은 사안을 다룬 다른 자료도 고르지 않는다(규칙 §2.2 — 같은 발표·법령·보고서를 "
                      "다룬 다른 기관의 글, 같은 연재의 다른 편, 다른 언어판·요약본. 애매하면 다른 후보를 고른다):")
                for it in topics[:30]:
                    print(f"#   {it['date'][5:]} 호 {it['id']} | {it['title']}" + (f" | {it['org'][:40]}" if it["org"] else ""))
                    extra = " | ".join(x for x in ((f"원제: {it['orig'][:90]}" if it["orig"] else ""), it["url"]) if x)
                    if extra:
                        print(f"#        {extra}")
            else:
                last = gpt_items[0]["date"] if gpt_items else ""
                print(f"# GPT 가 최근 {GB.TOPIC_DAYS}일 호에 실은 주제: 없음"
                      + (f"(받아 둔 가장 최근 호 {last})" if last else f"(최근 {GB.SAME_DOC_DAYS}일 안에 받은 발행분 없음)"))
            GB.save_overlap("daily", R.isoformat(), [{"note": info["stem"], "title": info["title"], "gpt": f"{it['run_id']}/{it['id']}",
                                                      "label": GB.adopted_line(it), "how": how} for info, it, how in gpt_out])
        except Exception as e:
            print(f"# ! GPT 채택 주제 안내 실패({type(e).__name__}: {e}) — 위 후보 목록은 그대로 쓴다")
    if rows and not getattr(a, "no_sheet", False):
        try:
            KS.make_sheet(R.isoformat(), [dict(stem=r["stem"], pages=r["pages"], pdf=r["pdf"], date=r["date"]) for r in rows])
        except Exception as e:
            print(f"# ! 채점표를 만들지 못했다({type(e).__name__}: {e}) — 규칙 §2.3 으로 직접 견줘 고른다")
    if recent:
        print("# 최근 사용(주제·기관 중복 회피용):")
        for d, b, w in sorted(recent, key=lambda x: x[0])[-5:]:      # 기록 순서가 아니라 호 날짜 순(보충 호는 나중에 덧붙는다)
            print(f"#  {d} 브리프: {b} / 워치: {' ; '.join(w)}")


def cmd_check(a):
    src_sigs = set()        # 유효숫자 2자리 이상인 원문 수치
    src_round = set()       # 어림수(200·4,000·30 등)의 유효숫자 — 원문에 두 자리 이상 수로 있을 때만
    for f in a.sources:
        text = pathlib.Path(f).read_text(encoding="utf-8", errors="replace")
        for m in NUM.finditer(text):
            tok = m.group(0); s = sig(tok)
            if s:
                src_sigs.add(s)
                if len(tok.replace(",", "").replace(".", "")) >= 2:
                    src_round.add(s)
    lines = body_lines(pathlib.Path(a.manuscript), a.item)
    total = ok = allnum = 0
    miss = []
    for ln in lines:
        allnum += len(tokens(ln, every=True))
        for tok in tokens(ln, every=True):
            s = sig(tok); digits = len(tok.replace(",", "").replace(".", ""))
            if len(s) >= 2 or "." in tok:               # 일반 수치: 유효숫자 일치
                total += 1
                if s in src_sigs:
                    ok += 1
                else:
                    miss.append((tok, ln))
            elif digits >= 2:                           # 어림수(200항·30일·4,000억): 원문에 같은 유효숫자의 두 자리 이상 수가 있어야 함
                total += 1
                if s in src_round:
                    ok += 1
                else:
                    miss.append((tok, ln))
    chars = sum(len(l) for l in lines)
    rate = ok / total * 100 if total else 0.0
    dens = allnum / chars * 1000 if chars else 0.0
    print(f"수치 {allnum}개(연도·날짜 제외) · 대조 대상 {total}개 중 원문 확인 {ok}개 ({rate:.0f}%) · "
          f"수치 밀도 1,000자당 {dens:.1f}개 · 본문 {chars:,}자")
    if allnum == 0:
        print("⚠ 원고에 수치가 없다 — 원문에 수치가 있으면 대표 수치를 싣는다(사용자 실물: 항목당 평균 9개, 개념·전략형 원문만 예외)")
    elif total and rate < 80:
        print("⚠ 원문 확인율 80% 미만 — 요약 노트의 수치를 옮겼거나 환산·오기 가능성. 아래 수치를 원문에서 직접 찾아 확인·수정한다")
    seen = set()
    for tok, ln in miss:
        key = (tok, ln[:30])
        if key in seen:
            continue
        seen.add(key)
        i = ln.find(tok)
        print(f"  미확인 {tok:>10} … {ln[max(0, i - 28): i + len(tok) + 28]}")
    if miss:
        print("(미확인 = 원문 텍스트에 같은 유효숫자가 없음. 단위 환산·합산·도표 속 수치·한자 숫자일 수 있으니 원문 쪽을 직접 확인해 근거표에 적는다)")


def cmd_fit(a):
    """동향워치 원고 2건이 한 쪽에 들어가는지 생성기의 분량 추정으로 미리 본다(hwpx 를 만들지 않음)"""
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_kiat_hwpx as b
    d = b.parse_md(pathlib.Path(a.manuscript))
    if d.meta.get("group_by"):                # 주간 국내 동향워치: 한 쪽에 2건씩 — 쪽마다 판정
        for ln in b.length_report_pairs(d.groups):
            print(ln)
        return
    for ln in b.length_report(b.Doc(), d.groups)[1:]:
        print(ln)


# ───────────────────────── 문장별 검증 (2026-11-22 사용자 지시 "검증과 pdf는 너가 저런식으로 바꿔") ─────────────────────────
# GPT 에이전트의 선정목록처럼 **완성된 원고의 문장을 하나씩** 원문 위치와 대조해 판정을 남긴다.
#   verify-prep : 원고에서 문장(개조식 한 줄)을 뽑아 빈 검증표를 만든다(수치·영문 낱말이 나오는 후보 쪽을 미리 적어 준다)
#   pages       : 원문의 지정한 쪽을 출력한다 — 검증자가 원문을 다시 여는 유일한 길이고, 출력한 쪽이 kiat_verify_log.jsonl 에 남는다
#   verify      : 채워진 검증표를 기계 점검한다(문장 누락·낡은 행, 판정 어휘, 인용한 쪽에 그 수치가 있는지, 인용한 쪽을 실제로 열었는지)
# 판정은 사람이(=검증 에이전트가) 하고, 표가 원고·원문·열람 기록과 어긋나지 않는지는 이 도구가 본다.
VERDICTS = ("일치", "일치(환산)", "요약·재구성", "범위 한정", "교정", "편집자 서술")
V_HEAD = "| 검증 ID | 실제 원고 문장 | 원문 위치 | 판정 | 대조한 내용·범위 |"
VLOG = pathlib.Path(__import__("os").environ.get("POLICYWIKI_VERIFY_LOG") or (ROOT / "99_Logs" / "kiat_verify_log.jsonl"))   # 환경변수는 시험용
PAGES_MAX = 24000            # pages 한 번에 내보내는 최대 바이트(셸 도구 전달 한도 약 30KB 보다 작게)
_KUNIT = {"천": 10 ** 3, "만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
_KTOK = re.compile(r"(\d[\d,]*(?:\.\d+)?)(\s?)(조|억|만|천)?")
_EXPLAIN = re.compile(r"환산|합산|반올림|계산|도표|그림|차트|표\s?\d|막대|이미지|한자 숫자|서수")


def _vault_rel(p: pathlib.Path) -> str:
    try:
        return str(pathlib.Path(p).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def norm_unit(s: str) -> str:
    """원고 한 줄 ↔ 검증표의 '실제 원고 문장' 칸을 견주기 위한 정규화(줄머리 기호·표 이스케이프·공백 차이를 없앤다)"""
    import unicodedata
    s = unicodedata.normalize("NFC", s or "").replace("\\|", "|").replace("\\*", "*").replace("&#124;", "|")
    s = re.sub(r"^\s*(?:□|ㅇ|○|∙|·|-|–|\*)\s*", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def ms_units(md: pathlib.Path, item: int | None = None) -> list[tuple[str, str]]:
    """검증 단위 = 원고의 개조식 한 줄. [(묶음 이름, 줄)] — 정책브리프: 요약문·절(01…)·붙임의 표 제목 / 동향워치: item 번째 항목의 줄.
    제목 줄·작성 메모·참고문헌·표의 칸·'출처:' 줄은 단위가 아니다."""
    raw = pathlib.Path(md).read_text(encoding="utf-8")
    if raw.startswith("---"):
        raw = raw[raw.find("\n---", 3) + 4:]
    out, group, entry, on = [], "", 0, item is None
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s.startswith(">"):
            continue
        m = re.match(r"^(#{1,6})\s*(.*)$", s)
        if m:
            lv, text = len(m.group(1)), m.group(2).strip()
            if lv == 1:
                continue
            if text.startswith("참고문헌"):
                on, group = False, ""
                if item is None:
                    break
                continue
            if item is not None:
                entry += 1
                on, group = entry == item, ""
            else:
                on, group = True, ("붙임" if text.startswith("붙임") else text)
            continue
        if not on:
            continue
        if group == "붙임":
            if re.match(r"^<표\s*\d+>", s):
                out.append((group, s))
            continue
        if s.startswith("|") or s.startswith(("출처:", "자료:")) or re.match(r"^<표\s*\d+>", s):
            continue
        out.append((group, s))
    return out


def num_keys(line: str) -> tuple[list[str], list[str]]:
    """줄에 든 수치의 유효숫자 열쇠: (강한 열쇠 = 유효숫자 2자리 이상·소수, 약한 열쇠 = 유효숫자 1자리).
    연도·날짜는 뺀다(tokens 와 같은 규칙). '2만 5,000'·'1억 5,000만' 같은 우리말 단위 수는 합쳐서 본다(25,000 ↔ '25')."""
    t = re.sub(r"[’‘']\d{2}(?:[.~∼\-–/]\d{1,2}){0,2}\.?(?:월|일)?", " ", line)
    t = re.sub(r"(?<!\d)(?:19|20)\d{2}(?:년|[.\-/]\d{1,2}(?:[.\-/]\d{1,2})?\.?)?(?![\d,])", " ", t)
    t = re.sub(r"\d{1,2}월(?:\s*\d{1,2}일)?|\d{1,2}일", " ", t)
    t = re.sub(r"^(?:#+\s*)?\d{1,2}[.)]?\s", " ", t)
    vals = []            # [(값, 원 토큰에 소수점이 있는가, 원 토큰)]
    prev = None          # (끝 위치, 단위 크기) — 바로 앞 토큰이 단위를 달고 끝났을 때
    for m in _KTOK.finditer(t):
        tok, unit = m.group(1), m.group(3)
        try:
            v = float(tok.replace(",", ""))
        except ValueError:
            continue
        mult = _KUNIT.get(unit, 1)
        val = v * mult
        if prev and m.start() - prev[0] <= 1 and val < prev[1] and vals:      # '2만' + ' 5,000' → 25,000
            vals[-1] = (vals[-1][0] + val, False, vals[-1][2] + " " + m.group(0).strip())
        else:
            vals.append((val, "." in tok and not unit, m.group(0).strip()))
        prev = (m.end(), mult) if unit else None
    strong, weak = [], []
    for val, dec, _tok in vals:
        s = sig(("%.6f" % val).rstrip("0").rstrip(".")) if (dec or val != int(val)) else sig(str(int(val)))
        if not s:
            continue
        (strong if (len(s) >= 2) else weak).append(s)
    return strong, weak


def page_sigs(text: str) -> set:
    import unicodedata
    return {sig(m.group(0)) for m in NUM.finditer(unicodedata.normalize("NFKC", text))} - {""}


def source_of(note_arg: str):
    """노트 → (노트 경로, frontmatter, 쪽 목록, 단위('page'|'block')) — read_source 와 같은 쪽 나눔을 쓴다."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import read_source as RS
    note = find_note(note_arg)
    fm = front(note)
    src = (ROOT / fm.get("file", "")) if fm.get("file") else None
    if not src or not src.exists():
        sys.exit(f"원본 파일 없음: file: {fm.get('file', '')!r} (노트 {note.name})")
    pages, unit = RS.load_pages(src)
    return note, fm, pages, unit


def parse_pages(spec: str) -> list[int]:
    """'p.12', 'p.12~14', 'p.4·7·24-26', '‘권고’ 절(p.5)' 같은 글에서 쪽 번호를 모두 뽑는다."""
    out = []
    for m in re.finditer(r"p\.\s?((?:\d+(?:\s?[~∼\-–]\s?\d+)?)(?:\s?[·,]\s?(?:p\.\s?)?\d+(?:\s?[~∼\-–]\s?\d+)?)*)", spec or ""):
        for part in re.split(r"[·,]", m.group(1)):
            part = part.replace("p.", "").strip()
            lo, _, hi = re.sub(r"[~∼–]", "-", part).partition("-")
            try:
                a, b = int(lo), int(hi or lo)
            except ValueError:
                continue
            if 0 < a <= b <= a + 400:
                out += list(range(a, b + 1))
    return sorted(set(out))


def cmd_pages(a):
    """검증용: 원문의 지정한 쪽을 그대로 출력한다. 출력한 쪽만 kiat_verify_log.jsonl 에 남는다(검증표가 인용한 쪽을 실제로 열었는지의 근거).
    원고를 쓰기 위한 읽기는 read_source.py 다 — 이 명령의 출력은 '원문 열람' 열에 들어가지 않는다."""
    import datetime, json
    sys.path.insert(0, str(ROOT / "scripts"))
    import read_source as RS
    note, fm, pages, unit = source_of(a.note)
    want = [n for n in parse_pages("p." + a.pages.replace(" ", "")) if 1 <= n <= len(pages)]
    if not want:
        sys.exit(f"쪽 번호를 읽지 못했거나 범위 밖입니다(이 원문은 1~{len(pages)}쪽): {a.pages}")
    kind, why = RS.stdout_kind()
    head = f"# 검증용 원문 쪽 — {fm.get('title', note.stem)} ({len(pages)}쪽 중 요청 {RS.page_ranges(want)})\n"
    used, shown, buf = RS.blen(head), [], [head]
    for n in want:
        block = f"\n===== p.{n} =====\n{pages[n - 1]}\n"
        if shown and used + RS.blen(block) > PAGES_MAX:
            break
        buf.append(block); used += RS.blen(block); shown.append(n)
    rest = [n for n in want if n not in shown]
    sys.stdout.write("".join(buf))
    if rest:
        print(f"\n⚠ 한 번에 낼 수 있는 분량을 넘어 p.{RS.page_ranges(rest)} 는 내지 않았다 — 같은 명령으로 그 쪽만 다시 요청한다")
    sys.stdout.flush()
    if why:
        print(f"[검증 열람 기록 안 됨] {why}", file=sys.stderr)
        return
    kind2, why2 = RS.stdout_kind()          # 출력한 뒤 누적 크기 재확인(한 명령에 여러 번 묶어 부른 경우)
    if why2:
        print(f"[검증 열람 기록 안 됨] {why2}", file=sys.stderr)
        return
    VLOG.parent.mkdir(parents=True, exist_ok=True)
    with open(VLOG, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.datetime.now().isoformat(timespec="seconds"), "note": note.stem, "pages": shown,
                             "pages_total": len(pages), "bytes": used, "out": kind2}, ensure_ascii=False) + "\n")
    print(f"\n[검증 열람 기록] p.{RS.page_ranges(shown)} ({len(shown)}쪽) 기록됨")


def opened_pages(stem: str) -> set:
    import json, unicodedata
    out = set()
    if not VLOG.exists():
        return out
    want = unicodedata.normalize("NFC", stem)
    for ln in VLOG.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if unicodedata.normalize("NFC", str(e.get("note", ""))) == want:
            out.update(int(x) for x in e.get("pages", []))
    return out


def _cell(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("|", "\\|")).strip()


def cmd_verify_prep(a):
    """원고 → 빈 검증표. 정책브리프는 B01 한 묶음, 동향워치는 항목마다 W01·W02 …(--note 를 항목 순서대로 준다)."""
    md = pathlib.Path(a.manuscript)
    if not md.exists():
        sys.exit(f"원고 없음: {md}")
    out = pathlib.Path(a.out)
    if out.exists() and not a.force and V_HEAD in out.read_text(encoding="utf-8"):
        sys.exit(f"이미 검증표가 있습니다(덮어쓰려면 --force): {out}")
    raw = md.read_text(encoding="utf-8")
    is_brief = "정책브리프" in md.name
    R = (re.match(r"(\d{4}-\d{2}-\d{2})", md.name) or [None, ""])[1]
    L = [f"# {R} {'정책브리프' if is_brief else '동향워치'} 문장별 검증".strip(), "",
         "완성된 원고의 문장(개조식 한 줄)을 하나씩 원문의 해당 쪽과 다시 대조한 결과입니다. 원고를 쓴 작업과 따로 검증했습니다.", ""]
    if is_brief:
        m = re.search(r'^title:\s*"?(.*?)"?\s*$', raw, flags=re.M)
        items = [("B01", (m.group(1) if m else md.stem), None)]
    else:
        heads = [h for h in re.findall(r"^##\s+(.*)$", raw, flags=re.M) if not h.startswith("참고문헌")]
        items = [(f"W{i:02d}", re.sub(r"^\d\d\s+", "", h).strip(), i) for i, h in enumerate(heads, 1)]
    if getattr(a, "items", None) and not is_brief:                 # 항목 범위만(예: 6-10) — 묶음 번호는 원고에서의 순서 그대로
        mr = re.fullmatch(r"(\d+)(?:-(\d+))?", a.items.strip())
        if not mr:
            sys.exit("--items 는 '1-5' 또는 '7' 형식")
        lo, hi = int(mr.group(1)), int(mr.group(2) or mr.group(1))
        items = [x for x in items if lo <= x[2] <= hi]
        if not items:
            sys.exit(f"--items {a.items}: 그 범위의 항목이 원고에 없다")
    if len(a.note) != len(items):
        sys.exit(f"--note 는 항목 순서대로 {len(items)}개가 필요합니다(받은 것 {len(a.note)}개)")
    total = 0
    for (vid, title, item), note_arg in zip(items, a.note):
        note, fm, pages, unit = source_of(note_arg)
        keys = [page_sigs(t) for t in pages]
        lows = [t.lower() for t in pages]
        L += [f"## {vid} {title}", "",
              f"- 원고: {_vault_rel(md)}",
              f"- 노트: {note.stem}",
              f"- 원문: {fm.get('title', note.stem)} ({fm.get('series') or fm.get('source', '')}, {fm.get('date', '')[:10]}) — "
              f"{len(pages)}{'쪽' if unit == 'page' else '구간(웹 본문을 3,000자씩 나눈 번호)'}·{sum(len(t) for t in pages):,}자 · {fm.get('source_url', '')}",
              "- 원문 위치와 확인 범위: ", ""]
        last, n = None, 0
        for group, line in ms_units(md, item):
            if group != last:
                if last is not None:
                    L.append("")
                if group:
                    L += [f"**{group}**", ""]
                L += [V_HEAD, "|---|---|---|---|---|"]
                last = group
            n += 1
            strong, _weak = num_keys(line)
            terms = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}(?:\s[A-Za-z][A-Za-z\-]{2,}){0,3}", line)]
            score = {}
            for i, (ks, low) in enumerate(zip(keys, lows), 1):
                sc = sum(2 for k in strong if k in ks) + sum(1 for w in terms if w in low)
                if sc:
                    score[i] = sc
            top = sorted(sorted(score, key=lambda i: (-score[i], i))[:3])
            cand = ("후보 p." + "·".join(str(i) for i in top)) if top else "후보 없음(낱말로 찾기)"
            L.append(f"| {vid}-{n:02d} | {_cell(line)} | {cand} |  |  |")
        total += n
        L.append("")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"검증표 초안: {out} — {len(items)}묶음, 문장 {total}개")
    print("채우는 법: '원문 위치'(후보를 지우고 실제 쪽·절), '판정'(" + " / ".join(VERDICTS) + "), '대조한 내용·범위'를 줄마다 적고, "
          "묶음 머리의 '원문 위치와 확인 범위'를 쓴다. 원문 쪽은 `kiat_source_tool.py pages \"<노트>\" --pages 4,7-9` 로만 연다.")


def _split_row(ln: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", ln.strip())
    if cells and cells[0].strip() == "":
        cells = cells[1:]
    if cells and cells[-1].strip() == "":
        cells = cells[:-1]
    return [c.strip() for c in cells]


def parse_verify(path: pathlib.Path) -> list[dict]:
    """검증표 md → [{id, title, manuscript, note, scope, rows:[{vid, text, where, verdict, memo}]}]"""
    secs, cur = [], None
    for ln in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+([BW]\d\d)\s*(.*)$", ln)
        if m:
            cur = {"id": m.group(1), "title": m.group(2).strip(), "manuscript": "", "note": "", "scope": "", "source": "", "rows": []}
            secs.append(cur)
            continue
        if cur is None:
            continue
        m = re.match(r"^-\s*(원고|노트|원문|원문 위치와 확인 범위)\s*:\s*(.*)$", ln)
        if m:
            cur[{"원고": "manuscript", "노트": "note", "원문": "source", "원문 위치와 확인 범위": "scope"}[m.group(1)]] = m.group(2).strip()
            continue
        if ln.startswith("|") and not ln.startswith("|---") and "검증 ID" not in ln:
            c = _split_row(ln)
            if len(c) >= 5 and re.match(r"^[BW]\d\d-\d+", c[0]):
                cur["rows"].append({"vid": c[0], "text": c[1], "where": c[2], "verdict": c[3], "memo": " | ".join(c[4:])})
    return secs


def verify_section(sec: dict) -> dict:
    """한 묶음(B01·W01…)의 기계 점검. problems 가 비면 통과."""
    from collections import Counter
    res = {"id": sec["id"], "title": sec["title"], "units": 0, "rows": len(sec["rows"]), "verdicts": Counter(), "problems": [],
           "nums": 0, "nums_onpage": 0, "nums_explained": 0, "pages_cited": 0, "pages_opened": 0, "scope": sec.get("scope", "")}
    P = res["problems"]
    md = ROOT / sec["manuscript"] if sec.get("manuscript") else None
    if not md or not md.exists():
        P.append(f"원고 파일을 찾지 못함: {sec.get('manuscript')!r}")
        return res
    try:
        note, fm, pages, unit = source_of(sec["note"])
    except SystemExit as ex:
        P.append(f"원문을 찾지 못함: {ex}")
        return res
    item = int(sec["id"][1:]) if sec["id"].startswith("W") else None
    units = [norm_unit(t) for _g, t in ms_units(md, item)]
    res["units"] = len(units)
    by_text = {}
    for r in sec["rows"]:
        k = norm_unit(r["text"])
        if k in by_text:
            P.append(f"{r['vid']}: 같은 문장이 두 번 있음")
        by_text[k] = r
    miss = [u for u in units if u not in by_text]
    stale = [r["vid"] for k, r in by_text.items() if k not in units]
    for u in miss[:8]:
        P.append(f"검증표에 없는 원고 문장: {u[:60]}…")
    if len(miss) > 8:
        P.append(f"… 그 밖에 없는 문장 {len(miss) - 8}개")
    if stale:
        P.append("원고에 없는(고친 뒤 낡은) 행: " + ", ".join(stale[:12]))
    if not sec.get("scope"):
        P.append("'원문 위치와 확인 범위' 가 비어 있음")
    keys = [page_sigs(t) for t in pages]
    opened = opened_pages(note.stem)
    cited_all = set()
    for k, r in by_text.items():
        if k not in units:
            continue
        v = r["verdict"].strip()
        base = v if v == "일치(환산)" else re.sub(r"\s*\(.*\)\s*$", "", v)
        if v in ("", "확인 불가") or base not in VERDICTS:
            P.append(f"{r['vid']}: 판정 '{v or '(빈칸)'}' — " + ("근거를 못 찾은 문장은 원고에서 빼거나 고친다" if v == "확인 불가" else "쓸 수 있는 판정: " + " / ".join(VERDICTS)))
            continue
        res["verdicts"][base] += 1
        if len(r["memo"].strip()) < 4:
            P.append(f"{r['vid']}: '대조한 내용·범위' 가 비어 있음")
        where = r["where"].strip()
        cited = [] if where.startswith("후보") else parse_pages(where)
        if where.startswith("후보") or (not cited and base != "편집자 서술"):
            P.append(f"{r['vid']}: '원문 위치' 에 쪽 번호(p.N)가 없음")
            continue
        bad = [n for n in cited if not 1 <= n <= len(pages)]
        if bad:
            P.append(f"{r['vid']}: 없는 쪽 p.{bad[0]} (원문은 {len(pages)}쪽)")
            cited = [n for n in cited if 1 <= n <= len(pages)]
        cited_all.update(cited)
        if base == "편집자 서술" and not cited:
            continue
        strong, _weak = num_keys(r["text"])
        here = set().union(*(keys[n - 1] for n in cited)) if cited else set()
        for s in strong:
            res["nums"] += 1
            if s in here:
                res["nums_onpage"] += 1
            elif base in ("일치(환산)", "편집자 서술") or _EXPLAIN.search(r["memo"]):
                res["nums_explained"] += 1
            else:
                P.append(f"{r['vid']}: 수치(유효숫자 {s})가 인용한 쪽 p.{'·'.join(map(str, cited))} 글자층에 없음 — 쪽을 바로잡거나, "
                         "환산·도표 수치면 판정·비고에 그 사실을 적는다")
    res["pages_cited"] = len(cited_all)
    res["pages_opened"] = len(cited_all & opened)
    unopened = sorted(cited_all - opened)
    if unopened:
        P.append("검증 도구(pages)로 열지 않은 인용 쪽: p." + "·".join(map(str, unopened[:20])) + (" …" if len(unopened) > 20 else ""))
    return res


def verify_summary(res: dict) -> str:
    """선정목록·로그에 쓰는 한 줄 요약"""
    order = [v for v in VERDICTS if res["verdicts"].get(v)]
    done = sum(res["verdicts"].values())
    s = f"문장 {res['units']}개 중 {done}개 대조" + ("(" + ", ".join(f"{v} {res['verdicts'][v]}" for v in order) + ")" if order else "")
    if res["nums"]:
        s += f" · 수치 {res['nums']}개 중 {res['nums_onpage']}개를 인용한 쪽에서 확인"
        if res["nums_explained"]:
            s += f", {res['nums_explained']}개는 환산·도표 등 사유 기재"
    if res["pages_cited"]:
        s += f" · 인용한 원문 {res['pages_cited']}쪽 중 {res['pages_opened']}쪽을 검증 때 다시 엶"
    if res["problems"]:
        s += f" · 점검에서 걸린 것 {len(res['problems'])}건"
    return s


def verify_file(path: pathlib.Path) -> list[dict]:
    return [verify_section(s) for s in parse_verify(pathlib.Path(path))]


def cmd_verify(a):
    bad = 0
    for f in a.tables:
        secs = verify_file(pathlib.Path(f))
        if not secs:
            print(f"검증표 형식이 아님(## B01 / ## W01 묶음이 없음): {f}")
            bad += 1
            continue
        for r in secs:
            print(f"[{r['id']}] {r['title'][:50]} — {verify_summary(r)}")
            for p in r["problems"]:
                print(f"   ✖ {p}")
            bad += len(r["problems"])
    print("기계 점검 통과" if not bad else f"기계 점검에서 걸린 것 {bad}건 — 표나 원고를 고친 뒤 다시 돌린다")
    if bad:
        sys.exit(1)


def main(argv=None):
    ap = argparse.ArgumentParser(description="KIAT 브리프 원문 분석 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("note"); e.add_argument("--out", required=True); e.set_defaults(fn=cmd_extract)
    g = sub.add_parser("png"); g.add_argument("pdf"); g.add_argument("--pages", required=True); g.add_argument("--out", required=True)
    g.set_defaults(fn=cmd_png)
    c = sub.add_parser("check"); c.add_argument("manuscript"); c.add_argument("sources", nargs="+")
    c.add_argument("--item", type=int, default=None); c.set_defaults(fn=cmd_check)
    f = sub.add_parser("fit"); f.add_argument("manuscript"); f.set_defaults(fn=cmd_fit)
    k = sub.add_parser("candidates"); k.add_argument("--date", default=None); k.add_argument("--days", type=int, default=7)
    k.add_argument("--top", type=int, default=20); k.add_argument("--no-gpt-sync", action="store_true")
    k.add_argument("--no-sheet", action="store_true", help="채점표를 만들지 않는다(보기만)")
    k.add_argument("--backfill", action="store_true",
                   help="보충 호(꺼져 있던 날의 호를 뒤늦게 만들 때): R-2 뒤 브리핑에 실린 노트 중 발행일이 R-2 이하인 것도 후보에 넣는다")
    k.set_defaults(fn=cmd_candidates)
    vp = sub.add_parser("verify-prep"); vp.add_argument("manuscript"); vp.add_argument("--note", action="append", default=[], required=True)
    vp.add_argument("--out", required=True); vp.add_argument("--force", action="store_true")
    vp.add_argument("--items", default=None, help="동향워치 원고의 항목 범위만(예: 1-5) — --note 도 그 범위의 항목 수만큼")
    vp.set_defaults(fn=cmd_verify_prep)
    pg = sub.add_parser("pages"); pg.add_argument("note"); pg.add_argument("--pages", required=True); pg.set_defaults(fn=cmd_pages)
    vf = sub.add_parser("verify"); vf.add_argument("tables", nargs="+"); vf.set_defaults(fn=cmd_verify)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
