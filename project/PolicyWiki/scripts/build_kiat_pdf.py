"""
build_kiat_pdf.py - KIAT 한글 보고서(hwpx)를 같은 모양의 PDF 로 만든다 (LLM 토큰 0)

2026-11-22 사용자 지시 ①"메일을 이런 식으로 보내도록 해 — 첨부는 한글 보고서(HWPX), 같은 내용의 PDF, 선정목록(MD)"
②같은 날 저녁 "검증과 pdf는 너가 저런식으로 바꿔"(GPT 에이전트가 쓰는 변환기 hwpx2pdf.py 를 함께 받음).

- **1순위 = 한글 파일 직접 변환**: scripts/hwpx2pdf.py(사용자 제공 v1.0.0 — 한컴오피스·LibreOffice 없이 HWPX XML 을 읽어
  스스로 줄·쪽을 나누고 reportlab 으로 그린다)에 생성된 hwpx 를 그대로 넣는다. 표지·제목 바·요약문 상자·번호 바·붙임 표·
  판권면까지 KIAT 양식 모양이 유지된다. 한글 프로그램을 띄우지 않으므로 '한글 자동 조작 금지'(CLAUDE.md §6)와 무관하다.
  · 필요한 것: reportlab·fonttools(2026-11-22 설치), 양식 글꼴 KoPub돋움체·페이퍼로지(사용자 글꼴 폴더
    %LOCALAPPDATA%/Microsoft/Windows/Fonts). 글꼴을 못 찾으면 변환기가 다른 글꼴로 바꿔 그리고 여기서 경고를 남긴다.
  · 변환기는 한글의 조판 엔진이 아니라서 줄 나눔·쪽 수가 한글 화면과 조금 다를 수 있다. 메일의 "PDF N쪽" 은
    **만들어진 PDF 에서 직접 찾은 쪽**(보기 프로그램의 쪽 번호 = 표지가 1쪽, 꼬리말에 찍힌 번호보다 1 크다)이다.
  · hwpx2pdf.py 는 받은 그대로 둔다(고치지 않는다). 글리프 대체 순서만 이 모듈에서 조정한다(SANS_ORDER 설명 참조).
- **2순위(변환 실패 시) = 원고 조판**: 원고 md 를 PyMuPDF Story 로 따로 조판(typeset, 맑은 고딕). 내용은 같지만 양식
  모양이 아니다. reportlab 이 없거나 변환기가 예외를 내도 PDF 첨부가 빠지지 않게 남겨 둔 길이다.

사용법:
  python scripts/build_kiat_pdf.py --for-date 2026-11-23      # kiat_brief_log.json 의 그날 hwpx 옆에 같은 이름 PDF
  python scripts/build_kiat_pdf.py --hwpx <한글 파일> [--out <pdf>]   # 아무 hwpx 나 변환
  python scripts/build_kiat_pdf.py --brief <정책브리프.md> --watch <동향워치.md>… --out <pdf> [--date "’26.11.23."]   # 원고 조판(2순위 방식)
반환: {"path", "pages", "summary_page", "watch_page", "watch_page_end", "brief_title", "watch_titles", "by"(hwpx2pdf|typeset), "warn"}
호출 시점: send_brief_mail.py 가 발송 직전에 build_for_entry() 로 만든다(실패해도 발송은 계속).
"""
import argparse
import datetime
import html
import json
import os
import pathlib
import re
import sys
import tempfile

from common import vault

FONT_DIR = pathlib.Path(r"C:/Windows/Fonts")
# 글리프 대체 순서(변환기 기본값의 앞부분만 바꾼다): 양식 글꼴(KoPub돋움체)에 없는 글자 — 일본 신자체 한자(発·拡·応·国 등) —
# 를 변환기 기본 순서대로 찾으면 윈도우의 'Noto Sans KR' 가변 글꼴이 걸리는데, 가변 글꼴은 기본 굵기(Thin)로 박혀 그 글자만
# 가늘게 보인다(2026-11-22 실측, JETRO 일본어 제목). 한글 프로그램이 대체에 쓰는 함초롬돋움(보통 굵기)을 먼저 보게 한다.
SANS_ORDER = ["kopub돋움체", "kopubdotum", "kopubworld돋움체", "kopubworlddotum", "함초롬돋움", "hcrdotum",
              "malgungothic", "맑은고딕", "yugothic"]
