# -*- coding: utf-8 -*-
"""kiat_eval.py - KIAT 원고의 '편집 평가' 도구 (토큰 0, LLM 미사용)

2026-11-23 사용자 지시: "오늘 만든 보고서를 너가 평가해봐 … 앞으로 평가 프로토콜도 추가하여 너가 봤을 때 그게 구리면 더욱 더 수정하는 등
한 단계 더 삽입해" → 원고 작성과 문장별 검증 사이에 **편집 평가 → (미달이면) 보완 → 재평가** 단계를 둔다.
문장별 검증은 '원문과 같은가'를 보고, 편집 평가는 '실을 만한 글인가'를 본다(소재·핵심 파악·구체성·구조·문장·형식, 정책브리프는 시사점까지).

  python scripts/kiat_eval.py metrics "<원고 md>"
      기계 지표만 본다(분량·수치 밀도·라벨·막연한 줄·서술형 종결·위계·제목 폭 …). ⚠ 는 해당 차원에 4점 이상을 줄 수 없다는 표시다.
  python scripts/kiat_eval.py prep "<원고 md>" [--round 1] [--units E02,E05] [--out <평가표>]
      평가표(단위마다 기계 지표 + 빈 점수표)를 만든다. 단위 = 정책브리프 1편(E01) 또는 동향워치 항목마다(E01, E02 …).
      기본 위치: 99_Logs/kiat_eval/{R}_정책브리프_{N}차.md · {R}_동향워치_{N}차.md · 국내_{기간}_{N}차.md
  python scripts/kiat_eval.py check "<평가표>" [...]
      평가표를 점검하고(점수·근거·약한 곳 인용) 단위마다 판정(통과 / 다듬기 / 다시 쓰기 / 교체)을 적는다. 결과는 99_Logs/kiat_eval_log.jsonl 에 남는다.
  python scripts/kiat_eval.py summary <R(YYYY-MM-DD) | 국내_기간>
      그 호의 평가 요약 한 줄(기록·메일 선정목록·사이트에 쓰는 문구)

규칙 문서: config/KIAT_브리프_작성규칙.md §10 (편집 평가)
"""
import argparse
import datetime
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_kiat_hwpx as B  # noqa: E402
import kiat_source_tool as K  # noqa: E402

EVAL_DIR = ROOT / "99_Logs" / "kiat_eval"
ELOG = pathlib.Path(__import__("os").environ.get("POLICYWIKI_EVAL_LOG") or (ROOT / "99_Logs" / "kiat_eval_log.jsonl"))   # 환경변수는 시험용
DIMS = ["소재", "핵심 파악", "구체성", "구조", "문장", "형식·분량"]
DIMS_BRIEF = DIMS + ["시사점"]
T_HEAD = "| 차원 | 점수 | 근거 |"
PASS_AVG, PASS_MIN = 4.2, 4          # 통과: 평균 4.2 이상이고 모든 차원 4점 이상
TRIM_AVG, TRIM_MIN = 3.6, 3          # 다듬기: 평균 3.6 이상이고 모든 차원 3점 이상(약한 곳만 고친다)
VAGUE_END = re.compile(r"(강화|확대|추진|마련|지원|활성화|고도화|제고|개선|촉진|도모|모색|구축|조성|육성|유도|정비|확충|대응)(\s*(필요|예정|계획|방침))?\s*$")
DECL_END = re.compile(r"(?:[았었였했됐]다|한다|된다|이다|있다|없다|는다|습니다|입니다)\.?\s*$")
KOREA_RX = re.compile(r"시사점|우리나라|국내(?:는|도|에서는)|한국(?:은|도)\s.{0,30}필요")
RHET_RX = re.compile(r"기대된다|기대됨|박차|밝혔다|강조했다|라고 말했다|시사점")
LABEL_RX = re.compile(r"^\(([^()]{1,26})\)\s")
END_OK = re.compile(r"필요|제언|전망|평가|권고|과제|제시|계획|예정|추진|시행|확정|완료|우려|가능성|주문|제안")


