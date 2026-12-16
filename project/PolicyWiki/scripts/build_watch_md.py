# -*- coding: utf-8 -*-
"""
build_watch_md.py - 데일리브리핑 수록 문서를 KIAT 'Policy Brief 동향워치 후보 목록'(선정목록) md 로 정리 (LLM 토큰 0)

2026-11-18 사용자 지시(엑셀 선정목록 개편):
  ① 요약 내용에 '<br>' 같은 표시가 나오지 않게
  ② 원문(PDF)을 실제로 읽었는지 보여 주는 열 → '원문 열람'
  ③ '선정' 열 — 한글 파일(정책브리프 1·동향워치 2)에 선정한 자료는 선정 사유를 적는다
  ④ 엑셀이 아니라 md 파일로 발송

- 출력: 40_Reports/데일리브리핑/첨부/{브리핑 stem}/{브리핑 stem} 선정목록.md
  (send_brief_mail.py 가 발송 직전에 만들어 브리핑 md 와 함께 첨부한다)
- '원문 열람' 은 scripts/read_source.py 가 남긴 99_Logs/source_read_log.jsonl(실제로 출력된 원문 구간)만 근거로 쓴다.
  ✔ 전체 = 원문 글자의 99.5% 이상 / △ 일부 = 읽은 쪽·비율 / ✖ = 기록 없음. Claude 가 손으로 고치는 칸이 아니다.
- '선정' 은 99_Logs/kiat_brief_log.json 의 선정 기록(brief_note·watch_notes·selection)에서 가져온다.
  한글 파일은 R-2 이전 수집분에서 고르므로, 그날 한글 파일에 실은 3건은 맨 위 '1. 한글 파일 선정 자료' 표에 따로 싣는다.
- 구성: 1. 한글 파일 선정 자료(선정 사유) / 2. 수집 문서 목록(표: 선정·원문 열람·분류·제목·내용 …) / 3. 문서별 내용(개조식 요약).
- 위키링크를 쓰지 않는다(첨부 폴더의 md 가 볼트 정합성 검사·브리핑 수록 이력과 얽히지 않게 — 제목은 원문 URL 링크).

사용법:
  python scripts/build_watch_md.py                      # 지금 완성 중인 브리핑(06시 이전=전날)
  python scripts/build_watch_md.py 2026-11-17           # 특정 날짜 브리핑
  python scripts/build_watch_md.py <브리핑 md 경로> [--out <md 경로>]
"""
import sys, re, json, datetime, pathlib
from common import vault
from build_daily_brief import brief_path, members_of, target_day
import build_watch_xlsx as X          # 노트 해석·분류 규칙(공용)
import read_source as RS             # 열람 로그

NOTES = vault() / "20_Notes"
LOGS = vault() / "99_Logs"
DAILY = vault() / "40_Reports" / "데일리브리핑"


def cell(s) -> str:
    """표 칸에 넣을 한 줄 평문"""
    s = X.clean_text("" if s is None else str(s))
    return re.sub(r"\s+", " ", s).replace("|", "/").strip()


def link(title: str, url: str) -> str:
    t = cell(title).replace("[", "(").replace("]", ")")
    if not url:
        return t
    u = url.strip().replace(" ", "%20").replace("(", "%28").replace(")", "%29").replace("|", "%7C")
    return f"[{t}]({u})"


def load_note(stem: str) -> dict | None:
    stem = X.nfc(stem.strip())
    p = NOTES / f"{stem}.md"
    if not p.exists():                                   # 로그에 적힌 이름이 잘렸거나 조금 다를 때: 앞부분 일치
        hits = [h for h in NOTES.glob("*.md") if X.nfc(h.stem).startswith(stem) or stem.startswith(X.nfc(h.stem))]
        if len(hits) != 1:
            return None
        p = hits[0]
    try:
        return X.parse_note(p)
    except Exception:
        return None


