"""
ingest_email.py - 매일 오는 메일링에서 PDF 링크/첨부 자동 수집 (IMAP)
config/sources.yaml 의 email 섹션과 .env 의 GMAIL_* 값을 사용합니다.
"""
import os, email, datetime, re
from email.header import decode_header
import imaplib, requests
from common import SOURCES, folder, load_index, save_index, file_hash
from ingest_web import (download, harvest_pdfs_from_page, looks_like_pdf_link,
                        unwrap_tracking, HEADERS)

def _dec(s):
    if not s: return ""
    return "".join(
        (t.decode(enc or "utf-8", "ignore") if isinstance(t, bytes) else t)
        for t, enc in decode_header(s))


_EP_ART = re.compile(
    r"https://www\.europarl\.europa\.eu/news/([a-z]{2})/press-room/(\d{8}[A-Z]{2,4}\d+)(/[a-z0-9\-]+)?")


def europarl_article_url(subject: str, body_html: str) -> str:
    """메일이 다루는 기사 '자체'의 영어 상세 URL 을 고른다.
    유럽의회 보도메일에는 같은 기사의 20여 개 언어판 + 관련기사 + 뉴스룸 홈 링크가
    섞여 있어, 첫 매치를 쓰면 전부 공통 홈 링크가 돼 45건이 같은 source_url 로
    묶였다(2026-10-07 integrity 검출). 기사 ID 별로 묶어 ①slug↔제목 토큰 겹침
    ②다국어 발행 빈도(같은 ID 5회+ = 이 메일의 기사)로 판별하고, 확신이 없으면
    빈 문자열(EP TODAY 류 소식지는 대응 기사가 없음)."""
    toks = set(re.findall(r"[a-z0-9]{3,}", subject.lower()))
    freq, best_url = {}, {}
    for lang, aid, slug in _EP_ART.findall(body_html):
        freq[aid] = freq.get(aid, 0) + 1
        # ID 별 대표 URL: 영어판 > slug 있는 것 > 먼저 온 것
        cur = best_url.get(aid)
        rank = (lang == "en", bool(slug))
        if cur is None or rank > cur[0]:
            best_url[aid] = (rank, f"https://www.europarl.europa.eu/news/{lang}/press-room/{aid}{slug}", slug)
    pick, pick_key = "", (-1.0, 0)
    for aid, (_, url, slug) in best_url.items():
        stoks = set(re.findall(r"[a-z0-9]{3,}", (slug or "").lower()))
        score = len(stoks & toks) / max(1, len(toks))
        if (score, freq[aid]) > pick_key:
            pick_key, pick = (score, freq[aid]), url
    return pick if (pick_key[0] >= 0.25 or pick_key[1] >= 5) else ""


def _save_mail_body(body_html: str, subj: str, label: str):
    """본문형 뉴스레터(유럽의회 등)의 메일 본문 HTML 을 raw 로 저장.
    내용 해시로 재저장 차단 → process 가 md 사본을 만들어 노트화한다."""
    import hashlib
    bh = hashlib.sha256(body_html.encode("utf-8", "ignore")).hexdigest()[:16]
    idx = load_index()
    known = idx.setdefault("hashes", {})
    if bh in known and os.path.exists(known[bh]):
        return
    from common import slugify
    day = datetime.date.today()
    dd = folder("raw") / f"{day:%Y}" / f"{day:%m}"
    dd.mkdir(parents=True, exist_ok=True)
    dest = dd / f"{slugify(subj)[:80]}.html"
    n = 1
    while dest.exists():
        dest = dd / f"{slugify(subj)[:80]}_{n}.html"; n += 1
    # ★ write_bytes 필수: write_text 는 개행을 CRLF 로 바꿔 파일 해시≠본문 해시가 되고,
    #   매일 해시 색인 재구축 후 같은 메일이 무한 재저장됐다(2026-09-13 실제 60여 파일)
    dest.write_bytes(body_html.encode("utf-8", "ignore"))
    known[bh] = str(dest)
    # 원문 레퍼런스(2026-10-07): 메일이 다루는 기사의 원문 URL 을 노트의 source_url 로
    idx.setdefault("urls", {})[f"mailbody:{bh}"] = {
        "path": str(dest), "source": label, "title": subj,
        "web_url": europarl_article_url(subj, body_html),
        "at": datetime.datetime.now().isoformat(timespec="seconds"), "hash": bh}
    save_index(idx)
    print(f"  + 본문기사 저장: {subj[:46]}")

