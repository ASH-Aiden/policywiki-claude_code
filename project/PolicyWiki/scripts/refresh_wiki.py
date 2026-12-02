"""
refresh_wiki.py - 대시보드(00_Dashboard.md)와 산업 MOC(30_Industries/*.md)를
20_Notes 의 frontmatter 로부터 **결정론적으로 재생성**한다.

왜 이 스크립트인가(변질 방지 프레임워크의 핵심):
  - 대시보드/MOC 의 '목록·집계' 구조를 사람(또는 Claude 에이전트)이 손으로 고치면
    세션마다 형식이 조금씩 달라져 위키가 변질된다.
  - 그래서 구조는 전부 이 스크립트가 만들고, 사람/Claude 는 마커 블록 안의
    '내용'(산업별 동향 정리)만 쓴다.

보존되는 것: 각 MOC 의 <!-- overview:start --> ~ <!-- overview:end --> 블록
  (Claude 가 작성하는 산업별 동향 정리. 재생성 시 그대로 유지)
그 외 모든 부분은 실행할 때마다 새로 생성된다.

사용법: python scripts/refresh_wiki.py   (daily.py 가 매일 자동 호출)
"""
import re, pathlib, datetime, unicodedata
from common import ROOT, TAXONOMY, SETTINGS, vault

NOTES = vault() / "20_Notes"
MOCS = vault() / "30_Industries"
REPORTS = vault() / "40_Reports"
DASH = vault() / "00_Dashboard.md"

STATUS_KO = {"detailed": "정밀", "auto_rough": "대략"}


def parse_notes() -> list[dict]:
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
                          (re.search(r"industries:\n((?:\s+- .*\n)+)", fm + "\n") or [None, ""])[1],
                          re.M)
        out.append({
            "stem": p.stem,
            "title": unicodedata.normalize("NFC", g("title")),
            "date": g("date"),
            "added": g("added"),
            "status": g("status"),
            "industry": (inds[0].strip() if inds else TAXONOMY.get("default_industry", "미분류")),
            "series": g("series"),
            "source": g("source"),
        })
    out.sort(key=lambda n: (n["date"], n["stem"]), reverse=True)
    return out


def parse_reports() -> list[dict]:
    """40_Reports 하위폴더(데일리브리핑/주간브리핑 등) 포함 전체 보고서."""
    out = []
    for p in sorted(REPORTS.rglob("*.md")):
        if "첨부" in p.parts:        # mail-attachment copies (.../데일리브리핑/첨부/...) are not reports (2026-11-03)
            continue
        if "GPT브리프" in p.parts:   # GPT 에이전트 발행분을 받아 둔 폴더(gpt_brief.py) — 대시보드 보고서 목록에 넣지 않는다 (2026-11-22)
            continue
        t = p.read_text(encoding="utf-8")
        m = re.search(r"^---\n(.*?)\n---", t, re.S)
        fm = m.group(1) if m else ""

        def g(key):
            mm = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', fm, re.M)
            return mm.group(1).strip() if mm else ""

        rel = str(p.relative_to(vault())).replace("\\", "/")[:-3]   # .md 제거한 링크 경로
        out.append({"stem": p.stem, "rel": rel, "topic": g("topic"),
                    "created": g("created"), "sources": g("sources")})
    out.sort(key=lambda r: (r["created"], r["stem"]), reverse=True)
    return out


def industry_order() -> list[str]:
    prio = SETTINGS.get("priority_industries", []) or []
    all_inds = list(TAXONOMY["industries"].keys()) + [TAXONOMY.get("default_industry", "미분류")]
    return [i for i in prio if i in all_inds] + [i for i in all_inds if i not in prio]


def keep_block(text: str, name: str, default: str) -> str:
    """기존 파일에서 <!-- name:start --> ~ <!-- name:end --> 안쪽 내용을 보존."""
    m = re.search(rf"<!-- {name}:start -->\n(.*?)\n<!-- {name}:end -->", text or "", re.S)
    return m.group(1).strip("\n") if m else default