# ───────────────────────── 선정 기록 ─────────────────────────
def _txt(x) -> str:
    if isinstance(x, str):
        return x.strip()
    if isinstance(x, dict):
        for k in ("reason", "사유", "why", "text"):
            if isinstance(x.get(k), str):
                return x[k].strip()
        return " / ".join(str(v) for v in x.values() if isinstance(v, str))[:300]
    return ""


def kiat_log() -> list:
    f = LOGS / "kiat_brief_log.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        return [e for e in d if isinstance(e, dict)]
    except Exception:
        return []


def picks_of(e: dict) -> list[dict]:
    """로그 항목 → [{kind, stem, reason, read, check}] (정책브리프 1 + 동향워치 N)"""
    sel = e.get("selection") if isinstance(e.get("selection"), dict) else {}
    rd = e.get("source_read") if isinstance(e.get("source_read"), dict) else {}
    ck = e.get("check") if isinstance(e.get("check"), dict) else {}
    out = []
    if e.get("brief_note"):
        out.append({"kind": "정책브리프", "stem": X.nfc(e["brief_note"]), "reason": _txt(sel.get("brief")),
                    "read": _txt(rd.get("brief")), "check": _txt(ck.get("brief"))})
    ws = sel.get("watch") if isinstance(sel.get("watch"), list) else []
    wr = rd.get("watch") if isinstance(rd.get("watch"), list) else []
    wc = ck.get("watch") if isinstance(ck.get("watch"), list) else []
    for i, w in enumerate(e.get("watch_notes") or []):
        out.append({"kind": f"동향워치 {i + 1}", "stem": X.nfc(str(w)), "reason": _txt(ws[i]) if i < len(ws) else "",
                    "read": _txt(wr[i]) if i < len(wr) else "", "check": _txt(wc[i]) if i < len(wc) else ""})
    return out


def selected_map(entries: list) -> list[tuple]:
    """[(노트 stem, 발송일 R, 구분, 사유)] — 실제로 한글 파일이 만들어진 항목만"""
    out = []
    for e in entries:
        if e.get("status") != "ok":
            continue
        for p in picks_of(e):
            out.append((p["stem"], str(e.get("date", "")), p["kind"], p["reason"]))
    return out


def sel_cell(stem: str, smap: list) -> str:
    hits = [(R, kind, why) for s, R, kind, why in smap if s == stem or s.startswith(stem) or stem.startswith(s)]
    if not hits:
        return ""
    R, kind, why = hits[-1]
    when = f"{R[5:7]}-{R[8:10]} 발송분" if len(R) >= 10 else ""
    return f"**{kind}**" + (f" ({when})" if when else "") + (f": {cell(why)}" if why else ": 사유 기록 없음")


def entry_for(brief: pathlib.Path, entries: list) -> dict | None:
    """이 브리핑 메일에 함께 가는 한글 파일의 선정 기록"""
    hit = [e for e in entries if e.get("status") == "ok"
           and (e.get("mail_brief") == brief.stem or f"첨부/{brief.stem}/" in str(e.get("out", "")))]
    return hit[-1] if hit else None


def collected_in(stem: str, upto: pathlib.Path) -> str:
    """이 노트가 실린 데일리브리핑(수집분) 표시: '11-15 수집'"""
    for p in sorted(DAILY.glob("*.md"), reverse=True)[:40]:
        if stem in members_of(p):
            m = re.match(r"(\d\d)_(\d\d)_(\d\d)", p.name)
            return f"{m.group(2)}-{m.group(3)} 수집" if m else p.stem
    return ""


# ───────────────────────── 원문 열람 ─────────────────────────
def kiat_window(R: str) -> tuple[str, str] | None:
    """발송일 R 의 한글 파일 원고가 쓰인 시간대: 전날 06시 ~ 당일 06시(새벽 정규 실행 또는 전날 저녁 사전 실행).
    같은 노트를 정밀요약 작업이 며칠 전에 읽은 기록과 구분하려고 쓴다."""
    try:
        d = datetime.date.fromisoformat(R[:10])
    except ValueError:
        return None
    return (f"{d - datetime.timedelta(days=1)}T06:00:00", f"{d}T06:00:00")