MARK = {0: "□", 1: "ㅇ", 2: "-", 3: ""}

CSS = """
@font-face {font-family: kr; src: url(malgun.ttf);}
@font-face {font-family: kr; src: url(malgunbd.ttf); font-weight: bold;}
* {font-family: kr; font-size: 10.3pt; line-height: 1.58; color: #111;}
.cover-top {font-size: 11pt; color: #444; margin: 150pt 0 6pt 0;}
.cover-title {font-size: 25pt; font-weight: bold; line-height: 1.3; margin: 0 0 10pt 0;}
.cover-date {font-size: 11pt; color: #444; margin: 0 0 46pt 0; border-bottom: 1.4pt solid #111; padding-bottom: 12pt;}
.toc-h {font-size: 10pt; font-weight: bold; color: #444; margin: 16pt 0 3pt 0;}
.toc-i {font-size: 12pt; margin: 2pt 0;}
.kind {font-size: 10pt; font-weight: bold; color: #444; margin: 0 0 4pt 0; page-break-before: always;}
h1 {font-size: 19pt; line-height: 1.35; margin: 0 0 6pt 0;}
.src {font-size: 9.2pt; color: #555; margin: 0 0 10pt 0; border-bottom: 1.2pt solid #111; padding-bottom: 8pt;}
.sumh {font-size: 10pt; font-weight: bold; margin: 0 0 3pt 0;}
.box {border: 0.8pt solid #333; background-color: #f4f4f1; padding: 7pt 10pt 8pt 10pt; margin: 4pt 0 0 0;}
h2 {font-size: 13.2pt; margin: 15pt 0 5pt 0; border-bottom: 0.9pt solid #111; padding-bottom: 2pt;}
h2.brk {page-break-before: always; margin-top: 0;}
h3 {font-size: 12.2pt; margin: 14pt 0 4pt 0; border-bottom: 0.6pt solid #777; padding-bottom: 2pt;}
.no {font-weight: bold;}
.tag {font-size: 9.5pt; font-weight: normal; color: #555;}
.grp {font-size: 10pt; font-weight: bold; color: #444; margin: 10pt 0 0 0;}
.l0 {margin: 6pt 0 1pt 0; padding-left: 13pt; text-indent: -13pt;}
.l1 {margin: 1pt 0; padding-left: 25pt; text-indent: -13pt;}
.l2 {margin: 1pt 0; padding-left: 35pt; text-indent: -8pt; font-size: 9.9pt;}
.l3 {margin: 0 0 1pt 0; padding-left: 35pt; text-indent: -7pt; font-size: 9.1pt; color: #555;}
.cap {font-size: 10pt; font-weight: bold; margin: 10pt 0 3pt 0;}
.note {font-size: 8.8pt; color: #555; margin: 2pt 0;}
.ref {font-size: 8.8pt; color: #444; margin: 2pt 0; padding-left: 8pt; text-indent: -8pt;}
table {border-collapse: collapse; margin: 3pt 0; width: 100%;}
th, td {border: 0.5pt solid #777; padding: 3pt 5pt; font-size: 8.8pt; line-height: 1.45;}
th {background-color: #ececea; font-weight: bold;}
"""


def esc(t: str) -> str:
    return html.escape(t, quote=False)


def rich(text: str) -> str:
    """줄 머리 '(라벨)' 과 **굵게** 를 굵게 — build_kiat_hwpx.runs_for 와 같은 규칙."""
    from build_kiat_hwpx import clean
    text = clean(text)
    head = ""
    m = re.match(r"^([-–*※]\s+)?(\((?:[^()]|\([^()]*\)){1,60}\))\s*(.*)$", text, flags=re.S)
    inner = m.group(2)[1:-1].strip() if m else ""
    if m and not inner.startswith(("’", "‘", "'")) and not re.fullmatch(r"\d[\d.,~∼\-–/%\s]*(?:년|월|일|분기)?(?:\s*기준)?", inner):
        head = esc(m.group(1) or "") + "<b>" + esc(m.group(2)) + "</b> "
        text = m.group(3)
    out = []
    for seg in re.split(r"(\*\*[^*]+\*\*)", text):
        if seg.startswith("**") and seg.endswith("**") and len(seg) > 4:
            out.append("<b>" + esc(seg[2:-2]) + "</b>")
        elif seg:
            out.append(esc(seg))
    return head + "".join(out)