DASH_TREND_DEFAULT = "(아직 작성 전 — 매일 새벽 자동 갱신됩니다)"


def build_dashboard(notes, reports, old_text: str = ""):
    """전체 상황 파악용 대시보드 (데일리브리핑=그날의 흐름, 대시보드=누적 전체상).
    '🧭 전체 동향' 블록만 Claude 가 매일 갱신하고 나머지는 이 스크립트가 생성한다."""
    today = datetime.date.today().isoformat()
    prio = SETTINGS.get("priority_industries", []) or []
    order = industry_order()
    trend = keep_block(old_text, "trend", DASH_TREND_DEFAULT)

    nd = sum(1 for n in notes if n["status"] == "detailed")
    nr = sum(1 for n in notes if n["status"] == "auto_rough")
    week_ago = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    new7 = sum(1 for n in notes if (n["added"] or n["date"]) >= week_ago)
    n_daily = sum(1 for r in reports if r["topic"] == "데일리브리핑")
    n_week = sum(1 for r in reports if r["topic"] == "주간브리핑")

    # 산업별 현황: 문서수·정밀·7일 신규·최신 문서까지 한 표에
    cnt = ["| 산업 | 문서 | 정밀 | 7일 신규 | 최신 문서 |", "|---|---|---|---|---|"]
    for ind in order:
        grp = [n for n in notes if n["industry"] == ind]
        if not grp and ind not in prio:
            continue                                   # 문서 없는 비우선 산업은 표에서 생략
        d = sum(1 for n in grp if n["status"] == "detailed")
        w = sum(1 for n in grp if (n["added"] or n["date"]) >= week_ago)
        star = " ⭐" if ind in prio else ""
        if grp:
            latest = grp[0]
            short = latest["title"][:26] + ("…" if len(latest["title"]) > 26 else "")
            short = short.replace("|", "ㅣ")
            last = f"[[{latest['stem']}\\|{short}]] ({latest['date'][5:]})"
        else:
            last = "—"
        cnt.append(f"| [[30_Industries/{ind}\\|{ind}]]{star} | {len(grp)} | {d} | "
                   f"{'+' + str(w) if w else '·'} | {last} |")
    cnt.append(f"| **합계** | **{nd + nr}** | **{nd}** | **+{new7}** | |")

    recent = ["| 날짜 | 문서 | 산업 | 상태 |", "|---|---|---|---|"]
    for n in notes[:10]:
        recent.append(f"| {n['date']} | [[{n['stem']}]] | {n['industry']} | {STATUS_KO.get(n['status'], n['status'])} |")

    rough = [n for n in notes if n["status"] == "auto_rough"]
    rough_p = [n for n in rough if n["industry"] in prio]
    rough_np = len(rough) - len(rough_p)
    need = [f"- {n['date']} — [[{n['stem']}]] ({n['industry']})" for n in rough_p[:8]]
    if len(rough_p) > 8:
        need.append(f"- … 외 {len(rough_p) - 8}건")
    if not rough_p:
        need = ["- (없음 — 우선순위 산업은 전부 정밀요약 완료)"]
    need.append(f"- 비우선순위 대략요약 {rough_np}건은 요청 시 정밀요약합니다")

    def rep_lines(kind, limit):
        rs = [r for r in reports if r["topic"] == kind][:limit]
        return [f"- {r['created']} — [[{r['rel']}|{r['stem']}]] (참고 {r['sources']}건)" for r in rs] or ["- (아직 없음)"]

    daily = rep_lines("데일리브리핑", 5)
    weekly = rep_lines("주간브리핑", 4)
    etc = [f"- {r['created']} — [[{r['rel']}|{r['stem']}]] ({r['topic']})"
           for r in reports if r["topic"] not in ("데일리브리핑", "주간브리핑")]
    etc_block = ("\n**기타 보고서**\n" + "\n".join(etc)) if etc else ""

    moc_prio = " · ".join(f"[[30_Industries/{i}|{i}]]" for i in order if i in prio)
    moc_rest = " · ".join(f"[[30_Industries/{i}|{i}]]" for i in order if i not in prio)

    # 주의: 표(테이블) 앞에는 HTML 주석·다른 줄이 붙으면 Obsidian 이 표로 렌더링하지
    # 않는다. 대시보드는 어차피 매일 전체 재생성되므로 보존용 마커는 trend 블록에만 쓴다.
    return f"""---
type: dashboard
updated: {today}
---
# 📊 정책 위키 대시보드

## 📌 한눈에

- **전체 {nd + nr}건** (정밀요약 {nd} · 대략요약 {nr}) — 최근 7일 신규 **{new7}건**
- 브리핑: 데일리 {n_daily}건 · 주간 {n_week}건 발간 — 갱신 {today}

## 🧭 전체 동향

<!-- trend:start -->

{trend}

<!-- trend:end -->

## 🏭 산업별 현황 (⭐ = 우선순위, 매일 자동 정밀요약)

{chr(10).join(cnt)}

## 🆕 최근 추가 (10건)

{chr(10).join(recent)}

## ✍️ 정밀요약 대기 — 우선순위 {len(rough_p)}건

{chr(10).join(need)}

## 📑 브리핑

**📰 데일리브리핑**
{chr(10).join(daily)}

**📚 주간브리핑**
{chr(10).join(weekly)}{etc_block}

## 🔎 산업별 지도(MOC)

**우선순위**: {moc_prio}
**기타**: {moc_rest}
"""