def read_cell(n: dict, rlog: dict, long: bool = False, reported: str = "", window: tuple | None = None) -> str:
    ents = rlog.get(n["stem"], [])
    if window:                                           # 1번 표(한글 파일 원고): 그 원고를 쓴 시간대의 기록만
        ents = [e for e in ents if window[0] <= str(e.get("ts", "")) < window[1]]
    else:                                                # 2번 표(노트 요약): 한글 파일 원고용으로 나중에 읽은 기록은 세지 않는다
        ents = [e for e in ents if e.get("by") != "kiat"]
    cov = RS.coverage(ents)
    if window and not cov and not reported:
        return "✖ 열람 기록 없음"
    if cov:
        s = RS.describe(cov, long)
        if long and cov.get("via"):
            s += " — 세션 기록 대조로 확인"
        return s
    if reported:                                         # 도구 기록은 없고 작업이 스스로 적은 범위만 있을 때(구분해 표시)
        return f"작업 보고: {cell(reported)} (도구 기록 없음)"
    if n.get("status") != "detailed":
        return "✖ 미열람 (기계요약, 정밀요약 전)"
    if (n.get("added") or "") < RS.LOG_START:
        return "기록 없음 (11-18 이전 요약)"
    return "✖ 열람 기록 없음"


# ───────────────────────── md 조립 ─────────────────────────
def detail_block(no: int, n: dict, f: dict, rlog: dict, smap: list) -> list[str]:
    L = [f"### {no}. {cell(f['ko'])}", ""]
    if f["orig"] and f["orig"] != f["ko"]:
        L.append(f"- 원제목: {cell(f['orig'])}")
    L.append("- 분류: " + " · ".join(dict.fromkeys(x for x in (f["kind"], f["doc"], f["lang"], f["country"], f["field"]) if x)))
    if f["kw"]:
        L.append(f"- 키워드: {cell(f['kw'])}")
    L.append("- 발행: " + " · ".join(x for x in (cell(f["pub"]), f["date"], f["vol"]) if x)
             + (f" · {link('원문 보기', f['url'])}" if f["url"] else ""))
    L.append(f"- 원문 열람: {read_cell(n, rlog, long=True)}")
    s = sel_cell(n["stem"], smap)
    if s:
        L.append(f"- 선정: {s}")
    one = X.one_line(n["body"])
    lines = X.content_lines(n["body"], 12)
    label = "내용" if n.get("status") == "detailed" else "내용(기계요약)"
    if one or lines:
        L.append(f"- {label}: {one}" if one else f"- {label}")
        for lv, t in lines:
            L.append("  " * (lv + 1) + f"- {t}")
    L.append("")
    return L


LAST: dict = {}     # 마지막 build() 의 집계 — send_brief_mail 이 메일 본문 문장을 만들 때 읽는다(2026-11-22)
_WL = re.compile(r"\[\[([^\]|]*\|)?([^\]]*)\]\]")


def _plain_links(s: str) -> str:
    """위키링크를 글자로([[a|b]]→b, [[폴더/이름]]→이름) — 이 파일에는 위키링크를 넣지 않는다."""
    return _WL.sub(lambda m: m.group(2) if m.group(1) else pathlib.PurePosixPath(m.group(2)).name, s)


def summary_of(text: str) -> str:
    """브리핑 md 의 '오늘의 종합' 본문(수집 N건 줄 앞까지)."""
    m = re.search(r"## 오늘의 종합\n+(.*?)\n+\*\*수집 ", text, re.S)
    return _plain_links(m.group(1).strip()) if m else ""