def blocks_html(blocks: list) -> str:
    out = []
    for b in blocks:
        if b[0] == "line":
            lvl, txt = b[1], b[2]
            mark = MARK.get(lvl, "")
            out.append(f'<p class="l{lvl}">{mark + " " if mark else ""}{rich(txt)}</p>')
        elif b[0] == "caption":
            out.append(f'<p class="cap">{esc(b[1])}</p>')
        elif b[0] in ("source", "tnote"):
            out.append(f'<p class="note">{esc(b[1])}</p>')
        elif b[0] == "table" and b[1]:
            rows = b[1]
            n = max(len(r) for r in rows)
            head = "".join(f"<th>{esc(c)}</th>" for c in rows[0] + [""] * (n - len(rows[0])))
            body = "".join("<tr>" + "".join("<td>" + esc(c).replace(" / ", "<br/>") + "</td>" for c in r + [""] * (n - len(r))) + "</tr>"
                           for r in rows[1:])
            out.append(f"<table><tr>{head}</tr>{body}</table>")
    return "\n".join(out)


def font_dirs() -> list:
    """양식 글꼴(KoPub돋움체·페이퍼로지)이 있는 사용자 글꼴 폴더. 예약 작업 환경에 LOCALAPPDATA 가 없어도 찾게 경로를 직접 준다.
    config/fonts 폴더가 있으면 그것도 본다(글꼴을 프로젝트 안에 둘 때)."""
    cand = []
    la = os.environ.get("LOCALAPPDATA")
    if la:
        cand.append(pathlib.Path(la) / "Microsoft" / "Windows" / "Fonts")
    cand.append(pathlib.Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts")
    # 03:05 작업(PolicyWiki_Daily)은 SYSTEM 계정으로 돌아 LOCALAPPDATA·home 이 systemprofile 이다 — 그 작업이 밀린 메일을 보낼 때
    # 양식 글꼴을 못 찾아 다른 글꼴로 그렸다(2026-11-27 03:33, 26_11_25 메일). run_daily.bat 이 사용자 것으로 맞춰 두는 APPDATA 의
    # 옆 폴더와, 사용자 폴더들 가운데 양식 글꼴(KoPub…)이 실제로 든 글꼴 폴더를 함께 본다.
    ap = os.environ.get("APPDATA")
    if ap:
        cand.append(pathlib.Path(ap).parent / "Local" / "Microsoft" / "Windows" / "Fonts")
    try:
        for u in pathlib.Path("C:/Users").iterdir():
            d = u / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"
            if d.is_dir() and any(d.glob("KoPub*")):
                cand.append(d)
    except Exception:
        pass
    cand.append(pathlib.Path(__file__).resolve().parent.parent / "config" / "fonts")
    out = []
    for c in cand:
        if c.is_dir() and str(c) not in out:
            out.append(str(c))
    return out


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def locate(pdf: pathlib.Path, watch_titles: list) -> dict:
    """만들어진 PDF 에서 '요약문' 쪽과 동향워치 본문 쪽을 찾는다(보기 프로그램의 쪽 번호, 1부터).
    동향워치 제목은 목차 쪽과 본문 쪽에 모두 나오므로 그 제목이 나오는 **마지막** 쪽을 본문 쪽으로 본다
    (참고문헌에는 원제가 실려 한글 제목이 없다). 변환기는 글자를 하나씩 놓아 낱말 사이 공백이 추출에서 빠지기도 하므로
    공백을 모두 지우고 견준다."""
    import pymupdf
    d = pymupdf.open(str(pdf))
    try:
        texts = [_squash(p.get_text()) for p in d]
    finally:
        d.close()
    r = {"pages": len(texts), "summary_page": None, "watch_page": None, "watch_page_end": None}
    for i, t in enumerate(texts, 1):
        if "요약문" in t:
            r["summary_page"] = i
            break
    hits = []
    for wt in watch_titles:
        key = _squash(wt)
        pg = [i for i, t in enumerate(texts, 1) if key and key in t]
        if pg:
            hits.append(pg[-1])
    if hits and len(hits) == len(watch_titles):
        r["watch_page"], r["watch_page_end"] = min(hits), max(hits)
    return r


def convert_hwpx(hwpx: pathlib.Path, out: pathlib.Path) -> dict:
    """hwpx2pdf.py 로 한글 파일을 그대로 PDF 로 바꾼다. 실패하면 예외(부르는 쪽이 2순위 조판으로 넘어간다).
    임시 파일은 시스템 임시 폴더에 쓴다 — 첨부 폴더에 덜 된 파일이 남으면 그대로 메일에 붙기 때문이다."""
    import hwpx2pdf as H
    H.SANS_PREF = SANS_ORDER + [x for x in H.SANS_PREF if x not in SANS_ORDER]
    fd, tmp = tempfile.mkstemp(prefix="kiat_pdf_", suffix=".pdf")
    os.close(fd)
    try:
        rep = H.convert(str(hwpx), tmp, font_dirs=font_dirs(), allow_pip=False)    # 없는 패키지를 밤에 몰래 설치하지 않는다
        size = os.path.getsize(tmp)
        if int(rep.get("pages") or 0) < 3 or size < 20000:
            raise RuntimeError(f"변환 결과가 비정상입니다({rep.get('pages')}쪽, {size}바이트)")
        out = pathlib.Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pathlib.Path(tmp).read_bytes())
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    warn = []
    bad = [f["requested"] for f in rep.get("fonts", []) if f.get("match") == "FALLBACK"]
    if bad:
        warn.append("양식 글꼴을 찾지 못해 다른 글꼴로 그림: " + ", ".join(bad))
    warn += [w for w in (rep.get("warnings") or []) if "글꼴" not in w][:3]
    return {"pages": rep.get("pages"), "bytes": size, "warn": warn, "version": rep.get("version")}