def nsp(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def lines_of(blocks: list) -> list:
    """블록 → [(단계 0~3, 글)] — 표·출처 줄은 뺀다"""
    return [(int(b[1]), B.clean(str(b[2]))) for b in blocks if b[0] == "line" and len(b) > 2]


def nums(text: str) -> tuple[list, list]:
    try:
        return K.num_keys(text)
    except Exception:
        return [], []


def stat(lines: list, skip_first_label: bool = False) -> dict:
    """줄 묶음의 기계 지표"""
    chars = sum(len(t) for _l, t in lines)
    nnum = sum(len(s) + len(w) for s, w in (nums(t) for _l, t in lines))
    head = [(l, t) for i, (l, t) in enumerate(lines) if l in (0, 1) and not (skip_first_label and i == 0)]
    labeled = sum(1 for _l, t in head if (m := LABEL_RX.match(t)) and not re.fullmatch(r"[\d’'.~\-년월일 ]+", m.group(1)))
    body = [(l, t) for l, t in lines if l in (0, 1, 2)]
    vague = [t for _l, t in body if not any(nums(t)) and not re.search(r"[A-Za-z]{2,}|[‘「“\"]", t) and VAGUE_END.search(t)]
    decl = [t for _l, t in lines if DECL_END.search(t)]
    longl = [t for _l, t in lines if len(t) > 150]
    orphan = []
    for i, (l, t) in enumerate(lines):
        if l == 2:
            prev = next((pl for pl, _pt in reversed(lines[:i]) if pl < 2), None)
            if prev == 0:
                orphan.append(t)
    cnt = {}
    for _l, t in lines:
        for k in set(nums(t)[0]):
            cnt[k] = cnt.get(k, 0) + 1
    return {"chars": chars, "paras": len(lines), "nums": nnum, "density": (nnum * 1000 / chars) if chars else 0.0,
            "head": len(head), "labeled": labeled, "vague": vague, "body": len(body), "decl": decl, "long": longl,
            "orphan": orphan, "dup": cnt, "notes": sum(1 for l, _t in lines if l == 3)}


def load(md: pathlib.Path) -> dict:
    """원고 → {kind, R/key, units:[{id, title, tag, group, lines, parts}], doc}"""
    d = B.parse_md(md)
    name = md.name
    if d.meta.get("group_by"):
        kind = "domestic"
    elif "정책브리프" in name or (d.summary and d.sections):
        kind = "brief"
    else:
        kind = "watch"
    mk = re.search(r"(\d{8}-\d{4})", name)
    mr = re.match(r"(\d{4}-\d{2}-\d{2})", name)
    ident = f"국내_{mk.group(1)}" if (kind == "domestic" and mk) else (mr.group(1) if mr else md.stem)
    units = []
    if kind == "brief":
        parts = [("요약문", lines_of(d.summary))] + [(B.clean(t), lines_of(b)) for t, _tag, b in d.sections]
        units.append({"id": "E01", "title": d.meta.get("title") or md.stem, "tag": "", "group": "", "parts": parts,
                      "lines": [x for _n, ls in parts[1:] for x in ls],
                      "tables_in_body": sum(1 for _t, _g, b in d.sections for x in b if x[0] == "table"),
                      "appendix": len(d.appendix), "app_tables": sum(1 for _t, b in d.appendix for x in b if x[0] == "table")})
    else:
        groups = d.groups or ([("", d.sections)] if d.sections else [])
        n = 0
        for g, entries in groups:
            for t, tag, b in entries:
                n += 1
                units.append({"id": f"E{n:02d}", "title": B.clean(t), "tag": tag or "", "group": g, "lines": lines_of(b), "parts": []})
    return {"kind": kind, "ident": ident, "units": units, "doc": d, "md": md, "raw": md.read_text(encoding="utf-8")}


def recent_topics(ident: str) -> list:
    """최근 5회 일간 브리프의 제목(소재가 겹치는지 보라고)"""
    out = []
    try:
        log = json.loads((ROOT / "99_Logs" / "kiat_brief_log.json").read_text(encoding="utf-8"))
        for e in sorted([x for x in log if isinstance(x, dict) and x.get("status") == "ok" and str(x.get("date", "")) < ident],
                        key=lambda x: x["date"], reverse=True)[:5]:
            ts = []
            for m in e.get("manuscripts", []):
                p = ROOT / m
                if not p.exists():
                    continue
                dd = B.parse_md(p)
                if "정책브리프" in p.name:
                    ts.append("[브리프] " + (dd.meta.get("title") or p.stem))
                else:
                    ts += ["[워치] " + B.clean(t) for _g, es in (dd.groups or [("", dd.sections)]) for t, _tag, _b in es]
            if ts:
                out.append(f"{e['date'][5:]}: " + " / ".join(ts))
    except Exception:
        pass
    return out


def unit_metrics(kind: str, u: dict, doc) -> tuple[list, dict]:
    """단위의 지표 줄과 차원별 ⚠ 사유 {차원: [사유]}"""
    L, W = [], {}

    def warn(dim, msg):
        W.setdefault(dim, []).append(msg)

    s = stat(u["lines"], skip_first_label=(kind != "brief"))
    if kind == "brief":
        parts = u["parts"]
        summ = stat(parts[0][1])
        nbox = sum(1 for l, _t in parts[0][1] if l == 0)
        L.append(f"- 요약문: {summ['chars']:,}자(기준 900~1,100) · □ {nbox}개(기준 4개 안팎) · 라벨 {summ['labeled']}개(기준 0)")
        if not 850 <= summ["chars"] <= 1150:
            warn("형식·분량", f"요약문 {summ['chars']:,}자(900~1,100 밖)")
        if not 3 <= nbox <= 5:
            warn("형식·분량", f"요약문 □ {nbox}개")
        secs = parts[1:]
        tot = sum(sum(len(t) for _l, t in ls) for _n, ls in secs)
        L.append(f"- 본문: {tot:,}자(기준 5,500~6,200) · 절 {len(secs)}개(기준 6~7) — "
                 + " / ".join(f"{n[:14]} {sum(len(t) for _l, t in ls):,}" for n, ls in secs))
        if not 5300 <= tot <= 6400:
            warn("형식·분량", f"본문 {tot:,}자(5,500~6,200 밖)")
        if secs:
            intro, concl = secs[0], secs[-1]
            ic, cc = sum(len(t) for _l, t in intro[1]), sum(len(t) for _l, t in concl[1])
            if not 650 <= ic <= 950:
                warn("형식·분량", f"서론 {ic:,}자(700~900 밖)")
            if not 500 <= cc <= 760:
                warn("형식·분량", f"결론 {cc:,}자(550~700 밖)")
            last_box = next((t for l, t in reversed(intro[1]) if l == 0), "")
            if not ("바탕으로" in last_box and "정리" in last_box):
                warn("구조", "서론 마지막 □ 가 '「…」 보고서를 바탕으로 …를 요약·정리' 꼴이 아님")
            dom = [t for l, t in concl[1] if l == 0 and re.match(r"^(국내는|우리나라는|우리나라도|국내도)", t)]
            sub = 0
            if dom:
                idx = [i for i, (l, t) in enumerate(concl[1]) if l == 0 and t == dom[-1]][-1]
                for l, _t in concl[1][idx + 1:]:
                    if l == 0:
                        break
                    sub += 1 if l == 1 else 0
            L.append(f"- 결론: 국내 시사점 □ {len(dom)}개(기준 1) · 그 아래 ㅇ {sub}개(기준 1~2)")
            if len(dom) != 1 or not 1 <= sub <= 2:
                warn("시사점", f"국내 시사점 □ {len(dom)}개·ㅇ {sub}개(기준 □ 1·ㅇ 1~2)")
        tl = len(u["title"])
        L.append(f"- 제목: {tl}자(기준 20~26, 최대 35)" + (" · 「」 포함" if "「" in u["title"] else ""))
        if tl > 35 or "「" in u["title"]:
            warn("형식·분량", "제목이 길거나 「」 포함")
        if u.get("tables_in_body"):
            warn("형식·분량", f"본문 절에 표 {u['tables_in_body']}개(표는 붙임으로)")
        L.append(f"- 붙임: {u.get('appendix', 0)}개 절 · 표 {u.get('app_tables', 0)}개(기준 1~2)")
        ratio = s["labeled"] / s["head"] if s["head"] else 0
        L.append(f"- 라벨: 본문 □·ㅇ {s['head']}줄 중 {s['labeled']}줄({ratio:.0%}, 실물 약 57%) · 주석(*) {s['notes']}개(문단 {s['paras']}개 — 실물은 4문단에 1개꼴)")
        if ratio < 0.4:
            warn("구조", f"라벨 붙은 □·ㅇ {ratio:.0%}")
        if s["paras"] >= 30 and s["notes"] < s["paras"] / 10:
            warn("문장", f"주석(*) {s['notes']}개 — 낯선 개념·기관·제도 풀이가 적다(실물은 4문단에 1개꼴, 문단 {s['paras']}개면 {s['paras'] // 4}개 안팎)")
        dup = sorted(((k, c) for k, c in s["dup"].items() if c >= 2 and len(k) >= 3), key=lambda x: -x[1])[:6]
    else:
        lo, hi, wlo, whi = (480, 620, 360, 680) if kind == "domestic" else (550, 650, 470, 720)
        tcp, tu = B.title_fit(u["title"], u["tag"] or None)
        L.append(f"- 분량: {s['chars']:,}자(기준 {lo}~{hi}) · 문단 {s['paras']}개(기준 7~9) · 제목 {len(u['title'])}자·실폭 {tu:.1f}/29.8"
                 + ("" if u["tag"] else " · 출처 괄호 없음"))
        if not wlo <= s["chars"] <= whi:
            warn("형식·분량", f"{s['chars']:,}자(기준 {lo}~{hi})")
        if tu > 29.8 or not u["tag"]:
            warn("형식·분량", "제목이 한 줄을 넘거나 출처 괄호가 없음")
        first = u["lines"][0] if u["lines"] else (9, "")
        fnum = nums(first[1])[0]
        L.append(f"- 첫 □: {len(first[1])}자(기준 60~140)" + (f" · 수치 {len(fnum)}개(기준 0)" if fnum else " · 수치 없음"))
        if first[0] != 0:
            warn("구조", "첫 줄이 □ 가 아님")
        if fnum and kind == "watch":
            warn("구조", "첫 □ 에 수치가 있음")
        npat = bool(re.search(r"\d\s?대\s|[①-⑩]", " ".join(t for _l, t in u["lines"])))
        if s["nums"] < 6 and not npat:
            warn("구체성", f"수치 {s['nums']}개(수치형이면 6개 이상, 개념형이면 'N대 ○○' 틀)")
        last = next((t for l, t in reversed(u["lines"]) if l in (0, 1)), "")
        if last and not END_OK.search(last[-40:]):
            L.append(f"- 끝맺음 확인: 마지막 ㅇ 가 제언·전망·일정 꼴이 아닐 수 있음 — `{last[:40]}…`")
        rx = RHET_RX if kind == "domestic" else KOREA_RX
        hits = [t for _l, t in u["lines"] if rx.search(t)]
        if hits:
            what = "보도자료 수사·발언 인용·시사점" if kind == "domestic" else "한국 시사점·작성자 평가(원문이 한국을 말한 것이면 예외)"
            warn("문장", f"{what} 의심 {len(hits)}줄: `{hits[0][:36]}…`")
        dup = sorted(((k, c) for k, c in s["dup"].items() if c >= 2 and len(k) >= 3), key=lambda x: -x[1])[:4]
    heavy = 20 if kind == "brief" else 25
    L.append(f"- 수치: {s['nums']}개(1,000자당 {s['density']:.0f}개 — 실물 약 10개) · 막연한 줄 {len(s['vague'])}/{s['body']}"
             + (" · 수치가 많다(대표값만 남겼는지 볼 것)" if s["density"] > heavy else "")
             + (f" · 같은 수치가 여러 줄에(유효숫자): {', '.join(f'{k}×{c}' for k, c in dup)}" if dup else ""))
    if len(s["vague"]) >= 3 and len(s["vague"]) / max(s["body"], 1) >= 0.3:
        warn("구체성", f"막연한 줄 {len(s['vague'])}/{s['body']}(수치·고유 표기 없이 강화·확대·추진류로 끝남)")
    two = [t for l, t in u["lines"] if l in (1, 2) and len(nums(t)[0]) + len(nums(t)[1]) >= 5 and len(t) > 90]
    if two:
        L.append(f"- 한 줄에 수치 5개 이상인 긴 줄 {len(two)}개(한 줄 = 한 생각인지 볼 것): `{two[0][:44]}…`")
    for t in s["vague"][:3]:
        L.append(f"  - 막연한 줄: `{t[:60]}`")
    if s["decl"]:
        warn("문장", f"서술형 종결 {len(s['decl'])}줄: `{s['decl'][0][-30:]}`")
    if len(s["long"]) >= 2:
        warn("문장", f"150자 넘는 줄 {len(s['long'])}개(한 줄에 두 생각)")
    if s["orphan"]:
        warn("구조", f"□ 바로 아래에 - 가 달린 줄 {len(s['orphan'])}개(ㅇ 없이): `{s['orphan'][0][:36]}…`")
    for dim, msgs in W.items():
        for m in msgs:
            L.append(f"- ⚠ [{dim}] {m}")
    return L, W


def doc_metrics(info: dict) -> list:
    """문서 전체의 지표 줄(단위에 속하지 않는 것)"""
    L, d, kind, us = [], info["doc"], info["kind"], info["units"]
    if kind != "brief" and len(us) > 1:
        cs = [sum(len(t) for _l, t in u["lines"]) for u in us]
        L.append(f"- 항목 {len(us)}건 · 분량 {min(cs):,}~{max(cs):,}자" + (" · 항목 간 분량 차가 큼(1.4배 초과)" if min(cs) and max(cs) / min(cs) > 1.4 else ""))
        try:
            rep = B.length_report_pairs(d.groups) if kind == "domestic" else B.length_report(B.Doc(), d.groups or [("", d.sections)])[1:]
            for ln in rep:
                if "쪽 점유" in ln or ln.startswith("⚠"):
                    L.append("- " + ln)
        except Exception:
            pass
    if kind == "domestic":
        gs = [(g, len(e)) for g, e in d.groups]
        L.append("- 묶음: " + " · ".join(f"{g} {n}" for g, n in gs) + (" — 한 건짜리 묶음 " + str(sum(1 for _g, n in gs if n == 1)) + "개" if any(n == 1 for _g, n in gs) else ""))
        if len(us) % 2:
            L.append(f"- 지면: 항목 {len(us)}건(홀수) — 마지막 쪽이 반쯤 빈다")
        if len(d.refs) != len(us):
            L.append(f"- ⚠ 참고문헌 {len(d.refs)}줄이 항목 수 {len(us)}건과 다름")
        agg = [r for r in d.refs if "eiec.kdi.re.kr" in r]
        if agg:
            L.append(f"- 참고문헌 {len(agg)}건의 주소가 KDI 경제정보센터(모아 놓은 쪽)다 — 원 기관의 쪽이 아님")
    else:
        rt = recent_topics(info["ident"])
        if rt:
            L.append("- 최근 5회 소재(겹치는지 볼 것):")
            L += [f"  - {x}" for x in rt]
    return L


def cmd_metrics(a):
    info = load(pathlib.Path(a.manuscript))
    print(f"# 기계 지표 — {info['md'].name} ({info['kind']})")
    for ln in doc_metrics(info):
        print(ln)
    for u in info["units"]:
        L, _W = unit_metrics(info["kind"], u, info["doc"])
        print(f"\n## {u['id']} {u['title']} {u['tag']}".rstrip())
        for ln in L:
            print(ln)


def sheet_path(info: dict, rnd: int) -> pathlib.Path:
    name = {"brief": "정책브리프", "watch": "동향워치", "domestic": ""}[info["kind"]]
    stem = f"{info['ident']}_{name}_{rnd}차" if name else f"{info['ident']}_{rnd}차"
    return EVAL_DIR / f"{stem}.md"


def cmd_prep(a):
    info = load(pathlib.Path(a.manuscript))
    out = pathlib.Path(a.out) if a.out else sheet_path(info, a.round)
    if out.exists() and not a.force:
        sys.exit(f"이미 평가표가 있습니다(덮어쓰려면 --force, 다시 평가는 --round {a.round + 1}): {out}")
    want = {x.strip().upper() for x in (a.units or "").split(",") if x.strip()}
    units = [u for u in info["units"] if not want or u["id"] in want]
    if not units:
        sys.exit("평가할 단위가 없습니다(--units 확인)")
    kname = {"brief": "정책브리프", "watch": "동향워치", "domestic": "주간 국내 동향워치"}[info["kind"]]
    L = [f"# {info['ident']} 편집 평가 — {kname} ({a.round}차)", "",
         f"- 원고: {K._vault_rel(info['md'])}",
         "- 평가자: ",
         "- 점수: 5 = 사용자가 직접 쓴 실물 수준(손댈 곳 없음) / 4 = 실을 만함(다듬을 곳 1~2개) / 3 = 보통(고칠 곳이 분명) / 2 = 구림(다시 써야 함) / 1 = 싣지 못함",
         "- ⚠ 가 붙은 차원에는 4점 이상을 주지 않는다(문제가 아닌 까닭이 있으면 근거 칸에 '예외:' 로 적는다). 약한 곳은 통과한 단위에도 2개씩 적고, 원고의 해당 구절을 `백틱` 안에 그대로 옮긴다.", ""]
    dm = doc_metrics(info)
    if dm:
        L += ["## 문서 전체 지표", ""] + dm + [""]
    for u in units:
        ml, _W = unit_metrics(info["kind"], u, info["doc"])
        L += [f"## {u['id']} {u['title']} {u['tag']}".rstrip(), ""] + ml + ["", T_HEAD, "|---|---|---|"]
        L += [f"| {dim} |  |  |" for dim in (DIMS_BRIEF if info["kind"] == "brief" else DIMS)]
        L += ["", "- 약한 곳 1: ", "- 약한 곳 2: ", "- 판정: ", ""]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"평가표: {K._vault_rel(out)} — 단위 {len(units)}개({', '.join(u['id'] for u in units)})")
    print("채우는 법: 차원마다 점수(1~5)와 근거(원고 구절이나 수치를 들어 15자 이상), 단위마다 '약한 곳' 2개(`원고 구절` — 무엇이 문제인지 → 어떻게 고칠지), "
          "'평가자'에 모델 ID. '판정'은 비워 둔다 — `kiat_eval.py check` 가 적는다.")