def demote(text: str, by: int = 2) -> list[str]:
    """다른 md 를 이 파일의 한 절로 넣을 때: frontmatter 제거, 제목 단계 내리기, 위키링크 제거."""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        text = text[end + 4:] if end > 0 else text
    out = []
    for ln in text.strip().splitlines():
        m = re.match(r"^(#{1,6})(\s.*)$", ln)
        if m:
            ln = "#" * min(6, len(m.group(1)) + by) + m.group(2)
        out.append(_plain_links(ln))
    return out


VERDICT_NOTE = ("일치 = 원문에 같은 내용이 있음 / 일치(환산) = 단위 환산·반올림·합산을 거친 표현 / 요약·재구성 = 원문의 여러 문장·쪽을 묶어 줄임 / "
                "범위 한정 = 원문이 일부 사례·조건·가능성으로 말한 내용 / 교정 = 대조에서 원문과 달라 원고를 고침 / "
                "편집자 서술 = 원문의 주장이 아닌 문장(보고서 소개·국내 시사점)")


def evidence_lines(files: list, vstat: dict) -> list[str]:
    """선정목록 4번 절의 본문. 새 형식(문장별 검증표)은 묶음마다 기계 점검 결과 한 줄을 붙이고, 볼트 안 경로 같은 내부 줄은 뺀다.
    옛 형식(원고 위치·내용·원문 쪽 근거표)은 예전처럼 그대로 싣는다."""
    try:
        import kiat_source_tool as K
    except Exception as ex:                      # 도구를 못 불러와도 표는 싣는다
        K = None
        print(f"  ! 검증 점검 도구 불러오기 실패(표만 실음): {ex}")
    new = [p for p in files if K and K.V_HEAD in p.read_text(encoding="utf-8")]
    old = [p for p in files if p not in new]
    L = []
    if new:
        L += ["한글 파일에 실은 원고의 문장(개조식 한 줄)을 하나씩 원문의 해당 쪽과 다시 대조한 표입니다. 원고를 쓴 작업과 별도의 검증 작업이 "
              "원문 쪽을 다시 열어 견주었고, 표가 원고·원문·열람 기록과 어긋나지 않는지는 점검 도구가 확인했습니다.", "",
              f"- 판정: {VERDICT_NOTE}",
              "- 원문 위치의 p.N 은 PDF 쪽 번호이고, 웹 본문은 3,000자씩 나눈 구간 번호입니다.",
              "- 점검 결과의 '인용한 쪽에서 확인'은 문장의 수치(유효숫자 2자리 이상)가 그 쪽 글자에 실제로 있는지, '다시 엶'은 검증 작업이 그 쪽을 "
              "도구로 실제 출력해 보았는지를 기계로 센 값입니다.", ""]
        for p in new:
            results = {}
            try:
                results = {r["id"]: r for r in K.verify_file(p)}
            except BaseException as ex:          # SystemExit(원본 없음 등) 포함 — 점검 줄만 빼고 표는 싣는다
                print(f"  ! 검증표 기계 점검 실패(표만 실음): {p.name}: {ex}")
            for ln in p.read_text(encoding="utf-8").strip().splitlines():
                if ln.startswith("# ") or re.match(r"^-\s*(원고|노트)\s*:", ln) or ln.startswith("완성된 원고의 문장"):
                    continue
                m = re.match(r"^##\s+([BW]\d\d)\s*(.*)$", ln)
                if m:
                    kind = "정책브리프" if m.group(1).startswith("B") else f"동향워치 {int(m.group(1)[1:])}"
                    L += [f"### {m.group(1)} {kind} — {m.group(2).strip()}", ""]
                    continue
                m = re.match(r"^-\s*원문 위치와 확인 범위\s*:\s*(.*)$", ln)
                if m:
                    L.append(_plain_links(ln))
                    r = results.get(cur_id(L))
                    if r:
                        L.append(f"- 점검 결과: {K.verify_summary(r)}")
                        for prob in r["problems"][:10]:
                            L.append(f"  - 점검에서 걸린 것: {prob}")
                        vstat["sentences"] += r["units"]
                        vstat["fixed"] += r["verdicts"].get("교정", 0)
                        vstat["problems"] += len(r["problems"])
                    continue
                L.append(_plain_links(ln))
            L.append("")
    if old:
        if not new:
            L += ["한글 파일에 실은 자료의 문장과 수치가 원문의 어느 쪽에서 왔는지 적은 표입니다(원고를 쓸 때 함께 작성).", ""]
        for p in old:
            L += demote(p.read_text(encoding="utf-8"), 2) + [""]
    return L


