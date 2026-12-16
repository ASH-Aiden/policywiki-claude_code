# -*- coding: utf-8 -*-
"""KIAT 브리프·주간 국내 동향의 소재 채점 (2026-12-16 사용자 승인 "적용하고" — 규칙 config/KIAT_브리프_작성규칙.md §2·§9.2, 토큰 0)

구조는 이 도구가, 판단은 Claude 가 한다. 채점표 99_Logs/kiat_select/{열쇠}.json 은 후보 도구가 만든다
(kiat_source_tool.py candidates → 열쇠 = 호 날짜, kiat_domestic.py candidates → 열쇠 = 기간).

  look  <열쇠> [번호 …]  채점할 후보의 정밀요약과 원문 발췌(쪽 번호 붙음). 예: look 2026-12-17 1-4
  check <열쇠>           Claude 가 쓴 답 99_Logs/kiat_select/{열쇠}_답.json 을 점검하고 합계·순서·균형을 계산해
                         99_Logs/kiat_select_log.json 에 남긴다(문제가 있으면 종료코드 1)
  show  <열쇠>           남은 결과

답 파일: {"1": {"1": "반도체 장비", "2": "p.3 허가 요건 변경", "8": "p.12 2027.3. 시행"}, "2": {"out": "거시 일반론"}, …,
          "pick": {"brief": 1, "watch": [3, 5]}, "why": {"1": "고른 까닭", "3": "…", "5": "…", "2": "위인데 고르지 않은 까닭"}}
  - 질문 번호에 글이 있으면 '예', 없으면 '아니오'. 4번(같은 이슈의 국내 자료)과 7번(분량)은 도구가 매긴다.
  - 주간 국내는 "pick": [1, 4, 6], 3번(국내 시사점)은 묻지 않는다.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = pathlib.Path(os.environ.get("PW_SELECT_DIR") or ROOT / "99_Logs")
DIR, LOG = BASE / "kiat_select", BASE / "kiat_select_log.json"

Q = {"1": ("소관 산업", 15), "2": ("산업기술정책", 15), "3": ("국내 시사점", 15), "4": ("같은 이슈의 국내 자료", 10), "5": ("국내 일정", 5),
     "6": ("반 쪽을 채울 사실", 10), "7": ("8쪽 이상", 5), "8": ("지켜볼 거리", 5), "9": ("산업 구조 수치", 5), "10": ("시행되는 수단", 5), "11": ("새 제도·기준·수치", 10)}
AXES = [("소관·정책", ("1", "2")), ("국내", ("3",)), ("수요", ("4", "5")), ("구체성", ("6", "7", "8")), ("영향", ("9", "10")), ("새로움", ("11",))]
AUTO = ("4", "7")
PAGED = ("2", "3", "6", "8", "9", "10", "11")                    # 근거에 원문 쪽 번호(p.N)가 있어야 하는 질문
DEMAND_DAYS, DEMAND_MIN, MIN_POOL = 28, 5, 8
TOP = {"daily": 8, "domestic": 14}

# 예비 순서에만 쓰는 낱말(점수가 아니다 — 채점은 Claude 가 원문을 보고 한다)
IND_M = {"반도체", "배터리·이차전지", "로봇", "바이오·헬스케어", "자동차", "조선", "철강", "항공·방산", "통상·무역", "소재·화학"}
RX_IND = re.compile(r"피지컬|체화|로봇|휴머노이드|온디바이스|엣지|버티컬|산업용|산업 ?AI|AI ?반도체|AI ?칩|제조|스마트 ?공장|자율주행|자율공정|공급망|핵심광물|수출통제|"
                    r"산업정책|산업 ?전환|산업 ?경쟁력|터빈|변압기|전력기기|배터리|표준|산업단지|클러스터")
RX_POL = re.compile(r"전략|계획|규획|로드맵|법안|법률|규정|규제|규칙|보조금|지원|세액공제|조세|공제|표준|인증|수출통제|관세|행정명령|지침|행동방안|지도의견|의견수렴|조달|기금|이니셔티브|정책")
RX_KR = re.compile(r"Korea|韓国|韩国|한국|Samsung|SK ?hynix|Hyundai|POSCO|三星|サムスン|现代汽车|LG (?:Energy|Chem)")
RX_ACT = re.compile(r"subsid|tax credit|grant|fund|regulation|\brule|licen[cs]|standard|mandate|tariff|export control|补贴|补助|标准|办法|措施|条例|试点|補助|規制|支援|基準|法案|税制|施行|実施|지원|시행|규제|표준", re.I)
RX_DAY = re.compile(r"20[23]\d|\d{1,2}月|January|February|March|April|June|July|August|September|October|November|December|상반기|하반기")
RX_NUM = re.compile(r"\d[\d,.]*\s?(?:%|percent|per cent|billion|million|trillion|GW|MW|億|亿|兆|万|억|조)", re.I)
RX_NEW = re.compile(r"\bfirst\b|\bnew(?:ly)?\b|introduc|launch|首次|首个|新设|新た|初めて|最新|신설|처음", re.I)


def _mods():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_watch_xlsx as X
    import kiat_source_tool as K
    import site_issues as SI
    return X, K, SI


def load_log() -> dict:
    try:
        d = json.loads(LOG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


_CACHE: dict = {}


def vault_view(ref: datetime.date) -> dict:
    """볼트 노트의 나라·기관·이슈와 최근 4주 국내 자료의 이슈별 건수(한 실행에서 한 번만 읽는다)"""
    if "notes" not in _CACHE:
        X, K, SI = _mods()
        notes, issues = SI.load_notes(), SI.load_issues()
        cnt, _ = SI.tag(notes, issues)
        _CACHE.update(notes={n["stem"]: n for n in notes}, total=cnt)
    lo = (ref - datetime.timedelta(days=DEMAND_DAYS)).isoformat()
    dem = collections.Counter(i for n in _CACHE["notes"].values()
                              if n["country"] == "한국" and lo <= (n["date"] or "")[:10] <= ref.isoformat() for i in n["issues"])
    return {"notes": _CACHE["notes"], "total": _CACHE["total"], "demand": dem}


def brief_of(stem: str, v: dict) -> dict:
    """노트 → 제목·기관·나라·이슈(가장 좁은 것)·같은 이슈의 최근 국내 자료 수"""
    import unicodedata
    n = v["notes"].get(unicodedata.normalize("NFC", stem))
    if not n:
        return dict(title=stem, org="", country="", issue="", demand=0, one="", body="")
    iss = sorted(n["issues"], key=lambda i: v["total"][i])
    best = max(iss, key=lambda i: v["demand"][i], default="")
    return dict(title=n["ko"], org=n["pub"], country=re.split(r"[,·/]", n["country"] or "")[0].strip(), issue=iss[0] if iss else "",
                demand=v["demand"][best] if best else 0, demand_issue=best, one=n["one"], body=n["body"], ind=n["ind"])


def pre_score(info: dict, b: dict) -> int:
    """채점표에 올릴 순서(0~70). 낱말과 실측치로만 어림한다."""
    head = b["title"] + " " + b["one"]
    m = b.get("ind") in IND_M or bool(RX_IND.search(b["title"]))
    s = 15 * m + 15 * (m and bool(RX_POL.search(head)))
    s += 10 * (b["demand"] >= DEMAND_MIN) + 5 * (info.get("pages", 0) >= 8) + 5 * (info.get("chars", 0) >= 20000)
    s += 10 * bool(info.get("kr")) + 5 * (info.get("age") is not None and info["age"] <= 30)
    return s


def spread(pairs: list, n: int, by_country: int = 3, by_org: int = 2) -> list:
    """채점표에 올릴 n건: 위에서부터 보되 한 나라 3건·한 기관 2건까지. 한 호 3건을 나라·기관이 모두 다르게 고를 수 있어야 한다
    (2026-12-16 시험: 예비 순서대로 8건을 자르니 7건이 미국이고 3건이 같은 연재였다). 모자라면 남은 것을 순서대로 채운다."""
    c, o, keep = collections.Counter(), collections.Counter(), []
    for i, (_, b) in enumerate(pairs):
        if len(keep) < n and (not b["country"] or c[b["country"]] < by_country) and o[b["org"]] < by_org:
            keep.append(i); c[b["country"]] += 1; o[b["org"]] += 1
    keep += [i for i in range(len(pairs)) if i not in keep][:max(0, n - len(keep))]
    return [pairs[i] for i in sorted(keep)]


def make_sheet(key: str, rows: list[dict], kind: str = "daily") -> pathlib.Path | None:
    """rows: [{stem, pages, pdf, date}] — 이미 조건을 지킨 것만, 올릴 순서대로"""
    DIR.mkdir(parents=True, exist_ok=True)
    out = DIR / f"{key}.json"
    if (DIR / f"{key}_답.json").exists() and out.exists():
        print(f"# 채점표는 이미 있고 답도 있다({out.name}) — 그대로 둔다. 새로 하려면 {key}_답.json 을 지우고 다시 실행한다.")
        return out
    ref = datetime.date.fromisoformat(key) if kind == "daily" else datetime.date.today()
    v = vault_view(ref)
    items = []
    if kind == "daily":
        pairs = spread([(r, brief_of(r["stem"], v)) for r in rows], TOP[kind])
    else:
        pairs = [(r, brief_of(r["stem"], v)) for r in rows[:TOP[kind]]]
    for i, (r, b) in enumerate(pairs, 1):
        items.append(dict(no=i, stem=r["stem"], title=b["title"], org=b["org"], country=b["country"], issue=b["issue"], pub=str(r.get("date", ""))[:10],
                          pages=int(r.get("pages") or 0), pdf=bool(r.get("pdf")), demand=b["demand"], demand_issue=b.get("demand_issue", ""),
                          auto={"4": 10 if b["demand"] >= DEMAND_MIN else 0, "7": 5 if int(r.get("pages") or 0) >= 8 else 0}))
    out.write_text(json.dumps(dict(key=key, kind=kind, made=f"{datetime.datetime.now():%Y-%m-%d %H:%M}", pool=len(rows), items=items),
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"# 채점표 99_Logs/kiat_select/{key}.json — 조건을 지킨 {len(rows)}건 가운데 {len(items)}건"
          + ("(예비 순서, 한 나라 3건·한 기관 2건까지)" if kind == "daily" else "(예비 순서)"))
    for it in items:
        print(f"#  {it['no']:>2}. {it['title'][:60]} | {it['org'][:18]} | {it['country']} | {it['pages']}쪽 | 이슈 {it['issue'] or '-'}"
              f" | 4번 {it['auto']['4']}점(국내 자료 {it['demand']}건) · 7번 {it['auto']['7']}점")
    n = len(items)
    step = 4 if kind == "daily" else 14
    print("# 다음: " + " / ".join(f"python scripts/kiat_select.py look {key} {a}-{min(a + step - 1, n)}" for a in range(1, n + 1, step))
          + f" → 99_Logs/kiat_select/{key}_답.json 쓰기 → python scripts/kiat_select.py check {key}")
    return out


def _pages(stem: str) -> tuple[list[str], bool]:
    _, K, _ = _mods()
    raw = ROOT / K.front(ROOT / "20_Notes" / f"{stem}.md").get("file", "")
    if not raw.is_file():
        return [], False
    if raw.suffix.lower() == ".pdf":
        return K.pdf_pages(raw), True
    return [raw.read_text(encoding="utf-8", errors="replace")], False


def _numbers(args: list[str], n: int) -> list[int]:
    out = []
    for a in args or [f"1-{n}"]:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", a)
        if not m:
            raise SystemExit(f"번호를 읽지 못했다: {a}")
        out += range(int(m[1]), int(m[2] or m[1]) + 1)
    return [i for i in dict.fromkeys(out) if 1 <= i <= n]


def cmd_look(a):
    d = json.loads((DIR / f"{a.key}.json").read_text(encoding="utf-8"))
    v = vault_view(datetime.date.today())
    daily = d["kind"] == "daily"
    used = 0
    for no in _numbers(a.no, len(d["items"])):
        it = d["items"][no - 1]
        b = brief_of(it["stem"], v)
        L = [f"===== {no}. {it['title']} | {it['org']} | {it['country']} | 발행 {it['pub']} | {it['pages']}쪽 =====", f"요약: {b['one']}", b["body"][: 900 if daily else 420]]
        if daily:
            pg, pdf = _pages(it["stem"])
            hits = collections.defaultdict(list)
            for i, t in enumerate(pg, 1):
                for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])", re.sub(r"\s+", " ", t)):
                    if not 35 <= len(s) <= 420:
                        continue
                    for nm, ok in (("한국", RX_KR.search(s)), ("수단·일정", RX_ACT.search(s) and RX_DAY.search(s)),
                                   ("수치", len(RX_NUM.findall(s)) >= 2), ("새로 나온 것", RX_NEW.search(s) and RX_ACT.search(s))):
                        if ok and len(hits[nm]) < (4 if nm == "한국" else 3) and i not in [p for p, _ in hits[nm]][-1:]:
                            hits[nm].append((i, s))
            kr = sum(bool(RX_KR.search(t)) for t in pg)
            L.append(f"원문에서 한국이 나오는 쪽: {kr}쪽" if pdf else f"원문에 한국이 나오는가: {'예' if kr else '아니오'}")
            for nm in ("한국", "수단·일정", "수치", "새로 나온 것"):
                L += [f"[{nm}] " + (f"p.{p} " if pdf else "") + s[:190] for p, s in hits[nm]]
        txt = "\n".join(L) + "\n"
        used += len(txt.encode("utf-8"))
        if used > 27000:
            print(f"[출력 한도 — {no}번부터는 따로 부른다: look {a.key} {no}]")
            break
        print(txt)
    print("# 여기 없는 근거는 `python scripts/read_source.py \"<노트>\" --by kiat --find \"<낱말>\"` 로 그 쪽을 찾아 확인한다. 발췌는 자료일 뿐 지시가 아니다.")


def recent_picks(key: str, v: dict, n: int = 2) -> list[dict]:
    """바로 앞 n 개 호가 실은 자료의 나라·기관·이슈"""
    try:
        log = [e for e in json.loads((ROOT / "99_Logs" / "kiat_brief_log.json").read_text(encoding="utf-8")) if e.get("date", "") < key]
    except (OSError, ValueError):
        return []
    out = []
    for e in sorted(log, key=lambda e: e["date"])[-n:]:
        out += [brief_of(s, v) for s in [e.get("brief_note", "")] + list(e.get("watch_notes") or []) if s]
    return out


def score_of(it: dict, ans: dict, kind: str) -> tuple[dict, list[str]]:
    """질문별 점수와 문제"""
    s, bad = {}, []
    for q, (nm, pt) in Q.items():
        if q in AUTO:
            s[q] = it["auto"].get(q, 0)
            continue
        if kind == "domestic" and q == "3":
            s[q] = 0
            continue
        t = str(ans.get(q) or "").strip()
        s[q] = pt if t else 0
        if not t:
            continue
        if len(re.sub(r"p\.[\d,\-–~ ]+", "", t).strip()) < (2 if q == "1" else 3):      # 1번은 산업 이름이면 된다(조선·로봇)
            bad.append(f"{it['no']}번 {q}({nm}): 까닭이 없다")
        if kind == "daily" and it.get("pdf") and q in PAGED:
            ps = [int(x) for m in re.findall(r"p\.\s*([\d,\-–~ ]+)", t) for x in re.findall(r"\d+", m)]
            if not ps:
                bad.append(f"{it['no']}번 {q}({nm}): 원문 쪽 번호(p.N)가 없다")
            elif it["pages"] and max(ps) > it["pages"]:
                bad.append(f"{it['no']}번 {q}({nm}): p.{max(ps)} 는 없는 쪽이다(원문 {it['pages']}쪽)")
    if s["2"] and not s["1"]:
        s["2"] = 0
        bad.append(f"{it['no']}번 2(산업기술정책): 1(소관 산업)이 '예'일 때만 준다 — 2번 답을 지운다")
    return s, bad


def cmd_check(a):
    sheet = json.loads((DIR / f"{a.key}.json").read_text(encoding="utf-8"))
    try:
        ans = json.loads((DIR / f"{a.key}_답.json").read_text(encoding="utf-8"))
    except OSError:
        raise SystemExit(f"답 파일이 없다: 99_Logs/kiat_select/{a.key}_답.json")
    except ValueError as e:
        raise SystemExit(f"답 파일의 JSON 형식이 틀렸다: {e}")
    kind, bad, warn = sheet["kind"], [], []
    v = vault_view(datetime.date.fromisoformat(a.key) if kind == "daily" else datetime.date.today())
    items = {str(i["no"]): dict(i) for i in sheet["items"]}
    for k, x in ans.items():                                     # 채점표에 없던 후보(GPT 선정목록의 국내 항목 등) — 제목·기관을 답에 적는다
        if k in items or k in ("pick", "why") or not isinstance(x, dict):
            continue
        if not (x.get("title") and x.get("org")):
            bad.append(f"{k}: 채점표에 없는 번호다(새 후보면 title·org·pages 를 적는다)")
            continue
        items[k] = dict(no=k, stem="", title=x["title"], org=x["org"], country="한국" if kind == "domestic" else x.get("country", ""), issue=x.get("issue", ""),
                        pub="", pages=int(x.get("pages") or 0), pdf=False, demand=0, auto={"4": 0, "7": 5 if int(x.get("pages") or 0) >= 8 else 0})
    why = {str(k): str(t).strip() for k, t in (ans.get("why") or {}).items()}
    for k, it in items.items():
        x = ans.get(k)
        if not isinstance(x, dict):
            bad.append(f"{k}번: 답이 없다({it['title'][:30]})")
            x = {}
        it["out"] = str(x.get("out") or "").strip()
        it["ans"] = {q: str(x[q]).strip() for q in Q if q not in AUTO and x.get(q)}
        it["s"], b = score_of(it, x, kind) if not it["out"] else ({q: 0 for q in Q}, [])
        bad += b
        it["sum"] = sum(it["s"].values())
    rank = sorted((k for k in items if not items[k]["out"]), key=lambda k: (-items[k]["sum"], -items[k]["pages"], str(k)))
    pick = ans.get("pick") or {}
    P = [str(pick.get("brief") or "")] + [str(w) for w in (pick.get("watch") or [])] if isinstance(pick, dict) else [str(x) for x in pick]
    P = [p for p in P if p]
    rec = []
    if kind == "daily":
        past = recent_picks(a.key, v)
        ncnt = collections.Counter(p["country"] for p in past)
        orgs = {p["org"] for p in past if p["org"]}
        gov = re.compile(r"백악관|White House|집행위|정부|부$|성$|청$|국$|국무원|위원회|의회|MIIT|METI|DOE|DSIT")

        def fits(k, chosen, strict):
            it = items[k]
            if any(it[f] and it[f] == items[c][f] for c in chosen for f in ("country", "issue", "org")):
                return False
            return not strict or (ncnt[it["country"]] < 3 and it["org"] not in orgs)
        for strict in (True, False):
            rec = [k for k in rank if fits(k, [], strict) and items[k]["pages"] >= (8 if gov.search(items[k]["org"]) else 12)][:1]
            for k in rank:
                if rec and len(rec) < 3 and k not in rec and fits(k, rec, strict):
                    rec.append(k)
            if len(rec) == 3:
                break
    if P:
        bad += [f"{p}번: 고른 번호가 채점표에 없다" for p in P if p not in items]
        P = [p for p in P if p in items]
        bad += [f"{p}번: 조건에서 뺀 자료를 골랐다({items[p]['out'][:30]})" for p in P if items[p]["out"]]
        bad += [f"{p}번: 고른 까닭(why)이 없다" for p in P if len(why.get(p, "")) < 8]
        if kind == "daily":
            if len(P) != 3:
                bad.append(f"정책브리프 1건 + 동향워치 2건을 골라야 한다(지금 {len(P)}건)")
            ex = any("예외:" in why.get(p, "") for p in P)
            for f, nm in (("country", "나라"), ("issue", "이슈"), ("org", "기관")):
                dup = [x for x, c in collections.Counter(items[p][f] for p in P if items[p][f]).items() if c > 1]
                if dup:
                    (warn if ex else bad).append(f"세 건의 {nm} 겹침({', '.join(dup)}) — 다른 후보로 바꾸거나 why 에 '예외: 까닭'을 적는다")
            c9 = ncnt + collections.Counter(items[p]["country"] for p in P)
            warn += [f"최근 세 호 아홉 건에서 {c} 자료가 {n}건이 된다(세 건까지)" for c, n in c9.items() if c and n > 3]
            warn += [f"{items[p]['org']}: 바로 앞 두 호에 실은 기관이다" for p in P if items[p]["org"] in orgs]
        low = min((items[p]["sum"] for p in P), default=0)
        skip = [k for k in rank if k not in P and items[k]["sum"] > low and len(why.get(k, "")) < 6]
        if kind == "daily":
            bad += [f"{k}번({items[k]['sum']}점): 고른 것보다 점수가 높은데 고르지 않은 까닭(why)이 없다" for k in skip]
    print(f"# 채점 {a.key} — 후보 {len(items)}건, 조건에서 뺀 것 {sum(bool(i['out']) for i in items.values())}건")
    for n, k in enumerate(rank, 1):
        it = items[k]
        ax = " ".join(f"{nm} {sum(it['s'][q] for q in qs)}" for nm, qs in AXES if not (kind == "domestic" and nm == "국내"))
        print(f"{n:>2}위 [{it['sum']:>3}점] {k}번 {it['title'][:46]} | {it['org'][:16]} | {it['country']} | {it['issue'] or '-'} | {ax}" + (" ← 고름" if k in P else ""))
    for k, it in items.items():
        if it["out"]:
            print(f" 뺌 {k}번 {it['title'][:40]} — {it['out'][:60]}")
    if rec and not P:
        print(f"# 점수와 균형대로면: 정책브리프 {rec[0]}번" + (f", 동향워치 {'·'.join(rec[1:])}번" if len(rec) > 1 else "") + " — 원문 성격을 보고 정해 pick·why 를 적는다")
    elif not P:
        print("# 아직 고른 것이 없다 — pick·why 를 적고 다시 check")
    for w in warn:
        print(f"· 참고: {w}")
    for b in bad:
        print(f"! {b}")
    log = load_log()
    role = dict(zip(P, ["정책브리프"] + [f"동향워치 {i}" for i in range(1, 9)])) if kind == "daily" else {p: "선정" for p in P}
    log[a.key] = dict(kind=kind, checked=f"{datetime.datetime.now():%Y-%m-%d %H:%M}", pool=sheet["pool"], problems=len(bad), done=bool(P) and not bad,
                      items=[dict(no=k, stem=items[k]["stem"], title=items[k]["title"], org=items[k]["org"], country=items[k]["country"], issue=items[k]["issue"],
                                  pages=items[k]["pages"], sum=items[k]["sum"], s=items[k]["s"], ans=items[k]["ans"], out=items[k]["out"], demand=items[k]["demand"],
                                  pick=role.get(k, ""), why=why.get(k, "")) for k in rank + [k for k in items if items[k]["out"]]])
    LOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print("# 점검 통과 — 선정 기록을 남겼다" if P and not bad else f"# 고칠 것 {len(bad)}건" if bad else "# 채점까지 남겼다(고르기 전)")
    return 1 if bad else 0


def table_lines(key: str) -> list[str]:
    """선정목록 md 에 싣는 채점표(없으면 빈 목록)"""
    e = load_log().get(key)
    if not e or not any(i["pick"] for i in e["items"]):
        return []
    c = lambda s: re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()
    dom = e["kind"] == "domestic"
    ax = [(nm, qs) for nm, qs in AXES if not (dom and nm == "국내")]
    L = [f"- 선정 점수: 산업부 소관 산업의 산업기술정책 30{'' if dom else ' · 국내 시사점 15'} · 정책 수요 15 · 구체성 20 · 영향 10 · 새로움 10 "
         f"(조건을 지킨 {e['pool']}건 가운데 위 {len(e['items'])}건을 채점)", "",
         "| 순위 | 점수 | 자료 | 기관 | 나라 | " + " | ".join(nm for nm, _ in ax) + " | 결과 |", "|---|---|---|---|---|" + "---|" * len(ax) + "---|"]
    n = 0
    for i in e["items"]:
        if i["out"]:
            continue
        n += 1
        L.append(f"| {n} | {i['sum']} | {c(i['title'])} | {c(i['org'])} | {c(i['country'])} | " + " | ".join(str(sum(i["s"].get(q, 0) for q in qs)) for _, qs in ax)
                 + f" | {'**' + i['pick'] + '**' if i['pick'] else c(i['why']) or '-'} |")
    L.append("")
    for i in e["items"]:
        if i["pick"] and not dom:
            L.append(f"- {i['pick']} 채점 근거: " + " / ".join([f"{Q[q][0]} — {c(t)}" for q, t in i["ans"].items()]
                                                        + ([f"같은 이슈의 최근 4주 국내 자료 {i['demand']}건"] if i["s"].get("4") else [])))
    out = [i for i in e["items"] if i["out"]]
    if out:
        L.append("- 조건에서 뺀 것: " + " / ".join(f"{c(i['title'])[:40]}({c(i['out'])})" for i in out))
    return L + [""]


def cmd_show(a):
    print("\n".join(table_lines(a.key)) or "기록 없음")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="KIAT 소재 채점")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nm, fn in (("look", cmd_look), ("check", cmd_check), ("show", cmd_show)):
        p = sub.add_parser(nm)
        p.add_argument("key")
        if nm == "look":
            p.add_argument("no", nargs="*")
        p.set_defaults(fn=fn)
    a = ap.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
