"""
retro_filter.py - 기존 auto_rough 노트에 수집 필터 v3(게이트①②·분류기)를 소급 적용 (2026-10-20)

  python scripts/retro_filter.py            # 드라이런: 삭제/유지/재분류 판정만 출력 + 99_Logs/retro_filter_plan.tsv
  python scripts/retro_filter.py --apply    # 실제 적용: drop_note 로 삭제, 재분류 frontmatter 수정, 브리핑 재생성

판정 순서(process.py 와 동일): 전역 제외 → KDI 발행기관 deny/allow → 게이트②(제목1 or 본문2종, 비지정 기관은 둘 다)
→ 기관 주제 조건 → 분류(복합어·negatives) 미분류면 탈락 → 거시경제·금융 비허용 출처 탈락.
offtopic_candidates.txt(새벽 2차 판단 기록)에 적힌 노트는 사유를 이어받아 삭제한다.
"""
import sys, re, pathlib, subprocess, collections
from common import vault, SETTINGS, SOURCES, TAXONOMY, classify_rule, extract_file
import drop_note

V = vault()
APPLY = "--apply" in sys.argv
S = SETTINGS
sigs = [re.compile(p, re.I) for p in (S.get("industry_signal_patterns") or [])]
gx = [re.compile(p) for p in (S.get("global_exclude_title_patterns") or [])]
exempt = S.get("gate2_exempt_sources") or []
kcfg = SOURCES.get("kdi_policy", {}) or {}
allow_rx = re.compile(kcfg["series_allow"]) if kcfg.get("series_allow") else None
deny_rx = re.compile(kcfg["series_deny"]) if kcfg.get("series_deny") else None
cand_reason = {}
cp = V / "99_Logs" / "offtopic_candidates.txt"
if cp.exists():
    for l in cp.read_text(encoding="utf-8").splitlines():
        if "\t" in l:
            n, r = l.split("\t", 1); cand_reason[n.strip()] = r.strip()


def fm_get(fm, k):
    m = re.search(rf'^{k}:\s*"?([^"\n]*)"?', fm, re.M)
    return m.group(1).strip() if m else ""


def judge(p: pathlib.Path):
    t = p.read_text(encoding="utf-8"); fm = t[:1500]
    title, source, series = fm_get(fm, "title"), fm_get(fm, "source"), fm_get(fm, "series")
    pages = int(fm_get(fm, "pages") or 0)
    ind_now = (re.search(r"^industries:\s*\n\s*-\s*(.+)$", fm, re.M) or [None, "?"])[1].strip()
    fl = fm_get(fm, "file"); raw = V / fl
    try:
        text = raw.read_text(encoding="utf-8", errors="ignore") if raw.suffix.lower() == ".md" else (extract_file(raw).get("text") or "")
    except Exception:
        text = ""
    if p.name in cand_reason:
        return "DROP", f"새벽 2차 판단: {cand_reason[p.name][:20]}", ind_now
    orig = (re.match(r"^(.*)\s\((.+)\)$", title) or [None, title, ""])[2] or title
    for rx in gx:
        if rx.search(title) or rx.search(orig):
            return "DROP", f"전역제외[{rx.pattern[:18]}]", ind_now
    strict = False
    is_exempt = any(tok.lower() in f"{source} {series}".lower() for tok in exempt)
    if source.startswith("KDI"):
        if series and deny_rx and deny_rx.search(series):
            return "DROP", f"기관 deny({series[:8]})", ind_now
        strict = not (series and allow_rx and allow_rx.search(series))
    if sigs and pages < 30 and not is_exempt:
        th = sum(1 for rx in sigs if rx.search(title)); bh = sum(1 for rx in sigs if rx.search(text[:3000]))
        ok = ((th >= 1 and bh >= 2) or bh >= 5) if strict else (th >= 1 or bh >= 2)
        if not ok:
            return "DROP", f"게이트② 제목{th}/본문{bh}{' 비지정' if strict else ''}", ind_now
    for rule in (S.get("agency_topic_rules") or []):
        if series and re.search(rule["series"], series) and not re.search(rule["require"], title + " " + text[:1500], re.I):
            return "DROP", f"기관 주제 조건({series[:8]})", ind_now
    inds = classify_rule(text, title)
    if inds == [TAXONOMY["default_industry"]]:
        inds = classify_rule(t, title)          # 한글화된 대략요약으로 재시도(일·영문 원문)
        if inds == [TAXONOMY["default_industry"]]:
            return "DROP", "산업 분류 불가", ind_now
    allow = (S.get("industry_source_allow") or {}).get(inds[0])
    allow_hay = f"{series} {title} {'' if source.startswith('KDI') else source}"
    if allow and not is_exempt and not re.search(allow, allow_hay, re.I):
        return "DROP", f"{inds[0]} 비허용 출처", ind_now
    # 수동 오버라이드(2026-10-20 2차 드라이런 전수 검토): 파일명 접두로 지정
    for pre in OVERRIDE_DROP:
        if p.name.startswith(pre):
            return "DROP", "검토 오버라이드(범위 밖)", ind_now
    for pre, fixed in OVERRIDE_IND.items():
        if p.name.startswith(pre):
            inds = [fixed]
            break
    return ("KEEP" if inds[0] == ind_now else f"RECLASS:{inds[0]}"), "", ind_now


