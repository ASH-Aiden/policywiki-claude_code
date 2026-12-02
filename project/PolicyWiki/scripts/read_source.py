# -*- coding: utf-8 -*-
"""read_source.py - 노트의 원문(PDF·본문 사본)을 구간으로 나눠 출력하고, 출력한 구간을 '열람 로그'에 남긴다 (LLM 토큰 0)

2026-11-18 사용자 지시 "항상 수집한 원문의 단순 요약자료가 아닌 pdf 를 읽으라고 했는데 진짜 읽었는지 열을 하나 더 추가해":
정밀요약·KIAT 원고를 쓰는 Claude 는 원문을 **반드시 이 도구로** 읽는다. 구간 본문이 표준출력으로 나간 뒤에만
99_Logs/source_read_log.jsonl 에 한 줄이 남으므로, 이 로그가 곧 "원문이 실제로 전달된 범위"다.
선정목록(build_watch_md.py)의 '원문 열람' 열은 이 로그로만 채운다 — head·cat·요약 노트로 읽으면 '열람 기록 없음'.

  python scripts/read_source.py "<노트 파일명>"              # 개요(쪽수·글자 수·구간 목차·읽기 범위) + 1구간 본문
  python scripts/read_source.py "<노트 파일명>" --part 3     # 3구간 본문 (한 호출 = 한 구간, 18KB 안팎: 한글 약 6천 자·영문 약 1.8만 자)
  python scripts/read_source.py "<노트 파일명>" --info       # 본문 없이 개요만 (로그에 남지 않음)
  python scripts/read_source.py "<노트 파일명>" --find 결론   # 낱말이 나오는 쪽·구간 찾기 (로그에 남지 않음)
  python scripts/read_source.py --status "<노트 파일명>" …   # 열람 기록 요약
  옵션 --by daily|kiat|chat : 어느 작업이 읽었는지 표시(선택)

- 쪽 표시(===== p.N =====)와 쪽 나눔은 kiat_source_tool.py extract 와 같다(PDF = 실제 쪽, 그 밖 = 3,000자 블록).
- 기록하지 않는 경우는 둘뿐이다(둘 다 모델에 전달되지 않은 출력): ①스크래치·볼트 안 파일로 돌린 출력(> file)
  ②한 명령에 여러 구간을 묶어 누적 출력이 약 27KB 를 넘은 경우(셸 도구가 앞 2KB 미리보기만 넘긴다 — 한 명령에 한 구간).
  Claude 셸 도구(Bash·PowerShell)는 표준출력을 임시 파일(…/tasks/<id>.output)로 받아 모델에 넘기므로 '일반 파일'이라는
  이유만으로 막지 않는다(2026-11-18 새벽 첫 무인 실행: 그렇게 막았다가 직접 호출이 전부 기록에서 빠져 `| cat` 재호출이 생겼다).
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import stat
import sys
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kiat_source_tool as K          # find_note · front · pdf_pages (같은 추출 결과를 쓰기 위해)

LOG = pathlib.Path(os.environ.get("POLICYWIKI_READ_LOG") or (ROOT / "99_Logs" / "source_read_log.jsonl"))   # 환경변수는 시험용
LOG_START = "2026-11-18"      # 이 날짜 전에 쓴 요약에는 열람 기록이 없다
# 구간 크기는 **바이트(UTF-8)** 기준: Claude 의 셸 도구는 출력이 약 30KB 를 넘으면 본문 대신 2KB 미리보기만 넘긴다
# (2026-11-18 실측: 한글 12,000자=35KB 는 잘리고 22.5KB 는 그대로 전달). 한글은 약 6,000자, 영문은 약 18,000자가 한 구간.
TARGET = 18000                # 구간 목표 바이트
HARD = 20000                  # 한 쪽이 이보다 크면 그 쪽을 나눈다
FIRST_MAX = 21000             # 개요+1구간을 한 번에 낼 수 있는 최대 바이트(넘으면 개요만)
BLOCK = 3000                  # PDF 가 아닌 원문의 가상 '쪽' 크기(글자)
HEAD_RX = re.compile(
    r"^\s*(?:\d+[.)]?\s*)?(Executive Summary|Summary|Key (?:findings|messages|takeaways)|Conclusions?|Recommendations?|"
    r"Policy (?:implications|recommendations)|Table of Contents|Contents|요\s*약|결\s*론|시사점|정책\s*제언|맺음말|목\s*차|"
    r"要約|要旨|まとめ|おわりに|結論|目次|摘要|结论|结语|建议|目录)\b", re.I)


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def blen(s: str) -> int:
    return len(s.encode("utf-8", errors="replace"))


def load_pages(src: pathlib.Path) -> tuple[list[str], str]:
    """원문을 '쪽' 목록으로: PDF 는 실제 쪽("page"), 그 밖(본문 md 사본·txt)은 3,000자 블록("block")"""
    if src.suffix.lower() == ".pdf":
        return K.pdf_pages(src), "page"
    if src.suffix.lower() in (".html", ".htm"):
        from common import extract_file
        text = extract_file(src)["text"]
    else:
        text = src.read_text(encoding="utf-8", errors="replace")
    return [text[i:i + BLOCK] for i in range(0, max(len(text), 1), BLOCK)], "block"


def make_parts(pages: list[str]) -> list[dict]:
    """쪽 경계에서 끊은 구간 목록. 각 구간: p_from·p_to(쪽), c_from·c_to(쪽 본문을 이어 붙인 글자 위치), segs[(쪽, 글)]"""
    parts, cur, cur_len, cur_b, pos, start = [], [], 0, 0, 0, 0

    def flush():
        nonlocal cur, cur_len, cur_b
        if cur:
            parts.append({"p_from": cur[0][0], "p_to": cur[-1][0], "c_from": start, "c_to": start + cur_len, "segs": cur})
        cur, cur_len, cur_b = [], 0, 0

    for i, t in enumerate(pages, 1):
        b = blen(t)
        if b > HARD:                                        # 한 쪽이 너무 크면 줄 경계로 나눈다
            flush()
            step = max(500, int(TARGET * len(t) / b))       # 이 쪽의 글자당 바이트로 환산한 구간 글자 수
            off = 0
            while off < len(t):
                end = min(len(t), off + step)
                if end < len(t):
                    nl = t.rfind("\n", off + step // 2, end)
                    if nl > off:
                        end = nl + 1
                parts.append({"p_from": i, "p_to": i, "c_from": pos + off, "c_to": pos + end, "segs": [(i, t[off:end])]})
                off = end
            pos += len(t)
            continue
        if cur and cur_b + b > TARGET:
            flush()
        if not cur:
            start = pos
        cur.append((i, t))
        cur_len += len(t)
        cur_b += b
        pos += len(t)
    flush()
    return parts


def page_ranges(pages: list[int]) -> str:
    out, i = [], 0
    pages = sorted(set(pages))
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(f"{pages[i]}" if i == j else f"{pages[i]}-{pages[j]}")
        i = j + 1
    return ", ".join(out)


# ───────────────────────── 열람 로그 ─────────────────────────
def read_log() -> dict:
    """노트 stem → 기록 목록(시간순)"""
    out: dict = {}
    if LOG.exists():
        for ln in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except Exception:
                continue
            if isinstance(r, dict) and r.get("note"):
                out.setdefault(nfc(r["note"]), []).append(r)
    return out


def coverage(entries: list) -> dict | None:
    """가장 최근에 읽은 원본(sha) 기준으로 읽은 글자 범위를 합친다"""
    if not entries:
        return None
    last = entries[-1]
    same = [e for e in entries if e.get("sha") == last.get("sha")]
    merged: list = []
    for a, b in sorted((int(e.get("c_from", 0)), int(e.get("c_to", 0))) for e in same):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    cov = sum(b - a for a, b in merged)
    total = int(last.get("chars_total") or 0)
    pages = sorted({p for e in same for p in range(int(e.get("p_from", 1)), int(e.get("p_to", 0)) + 1)})
    return {"chars_total": total, "pages_total": int(last.get("pages_total") or 0), "covered": cov,
            "ratio": (min(1.0, cov / total) if total else None), "pages": pages, "unit": last.get("unit") or "page",
            "first": same[0].get("ts", ""), "last": same[-1].get("ts", ""),
            "by": sorted({e.get("by") for e in same if e.get("by")}), "via": sorted({e.get("via") for e in same if e.get("via")}),
            "parts_read": sorted({e.get("part") for e in same if e.get("part")}), "parts": last.get("parts")}


def describe(cov: dict | None, long: bool = False) -> str:
    """선정목록 '원문 열람' 칸 문구. cov 가 없으면 빈 문자열(호출 쪽이 사유를 붙인다)"""
    if not cov:
        return ""
    when = ""
    if cov.get("last"):
        try:
            when = datetime.datetime.fromisoformat(cov["last"]).strftime("%m-%d %H:%M")
        except ValueError:
            when = cov["last"][:16]
    n, total, unit = cov["pages_total"], cov["chars_total"], cov["unit"]
    size = (f"{n}쪽" if unit == "page" else f"본문 {total:,}자")
    if cov["ratio"] is None:
        return "✖ 글자층 없음(이미지 PDF)"
    pct = round(cov["ratio"] * 100)
    if cov["ratio"] >= 0.995:
        if not long:
            return f"✔ 전체 {size}" + (" (세션 기록 확인)" if cov.get("via") else "")
        return f"✔ 전체: {size}" + (f"·{total:,}자" if unit == "page" else "") + f"를 모두 읽음 ({when})"
    where = (f"p.{page_ranges(cov['pages'])} / {n}쪽" if unit == "page" else f"{total:,}자 중 {cov['covered']:,}자")
    if not long:
        return f"△ 일부 {pct}% ({where})"
    return f"△ 일부 {pct}%: {where}" + (f", {total:,}자 중 {cov['covered']:,}자" if unit == "page" else "") + f" ({when})"


# ───────────────────────── 명령 ─────────────────────────
def scope_text(unit: str, n: int, k: int) -> str:
    if unit != "page":
        return f"웹 본문 — 전 구간(1~{k})을 읽는다"
    if n <= 60:
        return f"{n}쪽 — 전 구간(1~{k})을 처음부터 끝까지 읽는다"
    if n <= 150:
        return (f"{n}쪽 — 요약·목차·서론·결론/정책제언이 든 구간은 전부, 본론은 장마다 첫 구간을 읽는다(합계 40쪽 이상). "
                "요약에 쓸 수치·사례가 있는 곳은 --find 로 찾아 그 구간을 읽는다")
    return (f"{n}쪽(초장문) — 요약·목차·결론/정책제언 구간 전부 + --find 로 찾은 핵심 구간(합계 40쪽 이상). "
            "요약장에만 기대지 않는다")


def overview(note, fm, rel, unit, pages, parts) -> list[str]:
    n, total = len(pages), sum(len(t) for t in pages)
    low = [i for i, t in enumerate(pages, 1) if len(t) < 40]
    out = [f"[원문] {fm.get('title', note.stem)}",
           f"노트: {note.name}",
           f"원본: {rel} — {(str(n) + '쪽') if unit == 'page' else '웹 본문'} · {total:,}자"
           + (f" · 글자층 없는 쪽 {len(low)}" if unit == "page" and low else ""),
           f"발행: {fm.get('series') or fm.get('source', '')} / {fm.get('date', '')} / {fm.get('source_url', '')}"]
    if unit == "page" and n and len(low) > n * 0.5:
        out.append("⚠ 이미지형 PDF(글자층 거의 없음) — `python scripts/kiat_source_tool.py png \"<원본 PDF>\" --pages … --out <폴더>` 로 쪽 이미지를 만들어 Read 로 본다")
    toc = []
    for k, p in enumerate(parts, 1):
        first = next((ln.strip() for _, t in p["segs"] for ln in t.splitlines()
                      if re.search(r"[A-Za-z가-힣一-鿿ぁ-ヿ]{3,}", ln)), "")
        rng = f"p.{p['p_from']}" if p["p_from"] == p["p_to"] else f"p.{p['p_from']}-{p['p_to']}"
        toc.append(f"  {k}구간 {rng} ({p['c_to'] - p['c_from']:,}자) {first[:28]}")
    out.append(f"구간 {len(parts)}개 (한 호출 = 한 구간, `--part N`):")
    if len(toc) <= 36:
        out += toc
    else:                                                   # 초장문: 구간 범위만 한 줄에 여러 개씩
        short = [f"{k}:p.{p['p_from']}-{p['p_to']}" for k, p in enumerate(parts, 1)]
        out += ["  " + "  ".join(short[i:i + 10]) for i in range(0, len(short), 10)]
    marks = []
    for i, t in enumerate(pages, 1):
        for ln in t.splitlines()[:40]:
            if len(ln) <= 60 and HEAD_RX.match(ln):
                marks.append(f"p.{i} {ln.strip()[:40]}")
                break
        if len(marks) >= 14:
            break
    if marks and unit == "page":
        out.append("요약·결론 위치(추정): " + " · ".join(marks))
    out.append("읽기 범위: " + scope_text(unit, n, len(parts)))
    return out


def resolve(arg: str):
    note = K.find_note(arg)
    fm = K.front(note)
    rel = fm.get("file", "")
    src = (ROOT / rel) if rel else None
    if not src or not src.exists():
        sys.exit(f"원본 파일 없음: file: {rel!r} (노트 {note.name}) — 이 노트는 원문 없이 요약할 수 없다")
    pages, unit = load_pages(src)
    return note, fm, rel, src, pages, unit, make_parts(pages)


def cmd_status(names: list[str]):
    log = read_log()
    for arg in names:
        try:
            note = K.find_note(arg)
        except SystemExit as e:
            print(e)
            continue
        cov = coverage(log.get(nfc(note.stem), []))
        print(f"{describe(cov, long=True) or '✖ 열람 기록 없음'} — {note.stem[:70]}")


CAPTURE_MAX = 27000  # 셸 도구가 한 명령의 출력을 통째로 넘기는 한도(약 30KB)보다 조금 작게 잡은 누적 바이트


def _stdout_path(fd):
    """표준출력이 일반 파일일 때 그 경로. 알 수 없으면 ''."""
    try:
        if sys.platform != "win32":
            return os.readlink(f"/proc/self/fd/{fd}")
        import ctypes
        import msvcrt
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(2048)
        n = k32.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd), buf, 2048, 0)
        return buf.value if 0 < n < 2048 else ""
    except Exception:
        return ""


def _is_console(fd):
    """문자 장치가 실제 콘솔인가(윈도우에서는 NUL 도 문자 장치라 isatty 로는 구분되지 않는다)."""
    try:
        if sys.platform != "win32":
            return os.isatty(fd)
        import ctypes
        import msvcrt
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetConsoleMode.restype = wintypes.BOOL
        mode = wintypes.DWORD()
        return bool(k32.GetConsoleMode(msvcrt.get_osfhandle(fd), ctypes.byref(mode)))
    except Exception:
        return True


def stdout_kind():
    """(종류, 기록하지 않는 사유) — 종류는 pipe|tty|file|null|other, 사유가 비면 기록한다.

    Claude 셸 도구는 명령의 표준출력을 임시 파일(…/tasks/<id>.output)로 받아 그 내용을 모델에 넘긴다(2026-11-18 실측).
    그래서 '일반 파일이면 파일로 돌린 것'이라고 보면 직접 호출이 전부 빠진다. 기록하지 않는 경우는 둘뿐이다:
    ①스크래치·볼트 안 파일로 돌린 출력 ②한 명령의 누적 출력이 한도를 넘어 미리보기만 전달되는 경우.
    """
    try:
        fd = sys.stdout.fileno()
        st = os.fstat(fd)
    except Exception:
        return "other", ""
    if stat.S_ISFIFO(st.st_mode):
        return "pipe", ""
    if stat.S_ISCHR(st.st_mode):
        if _is_console(fd):
            return "tty", ""
        return "null", "출력을 버렸다(> /dev/null). 구간 본문을 그대로 출력해야 읽은 것으로 기록된다"
    if not stat.S_ISREG(st.st_mode):
        return "other", ""
    low = nfc(_stdout_path(fd)).replace("\\", "/").lower()
    proj = nfc(str(ROOT.parent)).replace("\\", "/").lower()
    if low and ("/scratchpad/" in low or (proj + "/") in low):
        return "file", "출력을 파일로 돌렸다(> file). 구간 본문을 그대로 출력해야 읽은 것으로 기록된다"
    if st.st_size > CAPTURE_MAX:
        return "file", (f"이 명령의 누적 출력이 {st.st_size:,}바이트라 셸 도구가 앞부분 미리보기만 전달한다. "
                        "이 구간은 전달되지 않았다 — 한 명령에 한 구간만 호출해 다시 읽어라")
    return "file", ""


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="원문 읽기 도구(열람 로그)")
    ap.add_argument("note", nargs="*")
    ap.add_argument("--part", type=int, default=None)
    ap.add_argument("--info", action="store_true")
    ap.add_argument("--find", default=None)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--by", default="")
    a = ap.parse_args(argv)
    if not a.note:
        ap.error("노트 파일명이 필요하다")
    if a.status:
        return cmd_status(a.note)
    note, fm, rel, src, pages, unit, parts = resolve(a.note[0])
    n, total = len(pages), sum(len(t) for t in pages)

    if a.info:
        print("\n".join(overview(note, fm, rel, unit, pages, parts)))
        cov = coverage(read_log().get(nfc(note.stem), []))
        print("열람 기록: " + (describe(cov, long=True) or "없음"))
        return
    if a.find:
        hits = 0
        for k, p in enumerate(parts, 1):
            for pg, t in p["segs"]:
                for m in re.finditer(re.escape(a.find), t, flags=re.I):
                    ctx = t[max(0, m.start() - 40): m.end() + 50].replace("\n", " ")
                    print(f"{k}구간 p.{pg}: …{ctx}…")
                    hits += 1
                    if hits >= 40:
                        print("(40건까지만 표시)")
                        return
        print(f"'{a.find}' {hits}건" + ("" if hits else " — 다른 낱말로 찾아본다"))
        return

    k = a.part or 1
    if not 1 <= k <= len(parts):
        sys.exit(f"구간 번호는 1~{len(parts)}")
    p = parts[k - 1]
    rng = f"p.{p['p_from']}" if p["p_from"] == p["p_to"] else f"p.{p['p_from']}-{p['p_to']}"
    body = f"[원문 {k}/{len(parts)}구간 · {rng} · {p['c_to'] - p['c_from']:,}자] {note.stem[:60]}\n" + \
           "".join(f"\n===== p.{pg} =====\n{t}\n" for pg, t in p["segs"])
    if a.part is None:
        head = "\n".join(overview(note, fm, rel, unit, pages, parts))
        print(head)
        if blen(head) + blen(body) > FIRST_MAX:             # 한 번에 내면 출력 한도를 넘는다 → 개요만 내고 본문은 --part 1 부터
            print("\n(개요만 출력했다. 본문은 `--part 1` 부터 읽는다 — 아직 열람으로 기록되지 않았다)")
            return
        print()
    print(body, end="")
    sys.stdout.flush()

    kind, why = stdout_kind()
    if why:
        print(f"\n[열람 기록 안 됨] {why}", file=sys.stderr)
        return
    rec = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "note": nfc(note.stem), "raw": rel,
           "sha": hashlib.sha1(src.read_bytes()).hexdigest()[:12], "unit": unit, "pages_total": n, "chars_total": total,
           "part": k, "parts": len(parts), "p_from": p["p_from"], "p_to": p["p_to"], "c_from": p["c_from"], "c_to": p["c_to"]}
    if a.by:
        rec["by"] = a.by
    rec["out"] = kind
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    cov = coverage(read_log().get(nfc(note.stem), []))
    done = set(cov["parts_read"]) if cov else {k}
    rest = [i for i in range(1, len(parts) + 1) if i not in done]
    print(f"\n[열람 기록] {k}/{len(parts)}구간 기록됨 · 누적 {describe(cov, long=False)}"
          + (f" · 안 읽은 구간: {', '.join(map(str, rest[:30]))}{' …' if len(rest) > 30 else ''} → --part {rest[0]}" if rest else " · 전 구간 읽음"))


if __name__ == "__main__":
    main()