def parse_sheet(path: pathlib.Path) -> dict:
    t = path.read_text(encoding="utf-8")
    head = re.match(r"^#\s+(\S+)\s+편집 평가\s+—\s+(.*?)\s*\((\d+)차\)", t)
    ms = re.search(r"^-\s*원고:\s*(.+)$", t, re.M)
    ev = re.search(r"^-\s*평가자:\s*(.*)$", t, re.M)
    units, cur = [], None
    for ln in t.splitlines():
        m = re.match(r"^##\s+(E\d\d)\s*(.*)$", ln)
        if m:
            cur = {"id": m.group(1), "title": m.group(2).strip(), "scores": {}, "reasons": {}, "weak": [], "flags": {}}
            units.append(cur)
            continue
        if cur is None:
            continue
        m = re.match(r"^-\s*⚠\s*\[([^\]]+)\]\s*(.*)$", ln)
        if m:
            cur["flags"].setdefault(m.group(1), []).append(m.group(2))
            continue
        if ln.startswith("|") and not ln.startswith("|---") and "점수" not in ln:
            c = [x.strip() for x in ln.strip().strip("|").split("|")]
            if len(c) >= 3 and c[0] in DIMS_BRIEF:
                cur["scores"][c[0]] = c[1]
                cur["reasons"][c[0]] = " | ".join(c[2:])
            continue
        m = re.match(r"^-\s*약한 곳\s*\d*\s*:\s*(.*)$", ln)
        if m and m.group(1).strip():
            cur["weak"].append(m.group(1).strip())
    return {"ident": head.group(1) if head else path.stem, "kname": head.group(2) if head else "", "round": int(head.group(3)) if head else 1,
            "manuscript": ms.group(1).strip() if ms else "", "evaluator": (ev.group(1).strip() if ev else ""), "units": units, "text": t}