MOC_OVERVIEW_DEFAULT = "(아직 정리 없음)"


def build_moc(ind: str, notes, reports, old_text: str):
    today = datetime.date.today().isoformat()
    group = [n for n in notes if n["industry"] == ind]
    overview = keep_block(old_text, "overview", MOC_OVERVIEW_DEFAULT)

    if group:
        docs = [f"- {n['date']} — [[{n['stem']}]] ({STATUS_KO.get(n['status'], n['status'])}"
                + (f", {n['series']}" if n["series"] else "") + ")" for n in group]
    else:
        docs = ["- (아직 수집된 문서가 없습니다)"]

    # 데일리브리핑은 산업별 문서가 아니므로 MOC 에는 싣지 않는다.
    rel = [f"- {r['created']} — [[{r['rel']}|{r['stem']}]]"
           for r in reports if ind in (r["topic"] or "") or r["topic"] == "주간브리핑"]
    rel = rel or ["- (없음)"]

    return f"""---
type: moc
industry: {ind}
updated: {today}
---
# 🗺️ {ind} — 산업 지도(MOC)

## 📌 동향 정리
<!-- overview:start -->
{overview}
<!-- overview:end -->

## 📚 이 산업의 문서 ({len(group)}건, 최신순)
<!-- docs:start -->
{chr(10).join(docs)}
<!-- docs:end -->

## 📑 관련 보고서
<!-- reports:start -->
{chr(10).join(rel)}
<!-- reports:end -->
"""


def main():
    notes = parse_notes()
    reports = parse_reports()
    old_dash = DASH.read_text(encoding="utf-8") if DASH.exists() else ""
    DASH.write_text(build_dashboard(notes, reports, old_dash), encoding="utf-8")
    MOCS.mkdir(exist_ok=True)
    wanted = set(industry_order())
    for ind in sorted(wanted):
        p = MOCS / f"{ind}.md"
        old = p.read_text(encoding="utf-8") if p.exists() else ""
        p.write_text(build_moc(ind, notes, reports, old), encoding="utf-8")
    # taxonomy 에 없는 MOC 파일 경고(삭제는 하지 않음 — 사람이 판단)
    for p in MOCS.glob("*.md"):
        if p.stem not in wanted:
            print(f"  ! taxonomy 에 없는 MOC: {p.name} (직접 확인 필요)")
    print(f"[refresh_wiki] 대시보드 + MOC {len(wanted)}개 재생성 (노트 {len(notes)}건, 보고서 {len(reports)}건)")


if __name__ == "__main__":
    main()
