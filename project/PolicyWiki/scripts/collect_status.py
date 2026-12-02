"""
collect_status.py - 가장 최근 수집 실행(daily.py)의 수집처별 결과를 로그에서 읽어 요약 (LLM 토큰 0)

2026-11-22 사용자 지시("메일을 이런 식으로 — 수집처 40곳 중 확인 18곳, 일부 확인 21곳, 미확인 1곳(…)으로 부분 수집입니다")로 신설.
수집 스크립트는 건드리지 않는다. 99_Logs/daily_run.log 의 마지막 실행 구간('1. 이메일 수집' ~ '4. 문서 처리' 앞)에서
수집처 머리줄([RSS]·[크롤링]·[KDI정책정보]·[이메일])과 그 아래 '  ! …'(오류)·'  → 신규 N건' 줄을 읽어 판정한다.

판정
  확인      : 오류 줄 없음
  일부 확인 : 목록은 읽었으나 일부 항목이 실패(내려받기 실패·빈 응답·시간 초과 등)
  미확인    : 목록 자체를 못 읽었거나(접근·파싱 실패, 항목 0건), 읽은 항목이 전부 막힘(오류 5건 이상이고 신규 0건)

사용법: python scripts/collect_status.py          # 요약 한 줄 + 일부 확인·미확인 목록 출력, 99_Logs/collect_status.json 갱신
다른 스크립트에서: latest() → dict | None,  sentence(st) → 메일용 한 문장
"""
import json
import re
import sys

from common import vault

HEAD = re.compile(r"^\[(이메일|RSS|크롤링|KDI정책정보)\]\s*(.*)$")
NEW = re.compile(r"→\s*신규\s*(\d+)건")
LIST_FAIL = re.compile(r"피드 접근 실패|피드 파싱 실패|목록 페이지 접근 실패|사이트맵 접근 실패|목록 API 실패|항목 0건|IMAP|로그인 실패|접속 실패")
KINDS = [("빈 응답", r"빈 응답"), ("접근 실패", r"접근 실패|상세 실패|상세 페이지 실패|관련 페이지 실패|목록 접근 실패|사이트맵 실패"),
         ("내려받기 실패", r"다운로드 실패|3회 실패|다운로드 시간 초과"), ("PDF 아님", r"PDF 아님"), ("시간 초과", r"시간 예산")]


def _reason(errs: list) -> str:
    out, used = [], 0
    for label, pat in KINDS:
        k = sum(1 for e in errs if re.search(pat, e))
        if k:
            out.append(f"{label} {k}건")
            used += k
    if not out and errs:
        out.append(re.sub(r"https?://\S+", "", errs[0]).strip(" :!")[:40])
    return ", ".join(out)


def latest() -> dict | None:
    log = vault() / "99_Logs" / "daily_run.log"
    if not log.exists():
        return None
    with open(log, "rb") as fh:
        fh.seek(max(0, log.stat().st_size - 1_500_000))
        t = fh.read().decode("utf-8", "replace")
    i = t.rfind("===== 1. 이메일 수집")
    if i < 0:
        return None
    j = t.find("===== 4. 문서 처리", i)
    blk = t[i:j if j > 0 else len(t)]
    srcs, cur = [], None
    for ln in blk.splitlines():
        m = HEAD.match(ln)
        if m:
            kind, rest = m.group(1), m.group(2)
            if kind in ("RSS", "크롤링"):
                if " - " not in rest:          # 웹 크롤링 단계가 RSS 목록을 한 번 더 도는 줄 — 수집처로 세지 않는다
                    cur = None
                    continue
                name = rest.split(" - ", 1)[0].strip()
            elif kind == "KDI정책정보":
                name = "KDI 정책정보 " + rest.replace("목록", "").strip()
            else:
                if cur and cur["kind"] == "이메일":
                    continue
                name = "이메일 구독"
            cur = {"name": name, "kind": kind, "errs": [], "new": None}
            srcs.append(cur)
            continue
        if ln.startswith("====="):
            cur = None
            continue
        if cur is None:
            continue
        s = ln.strip()
        if s.startswith("!"):
            cur["errs"].append(s)
        else:
            mm = NEW.search(s)
            if mm:
                cur["new"] = int(mm.group(1))
    if not srcs:
        return None
    for s in srcs:
        e = s["errs"]
        if any(LIST_FAIL.search(x) for x in e) or (s["kind"] in ("RSS", "크롤링") and (s["new"] or 0) == 0 and len(e) >= 5):
            s["status"] = "미확인"
        elif e:
            s["status"] = "일부 확인"
        else:
            s["status"] = "확인"
        s["reason"] = _reason(e)
    st = {"total": len(srcs),
          "ok": sum(1 for s in srcs if s["status"] == "확인"),
          "partial": sum(1 for s in srcs if s["status"] == "일부 확인"),
          "fail": sum(1 for s in srcs if s["status"] == "미확인"),
          "new": sum(s["new"] or 0 for s in srcs),
          "sources": [{"name": s["name"], "status": s["status"], "new": s["new"], "reason": s["reason"]} for s in srcs]}
    try:
        (vault() / "99_Logs" / "collect_status.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return st


def sentence(st: dict) -> str:
    if not st:
        return ""
    if st["partial"] == 0 and st["fail"] == 0:
        return f"수집처 {st['total']}곳을 모두 확인했습니다."
    parts = [f"확인 {st['ok']}곳"]
    if st["partial"]:
        parts.append(f"일부 확인 {st['partial']}곳")
    if st["fail"]:
        names = [s["name"] for s in st["sources"] if s["status"] == "미확인"]
        parts.append(f"미확인 {st['fail']}곳({', '.join(names[:3])}{' 등' if len(names) > 3 else ''})")
    return f"수집처 {st['total']}곳 중 " + ", ".join(parts) + "으로 부분 수집입니다."


def md_lines(st: dict) -> list:
    """선정목록 md 의 '수집 현황' 절."""
    if not st:
        return []
    L = [sentence(st)]
    bad = [s for s in st["sources"] if s["status"] != "확인"]
    if bad:
        L += ["", "| 수집처 | 상태 | 사유 |", "|---|---|---|"]
        L += [f"| {s['name']} | {s['status']} | {s['reason']} |" for s in bad]
    return L


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    r = latest()
    if not r:
        print("최근 수집 실행 기록을 찾지 못했습니다")
    else:
        print(sentence(r))
        for x in r["sources"]:
            if x["status"] != "확인":
                print(f"  {x['status']}: {x['name']} — {x['reason']}")