def tier_of(scores: dict) -> tuple[str, float]:
    vals = list(scores.values())
    avg = sum(vals) / len(vals)
    if scores.get("소재", 5) <= 2:
        return "교체", avg
    if avg >= PASS_AVG and min(vals) >= PASS_MIN:
        return "통과", avg
    if avg >= TRIM_AVG and min(vals) >= TRIM_MIN:
        return "다듬기", avg
    return "다시 쓰기", avg


def check_sheet(path: pathlib.Path) -> tuple[list, list]:
    """(문제 목록, 단위별 결과 [{id, title, scores, avg, tier}])"""
    sh = parse_sheet(path)
    P, res = [], []
    md = ROOT / sh["manuscript"] if sh["manuscript"] else None
    if not md or not md.exists():
        return [f"원고 파일을 찾지 못함: {sh['manuscript']!r}"], []
    raw = nsp(B.clean(md.read_text(encoding="utf-8")))
    raw2 = nsp(md.read_text(encoding="utf-8"))
    if not sh["evaluator"]:
        P.append("'평가자' 가 비어 있음(이 평가를 한 세션의 모델 ID)")
    brief = "정책브리프" in sh["kname"]
    dims = DIMS_BRIEF if brief else DIMS
    for u in sh["units"]:
        sc = {}
        for dim in dims:
            v = u["scores"].get(dim, "")
            if not re.fullmatch(r"[1-5]", v):
                P.append(f"{u['id']} [{dim}]: 점수 '{v or '(빈칸)'}' — 1~5 의 정수")
                continue
            sc[dim] = int(v)
            why = u["reasons"].get(dim, "")
            if len(why.strip()) < 15:
                P.append(f"{u['id']} [{dim}]: 근거가 너무 짧음(원고 구절이나 수치를 들어 15자 이상)")
            if dim in u["flags"] and sc[dim] >= 4 and "예외" not in why:
                P.append(f"{u['id']} [{dim}]: ⚠ 지표({u['flags'][dim][0][:40]})가 있는데 {sc[dim]}점 — 3점 이하로 내리거나 근거에 '예외:' 사유를 적는다")
        if len(u["weak"]) < 2:
            P.append(f"{u['id']}: '약한 곳' 이 {len(u['weak'])}개 — 통과할 단위에도 2개를 적는다")
        for w in u["weak"]:
            qs = re.findall(r"`([^`]{6,})`", w)
            if not qs:
                P.append(f"{u['id']}: 약한 곳에 원고 구절 인용(`…`)이 없음 — {w[:30]}")
            elif not any(nsp(q.rstrip("…")) in raw or nsp(q.rstrip("…")) in raw2 for q in qs):
                P.append(f"{u['id']}: 약한 곳의 인용이 원고에 없음 — `{qs[0][:30]}`")
            if len(re.sub(r"`[^`]*`", "", w).strip()) < 15:
                P.append(f"{u['id']}: 약한 곳에 '무엇이 문제이고 어떻게 고칠지'가 없음")
        if len(sc) == len(dims):
            tier, avg = tier_of(sc)
            res.append({"id": u["id"], "title": u["title"], "scores": sc, "avg": round(avg, 2), "tier": tier})
    if not sh["units"]:
        P.append("평가 단위(## E01 …)가 없음")
    return P, res


