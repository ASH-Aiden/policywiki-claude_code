"""
check_integrity.py - 위키 정합성·중복 검사 ("한번 더 확인하는 명령어")

검사 항목:
  1. 10_Raw: 내용이 같은 파일(해시 중복), 0바이트/잔류 파일
  2. 20_Notes: 같은 원본을 가리키는 노트 중복, 같은 source_url/제목 중복,
     원본 파일이 없는 노트, 산업 분류가 정확히 1개가 아닌 노트, 잘못된 status 값
  3. index.json: 등록된 경로가 실제로 존재하는지
  4. 대시보드/MOC/보고서의 위키링크가 실제 노트를 가리키는지

사용법:
  python scripts/check_integrity.py          # 검사만 (문제 있으면 종료코드 1)
결과는 99_Logs/integrity_last.txt 에도 기록된다.
daily.py 가 매일 실행 마지막에 자동 호출한다.
"""
import sys, re, json, hashlib, pathlib, unicodedata, datetime
from common import ROOT, vault, TAXONOMY

NOTES = vault() / "20_Notes"
RAW = vault() / "10_Raw"
LOGS = vault() / "99_Logs"

VALID_STATUS = {"auto_rough", "detailed"}


def sha16(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()[:16]


def norm(p):
    return unicodedata.normalize("NFC", str(p).replace("\\", "/")).lower()


def main() -> int:
    problems = []
    warn = problems.append

    # ---------- 1) raw 파일 ----------
    raw_files = [p for p in RAW.rglob("*") if p.is_file() and p.name != ".gitkeep"]
    by_hash = {}
    for p in raw_files:
        if p.stat().st_size == 0:
            warn(f"[raw] 0바이트 파일: {p.relative_to(vault())}")
            continue
        by_hash.setdefault(sha16(p), []).append(p)
    for h, ps in by_hash.items():
        if len(ps) > 1:
            warn(f"[raw] 내용 중복(해시 {h}): " + ", ".join(x.name for x in ps))

    # ---------- 2) 노트 ----------
    notes = []
    for p in sorted(NOTES.glob("*.md")):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"^---\n(.*?)\n---", t, re.S)
        if not m:
            warn(f"[note] frontmatter 없음: {p.name}")
            continue
        fm = m.group(1)

        def g(key):
            mm = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', fm, re.M)
            return mm.group(1).strip() if mm else ""

        inds = re.findall(r"^\s+- (.+)$",
                          (re.search(r"industries:\n((?:\s+- .*\n)+)", fm + "\n") or [None, ""])[1],
                          re.M)
        n = {"name": p.name, "title": g("title"), "url": g("source_url"),
             "file": g("file").replace("\\", "/"), "status": g("status"), "inds": inds}
        notes.append(n)

        if n["status"] not in VALID_STATUS:
            warn(f"[note] status 값 이상('{n['status']}'): {p.name}")
        if len(inds) != 1:
            warn(f"[note] 산업 분류가 {len(inds)}개(규칙: 정확히 1개): {p.name}")
        elif inds[0].strip() not in list(TAXONOMY["industries"].keys()) + [TAXONOMY.get("default_industry", "미분류")]:
            warn(f"[note] taxonomy 에 없는 산업 '{inds[0].strip()}': {p.name}")
        if n["file"] and not (vault() / n["file"]).exists():
            warn(f"[note] 원본 파일 없음({n['file']}): {p.name}")

    def dupcheck(key_fn, label):
        d = {}
        for n in notes:
            k = key_fn(n)
            if k:
                d.setdefault(k, []).append(n["name"])
        for k, v in d.items():
            if len(v) > 1:
                warn(f"[note] {label} 중복: {v}")

    dupcheck(lambda n: norm(vault() / n["file"]) if n["file"] and (vault() / n["file"]).exists() else None,
             "같은 원본파일")
    dupcheck(lambda n: n["url"] or None, "같은 source_url")
    # 제목 정규화는 process._norm_title 과 동일 기준('(참고자료)'·부서명·날짜 접두 제거) — 교차 출처 중복 탐지
    try:
        from process import _norm_title
    except Exception:
        _norm_title = lambda s: re.sub(r"[^0-9A-Za-z가-힣]", "", s).lower()
    dupcheck(lambda n: (_norm_title(unicodedata.normalize("NFC", n["title"])) or None)
             if len(_norm_title(n["title"])) >= 8 else None, "같은 제목(정규화)")

    # 같은 원본 '내용'(해시)을 가리키는 노트 중복 (경로가 달라도 잡음)
    hash_of = {}
    for n in notes:
        rp = vault() / n["file"] if n["file"] else None
        if rp and rp.exists() and rp.stat().st_size > 0:
            hash_of.setdefault(sha16(rp), []).append(n["name"])
    for h, v in hash_of.items():
        if len(v) > 1:
            warn(f"[note] 같은 원본내용(해시 {h}) 중복: {v}")

    # ---------- 3) index.json ----------
    ip = LOGS / "index.json"
    if ip.exists():
        idx = json.loads(ip.read_text(encoding="utf-8"))
        for u, v in idx.get("urls", {}).items():
            if isinstance(v, dict) and v.get("path") and not pathlib.Path(v["path"]).exists():
                warn(f"[index] urls 경로 소실: {pathlib.Path(v['path']).name} ← {u[:60]}")
        for h, p in idx.get("hashes", {}).items():
            if not pathlib.Path(p).exists():
                warn(f"[index] hashes 경로 소실: {pathlib.Path(p).name}")
        for h, v in idx.get("processed", {}).items():
            if isinstance(v, dict) and v.get("note") and not pathlib.Path(v["note"]).exists():
                warn(f"[index] processed 노트 소실: {pathlib.Path(v['note']).name}")
    else:
        warn("[index] index.json 없음")

    # ---------- 4) 위키링크 ----------
    note_stems = {unicodedata.normalize("NFC", p.stem) for p in NOTES.glob("*.md")}
    link_targets = [vault() / "00_Dashboard.md",
                    *(vault() / "30_Industries").glob("*.md"),
                    # GPT브리프 폴더는 GPT 에이전트가 만든 파일을 그대로 받아 둔 것이라 검사하지 않는다(우리 볼트의 노트를 모른다 — 2026-11-22)
                    *(p for p in (vault() / "40_Reports").rglob("*.md") if "GPT브리프" not in p.parts)]
    for p in link_targets:
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        for link in re.findall(r"\[\[([^\]|#]+)", t):
            link = unicodedata.normalize("NFC", link.strip()).rstrip("\\")  # 표 안의 \| 이스케이프 허용
            if "/" in link:                       # 경로 링크(10_Raw, 30_Industries 등)
                if not (vault() / link).exists() and not any(
                        (vault() / f"{link}{ext}").exists() for ext in (".md", "")):
                    warn(f"[link] 경로 링크 깨짐 '{link}' in {p.name}")
            elif link not in note_stems:
                warn(f"[link] 노트 링크 깨짐 '[[{link}]]' in {p.name}")

    # ---------- 결과 ----------
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    if problems:
        body = f"[{stamp}] 문제 {len(problems)}건\n" + "\n".join(problems)
    else:
        body = f"[{stamp}] 이상 없음 (raw {len(raw_files)}건, 노트 {len(notes)}건)"
    (LOGS / "integrity_last.txt").write_text(body, encoding="utf-8")
    print(body)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