def domestic_lines(dom: dict, no: int) -> list[str]:
    """선정목록의 '주간 국내 산업기술정책 동향' 절: 선정 표(부처·제목·원문·원문 열람·GPT 선정목록·선정 사유) + 문장별 검증표"""
    import kiat_domestic as KD
    items = dom.get("items") or []
    L = [f"## {no}. 주간 국내 산업기술정책 동향 ({dom.get('label') or dom.get('period')} 수집분)", "",
         f"- 그 주에 수집한 국내 자료와 GPT 선정목록의 국내 항목에서 고른 {len(items)}건입니다. 한글 파일 이름은 "
         f"{pathlib.PurePosixPath(str(dom.get('hwpx') or '')).name} 입니다.",
         "- '원문 열람'은 원 기관의 원문(보도자료·보고서 PDF, GPT 선정목록 주제는 그 링크의 글까지)을 읽기 도구로 실제 내보낸 범위입니다.", "",
         "| NO. | 부처 | 제목 | 원문 | 원문 열람 | GPT 선정목록 | 선정 사유 |", "|---|---|---|---|---|---|---|"]
    for it in items:
        L.append(f"| {it.get('no', '')} | {cell(it.get('group', ''))} | {cell(it.get('title', ''))} {cell(it.get('tag', ''))} | "
                 f"{link(KD.clean_org(it.get('org', '')) or '원문', it.get('url', ''))} ({it.get('pages') or '?'}쪽) | {cell(it.get('read', ''))} | "
                 f"{cell(it.get('gpt') or '-')} | {cell(it.get('reason', ''))} |")
    L.append("")
    try:                                        # GPT 가 자기 보고서에 이미 실은 자료와 같은 문서라 후보에서 뺀 것(2026-12-03)
        import gpt_brief as GB
        ov = [cell(o) for o in GB.overlap_lines("domestic", str(dom.get("period", "")))]
        if ov:
            L.append("- GPT 발행분이 이미 다룬 자료라 후보에서 뺀 것")
            L += [f"  - {o}" for o in ov[:8]]
            L.append("")
    except Exception:
        pass
    try:                                        # 선정 점수표(2026-12-16)
        import kiat_select as KS
        L += KS.table_lines(str(dom.get("period", "")))
    except Exception as ex:
        print(f"  ! 주간 국내 동향 선정 점수표 실패: {ex}")
    try:                                        # 편집 평가 결과(항목별 점수·판정)
        import kiat_eval as KE
        L += KE.table_lines(f"국내_{dom.get('period')}")
    except Exception as ex:
        print(f"  ! 주간 국내 동향 편집 평가 요약 실패: {ex}")
    evs = dom.get("evidence") or []
    evs = [evs] if isinstance(evs, str) else list(evs)
    files = [vault() / str(p) for p in evs if p and (vault() / str(p)).is_file()]
    if files:
        L += [f"### 문장별 검증표", ""] + evidence_lines(files, {"sentences": 0, "fixed": 0, "problems": 0})
    return L


def cur_id(lines: list) -> str:
    """지금까지 쓴 줄에서 가장 최근 묶음 제목(### B01 …)의 ID"""
    for ln in reversed(lines):
        m = re.match(r"^###\s+([BW]\d\d)\b", ln)
        if m:
            return m.group(1)
    return ""


