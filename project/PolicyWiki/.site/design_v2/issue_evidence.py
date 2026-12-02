# 'AI 데이터센터·전력' 이슈로 묶인 노트에서 트렌드 근거(공급·수요·자금·전력 위험 관련 줄)를 뽑는다(읽기 전용, 노트 요약만 본다).
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(r"D:/Claude/LLM 위키/산업정책/PolicyWiki")
HERE = pathlib.Path(__file__).resolve().parent
D = json.loads((HERE / "issue_proto.json").read_text(encoding="utf-8"))
ISSUE = sys.argv[1] if len(sys.argv) > 1 else "AI 데이터센터·전력"
MODE = sys.argv[2] if len(sys.argv) > 2 else "risk"
docs = sorted([n for n in D["notes"] if ISSUE in n["issues"]], key=lambda n: n["date"])
RISK = re.compile(r"과잉|거품|버블|과열|좌초|공급\s*(초과|역전|과잉)|수요.{0,10}(둔화|불확실|못 미|하회)|부채|차입|순환\s*금융|장부\s*밖|수익성|회수|감가|"
                  r"유휴|overbuild|bubble|stranded|병목|지연|전기\s*요금|용수|인허가\s*중단|모라토리엄|반대")
if MODE == "risk":
    k = 0
    for n in docs:
        p = ROOT / "20_Notes" / (n["stem"] + ".md")
        if not p.exists():
            continue
        body = p.read_text(encoding="utf-8")
        body = body.split("## 키워드")[0]
        hits = []
        for ln in body.splitlines():
            s = ln.strip()
            if s.startswith(("title:", "#", ">", "source", "file:")) or len(s) < 20:
                continue
            if "데이터센터" in s or "data cent" in s.lower() or "AI 인프라" in s:
                if RISK.search(s):
                    hits.append(re.sub(r"^[□ㅇ\-\*\s]+", "", s)[:150])
        if hits:
            k += 1
            print(f"[{n['date'][5:]}] {n['pub'][:14]} | {n['ko'][:38]}")
            for h in hits[:3]:
                print("   ·", h)
    print("근거 줄이 있는 문서", k, "/", len(docs))
else:
    import collections
    print("월별:", dict(sorted(collections.Counter(n["date"][:7] for n in docs).items())))
    print("국가:", collections.Counter(n["country"] for n in docs).most_common(6))
    for n in docs:
        if "한국" not in (n["country"] or "한국"):
            print(f"[{n['date'][5:]}] {n['pub'][:12]} | {n['ko'][:46]}")