def titles_of(brief_md, watch_mds) -> tuple:
    from build_kiat_hwpx import parse_md
    bt = ""
    if brief_md and pathlib.Path(brief_md).exists():
        bt = parse_md(pathlib.Path(brief_md)).meta.get("title", "") or pathlib.Path(brief_md).stem
    wt = []
    for w in watch_mds or []:
        if pathlib.Path(w).exists():
            wt += [t for _g, ents in parse_md(pathlib.Path(w)).groups for (t, _tag, _bl) in ents]
    return bt, wt


def from_hwpx(hwpx: pathlib.Path, out: pathlib.Path, brief_title: str = "", watch_titles: list | None = None) -> dict:
    """1순위: 한글 파일 직접 변환 + 쪽 찾기."""
    watch_titles = list(watch_titles or [])
    rep = convert_hwpx(pathlib.Path(hwpx), pathlib.Path(out))
    pos = locate(pathlib.Path(out), watch_titles)
    return {"path": pathlib.Path(out), "pages": pos["pages"], "summary_page": pos["summary_page"],
            "watch_page": pos["watch_page"], "watch_page_end": pos["watch_page_end"],
            "brief_title": brief_title, "watch_titles": watch_titles, "by": "hwpx2pdf", "warn": rep["warn"]}


def _health(msg: str):
    try:
        with open(vault() / "99_Logs" / "health.log", "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\tPDF: {msg}\n")
    except OSError:
        pass


