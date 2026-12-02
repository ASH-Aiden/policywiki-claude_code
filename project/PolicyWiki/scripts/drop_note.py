"""
drop_note.py - 노트 1건(또는 여러 건)을 '표준 절차'로 삭제 (2026-10-20)

새벽 Claude 작업이 2차 판단에서 '산업기술 정책 무관'으로 본 노트를 안전하게 지우기 위한 전용 스크립트.
(에이전트가 손으로 지우면 index.json·브리핑 링크가 어긋나 integrity 가 깨진다 — 구조는 스크립트가.)

절차: 노트 삭제 → 원본(+HTML 사본) 삭제 → index.json 정리(urls skip 등록·hashes 제거·processed note "" / skip)
      → 브리핑·MOC·대시보드의 위키링크를 일반 텍스트로 치환 → 영향받은 데일리브리핑 재생성(종합 보존)
      → 99_Logs/offtopic_deleted.txt 에 기록(날짜·노트·사유).

사용법:
  python scripts/drop_note.py "<20_Notes 파일명>" "<사유>"
  python scripts/drop_note.py --list 99_Logs/offtopic_candidates.txt      # 파일명<TAB>사유 목록 일괄
"""
import sys, re, json, pathlib, datetime, subprocess
from common import vault, load_index, save_index

V = vault()


def drop(note_name: str, reason: str, rebuild: bool = True) -> bool:
    p = V / "20_Notes" / note_name
    if not p.exists():
        print(f"  ! 없음: {note_name[:60]}")
        return False
    t = p.read_text(encoding="utf-8")
    fl = (re.search(r'file:\s*"([^"]+)"', t[:1200]) or [None, ""])[1].replace("\\", "/")
    idx = load_index()
    names = {p.name}
    p.unlink()
    for rp in {V / fl, V / (fl[:-3] + ".html") if fl.endswith(".md") else V / fl}:
        if fl and rp.exists():
            rp.unlink(); names.add(rp.name)
    for k in list(idx.get("urls", {})):
        v = idx["urls"][k]
        if isinstance(v, dict) and v.get("path") and pathlib.Path(v["path"]).name in names:
            idx["urls"][k] = {"path": "", "skip": "off_topic", "title": (v.get("title") or "")[:80]}
    for h in [h for h, pp in idx.get("hashes", {}).items() if pathlib.Path(pp).name in names]:
        idx["hashes"].pop(h)
    for h, v in list(idx.get("processed", {}).items()):
        if not isinstance(v, dict):
            continue
        if pathlib.Path(v.get("note", "≡")).name in names:
            v["note"] = ""; v["skip"] = "off_topic"
        elif pathlib.Path(v.get("file", "≡")).name in names:
            idx["processed"].pop(h)
    save_index(idx)
    stem = p.stem
    affected = set()
    link_re = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]")
    # 다른 노트 본문의 교차 위키링크도 치환 — 브리핑 발췌가 노트 본문을 그대로 옮기므로 남겨두면
    # 재생성 때 죽은 링크가 되살아난다(2026-10-20 26_08_15 브리핑 재발 사고)
    for doc in (list((V / "40_Reports").rglob("*.md")) + list((V / "30_Industries").glob("*.md"))
                + [V / "00_Dashboard.md"] + list((V / "20_Notes").glob("*.md"))):
        s = doc.read_text(encoding="utf-8")
        s2 = link_re.sub(lambda m: (m.group(2) or m.group(1)) if m.group(1).strip() == stem else m.group(0), s)
        if s2 != s:
            doc.write_text(s2, encoding="utf-8")
            m = re.match(r"(\d\d)_(\d\d)_(\d\d) ", doc.name)
            if m and doc.parent.name == "데일리브리핑":
                affected.add(f"20{m.group(1)}-{m.group(2)}-{m.group(3)}")
    with open(V / "99_Logs" / "offtopic_deleted.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.date.today()}\t{note_name}\t{reason}\n")
    if rebuild:
        for d in sorted(affected):
            subprocess.run([sys.executable, str(V / "scripts" / "build_daily_brief.py"), d],
                           check=False, capture_output=True)
    print(f"  × 삭제: {note_name[:60]}  ({reason[:30]})")
    return True


def main(argv):
    if len(argv) >= 2 and argv[0] == "--list":
        rows = [l.split("\t") for l in pathlib.Path(argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
        n = sum(drop(r[0].strip(), (r[1].strip() if len(r) > 1 else "offtopic"), rebuild=False) for r in rows)
        # 브리핑은 마지막에 한 번만 재생성(영향 날짜 전부)
        dates = set()
        for doc in (V / "40_Reports" / "데일리브리핑").glob("*.md"):
            m = re.match(r"(\d\d)_(\d\d)_(\d\d) ", doc.name)
            if m:
                dates.add(f"20{m.group(1)}-{m.group(2)}-{m.group(3)}")
        print(f"삭제 {n}건 — 브리핑 재생성은 refresh 단계에서 필요 날짜만 수행하세요")
        return
    if len(argv) < 1:
        print(__doc__); return
    drop(argv[0], argv[1] if len(argv) > 1 else "offtopic")


if __name__ == "__main__":
    main(sys.argv[1:])