def cmd_check(a):
    bad = 0
    for f in a.sheets:
        path = pathlib.Path(f)
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            print(f"평가표 없음: {f}")
            bad += 1
            continue
        P, res = check_sheet(path)
        sh = parse_sheet(path)
        print(f"# {K._vault_rel(path)} ({sh['round']}차)")
        for r in res:
            print(f"[{r['id']}] {r['title'][:44]} — 평균 {r['avg']:.2f} · " + " ".join(f"{k} {v}" for k, v in r["scores"].items()) + f" → {r['tier']}")
        for p in P:
            print(f"   ✖ {p}")
        if P:
            bad += len(P)
            continue
        t = sh["text"]
        for r in res:                                         # 판정 줄을 채운다
            seg = re.search(rf"(^##\s+{r['id']}\b.*?)(^-\s*판정:[^\n]*$)", t, re.S | re.M)
            if seg:
                t = t[:seg.start(2)] + f"- 판정: {r['tier']} (평균 {r['avg']:.2f})" + t[seg.end(2):]
        path.write_text(t, encoding="utf-8", newline="\n")
        ELOG.parent.mkdir(parents=True, exist_ok=True)
        with ELOG.open("a", encoding="utf-8", newline="\n") as fh:
            for r in res:
                fh.write(json.dumps({"ts": datetime.datetime.now().isoformat(timespec="seconds"), "ident": sh["ident"], "kname": sh["kname"],
                                     "round": sh["round"], "sheet": K._vault_rel(path), "evaluator": sh["evaluator"], **r}, ensure_ascii=False) + "\n")
        todo = [r for r in res if r["tier"] != "통과"]
        if todo:
            print("할 일: " + " · ".join(f"{r['id']} {r['tier']}" for r in todo)
                  + " — '다듬기'는 약한 곳만 고치고, '다시 쓰기'는 작성자에게 돌려보내 고친 뒤 그 단위만 다시 평가(--round "
                  + f"{sh['round'] + 1} --units …), '교체'는 다른 후보로 바꾸거나 뺀다")
        else:
            print("모든 단위 통과 — 약한 곳은 시간이 남으면 고친다")
    if bad:
        print(f"평가표 점검에서 걸린 것 {bad}건 — 표를 고친 뒤 다시 돌린다")
        sys.exit(2)