OVERRIDE_DROP = (
    "2026-08-22_The opinions, findings", "2026-10-09_EU의 첫 번째 반부패", "2026-10-14_EU Parliament hosts conference",
    "2026-10-16_European Parliament press kit", "2026-10-16_Steady progress on the One Europe", "2026-10-17_2026. 10. 14",
    "2026-10-17_EP President and Gulf", "2026-10-17_Korea Institute for International Economic Policy",
    "2026-10-17_Media invitation", "2026-10-20_신속한 TCPA", "2026-10-14_カンボジア", "2026-10-09_국제수지통계",
)
OVERRIDE_IND = {
    "2026-08-08_NSF stands up 2 Materials": "과학기술·R&D", "2026-08-14_지역성장동력을 키우는 유턴과 외투": "정책·거버넌스",
    "2026-08-20_세경포 26-58": "통상·무역", "2026-08-26_0825(26조간)시험인증정책과": "정책·거버넌스",
    "2026-08-27_Participation of third-country bidders": "통상·무역", "2026-08-31_권역별 성장엔진 육성을 위한 첨단산업": "과학기술·R&D",
    "2026-08-31_산업기술 R&D 사업화 우대금융": "정책·거버넌스", "2026-09-03_Why the Left Stopped": "정책·거버넌스",
    "2026-09-10_초혁신경제 위한 미래 산업 핵심 부품": "정책·거버넌스", "2026-09-17_0914(15조간)산업기술시장과": "과학기술·R&D",
    "2026-09-20_日・パラグアイ投資協定": "통상·무역", "2026-09-23_세경포 26-66": "통상·무역",
    "2026-09-26_Panel to review EU carbon border": "통상·무역", "2026-10-02_Comments to Korea Fair Trade Commission": "정책·거버넌스",
    "2026-10-17_US No Longer Embraces Innovation": "정책·거버넌스",
}


def main():
    notes = [p for p in sorted((V / "20_Notes").glob("*.md")) if "status: auto_rough" in p.read_text(encoding="utf-8")[:1500]]
    plan = []
    for p in notes:
        verdict, reason, ind_now = judge(p)
        plan.append((p.name, ind_now, verdict, reason))
    c = collections.Counter(v.split(":")[0] for _, _, v, _ in plan)
    print(f"auto_rough {len(notes)}건 → 삭제 {c['DROP']} / 유지 {c['KEEP']} / 재분류 {c['RECLASS']}")
    print("삭제 사유:", dict(collections.Counter(r.split('[')[0].split('(')[0] for _, _, v, r in plan if v == 'DROP').most_common()))
    (V / "99_Logs" / "retro_filter_plan.tsv").write_text("\n".join("\t".join(x) for x in plan) + "\n", encoding="utf-8")
    if not APPLY:
        print("\n== 삭제 표본(앞 40) =="); [print(f"  [{i[:6]}] {n[:62]} ← {r}") for n, i, v, r in plan if v == "DROP"][:0]
        shown = 0
        for n, i, v, r in plan:
            if v == "DROP" and shown < 40: print(f"  [{i[:6]}] {n[:62]} ← {r}"); shown += 1
        print("\n== 유지·재분류 전체 =="); [print(f"  [{i[:6]}→{v[8:] if v.startswith('RECLASS') else '='}] {n[:66]}") for n, i, v, r in plan if v != "DROP"]
        return
    n = 0
    for name, ind_now, verdict, reason in plan:
        if verdict == "DROP":
            n += drop_note.drop(name, reason, rebuild=False)
        elif verdict.startswith("RECLASS:"):
            new = verdict.split(":", 1)[1]; p = V / "20_Notes" / name; t = p.read_text(encoding="utf-8")
            t = re.sub(r"^industries:\s*\n\s*-\s*.+$", f"industries:\n  - {new}", t, count=1, flags=re.M)
            t = re.sub(r"^tags:\s*\n\s*-\s*정책/.+$", f"tags:\n  - 정책/{new}", t, count=1, flags=re.M)
            p.write_text(t, encoding="utf-8")
    # 영향 날짜 브리핑 재생성 — 삭제된 노트가 실렸던 날짜는 build_daily_brief 가 목록에서 자동 제외
    for d in sorted({f"20{m.group(1)}-{m.group(2)}-{m.group(3)}" for doc in (V / "40_Reports" / "데일리브리핑").glob("*.md")
                     for m in [re.match(r"(\d\d)_(\d\d)_(\d\d) ", doc.name)] if m and doc.stat().st_mtime > 0}):
        subprocess.run([sys.executable, str(V / "scripts" / "build_daily_brief.py"), d], check=False, capture_output=True)
    if cp.exists():
        cp.rename(cp.with_suffix(".done.txt"))
    print(f"적용 완료: 삭제 {n}건, 재분류 {c['RECLASS']}건, 유지 {c['KEEP']}건")


if __name__ == "__main__":
    main()
