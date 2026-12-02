"""
publish_site.py - PolicyWiki 를 읽기 전용 웹사이트로 빌드·배포 (LLM 토큰 0)

회사(공기업) 외부망 VDI 는 로컬 파일이 매일 삭제되고 클라우드 저장소가 차단되어
파일 반입이 불가능하다 → 파일은 집 PC 가 보관하고, 회사에서는 '웹사이트 열람'만 한다.
(2026-08-31 설계. VDI 에서 Cloudflare 도메인 접속 가능 확인됨 / GitHub Pages 는 차단)

동작:
  1) 볼트(대시보드·노트·MOC·브리핑·10_Raw 원문)를 .site/src 로 변환 복사
     - [[위키링크]] → 표준 마크다운 상대 링크 (없는 대상은 일반 텍스트로)
     - 노트 첫 제목 아래에 출처·발행일·원문 링크 한 줄 삽입
     - .html/.htm 원본은 제외(본문 md 사본이 이미 노트에 링크됨), 25MB 초과 파일 제외
  2) mkdocs-material 로 .site/out 에 정적 사이트 빌드 (검색·다크모드 포함)
  3) .env 에 CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID 가 있으면
     .site/node + wrangler 로 Cloudflare Pages 에 배포 (없으면 빌드까지만 하고 안내)

사용법:
  python scripts/publish_site.py            # 빌드 + (토큰 있으면) 배포
  python scripts/publish_site.py --build    # 빌드만
호출 시점(자동화): daily.py 9단계(03:05) + run_mail.bat(03:50, 새벽 Claude 의 종합 반영판)

보안 메모: 사이트 주소는 무작위 접미사(.site/project.txt)로 추측 불가하게 하고,
robots.txt·X-Robots-Tag 로 검색엔진 색인을 차단한다. 토큰은 .env 에만 두고 출력하지 않는다.
"""
import os, re, sys, shutil, secrets, subprocess, unicodedata, urllib.parse, pathlib
import yaml
from common import ROOT, vault

SITE = ROOT / ".site"
SRC = SITE / "src"
OUT = SITE / "out"
MAX_FILE = 25 * 1024 * 1024          # Cloudflare Pages 파일당 한도
COPY_DIRS = ["10_Raw", "20_Notes", "30_Industries", "40_Reports"]
# 2026-11-22 개편(사용자 승인한 시안 2판): 옵션 없이 부르면 새 구성(오늘·브리프·수집 문서·위키·주간브리핑 + 검색 쪽)으로 짓는다.
# --preview = 새 구성을 따로 빌드해(.site/src_preview·out_preview) Pages 의 preview 가지에만 올린다(운영 주소는 그대로).
# --old = 종전 구성(볼트 대시보드를 홈으로, 머티리얼 내장 검색) — 되돌릴 때만 쓴다.
NEW = True                # 2026-11-22 저녁 사용자 지시('최종반영')로 새 구성이 기본. 종전 구성은 --old
YML = SITE / "mkdocs.yml"


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def project_name() -> str:
    """Pages 프로젝트 이름(=사이트 주소). 최초 1회 무작위 생성 후 고정."""
    p = SITE / "project.txt"
    if p.exists() and p.read_text(encoding="utf-8").strip():
        return p.read_text(encoding="utf-8").strip()
    name = f"policywiki-{secrets.token_hex(3)}"
    SITE.mkdir(exist_ok=True)
    p.write_text(name, encoding="utf-8")
    return name


# ---------- 1) 볼트 → src 변환 복사 ----------

def collect_files():
    """복사 대상 (볼트상대경로 문자열 리스트, md 별도)."""
    mds, assets = [], []
    v = vault()
    for d in COPY_DIRS:
        base = v / d
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.name == ".gitkeep":
                continue
            if p.suffix.lower() in (".html", ".htm"):
                continue                      # 노트는 md 사본을 링크하므로 원본 HTML 불필요
            if p.stat().st_size > MAX_FILE:
                print(f"  ! 25MB 초과로 제외: {p.name} (노트의 '원문 링크'로 열람)")
                continue
            rel = str(p.relative_to(v)).replace("\\", "/")
            (mds if p.suffix.lower() == ".md" else assets).append(rel)
    return mds, assets