def records(ident: str) -> list:
    out = []
    if ELOG.exists():
        for ln in ELOG.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except Exception:
                continue
            if isinstance(r, dict) and r.get("ident") == ident:
                out.append(r)
    return out


def _tkey(t: str) -> str:
    return nsp(re.sub(r"\s*\([^()]*\)\s*$", "", t or ""))            # 출처 괄호를 뗀 제목


def _ratio(a: str, b: str) -> float:
    a, b = _tkey(a), _tkey(b)
    if not a or not b:
        return 0.0
    return 1.0 if a == b else __import__("difflib").SequenceMatcher(None, a, b).ratio()


def _current_units(rs: list):
    """그 기록들이 가리키는 원고의 지금 단위 [(id, 제목)] — 원고를 찾지 못하면 None.
    평가 뒤에 항목을 빼면 단위 번호가 밀려, 번호로만 묶으면 사라진 단위가 요약·선정목록 표에 남는다
    (2026-11-24 주간 국내 개정본, 11-30 주간 국내 — 6건인데 '다듬기 7 · 다시 쓰기 1'로 나왔다)."""
    for r in sorted(rs, key=lambda r: (r["round"], r["ts"]), reverse=True):
        try:
            ms = parse_sheet(ROOT / r["sheet"]).get("manuscript", "")
        except Exception:
            ms = ""
        if not ms:
            continue
        p = ROOT / ms
        if not p.exists() or "kiat_revisions" in p.parts:            # 고쳐 쓰기 작업본이면 같은 이름의 운영 원고를 본다
            hits = list((ROOT / "40_Reports" / "KIAT브리프").rglob(pathlib.Path(ms).name))
            p = hits[0] if hits else p
        if p.exists():
            try:
                return [(u["id"], f"{u['title']} {u['tag']}".strip()) for u in load(p)["units"]]
            except Exception:
                return None
    return None


