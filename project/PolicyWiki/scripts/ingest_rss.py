"""
ingest_rss.py - RSS 피드에서 기사(HTML)와 PDF를 자동 수집
- 각 피드 항목의 링크가 PDF면 그대로 다운로드,
  HTML 기사면 페이지를 받아 10_Raw 에 .html 로 저장(→ process.py가 본문 추출·요약).
- 이미 받은 링크는 색인(index.json)으로 건너뜀(중복 방지 = 토큰/트래픽 절감).
사용법:
  python scripts/ingest_rss.py            # sources.yaml 의 rss_sources 순회
"""
import datetime, pathlib, urllib.parse, re
import requests, feedparser
from common import folder, load_index, save_index, file_hash, SOURCES
from ingest_web import download, page_pdf_links, smart_text, decode_html, http_get, same_org, HEADERS, room, took, rotate, _PDF_NOISE  # 재사용

def slug(s: str) -> str:
    # 일본어·한자 보존 — 지우면 METI 제목이 "AI", "4" 같은 파일명이 된다(2026-09-13)
    s = re.sub(r"[^0-9A-Za-z가-힣぀-ヿ一-鿿]+", "-", s).strip("-")
    return (s or "article")[:70]

def _feed_date(e) -> str:
    """피드 항목의 발행일(ISO). 400일 밖·미래 날짜는 버린다(노트 파일명 접두가 되므로)."""
    import time as _time
    pp = e.get("published_parsed") or e.get("updated_parsed")
    if not pp:
        return ""
    try:
        d = datetime.date(pp.tm_year, pp.tm_mon, pp.tm_mday)
    except Exception:
        return ""
    today = datetime.date.today()
    if d > today + datetime.timedelta(days=2) or (today - d).days > 400:
        return ""
    return d.isoformat()

def save_article(url: str, source_name: str, title_hint: str = "",
                 html_text: str = None, pub_date: str = "") -> pathlib.Path | None:
    """기사 HTML 을 raw 로 저장. html_text 를 주면(목록 크롤이 이미 받은 상세 페이지) 다시 받지 않고,
    pub_date(ISO) 는 색인에 남겨 노트 발행일이 된다(2026-11-03)."""
    idx = load_index()
    if url in idx.get("urls", {}):
        return None
    if html_text is None:
        try:
            r = http_get(url, timeout=60)          # 봇차단 호스트는 지문 폴백(2026-11-03)
            r.raise_for_status()
        except Exception as e:
            print(f"  ! 기사 접근 실패 {url}: {e}"); return None
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            return download(url, source_name)          # 실제 PDF면 PDF 경로로
        text = decode_html(r.content, ctype)           # 문자셋 오인 방지(일본 IPA 모지바케 사고)
    else:
        text = html_text
    if len((text or "").strip()) < 200:            # 빈 200 응답(METI 봇차단) → 저장 금지
        print(f"  ! 빈 응답 — 저장 안 함: {url[:70]}")
        return None

    day = datetime.date.today()
    dd = folder("raw") / f"{day:%Y}" / f"{day:%m}"; dd.mkdir(parents=True, exist_ok=True)
    base = slug(title_hint) or slug(pathlib.Path(urllib.parse.urlparse(url).path).stem)
    dest = dd / f"{base}.html"
    n = 1
    while dest.exists():
        dest = dd / f"{base}_{n}.html"; n += 1
    dest.write_bytes(text.encode("utf-8", "ignore"))   # 바이트 모드(§3 불변식) + 올바른 문자셋
    ent = {"path": str(dest), "source": source_name, "web_url": url,
           "title": title_hint,
           "at": datetime.datetime.now().isoformat(timespec="seconds"),
           "hash": file_hash(dest)}
    if pub_date:
        ent["date"] = pub_date
    idx.setdefault("urls", {})[url] = ent
    save_index(idx)
    print(f"  + 기사저장: {dest.name}  (출처: {source_name})")
    return dest