def build_stem_map(mds):
    """위키링크 해석용: NFC 정규화 stem → 사이트 내 상대경로(md)."""
    m = {"00_Dashboard": "index.md"}
    for rel in mds:
        m.setdefault(nfc(pathlib.PurePosixPath(rel).stem), rel)
    return m


def href(from_rel: str, to_rel: str) -> str:
    """현재 문서 위치 기준 상대 URL (한글·공백 퍼센트 인코딩)."""
    cur = pathlib.PurePosixPath(from_rel).parent
    rel = os.path.relpath(to_rel, str(cur)).replace("\\", "/")
    return "/".join(urllib.parse.quote(seg) for seg in rel.split("/"))


# 별칭 안에 '[지식재산처]' 같은 대괄호가 있어도 잡히도록 1단계 중첩 허용
_WIKI = re.compile(r"\[\[((?:[^\[\]]|\[[^\[\]]*\])+?)\]\]")


def convert_links(text: str, cur_rel: str, stems: dict, files: dict) -> str:
    """files: {NFC정규화 경로: 실제 경로} — NFD 한글 파일명도 매칭·링크되게 한다."""
    def repl(m):
        raw = m.group(1)
        target, alias = (re.split(r"\\\||\|", raw, maxsplit=1) + [None])[:2]
        target = nfc(target.strip().split("#", 1)[0])   # 앵커는 페이지 링크로 단순화
        label = (alias or pathlib.PurePosixPath(target).name or target).strip()
        label = label.replace("[", "\\[").replace("]", "\\]")   # 링크 텍스트 안 대괄호 이스케이프
        if "/" in target:                               # 볼트 경로 링크 (10_Raw/… 등)
            for cand in (target, target + ".md"):
                if cand in files:
                    return f"[{label}]({href(cur_rel, files[cand])})"
            return label                                # 제외된 파일(HTML·대용량) → 텍스트
        if target in stems:                             # 노트/MOC/브리핑 stem 링크
            return f"[{label}]({href(cur_rel, stems[target])})"
        return label
    return _WIKI.sub(repl, text)


def note_info_line(text: str) -> str:
    """노트 첫 # 제목 아래에 출처·발행일·원문 링크 한 줄 삽입."""
    fm = re.search(r"^---\n(.*?)\n---", text, re.S)
    if not fm:
        return text
    def g(key):
        mm = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', fm.group(1), re.M)
        return mm.group(1).strip() if mm else ""
    parts = []
    if g("source"):
        parts.append(f"출처: {g('source')}")
    if g("date"):
        parts.append(f"발행일 {g('date')}")
    if g("source_url"):
        parts.append(f"[원문 링크]({g('source_url')})")
    if not parts:
        return text
    line = "> " + " · ".join(parts) + "\n"
    return re.sub(r"^(# .+\n)", r"\1\n" + line.replace("\\", "\\\\"), text,
                  count=1, flags=re.M)


def _esc(t: str) -> str:
    return t.replace("[", "\\[").replace("]", "\\]")