def summary(ident: str) -> dict:
    """그 호의 평가 요약 → {line, groups:[{kname, units:[{id,title,first,last,tier,rounds}]}]} — 기록이 없으면 line 이 빈 문자열"""
    recs = records(ident)
    if not recs:
        return {"line": "", "groups": []}
    groups, bits = [], []
    for kname in dict.fromkeys(r["kname"] for r in recs):
        rs = [r for r in recs if r["kname"] == kname]
        us = []
        cur = _current_units(rs)
        if cur is None:                                       # 원고를 못 찾으면 종전대로 기록의 단위 번호로 묶는다
            keyed = [(uid, [r for r in rs if r["id"] == uid]) for uid in dict.fromkeys(r["id"] for r in rs)]
        else:                                                 # 지금 원고의 단위마다, 제목이 같은 기록을 번호와 관계없이 모은다
            assign = {}
            for r in rs:
                best = max(cur, key=lambda c: _ratio(r["title"], c[1]))
                if _ratio(r["title"], best[1]) >= 0.72:
                    assign.setdefault(best[0], []).append(r)
            keyed = []
            for uid, _title in cur:
                hit = assign.get(uid) or (list(rs) if len(cur) == 1 else [])   # 단위가 하나(정책브리프)면 제목이 바뀌어도 같은 단위
                if hit:
                    keyed.append((uid, hit))
        for uid, hist0 in keyed:
            hist = sorted(hist0, key=lambda r: (r["round"], r["ts"]))
            byround = {}
            for r in hist:
                byround[r["round"]] = r
            hs = [byround[k] for k in sorted(byround)]
            us.append({"id": uid, "title": hs[-1]["title"], "first": hs[0]["avg"], "last": hs[-1]["avg"], "tier": hs[-1]["tier"],
                       "rounds": len(hs), "scores": hs[-1]["scores"]})
        if not us:
            continue
        groups.append({"kname": kname, "units": us})
        avg1 = sum(u["first"] for u in us) / len(us)
        avgn = sum(u["last"] for u in us) / len(us)
        redo = sum(1 for u in us if u["rounds"] > 1)
        cnt = {}
        for u in us:
            cnt[u["tier"]] = cnt.get(u["tier"], 0) + 1
        tiers = " · ".join(f"{k} {cnt[k]}" for k in ("통과", "다듬기", "다시 쓰기", "교체") if cnt.get(k))
        bits.append(f"{kname} 평균 {avgn:.1f}/5" + (f"(처음 {avg1:.1f}, {redo}개 단위를 보완 뒤 다시 평가)" if redo else "")
                    + (f" — {tiers}" if len(us) > 1 else f" — {us[0]['tier']}"))
    return {"line": " / ".join(bits), "groups": groups}


