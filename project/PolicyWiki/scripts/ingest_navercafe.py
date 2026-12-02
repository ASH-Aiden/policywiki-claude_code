"""
ingest_navercafe.py - 네이버 카페 수집 (회원 전용 카페, 쿠키 세션 방식)

★ 로그인 방식: 아이디/비밀번호가 아니라 **브라우저 로그인 쿠키**를 사용한다.
  (네이버는 스크립트의 ID/PW 로그인을 봇 감지로 차단하며, 비밀번호를 파일에
   저장하는 것 자체가 위험하다. 쿠키는 세션 한정이라 유출 피해도 제한적.)

설정:
  1) .env 에 두 줄 추가 (브라우저 F12 → Application → Cookies → naver.com):
       NAVER_NID_AUT=<NID_AUT 값>
       NAVER_NID_SES=<NID_SES 값>
  2) config/sources.yaml 의 naver_cafe 섹션에 카페 주소 기입, enabled: true
  쿠키가 만료되면(수 주~수 개월) 로그에 '쿠키 만료' 경고가 남는다 — 브라우저에서
  다시 로그인 후 새 쿠키 값으로 교체하면 된다.

동작: 최근 글 목록 → 신규 글만 본문을 10_Raw 에 .html 로 저장(제목은 index 에 기록,
  process.py 가 노트 생성) + 첨부 PDF 다운로드. 모두 내용 해시로 중복 차단.
"""
import os, re, json, datetime, pathlib, hashlib
import requests
from common import SOURCES, folder, load_index, save_index, slugify
from ingest_web import _filename_from

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _session():
    aut = os.environ.get("NAVER_NID_AUT")
    ses = os.environ.get("NAVER_NID_SES")
    if not (aut and ses):
        return None
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    s.cookies.set("NID_AUT", aut, domain=".naver.com")
    s.cookies.set("NID_SES", ses, domain=".naver.com")
    return s


_NEWS = re.compile(r"(news\.naver\.com|n\.news\.naver|naver\.me|v\.daum\.net|news\.daum|"
                   r"hankyung|mk\.co\.kr|yna\.co\.kr|chosun\.com|joongang|donga\.com|hani\.co\.kr|"
                   r"etnews|zdnet|newsis|edaily|mt\.co\.kr|sedaily|fnnews|ajunews|news1\.kr|"
                   r"biz\.heraldcorp|kmib|segye|khan\.co\.kr|dt\.co\.kr|inews24|aitimes)", re.I)


def is_clipping(subject: str, html: str) -> bool:
    """'뉴스클리핑' 글 판정: 첨부 없이 기사 링크를 모아놓은 글.
    (제목이 기사 헤드라인 여러 개를 이어붙인 꼴이거나 본문에 언론사 링크가 2개 이상)
    이런 글은 정책 위키의 '문서'가 아니라 잡음이라 기본적으로 수집하지 않는다 (2026-08-23 사용자 지적)."""
    if len(_NEWS.findall(html or "")) >= 2:
        return True
    s = subject or ""
    return ("…" in s and len(s) > 45) or s.count("'") >= 4 or s.count("‘") >= 2


def _clean_attach_stem(stem: str) -> str:
    """첨부 파일명 정리: '260820_국민_창업_열기...' → '국민 창업 열기...'"""
    stem = re.sub(r"^\d{6,8}[_\-\s]+", "", stem)
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()


def _save_bytes(content: bytes, name: str, source: str, url: str, title: str, idx) -> bool:
    """내용 해시 중복 검사 후 10_Raw 에 저장. 저장했으면 True.
    이미 같은 내용을 보유한 경우에도 url 키는 등록해 다음 실행부터 재조회를 건너뛴다."""
    h = hashlib.sha256(content).hexdigest()[:16]
    known = idx.setdefault("hashes", {})
    if h in known and pathlib.Path(known[h]).exists():
        idx.setdefault("urls", {}).setdefault(url, {
            "path": known[h], "source": source, "title": title,
            "at": datetime.datetime.now().isoformat(timespec="seconds"), "hash": h})
        save_index(idx)
        return False
    day = datetime.date.today()
    dd = folder("raw") / f"{day:%Y}" / f"{day:%m}"
    dd.mkdir(parents=True, exist_ok=True)
    dest = dd / name
    n = 1
    while dest.exists():
        dest = dd / f"{dest.stem}_{n}{dest.suffix}"; n += 1
    dest.write_bytes(content)
    known[h] = str(dest)
    idx.setdefault("urls", {})[url] = {
        "path": str(dest), "source": source, "title": title,
        "at": datetime.datetime.now().isoformat(timespec="seconds"), "hash": h}
    save_index(idx)
    print(f"  + 저장: {dest.name}")
    return True