def build(brief_md: pathlib.Path, watch_mds: list, out: pathlib.Path, date_str: str = "") -> dict:
    """2순위: 원고 md 를 따로 조판(양식 모양 아님). 한글 파일 변환이 실패했을 때만 쓴다."""
    import pymupdf
    from build_kiat_hwpx import parse_md
    brief = parse_md(pathlib.Path(brief_md))
    groups, wrefs = [], []
    for w in watch_mds:
        d = parse_md(pathlib.Path(w))
        groups += d.groups
        wrefs += d.refs
    title = brief.meta.get("title", "") or pathlib.Path(brief_md).stem
    items = [(g, t, tag, bl) for g, ents in groups for (t, tag, bl) in ents]
    H = []
    # 1쪽 표지
    H.append('<p class="cover-top">KIAT Policy Brief</p>')
    H.append('<p class="cover-title">산업기술 정책브리프·동향워치</p>')
    H.append(f'<p class="cover-date">{esc(date_str)}</p>')
    H.append('<p class="toc-h">정책브리프</p>')
    H.append(f'<p class="toc-i">{esc(title)}</p>')
    if items:
        H.append('<p class="toc-h">산업기술 동향워치</p>')
        for i, (_, t, tag, _) in enumerate(items, 1):
            H.append(f'<p class="toc-i">{i:02d}  {esc(t)} <span class="tag">{esc(tag or "")}</span></p>')
    # 정책브리프
    H.append('<p class="kind" id="sum">산업기술 정책브리프</p>')
    # 제목이 한 줄을 조금 넘쳐 한두 글자만 다음 줄로 떨어지는 것을 막는다(글자 폭: 한글 1, 영숫자 0.55, 공백 0.3)
    units = sum(1.0 if ord(c) > 0x2E7F else (0.3 if c == " " else 0.55) for c in title)
    fs, line_w = 19.0, 471.0
    if line_w / fs * 0.93 < units <= line_w / fs * 1.15:      # 실측: 굵은 맑은 고딕은 계산보다 5% 남짓 넓게 놓인다
        fs = max(15.5, int(line_w * 0.92 / units * 10) / 10)
    H.append(f'<h1 style="font-size:{fs}pt">{esc(title)}</h1>')
    if brief.meta.get("source_line"):
        H.append(f'<p class="src">{esc(brief.meta["source_line"])}</p>')
    if brief.summary:
        H.append('<p class="sumh">요약문</p>')
        H.append('<div class="box">' + blocks_html(brief.summary) + "</div>")
    for i, (t, _tag, bl) in enumerate(brief.sections, 1):
        H.append(f'<h2{" class=\"brk\"" if i == 1 else ""}><span class="no">{i:02d}</span>&#160; {esc(t)}</h2>')
        H.append(blocks_html(bl))
    for t, bl in brief.appendix:
        H.append(f'<h2 class="brk"><span class="no">붙임</span>&#160; {esc(t)}</h2>')
        H.append(blocks_html(bl))
    if brief.refs:
        H.append('<p class="cap">참고문헌</p>')
        H += [f'<p class="ref">{esc(r)}</p>' for r in brief.refs]
    # 동향워치
    if items:
        H.append('<p class="kind" id="watch">산업기술 동향워치</p>')
        last = None
        for i, (g, t, tag, bl) in enumerate(items, 1):
            if g != last:
                H.append(f'<p class="grp">{esc(g)}</p>')
                last = g
            H.append(f'<h3><span class="no">{i:02d}</span>&#160; {esc(t)} <span class="tag">{esc(tag or "")}</span></h3>')
            H.append(blocks_html(bl))
        if wrefs:
            H.append('<p class="cap">참고문헌</p>')
            H += [f'<p class="ref">{esc(r)}</p>' for r in wrefs]
    story = pymupdf.Story(html="\n".join(H), user_css=CSS, archive=pymupdf.Archive(str(FONT_DIR)))
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    import io
    buf = io.BytesIO()                       # 임시 파일을 첨부 폴더에 남기지 않도록 메모리에 쓴다(윈도우는 열린 파일을 못 지운다)
    writer = pymupdf.DocumentWriter(buf)
    box = pymupdf.paper_rect("a4")
    where = box + (62, 60, -62, -64)
    pos = {}

    def rec(p):
        if (p.open_close & 1) and p.id and p.id not in pos:
            pos[p.id] = p.page_num

    more, pn = 1, 0
    while more:
        pn += 1
        dev = writer.begin_page(box)
        more, _ = story.place(where)
        story.element_positions(rec, {"page_num": pn})
        story.draw(dev)
        writer.end_page()
        if pn > 60:          # 안전장치(원고가 비정상적으로 길 때 무한 반복 방지)
            break
    writer.close()
    doc = pymupdf.open("pdf", buf.getvalue())
    for i, page in enumerate(doc):
        if i == 0:
            continue
        r = page.rect
        page.insert_textbox(pymupdf.Rect(0, r.height - 44, r.width, r.height - 28), f"- {i + 1} -", fontsize=9,
                            fontname="helv", color=(0.35, 0.35, 0.35), align=1)
    doc.set_metadata({"title": f"KIAT Policy Brief {date_str} 산업기술 정책브리프·동향워치", "author": "PolicyWiki"})
    try:
        doc.subset_fonts()                   # 쓰인 글자만 남긴다 — 안 하면 맑은 고딕이 통째로 들어가 16MB 가 된다(2026-11-22 실측)
    except Exception as ex:
        print(f"  ! 글꼴 줄이기 실패(파일이 커질 수 있음): {ex}")
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    return {"path": out, "pages": pn, "summary_page": pos.get("sum"), "watch_page": pos.get("watch"),
            "watch_page_end": pos.get("watch"), "brief_title": title, "watch_titles": [t for _, t, _, _ in items],
            "by": "typeset", "warn": []}


