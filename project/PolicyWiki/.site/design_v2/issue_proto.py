# 이슈 위키 시험: 이슈 초안 목록(이름·묶음·매칭 규칙)을 볼트 노트에 적용해 문서 수·연결 강도를 본다(읽기 전용).
# 결과는 스크래치의 issue_proto.json 에 저장 — 볼트는 건드리지 않는다.
import collections
import json
import pathlib
import re
import sys
import unicodedata

ROOT = pathlib.Path(r"D:/Claude/LLM 위키/산업정책/PolicyWiki")
sys.path.insert(0, str(ROOT / "scripts"))
import build_watch_xlsx as X  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
nfc = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731

ISSUES = [
    # (묶음, 이름, 매칭 규칙) — 2026-11-22 사용자 지시: 먼저 산업별로 묶고, 그다음 특수 상황을 묶는다
    ("산업|반도체", "첨단 반도체 수출통제", r"수출\s*통제|export control|우회\s*수출|원격\s*접근|輸出規制|輸出管理|出口管制|엔티티|수출\s*관리|양용\s*품목|이중용도"),
    ("산업|반도체", "반도체 산업정책·보조금", r"반도체.{0,12}(보조금|지원|투자|공장|클러스터|특별법|산업|전략)|칩스법|CHIPS|HBM|파운드리|半導体"),
    ("산업|AI·디지털", "AI 데이터센터·전력", r"데이터\s*센터|data\s*cent|aidc|データセンター|数据中心|AI\s*인프라|컴퓨팅\s*인프라"),
    ("산업|AI·디지털", "AI 규제·안전", r"AI\s*안전|AI\s*거버넌스|AI\s*규제|AI\s*기본법|AI\s*법|AI Act|ai safety|ai governance|프런티어\s*AI|초지능|슈퍼지능|AGI|통제력 상실"),
    ("산업|AI·디지털", "생성형 AI·에이전트 확산", r"생성형\s*AI|AI\s*에이전트|에이전틱|agentic|generative ai|AI\s*(도입|확산|활용률)"),
    ("산업|AI·디지털", "AI와 노동·생산성", r"AI\s*노출도|AI.{0,14}(일자리|노동|고용|생산성)|(일자리|노동\s*시장|고용|생산성).{0,14}AI"),
    ("산업|AI·디지털", "플랫폼·경쟁 규제", r"플랫폼.{0,10}(규제|법|경쟁|독점)|디지털시장법|DMA|디지털세|경쟁\s*정책|반독점|경쟁\s*당국|CMA|앱\s*마켓"),
    ("산업|로봇", "피지컬 AI·휴머노이드", r"피지컬\s*AI|physical ai|휴머노이드|로봇"),
    ("산업|배터리·이차전지", "배터리 공급망·전고체", r"배터리|이차\s*전지|전고체"),
    ("산업|자동차", "전기차 전환·자동차 통상", r"전기차|전동화|친환경차|자동차.{0,10}(관세|수출|산업|전환)|자동차산업|automotive"),
    ("산업|철강", "철강 과잉설비·무역구제", r"철강|steel|스테인리스|반덤핑|세이프가드"),
    ("산업|조선", "조선·해운 재건", r"조선\s*(업|소|산업)|선박|해사|해운|shipbuilding|MASGA"),
    ("산업|바이오·헬스케어", "바이오 제조·바이오안보", r"바이오\s*(제조|안보|경제|데이터|혁신)|생물\s*보안|biosecurity|biotech|거울\s*생명"),
    ("산업|양자", "양자 기술", r"양자\s*(컴퓨|기술|통신|센싱|내성|플래그십)|quantum|PQC"),
    ("산업|에너지·탄소", "원전·SMR", r"원전|SMR|원자력|nuclear|우라늄|핵연료"),
    ("산업|에너지·탄소", "전력망·전기요금", r"전력망|송전|전력\s*계통|계통\s*영향|전기화|전기\s*요금|전력\s*(수요|설비|시장)|grid"),
    ("산업|에너지·탄소", "청정에너지·수소", r"재생\s*에너지|태양광|풍력|수소|hydrogen|청정\s*에너지|IRA|인플레이션\s*감축법"),
    ("산업|에너지·탄소", "탄소중립·배출권", r"탄소\s*중립|배출권|ETS|넷제로|NDC|온실가스|메탄"),
    ("산업|소재·화학", "핵심광물·희토류", r"핵심\s*광물|희토류|critical mineral|rare earth|리튬|갈륨|흑연|重要鉱物|중요\s*광물|비축"),
    ("산업|항공·방산", "방산·우주 산업", r"방산|방위\s*산업|국방.{0,8}(산업|기술|조달)|우주\s*(산업|경쟁력|법|안보)|space"),
    ("상황|통상 갈등", "미국 관세(232조·상호관세)", r"232조|상호\s*관세|IEEPA|301조|품목\s*관세|관세\s*(정책|위협|부과|인상|협상)|tariff"),
    ("상황|통상 갈등", "무역협정·통상 규범", r"CPTPP|FTA|USMCA|WTO|무역\s*협정|통상\s*협정|무역\s*원활화"),
    ("상황|통상 갈등", "CBAM·탄소 통상", r"CBAM|탄소\s*국경"),
    ("상황|통상 갈등", "표준·기술규제", r"국가\s*표준|표준화|국제\s*표준|standardi[sz]|기술\s*규제|TBT"),
    ("상황|경제안보", "미중 기술경쟁", r"미\s*[·‧]?\s*중\s*(경쟁|갈등|기술|AI|관계|무역)|美中|US.China|대중국\s*(견제|규제|제재|투자)|대중\s*(견제|규제|제재|과학)"),
    ("상황|경제안보", "경제안보·공급망 재편", r"경제\s*안보|공급망|디리스킹|리쇼어링|friend.?shor|supply chain"),
    ("상황|경제안보", "외국인투자·투자심사", r"외국인\s*투자|FDI|투자\s*심사|CFIUS|대미\s*투자|투자\s*유치"),
    ("상황|경제안보", "연구안보·국제 과학협력", r"연구\s*보안|연구\s*안보|research security|과학\s*협력|국제\s*공동\s*연구"),
    ("상황|주요국 정책 변화", "미 중간선거 이후 정책 변화", r"중간\s*선거|midterm|中間選挙"),
    ("상황|주요국 정책 변화", "중국 15차 5개년·산업정책", r"15차\s*5개년|15·5|공업정보화부|MIIT|중국.{0,12}(산업정책|규획|보조금|표준|실시방안)|과잉\s*(생산|설비)|overcapacity|내권"),
    ("상황|주요국 정책 변화", "EU 산업정책·규제", r"산업가속화법|청정산업딜|Clean Industrial|경쟁력\s*(나침반|기금)|유럽의회|EU\s*(집행위|규정|지침|법안)|옴니버스|MEPs"),
    ("상황|주요국 정책 변화", "주요국 보조금·산업정책 경쟁", r"보조금|세액\s*공제|subsid|국부\s*펀드|전략\s*기금|산업\s*정책"),
    ("상황|지정학·에너지 위기", "호르무즈 해협·에너지안보", r"호르무즈|에너지\s*안보|국제\s*유가|석유\s*최고가격|원유|LNG"),
]
RX = [(g, n, re.compile(p, re.I)) for g, n, p in ISSUES]

