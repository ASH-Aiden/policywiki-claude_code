"""
site_issues.py - 이슈 위키의 자료 층: 이슈 목록(config/issues.yaml)을 볼트 노트에 적용한다 (LLM 토큰 0)

2026-11-22 사용자 지시: "단어간의 연결성과 그 정도, 그 단어를 누르면 취합된 내용에 대한 트렌드" + "이슈는 산업별로 우선 묶고 그 다음에
특수 상황들을 묶어봐" + "'특수 상황:' 이 말은 빼".
- 자유 키워드는 5,656종 중 84%가 한 문서에만 나와 지도가 되지 않는다 → **정해 둔 이슈 목록**의 정규식으로 문서를 잇는다.
- 문서 하나에 이슈가 여러 개 붙을 수 있고, 두 이슈의 연결 정도 = 두 이슈를 함께 다룬 문서 수.
- 볼트는 읽기만 한다. 결과는 site_pages.py 가 사이트의 위키 쪽(이슈 지도·이슈 쪽)과 홈의 이슈 색인을 만들 때 쓴다.

사용법:  python scripts/site_issues.py            # 이슈별 문서 수와 강한 연결을 출력(점검용)
"""
import collections
import pathlib
import re
import sys
import unicodedata

import yaml

from common import vault

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONF = ROOT / "config" / "issues.yaml"
TRENDS = ROOT / "config" / "issue_trends"


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def slug_of(name: str) -> str:
    """이슈 이름 → 사이트 파일 이름(한글 유지, 주소에 곤란한 기호만 바꾼다)"""
    s = re.sub(r"[()\[\]{}<>:\"'?*|\\/]", " ", nfc(name))
    s = re.sub(r"[·\s]+", "-", s).strip("-")
    return s


def load_issues() -> list[dict]:
    d = yaml.safe_load(CONF.read_text(encoding="utf-8")) or {}
    out = []
    for i, x in enumerate(d.get("issues") or [], 1):
        out.append({"no": i, "kind": x["kind"], "group": x["group"], "name": x["name"], "desc": x.get("desc", ""),
                    "rx": re.compile(x["pattern"], re.I), "slug": slug_of(x["name"])})
    return out


def load_notes() -> list[dict]:
    """볼트 노트 전부 → [{stem, ko, orig, pub, country, date, added, ind, one, url, pages, kw, status}]"""
    import build_watch_xlsx as X
    out = []
    for p in sorted((vault() / "20_Notes").glob("*.md")):
        try:
            n = X.parse_note(p)
            f = X.fields_of(n)
        except Exception:
            continue
        m = re.search(r"^## 키워드\s*\n(.*?)(?=^---|^## |\Z)", n["body"], re.S | re.M)
        out.append({"stem": nfc(n["stem"]), "ko": f["ko"], "orig": f["orig"], "pub": f["pub"], "country": f["country"],
                    "date": f["date"] or "", "added": str(n.get("added") or ""), "ind": n["industry"], "one": X.one_line(n["body"]),
                    "url": f["url"], "pages": n.get("pages"), "kw": (m.group(1).replace("\n", " ").strip() if m else ""),
                    "status": n.get("status", ""), "file": str(n.get("file") or ""), "body": clean_body(n["body"])})
    return out


def clean_body(body: str) -> str:
    """검색용 본문: 제목 줄·인용 줄·원본 링크 꼬리·개조식 기호를 걷어낸 글(한 줄로). 키워드 절은 따로 있으므로 뺀다."""
    out = []
    skip = False
    for ln in (body or "").splitlines():
        s = ln.strip()
        if s.startswith("## "):
            skip = s[3:].strip().startswith("키워드")
            continue
        if skip or not s or s.startswith(("#", ">", "---", "|")):
            continue
        s = re.sub(r"^(?:□|■|ㅇ|○|∙|·|-|–|\*)\s*", "", s)
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", s)
        s = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", s)
        out.append(s)
    return re.sub(r"\s+", " ", " ".join(out)).strip()


def tag(notes: list[dict], issues: list[dict]) -> tuple[dict, dict]:
    """노트마다 n['issues'](이슈 이름 목록)를 붙이고 (이슈별 문서 수, 이슈 쌍별 함께 다룬 문서 수)를 돌려준다."""
    cnt, pair = collections.Counter(), collections.Counter()
    for n in notes:
        text = " | ".join([n["ko"], n["orig"], n["kw"], n["one"]])
        n["issues"] = [i["name"] for i in issues if i["rx"].search(text)]
        cnt.update(n["issues"])
        ts = sorted(set(n["issues"]))
        for a in range(len(ts)):
            for b in range(a + 1, len(ts)):
                pair[(ts[a], ts[b])] += 1
    return cnt, pair


def trend_of(issue: dict) -> str:
    """이슈의 트렌드 글(config/issue_trends/{slug}.md) — 없으면 빈 글. 새벽 작업이 새 문서가 들어온 이슈만 갱신한다."""
    p = TRENDS / f"{issue['slug']}.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    issues = load_issues()
    notes = load_notes()
    cnt, pair = tag(notes, issues)
    tagged = sum(1 for n in notes if n["issues"])
    print(f"노트 {len(notes)}건 중 이슈가 하나라도 붙은 문서 {tagged}건({tagged / max(1, len(notes)):.0%}) · 이슈 {len(issues)}개")
    for i in issues:
        links = sorted(((b if a == i["name"] else a, c) for (a, b), c in pair.items() if i["name"] in (a, b)), key=lambda x: -x[1])[:3]
        print(f"{i['group']:<12} | {i['name']:<22} | {cnt[i['name']]:>4} | " + ", ".join(f"{k} {c}" for k, c in links)
              + (" | 트렌드 있음" if trend_of(i) else ""))


if __name__ == "__main__":
    main()