def table_lines(ident: str) -> list:
    """선정목록 md 에 싣는 편집 평가 요약(한 줄 + 표). 기록이 없으면 빈 목록."""
    s = summary(ident)
    if not s["line"]:
        return []
    L = ["- 편집 평가(검증에 앞서 원고를 쓰지 않은 평가자가 채점 — 5점 만점, 사용자가 직접 쓴 실물 수준이 5점): " + s["line"], "",
         "| 구분 | 단위 | 소재 | 핵심 파악 | 구체성 | 구조 | 문장 | 형식·분량 | 시사점 | 평균 | 판정 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in s["groups"]:
        for u in g["units"]:
            sc = u["scores"]
            title = re.sub(r"\s*\([^()]*\)\s*$", "", u["title"]).replace("|", "/")
            L.append(f"| {g['kname']} | {u['id']} {title[:30]} | " + " | ".join(str(sc.get(d, "-")) for d in DIMS_BRIEF)
                     + f" | {u['last']:.2f} | {u['tier']}" + (f"(처음 {u['first']:.2f})" if u["rounds"] > 1 else "") + " |")
    L.append("")
    return L


def cmd_summary(a):
    s = summary(a.ident)
    if not s["line"]:
        print("편집 평가 기록 없음")
        return
    print("편집 평가: " + s["line"])
    for g in s["groups"]:
        for u in g["units"]:
            print(f"   [{g['kname']} {u['id']}] {u['title'][:40]} — {u['last']:.2f} {u['tier']}"
                  + (f" (처음 {u['first']:.2f}, {u['rounds']}차)" if u["rounds"] > 1 else ""))


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="KIAT 원고 편집 평가 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("metrics")
    m.add_argument("manuscript")
    m.set_defaults(fn=cmd_metrics)
    p = sub.add_parser("prep")
    p.add_argument("manuscript")
    p.add_argument("--round", type=int, default=1)
    p.add_argument("--units", default="")
    p.add_argument("--out", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_prep)
    c = sub.add_parser("check")
    c.add_argument("sheets", nargs="+")
    c.set_defaults(fn=cmd_check)
    s = sub.add_parser("summary")
    s.add_argument("ident")
    s.set_defaults(fn=cmd_summary)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