notes = []
for p in sorted((ROOT / "20_Notes").glob("*.md")):
    try:
        n = X.parse_note(p)
    except Exception:
        continue
    f = X.fields_of(n)
    m = re.search(r"^## 키워드\s*\n(.*?)(?=^---|^## |\Z)", n["body"], re.S | re.M)
    kw = m.group(1).replace("\n", " ") if m else ""
    one = X.one_line(n["body"])
    text = " | ".join([f["ko"], f["orig"], kw, one])
    tags = [name for _, name, rx in RX if rx.search(text)]
    notes.append({"stem": n["stem"], "ko": f["ko"], "pub": f["pub"], "country": f["country"], "date": f["date"],
                  "added": n.get("added", ""), "ind": n["industry"], "one": one, "issues": tags})

cnt = collections.Counter(t for n in notes for t in n["issues"])
pair = collections.Counter()
for n in notes:
    ts = sorted(set(n["issues"]))
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            pair[(ts[i], ts[j])] += 1
tagged = sum(1 for n in notes if n["issues"])
foreign = [n for n in notes if "한국" not in (n["country"] or "한국")]
print(f"노트 {len(notes)}건 중 이슈가 하나라도 붙은 문서 {tagged}건({tagged / len(notes):.0%}) · 해외 자료 {len(foreign)}건 중 {sum(1 for n in foreign if n['issues'])}건")
print("문서당 이슈 수:", dict(sorted(collections.Counter(len(n["issues"]) for n in notes).items())))
print("\n이슈 | 문서 | 해외 | 강하게 이어진 이슈(함께 다룬 문서 수)")
for g, name, _ in ISSUES:
    links = sorted(((b if a == name else a, c) for (a, b), c in pair.items() if name in (a, b)), key=lambda x: -x[1])[:3]
    fo = sum(1 for n in foreign if name in n["issues"])
    print(f"{g} | {name} | {cnt[name]} | {fo} | " + ", ".join(f"{k} {c}" for k, c in links))
(HERE / "issue_proto.json").write_text(json.dumps({"issues": [{"group": g, "name": n, "count": cnt[n]} for g, n, _ in ISSUES],
                                                    "pairs": [[a, b, c] for (a, b), c in pair.items()], "notes": notes},
                                                   ensure_ascii=False), encoding="utf-8")
print("\n가장 강한 연결 12:", ", ".join(f"{a}↔{b} {c}" for (a, b), c in pair.most_common(12)))