def raw_archive_section(files: dict) -> str:
    """대시보드(index.md) 끝에 붙일 '산업별 원문 모음' — 사이트 전용 섹션.
    볼트의 00_Dashboard.md 는 건드리지 않는다(refresh_wiki 전용 영역)."""
    from common import TAXONOMY
    notes = []
    for p in sorted((vault() / "20_Notes").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        fm = re.search(r"^---\n(.*?)\n---", t, re.S)
        if not fm:
            continue
        def g(key, s=fm.group(1)):
            m = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', s, re.M)
            return m.group(1).strip() if m else ""
        ind = re.search(r"industries:\n\s+- (.+)", fm.group(1))
        notes.append({"title": g("title") or p.stem, "date": g("date"),
                      "file": nfc(g("file").replace("\\", "/")), "url": g("source_url"),
                      "ind": ind.group(1).strip() if ind else "미분류"})
    by = {}
    for n in notes:
        by.setdefault(n["ind"], []).append(n)
    order = [k for k in list(TAXONOMY["industries"].keys()) + ["미분류"] if k in by]
    order += [k for k in by if k not in order]
    out = ["", "## 📁 산업별 원문 모음", "",
           "제목을 누르면 원문(PDF·본문)이 바로 열립니다.", ""]
    for ind in order:
        rows = sorted(by[ind], key=lambda n: n["date"], reverse=True)
        out += [f"### {ind} ({len(rows)}건)", ""]
        for n in rows:
            if n["file"] in files:
                link = f"[{_esc(n['title'])}]({href('index.md', files[n['file']])})"
            elif n["url"]:
                link = f"[{_esc(n['title'])}]({n['url']})"
            else:
                link = _esc(n["title"])
            d = n["date"][5:] if len(n["date"]) >= 10 else n["date"]
            out.append(f"- {link} — {d}" if d else f"- {link}")
        out.append("")
    return "\n".join(out)


_GAEJO_LINE = re.compile(r"^( {0,3})([□■ㅇ\-\*])\s+(.*)$")


def gaejo_lines(text: str) -> str:
    """개조식 4단(□/ㅇ/-/*) 블록을 사이트에서 줄·들여쓰기가 보존되게 변환(2026-11-03 사용자 지시).
    마크다운은 연속 줄을 한 문단으로 합치고 ' - '·' * ' 줄을 목록으로 바꾸므로, □/■ 로 시작하는 문단의
    각 줄을 '들여쓰기(&nbsp;) + 마커 이스케이프 + 줄 끝 2칸(강제 개행)' 으로 바꾼다. 다른 문단은 손대지 않는다."""
    out, block = [], []

    def flush():
        if block and re.match(r"^[□■]\s", block[0]):
            for ln in block:
                m = _GAEJO_LINE.match(ln)
                if m:
                    ind, mark, body = m.groups()
                    mark = {"-": "\\-", "*": "\\*"}.get(mark, mark)
                    out.append("&nbsp;&nbsp;" * len(ind) + f"{mark} {body}  ")
                else:
                    out.append(ln.rstrip() + "  ")
        else:
            out.extend(block)
        block.clear()

    for ln in text.split("\n"):
        if not ln.strip() or re.match(r"^#{1,6} ", ln) or ln.startswith(("```", "> ", "---")):
            flush()
            out.append(ln)
        else:
            block.append(ln)
    flush()
    return "\n".join(out)


def pw_css() -> str:
    """새 구성의 스타일: 시안 2판의 지면 규칙(design_v2/mock2.css)에 '.md-typeset .pw' 를 앞에 붙이고 손으로 쓴 덧붙임(pw_extra.css)을 잇는다."""
    base = (SITE / "design_v2" / "mock2.css").read_text(encoding="utf-8")
    base = re.sub(r"/\*.*?\*/", "", base, flags=re.S)
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", base):
        sel, decl = m.group(1).strip(), m.group(2).strip()
        if not sel or sel in ("body", "*"):
            continue                                   # 바탕 규칙은 머티리얼 쪽 것을 쓴다
        sels = [".md-typeset .pw " + s.strip() for s in sel.split(",") if s.strip() and s.strip() != ".wrap"]
        if sels:
            out.append(",".join(sels) + "{" + decl + "}")
    return "\n".join(out) + "\n" + (SITE / "pw_extra.css").read_text(encoding="utf-8")


def build_src():
    if SRC.exists():
        shutil.rmtree(SRC)
    SRC.mkdir(parents=True)
    v = vault()
    mds, assets = collect_files()
    files = {nfc(f): f for f in [*mds, *assets]}   # NFC 키 → 실제 경로
    stems = build_stem_map(mds)

    site = None
    if NEW:
        import site_pages as SP
        site = SP.Site(SRC, files)                 # 노트·이슈·브리프 기록을 한 번 읽어 둔다(볼트는 읽기만)
    else:
        # 대시보드 → index.md (+ 사이트 전용 '산업별 원문 모음' 섹션)
        dash = (v / "00_Dashboard.md").read_text(encoding="utf-8")
        dash = convert_links(dash, "index.md", stems, files) + raw_archive_section(files)
        (SRC / "index.md").write_text(dash, encoding="utf-8")
    for rel in mds:
        t = (v / rel).read_text(encoding="utf-8")
        t = convert_links(t, rel, stems, files)
        if rel.startswith(("20_Notes/", "40_Reports/")):
            t = gaejo_lines(t)                     # 개조식 □/ㅇ/-/* 줄 보존(2026-11-03)
        if rel.startswith("20_Notes/"):
            t = note_info_line(t)
            if site:                               # 문서 요약 쪽 머리에 그 문서가 이어진 이슈를 한 줄로
                # 새벽 정리 전의 임시 요약 쪽: 운영 용어(자동·비-LLM 추출 등)를 독자용 말로 바꾼다(볼트 노트는 그대로)
                t = re.sub(r"^## 대략 ?요약.*$", "## 요약 (임시)", t, flags=re.M)
                t = re.sub(r"^## 키워드\s*\(자동\)\s*$", "## 키워드", t, flags=re.M)
                t = re.sub(r"^> .*자동 추출 요약.*$", "> 임시 요약입니다. 다음 날 새벽에 원문을 읽고 쓴 요약으로 바뀝니다.", t, flags=re.M)
                il = site.issue_line(pathlib.PurePosixPath(rel).stem, rel)
                if il:
                    t2 = re.sub(r"^(> (?:출처|발행일|\[원문).*\n)", lambda m: m.group(1) + ">\n" + il, t, count=1, flags=re.M)
                    t = t2 if t2 != t else re.sub(r"^(# .+\n)", lambda m: m.group(1) + "\n" + il, t, count=1, flags=re.M)
        dst = SRC / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(t, encoding="utf-8")
    for rel in assets:
        dst = SRC / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(v / rel, dst)

    # 검색엔진 색인 차단 (무작위 주소 + noindex)
    (SRC / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (SRC / "_headers").write_text("/*\n  X-Robots-Tag: noindex\n", encoding="utf-8")

    # AI 검색 UI (2026-09-14 사용자 요청) — /api/ask Pages Function 과 세트
    (SRC / "assets").mkdir(exist_ok=True)
    ai_src = SITE / "ai_search.js"
    if ai_src.exists():
        shutil.copy2(ai_src, SRC / "assets" / "ai.js")

    # 원문 PDF·외부 원문 링크는 새 탭에서 열기 (2026-08-31 사용자 요청)
    (SRC / "assets" / "newtab.js").write_text(
        "document.querySelectorAll('a[href]').forEach(function(a){\n"
        "  var u; try { u = new URL(a.getAttribute('href'), location.href); }\n"
        "  catch (e) { return; }\n"
        "  if (u.origin !== location.origin || /\\/10_Raw\\//.test(u.pathname)\n"
        "      || /\\.pdf$/i.test(u.pathname)) {\n"
        "    a.target = '_blank'; a.rel = 'noopener';\n"
        "  }\n"
        "});\n", encoding="utf-8")
    if site:
        site.briefs()                              # 브리프 전문·검증표 쪽(홈이 이 주소를 건다)
        site.docs()
        site.wiki()
        n_docs, n_briefs = site.search()            # 검색 쪽과 가벼운 색인(문서 요약·브리프만)
        site.home()
        (SRC / "assets" / "pw.css").write_text(pw_css(), encoding="utf-8")
        for js in ("pw.js", "pw_search.js"):           # 제호 → 처음 쪽, 윗줄 검색칸, 검색 쪽 동작
            shutil.copy2(SITE / js, SRC / "assets" / js)
        print(f"  검색 색인: 문서 요약 {n_docs:,}건 · 브리프 {n_briefs}편")
        print(f"  새 구성 쪽: 브리프 {len(site.pages['brief'])}회 · 수집 문서 {len(site.pages['docs'])}일 · 이슈 {len(site.pages['wiki'])}개")
    print(f"  src 준비: md {len(mds) + 1}건, 원문 파일 {len(assets)}건")
    return (mds, site) if NEW else mds


# ---------- 2) mkdocs 빌드 ----------

def write_mkdocs_yml_new(mds, site):
    """새 구성(2026-11-22): 윗줄 차림 5개 — 오늘 · 브리프 · 수집 문서 · 위키 · 주간브리핑. 운영 통계·파일명 목록은 화면에서 뺀다."""
    def sect(prefix, reverse=True):
        return [{pathlib.PurePosixPath(m).stem: m}
                for m in sorted([x for x in mds if x.startswith(prefix) and "/첨부/" not in x], reverse=reverse)]
    # GPT 발행분 폴더의 md(원고·선정목록)는 차림에 넣지 않는다 — 브리프 쪽(brief/gpt-*.html)의 링크로만 연다(2026-12-03: 빠져 있어
    # '수집 문서 → 보고서'에 파일 이름으로 나열되고 있었다)
    other = [d for d in sect("40_Reports/")
             if not any(k in list(d.values())[0] for k in ("/데일리브리핑/", "/주간브리핑/", "/KIAT브리프/", "/GPT브리프/"))]
    docs = ["docs/index.md", {"산업별": sect("30_Industries/", reverse=False)},
            {"날짜별": [{t: p} for t, p in site.pages["docs"][:60]]}]
    if other:
        docs.append({"보고서": other})
    nav = [{"오늘": "index.md"},
           {"브리프": ["brief/index.md"] + [{t: p} for t, p in site.pages["brief"]]},
           {"수집 문서": docs},
           {"위키": ["wiki/index.md"] + [{t: p} for t, p in site.pages["wiki"]]},
           {"주간브리핑": sect("40_Reports/주간브리핑/")}]
    cfg = {
        "site_name": "PolicyWiki 산업정책",
        "docs_dir": SRC.name, "site_dir": OUT.name,
        "use_directory_urls": False,
        # 바닥글(2026-11-22 사용자 지시 "Made by Seunghwan Ahn 으로 기재해"): 테마 기본 문구 'Made with Material for MkDocs' 를 끄고 이 문구를 쓴다
        "copyright": "Made by Seunghwan Ahn",
        "extra": {"generator": False},
        # 문서 요약·원문·옛 데일리브리핑·원고 md·검증표·오래된 날짜 쪽은 차림에 넣지 않는다(링크·검색으로 연다)
        "not_in_nav": "20_Notes/**\n10_Raw/**\n40_Reports/데일리브리핑/**\n40_Reports/KIAT브리프/**\n40_Reports/GPT브리프/**\nbrief/*검증.md\ndocs/*.md\nsearch.md\n",
        "theme": {
            "name": "material", "language": "ko", "font": False,
            "features": ["navigation.tabs", "navigation.top", "search.suggest", "toc.follow"],
            "palette": {"scheme": "default", "primary": "white", "accent": "red"},
        },
        "markdown_extensions": ["tables", "admonition", {"toc": {"permalink": True, "toc_depth": 2}}],
        "extra_css": ["assets/pw.css"],
        # 검색은 search.html 한 곳에서 한다(site_pages.search + .site/pw_search.js). 머티리얼 내장 검색은 끈다 —
        # 색인이 23MB(원문 사본·옛 브리핑까지 8,050항목)에 영어 설정이라 한국어 띄어쓰기·부분어를 못 찾고 같은 문서가 여러 번 나왔다(2026-11-22 실측).
        "extra_javascript": ["assets/newtab.js", "assets/pw.js", "assets/pw_search.js"],
        "plugins": [],
        "nav": nav,
    }
    YML.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")


def write_mkdocs_yml(mds):
    def sect(prefix, reverse=True):
        # 사이드바 제목 = 파일명(stem) — 'AI·디지털 — 산업 지도(MOC)' 대신 'AI·디지털'
        return [{pathlib.PurePosixPath(m).stem: m}
                for m in sorted([x for x in mds if x.startswith(prefix) and "/첨부/" not in x],
                                reverse=reverse)]          # 메일 첨부 사본 폴더는 nav 제외(2026-11-03)
    nav = [{"대시보드": "index.md"},
           {"산업별": sect("30_Industries/", reverse=False)},
           {"데일리브리핑": sect("40_Reports/데일리브리핑/")},
           {"주간브리핑": sect("40_Reports/주간브리핑/")}]
    other = [d for d in sect("40_Reports/")
             if "/데일리브리핑/" not in list(d.values())[0]
             and "/주간브리핑/" not in list(d.values())[0]]
    if other:
        nav.append({"기타 보고서": other})
    cfg = {
        "site_name": "PolicyWiki 산업정책",
        "docs_dir": "src", "site_dir": "out",
        "use_directory_urls": False,
        # 바닥글(2026-11-22 사용자 지시 "Made by Seunghwan Ahn 으로 기재해"): 테마 기본 문구 'Made with Material for MkDocs' 를 끄고 이 문구를 쓴다
        "copyright": "Made by Seunghwan Ahn",
        "extra": {"generator": False},
        "not_in_nav": "20_Notes/**\n10_Raw/**\n40_Reports/데일리브리핑/첨부/**\n",   # 노트·원문·첨부 사본은 링크/검색으로 접근
        "theme": {
            "name": "material", "language": "ko",
            "features": ["navigation.top", "search.suggest", "toc.follow"],
            "palette": [
                {"media": "(prefers-color-scheme: light)", "scheme": "default",
                 "toggle": {"icon": "material/brightness-7", "name": "다크 모드"}},
                {"media": "(prefers-color-scheme: dark)", "scheme": "slate",
                 "toggle": {"icon": "material/brightness-4", "name": "라이트 모드"}},
            ],
        },
        # toc_depth 2: 우측 목차에 대분류(##)만 — 원문 모음의 산업별(###) 나열로 목차가 넘치는 것 방지
        "markdown_extensions": ["tables", "admonition",
                                {"toc": {"permalink": True, "toc_depth": 2}}],
        "extra_javascript": ["assets/newtab.js", "assets/ai.js"],
        "plugins": [{"search": {"separator": r"[\s\-,:·|]+"}}],
        "nav": nav,
    }
    YML.write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")


def run_mkdocs() -> bool:
    r = subprocess.run([sys.executable, "-m", "mkdocs", "build",
                        "-f", str(YML)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = (r.stdout or "") + (r.stderr or "")
    warns = [l for l in log.splitlines() if "WARNING" in l]
    for w in warns[:8]:
        print("  " + w[:160])
    if len(warns) > 8:
        print(f"  … 경고 {len(warns)}건 (전체는 99_Logs/site_build.log)")
    (vault() / "99_Logs" / "site_build.log").write_text(log, encoding="utf-8")
    if r.returncode != 0:
        print("  ! mkdocs 빌드 실패 — 99_Logs/site_build.log 확인")
        return False
    n = sum(1 for _ in OUT.rglob("*") if _.is_file())
    print(f"  빌드 완료: {n}개 파일 → .site/{OUT.name}")
    return True


# ---------- 3) Cloudflare Pages 배포 ----------

def deploy(branch: str = "main") -> bool:
    """branch='main' 이 운영 주소, 그 밖의 이름(preview)은 Pages 의 미리보기 가지(https://{branch}.{프로젝트}.pages.dev)다."""
    tok = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    if not (tok and acct):
        print("  (배포 생략) .env 에 CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID 를 넣으면"
              " 다음 실행부터 자동 배포됩니다.")
        return False
    wrangler = SITE / "node_modules" / ".bin" / "wrangler.cmd"
    if not wrangler.exists():
        print("  ! wrangler 없음(.site/node_modules) — 배포 불가")
        return False
    name = project_name()
    env = dict(os.environ, CI="true", WRANGLER_SEND_METRICS="false",
               PATH=str(SITE / "node") + os.pathsep + os.environ.get("PATH", ""))

    def run(*args):
        return subprocess.run([str(wrangler), *args], env=env, cwd=str(SITE),
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=1800)

    r = run("pages", "deploy", str(OUT), "--project-name", name,
            "--branch", branch, "--commit-dirty=true")
    if r.returncode != 0 and "project" in (r.stdout + r.stderr).lower():
        run("pages", "project", "create", name, "--production-branch", "main")
        r = run("pages", "deploy", str(OUT), "--project-name", name,
                "--branch", branch, "--commit-dirty=true")
    if r.returncode != 0:
        # AI 바인딩(wrangler.toml 의 Vectorize/AI) 문제로 실패하면 바인딩 없이 재시도 —
        # 색인/권한이 아직 없어도 사이트 배포 자체는 절대 막히지 않게 (2026-09-14)
        toml = SITE / "wrangler.toml"
        if toml.exists() and re.search(r"vectorize|binding|index|\[ai\]",
                                       (r.stdout or "") + (r.stderr or ""), re.I):
            print("  ! AI 바인딩 오류 — 바인딩 없이 재배포(색인 준비되면 자동 복구)")
            off = SITE / "wrangler.toml.off"
            toml.rename(off)
            try:
                r = run("pages", "deploy", str(OUT), "--project-name", name,
                        "--branch", branch, "--commit-dirty=true")
            finally:
                off.rename(toml)
    if r.returncode != 0:
        tail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip().splitlines()[-6:]
        print("  ! 배포 실패:\n    " + "\n    ".join(tail))
        return False
    print(f"  배포 완료 → https://{name}.pages.dev" if branch == "main" else f"  미리보기 배포 완료 → https://{branch}.{name}.pages.dev")
    return True


def ensure_brief_pdfs():
    """한글 보고서(hwpx)는 있는데 PDF 가 없거나 한글 파일보다 오래된 곳의 PDF 를 만든다(토큰 0).
    PDF 는 본래 03:50 메일 발송 직전에 만들어진다(send_brief_mail → build_kiat_pdf). 그래서 메일 작업이 돌지 못한 날에는
    PDF 가 없어 홈페이지 '받기'에 한글 파일만 남았다(2026-12-02 사용자 지적 "홈페이지에 왜 pdf는 안올리는거야").
    사이트를 지을 때도 확인해서, 메일이 어떻게 되든 한글 파일이 있는 브리프에는 PDF 가 함께 실리게 한다.
    실패해도 사이트는 계속 짓는다(그 브리프는 한글 파일만 실리고, 03:50 메일 작업이 다시 만든다)."""
    v = vault()
    todo = []
    for pat in ("40_Reports/데일리브리핑/첨부/*/*.hwpx", "40_Reports/KIAT브리프/국내/*.hwpx"):
        for hw in sorted(v.glob(pat)):
            pdf = hw.with_suffix(".pdf")
            if not pdf.is_file() or pdf.stat().st_mtime < hw.stat().st_mtime:
                todo.append(hw)
    if not todo:
        return
    try:
        import build_kiat_pdf as BP
    except Exception as e:
        print(f"  ! 브리프 PDF 확인 생략(사이트는 계속): {e}")
        return
    for hw in todo:
        pdf = hw.with_suffix(".pdf")
        try:
            rep = BP.convert_hwpx(hw, pdf)
            print(f"  + 브리프 PDF 생성: {pdf.name} ({rep.get('pages')}쪽)")
            if any("글꼴" in w for w in rep.get("warn") or []):
                BP._health("; ".join(rep["warn"]) + f" — {pdf.name}")
        except Exception as e:
            print(f"  ! 브리프 PDF 생성 실패(사이트는 계속 — 한글 파일만 실린다): {hw.name}: {type(e).__name__}: {e}")


def main():
    global NEW, SRC, OUT, YML
    preview = "--preview" in sys.argv
    NEW = "--old" not in sys.argv or preview
    if preview:                                    # 운영 빌드(.site/src·out)와 섞이지 않게 따로 짓는다
        SRC, OUT, YML = SITE / "src_preview", SITE / "out_preview", SITE / "mkdocs_preview.yml"
    print("[사이트] 볼트 → 웹사이트 변환" + (" (새 구성 미리보기)" if preview else " (새 구성)" if NEW else ""))
    try:
        ensure_brief_pdfs()
    except Exception as e:
        print(f"  ! 브리프 PDF 확인 실패(사이트는 계속): {e}")
    if NEW:
        try:                                       # GPT 에이전트 발행분: 새로 온 것이 있으면 받아 둔다(홈의 둘째 '오늘의 브리프' — 실패해도 빌드는 계속)
            import gpt_brief
            gpt_brief.sync()
        except Exception as e:
            print(f"  ! GPT 발행분 받기 실패(사이트는 계속): {e}")
        mds, site = build_src()
        write_mkdocs_yml_new(mds, site)
    else:
        mds = build_src()
        write_mkdocs_yml(mds)
    if not run_mkdocs():
        return
    if "--build" not in sys.argv:
        if deploy("preview" if preview else "main") and not preview:
            try:
                import build_ai_index          # AI 검색 색인 증분 갱신(실패해도 사이트는 정상)
                build_ai_index.run()
            except Exception as e:
                print(f"  ! AI 색인 갱신 실패(사이트는 정상): {e}")


if __name__ == "__main__":
    main()