def run():
    cfg = SOURCES.get("naver_cafe", {}) or {}
    if not cfg.get("enabled"):
        print("[네이버카페] 비활성화(sources.yaml naver_cafe.enabled=false)")
        return
    s = _session()
    if not s:
        print("[네이버카페] .env 에 NAVER_NID_AUT / NAVER_NID_SES 필요 — 건너뜀")
        return
    cafe_url = (cfg.get("cafe_url") or "").rstrip("/")
    if not cafe_url:
        print("[네이버카페] sources.yaml 에 cafe_url 필요")
        return

    # 카페 메인에서 clubid 추출 (쿠키가 만료되면 로그인 페이지로 넘어가 실패)
    try:
        r = s.get(cafe_url, timeout=60)
    except Exception as e:
        print(f"[네이버카페] 접속 실패: {e}")
        return
    m = (re.search(r'g_sClubId\s*=\s*"(\d+)"', r.text)
         or re.search(r'"cafeId"\s*:\s*"?(\d+)', r.text)
         or re.search(r"clubid=(\d+)", r.text))
    if not m or "nid.naver.com" in r.url:
        print("[네이버카페] ! clubid 확인 실패 — 쿠키 만료이거나 주소 오류. "
              "브라우저에서 재로그인 후 .env 쿠키를 갱신하세요.")
        return
    clubid = m.group(1)
    source = cfg.get("name", "네이버카페")
    # ★ 제목 유사 사전 차단(2026-09-13 사용자 지시): 카페 글은 부처·기관 자료의 재공유가
    #   많아, 저장 전에 기존 노트와 제목을 대조해 어느 쪽이 먼저 왔든 한 건만 남긴다.
    from process import similar_existing
    per_page = int(cfg.get("max_new_per_run", 10))
    menus = cfg.get("menus") or [None]
    idx = load_index()
    got = 0

    for menu in menus:
        api = (f"https://apis.naver.com/cafe-web/cafe2/ArticleListV2.json"
               f"?search.clubid={clubid}&search.queryType=lastArticle"
               f"&search.page=1&search.perPage={per_page}")
        if menu:
            api += f"&search.menuid={menu}"
        try:
            jr = s.get(api, timeout=60, headers={"Referer": cafe_url})
            data = jr.json()
        except Exception as e:
            print(f"  ! 목록 조회 실패(menu={menu}): {e}")
            continue
        arts = (data.get("message", {}).get("result", {}) or {}).get("articleList", [])
        if not arts:
            print(f"  (menu={menu or '전체'}) 글 없음 또는 응답 형식 변경 — 응답 키: {list(data)[:5]}")
            continue

        for a in arts:
            aid = a.get("articleId") or a.get("articleid")
            subject = (a.get("subject") or f"글{aid}").strip()
            perma = f"{cafe_url}/{aid}"
            if perma in idx.get("urls", {}):
                continue
            # 본문 조회 (JSON API)
            art_api = (f"https://apis.naver.com/cafe-web/cafe-articleapi/v2.1/cafes/"
                       f"{clubid}/articles/{aid}?useCafeId=true&requestFrom=A")
            try:
                ar = s.get(art_api, timeout=60, headers={"Referer": perma})
                aj = ar.json()
            except Exception as e:
                print(f"  ! 글 조회 실패({aid}): {e}")
                continue
            result = aj.get("result", aj.get("message", {}).get("result", {})) or {}
            article = result.get("article", result) or {}
            html = article.get("contentHtml") or article.get("content") or ""

            # 1) 첨부파일(PDF) 먼저 — 첨부가 있는 글은 첨부가 '문서'이고 글 본문은 껍데기
            attaches = (result.get("attaches") or article.get("attaches") or [])
            pdf_saved = 0
            for att in attaches:
                aurl = att.get("url") or att.get("downloadUrl") or ""
                aname = att.get("name") or att.get("fileName") or "attach.pdf"
                if not aurl or not aname.lower().endswith(".pdf"):
                    continue
                stem0 = _clean_attach_stem(re.sub(r"\.pdf$", "", aname, flags=re.I))
                dupof = similar_existing(stem0) if len(stem0) >= 6 else None
                if dupof:
                    idx.setdefault("urls", {})[f"{perma}#att:{stem0}"] = {
                        "path": "", "source": source, "title": stem0,
                        "skip": "dup_title", "of": dupof,
                        "at": datetime.datetime.now().isoformat(timespec="seconds")}
                    save_index(idx)
                    print(f"  = 제목 유사 중복(첨부) — 스킵: {stem0[:44]}")
                    pdf_saved += 1          # 첨부 있는 글로 취급 → 본문도 저장 안 함
                    continue
                try:
                    fr = s.get(aurl, timeout=120, headers={"Referer": perma})
                    fr.raise_for_status()
                except Exception as e:
                    print(f"  ! 첨부 다운로드 실패({aname}): {e}")
                    continue
                # API 의 name 은 표시용 말줄임("…")일 수 있음 → 응답 헤더의 실제 파일명 우선
                real = _filename_from(fr, aurl)
                if real and real.lower().endswith(".pdf") and "…" not in real and "..." not in real:
                    aname = real
                stem = _clean_attach_stem(re.sub(r"\.pdf$", "", aname, flags=re.I))
                dupof = similar_existing(stem) if stem != stem0 and len(stem) >= 6 else None
                if dupof:                   # 실제 파일명 기준 재확인
                    idx.setdefault("urls", {})[f"{perma}#att:{stem}"] = {
                        "path": "", "source": source, "title": stem,
                        "skip": "dup_title", "of": dupof,
                        "at": datetime.datetime.now().isoformat(timespec="seconds")}
                    save_index(idx)
                    print(f"  = 제목 유사 중복(첨부) — 스킵: {stem[:44]}")
                    pdf_saved += 1
                    continue
                if _save_bytes(fr.content, slugify(stem) + ".pdf",
                               source, f"{perma}#att:{stem}", stem, idx):
                    got += 1
                pdf_saved += 1

            # 2) 글 본문: 첨부가 있으면 본문은 저장하지 않음(중복 노트 방지),
            #    첨부 없는 '뉴스클리핑' 글은 기본 제외 — 글 url 은 등록해 재조회를 막는다
            reason = None
            if pdf_saved:
                reason = "attach_only"
            elif not html:
                reason = "empty"
            elif is_clipping(subject, html) and not cfg.get("collect_clippings", False):
                reason = "clipping"
            elif similar_existing(subject):
                reason = "dup_title"        # 타 출처(부처·KDI 등)로 이미 수집된 자료의 재공유 글
            if reason:
                idx.setdefault("urls", {})[perma] = {
                    "path": "", "source": source, "title": subject, "skip": reason,
                    "at": datetime.datetime.now().isoformat(timespec="seconds")}
                save_index(idx)
                if reason == "clipping":
                    print(f"  - 클리핑 제외: {subject[:50]}")
                elif reason == "dup_title":
                    print(f"  = 제목 유사 중복(글) — 스킵: {subject[:46]}")
                continue
            page = (f"<html><head><title>{subject}</title></head><body>"
                    f"{html}\n<p>원문: <a href='{perma}'>{perma}</a></p></body></html>")
            if _save_bytes(page.encode("utf-8"), f"{slugify(subject)}.html",
                           source, perma, subject, idx):
                got += 1
    print(f"[네이버카페] 신규 {got}건")


if __name__ == "__main__":
    run()
