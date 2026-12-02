"""
build_daily_brief.py - 데일리브리핑 자동 생성 (비-LLM, 무료)

★ 브리핑 날짜 = 자료가 '도착한' 날 (2026-08-11 사용자 확정):
  새벽 03:05 실행 시 수집되는 것은 전날 도착한 메일·발간물이므로,
  오전 6시 이전 실행이면 **전날 날짜의 브리핑**을 생성/갱신한다.
  (예: 8/11 03:05 실행 → "26_08_10 데일리브리핑" 생성 → 03:50 발송)

수록 기준: "아직 어떤 데일리브리핑에도 실리지 않은 노트" 전부를 이번 브리핑에 담는다.
  - 기존 브리핑들의 '## 수집 문서' 절에 있는 위키링크를 수록 이력으로 삼는다(별도 상태파일 불필요).
  - PC 가 하루 꺼져 있어도 다음 실행 때 밀린 노트가 자동 수록되어 누락이 없다.

- 구조·목록은 이 스크립트가 만들고(결정론적), '## 오늘의 종합' 절의 내용만 Claude 가
  예약작업(policywiki-daily-detailed)에서 작성한다. 재실행해도 그 절의 내용은 보존된다.
- 마커 주석·안내문은 넣지 않는다. 각 문서에 웹 원문 URL 을 하이퍼링크로 명기한다.
- 수록할 노트가 없으면 파일을 만들지 않는다.

사용법:
  python scripts/build_daily_brief.py              # 자동(06시 이전=전날, 이후=오늘) + 미수록분 수록
  python scripts/build_daily_brief.py 2026-08-10   # 특정 날짜 재생성(기존 수록 목록 유지)
daily.py 가 매일 자동 호출한다.
"""
import sys, re, datetime, pathlib, unicodedata
from common import vault, SETTINGS

NOTES = vault() / "20_Notes"
OUTDIR = vault() / "40_Reports" / "데일리브리핑"

def one_liner(body: str) -> str:
    """노트 본문에서 한 줄 발췌: 정밀요약의 한줄요약 > 대략요약 첫 불릿."""
    m = re.search(r"## 한줄요약\n+([^\n]+)", body)
    if m:
        return m.group(1).strip()
    m = re.search(r"## 대략 요약[^\n]*\n- ([^\n]+)", body)
    if m:
        return m.group(1).strip()[:180]
    return ""


def keep_summary(text: str) -> str:
    """기존 파일의 '오늘의 종합' 내용 보존. (구버전 마커 형식도 인식)"""
    m = re.search(r"<!-- summary:start -->\n(.*?)\n<!-- summary:end -->", text or "", re.S)
    if m:
        s = m.group(1).strip()
        return "" if s.startswith("(자동 생성 브리핑") else s
    m = re.search(r"## 오늘의 종합\n+(.*?)\n+\*\*수집 ", text or "", re.S)
    return m.group(1).strip() if m else ""


def parse_all_notes() -> list[dict]:
    out = []
    for p in sorted(NOTES.glob("*.md")):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"^---\n(.*?)\n---", t, re.S)
        if not m:
            continue
        fm = m.group(1)

        def g(key):
            mm = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', fm, re.M)
            return mm.group(1).strip() if mm else ""

        inds = re.findall(r"^\s+- (.+)$",
                          (re.search(r"industries:\n((?:\s+- .*\n)+)", fm + "\n") or [None, ""])[1], re.M)
        out.append({"stem": unicodedata.normalize("NFC", p.stem),
                    "industry": (inds[0].strip() if inds else "미분류"),
                    "source": g("source"), "url": g("source_url"), "status": g("status"),
                    "added": g("added"), "line": one_liner(t[m.end():])})
    return out


def brief_path(day: str) -> pathlib.Path:
    return OUTDIR / f"{day[2:].replace('-', '_')} 데일리브리핑.md"


def members_of(path: pathlib.Path) -> set[str]:
    """브리핑 파일의 '## 수집 문서' 절에 실린 노트 위키링크(수록 이력)."""
    if not path.exists():
        return set()
    t = path.read_text(encoding="utf-8")
    body = t.split("## 수집 문서", 1)
    if len(body) < 2:
        return set()
    return {unicodedata.normalize("NFC", l.strip())
            for l in re.findall(r"\[\[([^\]|#]+)", body[1])}


def target_day() -> str:
    """자동 모드의 브리핑 날짜: 오전 6시 이전 실행이면 전날(새벽 수집분은 전날 도착 자료)."""
    now = datetime.datetime.now()
    d = now.date() - datetime.timedelta(days=1) if now.hour < 6 else now.date()
    return d.isoformat()


def main(day: str | None = None):
    explicit = day is not None
    day = day or target_day()
    dest = brief_path(day)
    all_notes = parse_all_notes()
    own = members_of(dest)

    if explicit and dest.exists():          # 특정 날짜 재생성: 기존 수록 목록 그대로
        notes = [n for n in all_notes if n["stem"] in own]
    elif explicit:                          # 과거 날짜 백필: 그날 added 기준
        notes = [n for n in all_notes if n["added"] == day]
    else:                                   # 자동: 기존 수록분 + 아직 어디에도 안 실린 노트
        covered = set()
        for p in OUTDIR.glob("*.md"):
            if p.name != dest.name:
                covered |= members_of(p)
        notes = [n for n in all_notes if n["stem"] in own or n["stem"] not in covered]

    if not notes:
        print(f"[데일리브리핑] {day} 수록할 노트 없음 — 생성 안 함")
        return

    old = dest.read_text(encoding="utf-8") if dest.exists() else ""
    summary = keep_summary(old)

    prio = set(SETTINGS.get("priority_industries", []) or [])
    by_ind: dict[str, list] = {}
    for n in notes:
        by_ind.setdefault(n["industry"], []).append(n)
    order = sorted(by_ind, key=lambda i: (i not in prio, -len(by_ind[i])))

    ind_line = " · ".join(f"{i} {len(by_ind[i])}건" for i in order)
    sections = []
    for ind in order:
        star = " ⭐" if ind in prio else ""
        sections.append(f"### {ind}{star} ({len(by_ind[ind])}건)")
        for n in by_ind[ind]:
            line = f" — {n['line']}" if n["line"] else ""
            if n["url"]:                                     # 원문 URL 하이퍼링크 명기
                src = f" ([{n['source'] or '원문'}]({n['url']}))"
            else:
                src = f" ({n['source']})" if n["source"] else ""
            sections.append(f"- [[{n['stem']}]]{src}{line}")
        sections.append("")

    summary_part = (summary + "\n\n") if summary else ""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(f"""---
type: report
topic: "데일리브리핑"
created: {day}
sources: {len(notes)}
---

# 데일리브리핑 ({day})

## 오늘의 종합
{summary_part}**수집 {len(notes)}건**: {ind_line}

## 수집 문서
{chr(10).join(sections).rstrip()}
""", encoding="utf-8")
    print(f"[데일리브리핑] 생성: {dest.name} (노트 {len(notes)}건)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