def weekly_for(day: str) -> pathlib.Path | None:
    """이 브리핑과 같은 메일로 나가는 주간브리핑(브리핑 날짜 다음 날 또는 같은 날 작성분)."""
    try:
        d = datetime.date.fromisoformat(day)
    except Exception:
        return None
    for x in (d + datetime.timedelta(days=1), d):
        p = vault() / "40_Reports" / "주간브리핑" / f"{x.isoformat()}_주간브리핑.md"
        if p.exists():
            return p
    return None


def build(brief: pathlib.Path, out: pathlib.Path | None = None) -> pathlib.Path | None:
    text = brief.read_text(encoding="utf-8")
    order = [X.nfc(s) for s in re.findall(r"\[\[([^\]|#]+)", text.split("## 수집 문서", 1)[-1])] if "## 수집 문서" in text else []
    notes = [n for n in (load_note(s) for s in dict.fromkeys(order)) if n]
    if not notes:
        print(f"[선정목록] 수록 문서 없음: {brief.name}")
        return None
    day = (re.search(r"created:\s*(\d{4}-\d{2}-\d{2})", text) or [None, ""])[1]
    try:
        dd = datetime.date.fromisoformat(day)
        label = f"{dd.month}월 {dd.day}일"
    except Exception:
        label = day or brief.stem
    entries = kiat_log()
    smap = selected_map(entries)
    rlog = RS.read_log()
    rows = [(n, X.fields_of(n)) for n in notes]
    n_det = sum(1 for n in notes if n.get("status") == "detailed")
    covs = [RS.coverage([e for e in rlog.get(n["stem"], []) if e.get("by") != "kiat"]) for n in notes]
    n_full = sum(1 for c in covs if c and (c.get("ratio") or 0) >= 0.995)
    n_part = sum(1 for c in covs if c) - n_full

    L = [f"# KIAT Policy Brief 동향워치 후보 목록 ({label} 수집분)", ""]
    L.append(f"- 수집 문서 {len(notes)}건: 정밀요약 {n_det}건" + (f", 정밀요약 전(기계요약) {len(notes) - n_det}건" if n_det < len(notes) else ""))
    L.append(f"- 원문 열람: 전체 {n_full}건, 일부 {n_part}건, 기록 없음 {len(notes) - n_full - n_part}건")
    L.append("- '원문 열람' 열은 요약·원고를 쓰기 전에 원문(PDF·웹 본문)을 읽은 범위입니다. 읽기 도구가 원문 구간을 실제로 내보낸 기록만 세며, "
             "✔ 는 전체, △ 는 일부(읽은 쪽과 비율), ✖ 는 기록 없음입니다.")
    L.append("- '선정' 열은 한글 파일(정책브리프 1건, 동향워치 2건)에 실은 자료와 선정 사유입니다. 한글 파일은 이틀 전까지 수집한 문서에서 고르므로 "
             "오늘 실은 3건은 1번 표에 따로 싣고, 이 목록의 문서는 다음 발송분의 후보가 됩니다.")
    L.append("")

    # 오늘의 종합 — 2026-11-22: 메일에서 브리핑 md 첨부를 없애고 일간 브리핑 내용을 이 파일에 담는다
    summ = summary_of(text)
    if summ:
        L += ["## 오늘의 종합", "", summ, ""]
    # 수집 현황 — 가장 최근 수집 실행의 수집처별 결과(collect_status.py 가 daily_run.log 에서 읽는다)
    status = None
    try:
        import collect_status as CS
        status = CS.latest()
        if status:
            L += ["## 수집 현황", ""] + CS.md_lines(status) + [""]
    except Exception as ex:
        print(f"  ! 수집 현황 생략: {ex}")

    # 1. 한글 파일 선정 자료
    e = entry_for(brief, entries)
    # 4번 절(문장별 근거)의 본문과 집계를 먼저 만든다 — 1번 절에 한 줄 요약을 적기 위해서다
    n_ev, ev_lines = 0, []
    vstat = {"sentences": 0, "fixed": 0, "problems": 0}
    if e:
        ev = [vault() / str(p) for p in (e.get("evidence") or [])]
        ev = [p for p in ev if p.is_file()]
        if ev:
            ev_lines = evidence_lines(ev, vstat)
            n_ev = len(picks_of(e))
    L.append("## 1. 한글 파일 선정 자료" + (f" ({e.get('date', '')} 발송분)" if e else ""))
    L.append("")
    if not e:
        L += ["이 메일에 함께 가는 한글 파일의 선정 기록이 없습니다.", ""]
    else:
        L.append("| 선정 | 원문 열람 | 한글 제목 | 발행기관 | 발간일 | 분량 | 수집분 |")
        L.append("|---|---|---|---|---|---|---|")
        checks = []
        for p in picks_of(e):
            n = load_note(p["stem"])
            why = cell(p["reason"]) or "사유 기록 없음"
            if not n:
                L.append(f"| **{p['kind']}**: {why} | {cell(p['read']) or '기록 없음'} | {cell(p['stem'])} |  |  |  |  |")
                continue
            f = X.fields_of(n)
            L.append(f"| **{p['kind']}**: {why} | {read_cell(n, rlog, reported=p['read'], window=kiat_window(str(e.get('date', ''))))} | "
                     f"{link(f['ko'], f['url'])} | "
                     f"{cell(f['pub'])} | {f['date']} | {f['vol']} | {collected_in(n['stem'], brief)} |")
            if p["check"]:
                checks.append(f"{p['kind']} {cell(p['check'])}")
        L.append("")
        if checks:
            L.append("- 원고 수치의 원문 대조: " + " / ".join(checks))
        if vstat["sentences"]:
            L.append(f"- 문장별 검증: 세 자료의 원고 문장 {vstat['sentences']}개를 원문 쪽과 하나씩 다시 대조"
                     + (f", 그 과정에서 원고 {vstat['fixed']}곳을 고침" if vstat["fixed"] else "")
                     + (f", 점검에서 걸린 것 {vstat['problems']}건" if vstat["problems"] else "") + " — 표는 4번 절")
        try:                                    # 편집 평가(2026-11-23 — 작성 뒤·검증 앞의 평가 단계) 결과
            import kiat_eval as KE
            L += KE.table_lines(str(e.get("date", "")))
        except Exception as ex:
            print(f"  ! 편집 평가 요약 실패(선정목록은 계속): {ex}")
        try:                                    # 선정 점수표(2026-12-16 — kiat_select.py 가 남긴 채점 기록)
            import kiat_select as KS
            L += KS.table_lines(str(e.get("date", "")))
        except Exception as ex:
            print(f"  ! 선정 점수표 실패(선정목록은 계속): {ex}")
        sel = e.get("selection") if isinstance(e.get("selection"), dict) else {}
        rej = [cell(_txt(r)) for r in (sel.get("rejected") or []) if _txt(r)]
        if rej:
            L.append("- 선정하지 않은 후보")
            L += [f"  - {r}" for r in rej[:12]]
        try:                                    # GPT 에이전트가 이미 실은 자료와 같은 문서라 후보 도구가 뺀 것(2026-12-03 — kiat_source_tool.py candidates 가 남긴 기록)
            import gpt_brief as GB
            ov = [cell(o) for o in GB.overlap_lines("daily", str(e.get("date", "")))]
        except Exception:
            ov = []
        if ov:
            L.append("- GPT 발행분이 이미 다룬 자료라 후보에서 뺀 것")
            L += [f"  - {o}" for o in ov[:8]]
        if e.get("out"):
            L.append(f"- 한글 파일: {pathlib.PurePosixPath(str(e['out'])).name}")
        L.append("")

    # 2. 수집 문서 목록
    L += [f"## 2. 수집 문서 목록 ({len(notes)}건)", ""]
    L.append("| NO. | 선정 | 원문 열람 | 유형분류 | 관련 분야 | 대상 국가 | 한글 제목 | 내용 | 발행기관 | 발간일 | 분량 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for i, (n, f) in enumerate(rows, 1):
        L.append(f"| {i} | {sel_cell(n['stem'], smap)} | {read_cell(n, rlog)} | {f['kind']} | {cell(f['field'])} | {f['country']} | "
                 f"{link(f['ko'], f['url'])} | {cell(X.one_line(n['body']))} | {cell(f['pub'])} | {f['date']} | {f['vol']} |")
    L.append("")

    # 3. 문서별 내용
    L += ["## 3. 문서별 내용", ""]
    for i, (n, f) in enumerate(rows, 1):
        L += detail_block(i, n, f, rlog, smap)

    # 4. 채택 자료의 문장별 근거
    #    2026-11-22 저녁 사용자 지시("검증과 pdf는 너가 저런식으로 바꿔")부터: 완성된 원고의 문장을 하나씩 원문 쪽과 다시 대조한
    #    검증표(검증 ID·실제 원고 문장·원문 위치·판정·대조한 내용·범위 — kiat_source_tool.py verify-prep/pages/verify)를 싣고,
    #    표가 원고·원문·열람 기록과 맞는지 본 기계 점검 결과를 묶음마다 한 줄로 적는다. 그 전의 근거표(원고 위치·내용·원문 쪽)는 그대로 싣는다.
    if ev_lines:
        L += ["## 4. 채택 자료의 문장별 근거", ""] + ev_lines
    # 5. 주간브리핑 — 같은 날 나가는 주간브리핑이 있으면 함께 싣는다
    wk = weekly_for(day)
    if wk:
        L += [f"## 5. 주간브리핑 ({wk.stem[:10]})", ""] + demote(wk.read_text(encoding="utf-8"), 2) + [""]
    # 주간 국내 산업기술정책 동향 — 이 메일에 함께 나가는 호가 있으면(월요일) 선정 사유·원문 열람·문장별 검증표를 싣는다(2026-11-22 밤)
    dom_on = False
    try:
        import kiat_domestic as KD
        mm = re.match(r"(\d\d)_(\d\d)_(\d\d)", brief.stem)
        dom, dstat = (KD.issue_for_mail(datetime.date(2000 + int(mm.group(1)), int(mm.group(2)), int(mm.group(3))), brief.stem)
                      if mm else (None, "none"))
        if dom and dstat in ("new", "same"):
            L += domestic_lines(dom, 6 if wk else 5)
            dom_on = True
    except Exception as ex:
        print(f"  ! 주간 국내 동향 절 실패(선정목록은 계속): {ex}")
    LAST.clear()
    LAST.update(notes=len(notes), read_full=n_full, read_part=n_part, evidence=n_ev, weekly=bool(wk), status=status,
                summary=bool(summ), verify=vstat, domestic=dom_on)

    out = out or (brief.parent / "첨부" / brief.stem / f"{brief.stem} 선정목록.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L).rstrip() + "\n", encoding="utf-8", newline="\n")
    try:
        shown = out.relative_to(vault())
    except ValueError:
        shown = out
    print(f"[선정목록] 생성: {shown} ({len(notes)}건, 원문 열람 전체 {n_full}·일부 {n_part})")
    return out


def build_for_brief(brief: pathlib.Path) -> pathlib.Path | None:
    """send_brief_mail 용: 브리핑 md 경로 → 선정목록 md 경로(없으면 None)."""
    return build(brief)


def main():
    args = [a for a in sys.argv[1:] if a != "--out"]
    out = None
    if "--out" in sys.argv:
        i = sys.argv.index("--out")
        out = pathlib.Path(sys.argv[i + 1])
        args = [a for a in args if a != sys.argv[i + 1]]
    arg = args[0] if args else None
    if arg and arg.lower().endswith(".md"):
        brief = pathlib.Path(arg) if pathlib.Path(arg).is_absolute() else vault() / arg
    else:
        brief = brief_path(arg or target_day())
    if not brief.exists():
        print(f"[선정목록] 브리핑 없음: {brief}")
        return
    build(brief, out)


if __name__ == "__main__":
    main()