def run():
    feeds = rotate(SOURCES.get("rss_sources", []))
    if not feeds:
        print("[RSS] sources.yaml 의 rss_sources 가 비어있음"); return
    for feed in feeds:
        print(f"[RSS] {feed['name']} - {feed['feed_url']}")
        # 항상 requests+브라우저 UA 로 받아서 파싱 — feedparser 자체 UA 는
        # METI·EU집행위 등에서 차단됨 (2026-08-31 확인). 산업통상부는 POST 전용.
        try:
            r = http_get(feed["feed_url"], timeout=60,
                         method=str(feed.get("method", "get")).lower())   # 봇차단 호스트는 지문 폴백
            r.raise_for_status()
            d = feedparser.parse(r.content)
        except Exception as e:
            # 반대로 브라우저 UA 를 차단하는 곳(WTO)도 있다 → feedparser 기본 UA 로 폴백
            d = feedparser.parse(feed["feed_url"])
            if not d.entries:
                print(f"  ! 피드 접근 실패: {e}"); continue
        if getattr(d, "bozo", 0) and not d.entries:
            print(f"  ! 피드 파싱 실패: {getattr(d,'bozo_exception','')}"); continue
        limit = room(feed, 8)
        # 피드별 필터(2026-09-13): 제목 제외 패턴(설명자료 등)·오래된 항목 백필 차단
        excl = [re.compile(p) for p in feed.get("exclude_title_patterns", [])]
        # ★ 화이트리스트(2026-10-20 사용자 승인): 잡음률 높은 피드(DSIT·CRS·WTO·백악관)는
        #   include_title_patterns(문서 유형) 와 include_topic_patterns(주제) 를 '모두' 만족하는 제목만 수집
        incl = [re.compile(p, re.I) for p in feed.get("include_title_patterns", [])]
        topic = [re.compile(p, re.I) for p in feed.get("include_topic_patterns", [])]
        # ★ URL 경로 선별(2026-11-03): 한 피드에 전 분야가 섞인 곳(McKinsey insights)은 산업 섹션 경로만
        urlpat = [re.compile(p, re.I) for p in feed.get("include_url_patterns", [])]
        skip_old = feed.get("skip_older_days")
        import time as _time
        got = 0
        for e in d.entries:
            if got >= limit: break
            et = (e.get("title") or "")
            if any(rx.search(et) for rx in excl):
                continue
            if incl and not any(rx.search(et) for rx in incl):
                continue
            if topic and not any(rx.search(et) for rx in topic):
                continue
            if skip_old:
                pp = e.get("published_parsed") or e.get("updated_parsed")
                # BOK 국회 업무보고처럼 피드에 10년치가 실려 있으면 옛 항목을 매일
                # 백필하며 껍데기 노트를 양산한다(2026-09-13 실제 52건) → 날짜로 차단
                if pp and (_time.time() - _time.mktime(pp)) > skip_old * 86400:
                    continue
            link = e.get("link") or ""
            if urlpat and not any(rx.search(link) for rx in urlpat):
                continue
            fdate = _feed_date(e)

            def _backfill(u: str):
                """PDF 색인 항목에 피드 제목·링크·발행일 보강(제목 없는 PDF 메타 — METI '000001407' 사례)."""
                ix = load_index()
                ent = ix.get("urls", {}).get(u.split("?", 1)[0]) or ix.get("urls", {}).get(u)
                if ent is None:
                    return
                if not ent.get("title") and et.strip():
                    ent["title"] = et.strip()
                ent.setdefault("web_url", link)
                if fdate and not ent.get("date"):
                    ent["date"] = fdate
                save_index(ix)
            # 항목 첨부에 PDF가 따로 있으면 우선 수집
            pdfs = [l.get("href") for l in e.get("links", [])
                    if (l.get("href") or "").lower().endswith(".pdf")]
            handled = False
            for pu in pdfs:
                if download(pu, feed["name"]):
                    got += 1; handled = True; _backfill(pu)
            # 2단계: 기사 페이지 안의 실제 보고서 PDF까지 따라가 수집
            page_pdfs = []
            if link and feed.get("harvest_pdfs", True):
                # 기사와 다른 조직의 PDF(본문 인용 외부 문헌·법원문서 등)는 첨부로 보지 않는다
                # (2026-10-08 ITIF 오귀속 2건) — 같은 조직만, 예외는 피드 설정으로
                page_pdfs = [u for u in page_pdf_links(link)
                             if feed.get("allow_external_pdfs")
                             or same_org(link, u, feed.get("extra_pdf_hosts", ()))]
                if feed.get("group") or feed.get("exclude_pdf_patterns"):       # 소개 책자·안내문은 첨부가 아니다
                    no = [_PDF_NOISE] + list(feed.get("exclude_pdf_patterns", []))
                    page_pdfs = [u for u in page_pdfs if not any(re.search(p, u, re.I) for p in no)]
                if feed.get("pdf_hosts"):          # 이 주소의 PDF 만(2026-12-16 — NIST 글이 인용한 백악관 문서가 첨부로 들어왔다. .gov 는 한 조직으로 본다)
                    page_pdfs = [u for u in page_pdfs if any(h in u for h in feed["pdf_hosts"])]
                for u in page_pdfs[:1 if feed.get("first_pdf_only") else 10]:          # 첫 PDF 만(관련 글의 PDF 가 이 글 제목으로 들어오지 않게)
                    if download(u, feed["name"]):
                        got += 1; handled = True
                        _backfill(u)      # 피드 제목·링크·발행일 보강
            # ★ 게시글에 PDF 첨부가 '존재'하면(과거에 이미 수집됐어도) 페이지 HTML 은
            #   저장하지 않는다 — 같은 보고서가 PDF 노트 + 게시글 노트로 이중 생성되던
            #   문제 방지 (2026-08-31 BOK 국회 업무보고·주력산업에서 실제 발생)
            if (not handled and not pdfs and not page_pdfs
                    and link and feed.get("keep_article", True)):
                if save_article(link, feed["name"], e.get("title", ""), pub_date=fdate): got += 1
        took(feed, got)
        print(f"  → 신규 {got}건")

def main():
    run()

if __name__ == "__main__":
    main()