def build_for_entry(e: dict) -> dict | None:
    """kiat_brief_log.json 항목 하나의 hwpx 옆에 같은 이름의 PDF 를 만든다.
    1순위 한글 파일 직접 변환(양식 모양 그대로) → 실패하면 2순위 원고 조판. 둘 다 안 되면 None(메일은 PDF 없이 간다)."""
    v = vault()
    ms = [v / m for m in e.get("manuscripts", [])]
    brief = next((m for m in ms if "정책브리프" in m.name and m.exists()), None)
    watch = [m for m in ms if "동향워치" in m.name and m.exists()]
    hw = v / e.get("out", "") if e.get("out") else None
    if not hw:
        return None
    out = hw.with_suffix(".pdf")
    if hw.is_file():
        try:
            bt, wt = titles_of(brief, watch)
            meta = from_hwpx(hw, out, bt, wt)
            for w in meta["warn"]:
                print(f"  ! PDF 변환 경고: {w}")
            if any("글꼴" in w for w in meta["warn"]):
                _health("; ".join(meta["warn"]))
            return meta
        except Exception as ex:
            print(f"  ! 한글 파일 직접 변환 실패 → 원고 조판으로 대신함: {type(ex).__name__}: {ex}")
            _health(f"한글 파일 직접 변환 실패({type(ex).__name__}: {ex}) — 원고 조판 PDF 로 대신함: {hw.name}")
    if not brief:
        return None
    d = datetime.date.fromisoformat(e["date"])
    return build(brief, watch, out, f"’{d:%y}.{d.month}.{d.day}.")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="KIAT 한글 보고서(hwpx) → 같은 모양의 PDF (실패 시 원고 조판)")
    ap.add_argument("--hwpx", help="이 한글 파일을 그대로 변환")
    ap.add_argument("--brief")
    ap.add_argument("--watch", nargs="*", default=[])
    ap.add_argument("--out")
    ap.add_argument("--date", default="")
    ap.add_argument("--for-date", dest="for_date")
    a = ap.parse_args(argv)
    if a.for_date:
        log = json.loads((vault() / "99_Logs" / "kiat_brief_log.json").read_text(encoding="utf-8"))
        log = log if isinstance(log, list) else log.get("runs", [])
        e = next((x for x in reversed(log) if x.get("date") == a.for_date and x.get("status") == "ok"), None)
        if not e:
            print("그 날짜의 완료된 브리프 기록이 없습니다:", a.for_date)
            return 1
        r = build_for_entry(e)
    elif a.hwpx:
        hw = pathlib.Path(a.hwpx)
        bt, wt = titles_of(a.brief, a.watch)
        r = from_hwpx(hw, pathlib.Path(a.out) if a.out else hw.with_suffix(".pdf"), bt, wt)
    else:
        if not (a.brief and a.out):
            ap.error("--hwpx, --for-date, 또는 --brief 와 --out 이 필요합니다")
        r = build(pathlib.Path(a.brief), [pathlib.Path(w) for w in a.watch], pathlib.Path(a.out), a.date)
    if not r:
        print("PDF 를 만들 한글 파일·원고·출력 위치를 찾지 못했습니다")
        return 1
    how = "한글 파일 직접 변환" if r.get("by") == "hwpx2pdf" else "원고 조판(양식 모양 아님)"
    wp = r.get("watch_page")
    if wp and r.get("watch_page_end") and r["watch_page_end"] != wp:
        wp = f"{wp}~{r['watch_page_end']}"
    print(f"[PDF] {r['path'].name} — {how}, {r['pages']}쪽 (브리프 요약 {r['summary_page']}쪽, 동향워치 {wp}쪽)")
    for w in r.get("warn") or []:
        print(f"  ! {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