def run():
    cfg = SOURCES.get("email", {})
    if not cfg.get("enabled"):
        print("[이메일] 비활성화됨(sources.yaml email.enabled=false)"); return
    addr = os.environ.get("GMAIL_ADDRESS"); pw = os.environ.get("GMAIL_APP_PASSWORD")
    if not (addr and pw):
        print("[이메일] .env 에 GMAIL_ADDRESS/GMAIL_APP_PASSWORD 필요"); return

    server = cfg.get("imap_server", "imap.gmail.com")

    def connect():
        m = imaplib.IMAP4_SSL(server)
        m.login(addr, pw); m.select("INBOX")
        return m

    M = connect()
    since = (datetime.date.today() - datetime.timedelta(days=cfg.get("since_days", 2)))
    typ, data = M.search(None, f'(SINCE {since:%d-%b-%Y})')
    ids = data[0].split()
    print(f"[이메일] 최근 {cfg.get('since_days',2)}일 후보 메일 {len(ids)}건")

    froms = [f.lower() for f in cfg.get("from_filters", [])]
    subs  = [s for s in cfg.get("subject_contains", [])]
    idx = load_index()

    for i in ids:
        # ★ 소켓 끊김(EOF) 내성: 실패 시 1회 재접속 후 재시도, 그래도 실패면 그 메일만 건너뜀.
        #   (예전엔 fetch 예외 하나로 그날 이메일 수집 전체가 중단됐다 — 2026-08-12 실제 발생)
        try:
            typ, msg_data = M.fetch(i, "(RFC822)")
        except (imaplib.IMAP4.abort, OSError):
            print("  ! IMAP 연결 끊김 — 재접속 후 계속")
            try:
                M = connect()
                typ, msg_data = M.fetch(i, "(RFC822)")
            except Exception as e:
                print(f"  ! 메일 {i} 건너뜀: {e}")
                continue
        if typ != "OK" or not msg_data or not msg_data[0]:
            continue
        msg = email.message_from_bytes(msg_data[0][1])
        # From 표시명의 큰따옴표("kiep"<…>)는 노트 frontmatter source 에 그대로 들어가 YAML 을 깨뜨린다
        # (2026-10-21, 22건) → 따옴표 제거·공백 정리
        frm = re.sub(r'\s*<', ' <', _dec(msg.get("From")).replace('"', "")).strip().lower()
        subj = _dec(msg.get("Subject"))
        if froms and not any(f in frm for f in froms):        continue
        if subs and not any(s in subj for s in subs):         continue
        # ★ 발신자별 제목 제외(2026-10-20): 한국은행 '공보 N호'·통계·의사록 메일은 첨부째 건너뛴다(잡음률 89%)
        mex = cfg.get("mail_subject_exclude", {}) or {}
        if any(dom in frm and any(re.search(p, subj) for p in pats) for dom, pats in mex.items()):
            print(f"  – 선별 제외(발신자 규칙): {subj[:46]}")
            continue

        # 1) 첨부 PDF 저장 — ★ 내용 해시로 중복 검사.
        #    (예전 키 mail:{파일명}:{메일번호} 는 IMAP 번호가 매일 바뀌어
        #     같은 첨부가 매 실행마다 다시 저장되는 사고가 났었음)
        # ★ index 는 메일마다 새로 읽는다 — 오래된 복사본을 나중에 저장하면
        #   그 사이 download() 가 기록한 url/hash 항목이 지워져(lost update)
        #   같은 보고서가 _1 로 다시 저장되는 사고가 난다 (2026-08-15 실제 발생)
        idx = load_index()
        import hashlib
        for part in msg.walk():
            fn = _dec(part.get_filename())
            if fn and fn.lower().endswith(".pdf"):
                payload = part.get_payload(decode=True) or b""
                if not payload:
                    continue
                h = hashlib.sha256(payload).hexdigest()[:16]
                known = idx.setdefault("hashes", {})
                if h in known and os.path.exists(known[h]):
                    print(f"  = 첨부 이미 보유(해시 일치): {fn}")
                    continue
                day = datetime.date.today()
                dd = folder("raw") / f"{day:%Y}" / f"{day:%m}"; dd.mkdir(parents=True, exist_ok=True)
                dest = dd / fn
                n = 1
                while dest.exists():                      # 다른 내용·같은 이름 충돌만 회피
                    dest = dd / f"{dest.stem}_{n}{dest.suffix}"; n += 1
                dest.write_bytes(payload)
                known[h] = str(dest)
                idx.setdefault("urls", {})[f"mail:{h}"] = {
                    "path": str(dest), "source": f"email:{frm}",
                    "at": datetime.datetime.now().isoformat(timespec="seconds"),
                    "hash": h}
                print(f"  + 첨부저장: {fn}")
        save_index(idx)

        # 2) 본문 수집: HTML 본문에서 링크 추출.
        #    ★ 판정 전에 반드시 unwrap_tracking 으로 추적링크(stibee·emerics)를 푼다 —
        #      KDI 왓츠업은 모든 링크가 stibee 로 감싸져 있어 안 풀면 하나도 못 잡는다.
        try:
            from bs4 import BeautifulSoup
            body = ""
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    body += (part.get_payload(decode=True) or b"").decode("utf-8", "ignore")
            anchors = BeautifulSoup(body, "html.parser").find_all("a", href=True)
            links = []                                   # (실제URL, 링크텍스트)
            ltext = {}                                   # 실제URL → 앵커 원문(제목 힌트용, 2026-11-08)
            for a in anchors:
                href = a["href"]
                if not href.lower().startswith("http"):
                    continue
                raw_txt = re.sub(r"\s+", " ", a.get_text() or "").strip()
                real = unwrap_tracking(href)
                links.append((real, raw_txt.lower()))
                ltext.setdefault(real, raw_txt)

            # 본문형 뉴스레터(유럽의회 등)는 본문이 완결 기사 — 링크는 의제·중계 페이지라
            #   하베스트 소득이 없고 시간만 소모(2026-09-01 확인) → 본문 저장 후 링크 생략
            body_from = cfg.get("body_article_from", {}) or {}
            label = next((v for k, v in body_from.items() if k.lower() in frm), "")
            if label:
                skip_pat = cfg.get("body_article_exclude", []) or []
                # ★ 화이트리스트(2026-10-20): 유럽의회는 ITRE·INTA 등 산업 관련 위원회 보도와 본회의
                #   채택/승인 보도만 — 일정·기자회견·개회·인사·수상은 body_article_include 에 안 걸려 제외
                incl_pat = cfg.get("body_article_include", []) or []
                if any(re.search(p, subj) for p in skip_pat):
                    print(f"  – 선별 제외(예고성): {subj[:46]}")
                elif incl_pat and not any(re.search(p, subj, re.I) for p in incl_pat):
                    print(f"  – 선별 제외(비산업 의회 보도): {subj[:46]}")
                elif body:
                    _save_mail_body(body, subj, label)
                continue

            # 2a-0) eiec 경제정책정보 상세 링크(epic@kdi.re.kr 메일)는 전용 수집기로 —
            #        산업·과학기술 등 전 카테고리를 원문 PDF까지 수집 (2026-08-31 사용자 지시)
            eiec = [u for u, _ in links if "eiec.kdi.re.kr" in u and "View.do" in u]
            if eiec:
                from ingest_kdi_policy import collect_view_url, eiec_tripped
                import time as _t
                for u in dict.fromkeys(eiec):
                    if eiec_tripped():     # 서버 차단 시 잔여 링크 포기(다음 실행에 재시도)
                        break
                    try:
                        collect_view_url(u)
                        _t.sleep(0.8)
                    except Exception as ex:
                        print(f"  ! eiec 링크 처리 실패: {ex}")

            # 2a) 직접 PDF 링크 (NABO download.jsp, BOK fileSrc 등)
            direct = [u for u, txt in links if looks_like_pdf_link(u, txt)]
            # ★ 발신자별 링크 텍스트 제외 + 제목 힌트(2026-11-08): 한국은행 뉴스레터의 통계성 PDF(지역 경제동향·PMI…)는
            #   앵커 텍스트로 걸러 받지 않고, 받는 PDF 는 앵커 텍스트를 제목으로 기록(첨부 첫 줄 제목 사고 방지)
            lex = cfg.get("mail_link_exclude", {}) or {}
            for url in dict.fromkeys(direct):
                txt = ltext.get(url, "")
                if any(dom in url and any(re.search(p, txt) for p in pats) for dom, pats in lex.items()):
                    print(f"  – 선별 제외(링크 텍스트): {txt[:46]}")
                    continue
                generic = re.fullmatch(r"(?i)\s*(pdf|download|다운로드|바로가기|보기|첨부|원문|링크|click here|here)?\s*", txt)
                download(url, f"email:{frm}", title_hint=("" if generic or len(txt) < 8 else txt[:150]))

            # 2b) 2단계 수집: '보고서로 보이는' 상세 링크를 열어 그 안의 PDF까지 따라감
            #     (구독취소/SNS 링크까지 무분별하게 열지 않도록 힌트·개수 제한)
            if cfg.get("harvest_pdfs", True):
                hints = cfg.get("harvest_link_hints",
                                ["report", "publication", "gallery.es", "view.do",
                                 "pub_no=", "보고서", "발간", "원문", "전문"])
                followed = 0
                seen_pages = set()
                for u, txt in links:
                    if followed >= cfg.get("harvest_max_links", 10):
                        break
                    if u in direct or u in seen_pages:
                        continue
                    if "eiec.kdi.re.kr" in u:
                        continue           # eiec 링크는 위 2a-0 전용 수집기가 전담(이중 처리 방지)
                    if any(h.lower() in u.lower() or h.lower() in txt for h in hints):
                        seen_pages.add(u)
                        harvest_pdfs_from_page(u, f"email:{frm}", limit=5)
                        followed += 1
        except Exception as e:
            print(f"  ! 메일 본문 처리 오류(건너뜀): {e}")

    try:
        M.logout()
    except Exception:
        pass

if __name__ == "__main__":
    run()
