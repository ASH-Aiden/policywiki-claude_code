"""
build_report.py - 필요할 때 산업별/주제별 보고서 생성
사용법:
  python scripts/build_report.py 반도체
  python scripts/build_report.py 반도체 --since 2026-01-01
  python scripts/build_report.py "HBM 공급망" --query   # 자유 주제(요약본 검색)

★ 토큰 절감 핵심: 원본 PDF가 아니라 이미 만들어둔 '노트 요약'만 모아 투입.
   문서가 수백 건이어도 입력은 요약 몇 페이지 수준.
"""
import sys, datetime, re, pathlib
from common import folder, ask_claude, SETTINGS, log_usage

def _find(pattern, text, default="", flags=0):
    m = re.search(pattern, text, flags)
    return m.group(1) if m else default

def read_notes():
    """20_Notes 의 각 노트에서 frontmatter(제목/날짜/산업)와 본문을 파싱."""
    notes = []
    for p in sorted(folder("notes").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"^---\n(.*?)\n---\n(.*)$", t, re.S)
        fm, body = (m.group(1), m.group(2)) if m else ("", t)
        ind_block = _find(r"industries:\n((?:\s*-.*\n)+)", fm + "\n")
        inds = [x.strip() for x in re.findall(r"^\s*-\s*(.+)$", ind_block, re.M)]
        notes.append({
            "path": p,
            "title": _find(r'title:\s*"?(.*?)"?\s*$', fm, p.stem, re.M),
            "date": _find(r"date:\s*(\S+)", fm),
            "industries": inds,
            "body": body,
        })
    return notes

REPORT_SYSTEM = (
    "당신은 산업기술정책 전문가입니다. 여러 정책보고서 요약을 종합해 "
    "의사결정자용 브리핑을 작성합니다. 출처(문서 제목)를 본문에 명시하고, "
    "요약에 없는 내용은 지어내지 않습니다.")

def main():
    if len(sys.argv) < 2:
        print("사용: python build_report.py <산업 또는 주제> [--since YYYY-MM-DD] [--query] [--premium]")
        return
    topic = sys.argv[1]
    since = None; free_query = "--query" in sys.argv; premium = "--premium" in sys.argv
    if "--since" in sys.argv:
        since = sys.argv[sys.argv.index("--since")+1]

    notes = read_notes()
    if free_query:
        sel = [n for n in notes if any(w in (n["title"]+n["body"]) for w in topic.split())]
    else:
        sel = [n for n in notes if topic in n["industries"]]
    if since:
        sel = [n for n in sel if n["date"] >= since]

    if not sel:
        print(f"'{topic}' 관련 노트가 없습니다. 먼저 수집/처리하세요."); return
    print(f"[보고서] '{topic}' - 노트 {len(sel)}건 종합")

    # 요약본만 이어붙임(원문 아님)
    corpus = "\n\n".join(f"### {n['title']} ({n['date']})\n{n['body']}" for n in sel)
    prompt = f"""다음은 '{topic}' 관련 정책보고서 요약 모음입니다({len(sel)}건).
이를 종합해 아래 구조의 브리핑을 작성하세요.

# {topic} 정책 동향 브리핑
## 개요
## 주요 흐름 (3~5개, 각 문단)
## 쟁점 및 이견
## 정책 시사점 / 제언
## 참고 문서 목록 (제목·날짜)

--- 요약 모음 ---
{corpus}"""

    model = SETTINGS["models"]["report_premium"] if premium else SETTINGS["models"]["report"]
    out, usage = ask_claude(REPORT_SYSTEM, prompt, model=model, max_tokens=4000, cache_system=True)
    log_usage("report", usage, note=topic)

    fname = f"{datetime.date.today():%Y-%m-%d}_{topic}_브리핑.md"
    dest = folder("reports") / fname
    header = (f"---\ntype: report\ntopic: \"{topic}\"\ncreated: {datetime.date.today()}\n"
              f"sources: {len(sel)}\n---\n\n")
    dest.write_text(header + out, encoding="utf-8")
    print(f"→ 저장: {dest}  (입력 {usage['in']}토큰 / 캐시읽기 {usage['cache_read']})")

if __name__ == "__main__":
    main()
