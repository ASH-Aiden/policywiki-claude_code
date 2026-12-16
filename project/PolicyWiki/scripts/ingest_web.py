"""
ingest_web.py - 웹 수집
사용법:
  python scripts/ingest_web.py                 # sources.yaml 의 사이트 자동 크롤링
  python scripts/ingest_web.py <PDF직접URL>    # 링크 하나만 즉시 수집(반자동)
raw 폴더에 신규 PDF만 내려받고, 이미 받은 것은 색인으로 건너뜁니다(토큰/트래픽 절감).
"""
import sys, re, json, html as _html, datetime, calendar, pathlib, urllib.parse
import time as _time
import requests
from bs4 import BeautifulSoup
from common import folder, load_index, save_index, file_hash, SOURCES, SETTINGS

# 실제 브라우저 UA — 'bot' 표기 UA 는 RAND·OECD·WEF 등에서 403 (2026-08-31 확인)
HEADERS = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/127.0.0.0 Safari/537.36"),
           "Accept-Language": "ko,en;q=0.8,ja;q=0.6,zh;q=0.5"}

# ★ 봇차단 우회(2026-11-03 사용자 지시 — 수집 범위 확대): requests 가 403/429/412/503·연결 리셋을
#   받으면 curl_cffi 로 실제 Chrome/Safari 의 TLS 지문을 흉내내 재시도한다(RAND·WEF·OECD·Brookings·
#   McKinsey 는 UA 만으로는 차단). settings.yaml `impersonate_hosts` 에 등록된 호스트는 처음부터
#   지문 모드로 간다(McKinsey 는 chrome 지문은 막고 safari 는 통과 — 호스트별 프로필). 토큰 0.
try:
    from curl_cffi import requests as _creq
except Exception:                      # 미설치 환경에서도 기존 수집은 그대로 돌아가야 한다
    _creq = None

_IMP_HOSTS = {str(k).lower(): (v or "chrome") for k, v in
              (SETTINGS.get("impersonate_hosts") or {}).items()}
_BLOCKED = {403, 429, 412, 503}


def _imp_profile(url: str):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    for h, prof in _IMP_HOSTS.items():
        if host == h or host.endswith("." + h):
            return prof
    return None


# 브라우저라고 적어 보내면 응답을 멈추고, 프로그램 그대로 알리면 바로 여는 곳(캐나다 정부, 2026-12-16) — settings.yaml `plain_hosts`
_PLAIN = [str(h).lower() for h in (SETTINGS.get("plain_hosts") or [])]


def ua(url: str):
    """그 주소에 보낼 머리말(plain_hosts 면 requests 기본값 그대로)"""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return None if any(host == h or host.endswith("." + h) for h in _PLAIN) else HEADERS


# ★ 묶음(sources.yaml 의 group, 2026-12-16): 한꺼번에 더한 수집처가 그날 유입을 불리지 않게 실행 1회의 합계를 group_max 로 막는다.
#   이 묶음의 누리집이 접근을 막으면(403 등) 지문을 바꿔 다시 들어가지 않고 물러난다.
_GROUP: dict = {}
_STAY_OUT = {(urllib.parse.urlparse(str(u)).hostname or "").lower()
             for x in (SOURCES.get("web_sources") or []) + (SOURCES.get("rss_sources") or []) if x.get("group")
             for u in [x.get("list_url"), x.get("feed_url")] + list(x.get("list_urls") or []) if u}


def room(site: dict, default: int = 3) -> int:
    """이 수집처가 이번 실행에서 더 받을 수 있는 건수"""
    n, g = int(site.get("max_new_per_run", default)), site.get("group")
    cap = (SOURCES.get("group_max") or {}).get(g) if g else None
    return n if cap is None else min(n, max(0, int(cap) - _GROUP.get(g, 0)))


def took(site: dict, n: int):
    if site.get("group"):
        _GROUP[site["group"]] = _GROUP.get(site["group"], 0) + n


def rotate(sites: list) -> list:
    """묶음에 든 수집처는 날마다 다른 곳부터 본다 — 묶음 상한에 걸려도 늘 같은 곳만 앞서지 않게. 나머지 수집처의 자리는 그대로다."""
    g = [x for x in sites if x.get("group")]
    k = datetime.date.today().toordinal() * 5 % len(g) if g else 0
    it = iter(g[k:] + g[:k])
    return [next(it) if x.get("group") else x for x in sites]


def _as_timeout(t):
    return max(t) if isinstance(t, (tuple, list)) else t


def http_get(url: str, headers=None, timeout=60, impersonate=None, method="get", **kw):
    """GET/POST/HEAD — 기본은 requests. 봇차단 응답(403/429/412/503)·연결 오류면 curl_cffi 지문 모드
    (chrome→safari 순)로 재시도하고, impersonate=프로필명이면 처음부터 지문 모드.
    반환은 requests.Response 또는 curl_cffi Response(둘 다 status_code/content/headers/raise_for_status)."""
    if headers is None and ua(url) is None:
        return getattr(requests, method)(url, timeout=timeout, **kw)
    headers = headers or HEADERS
    prof = impersonate or _imp_profile(url)
    last = None
    if not prof:
        try:
            r = getattr(requests, method)(url, headers=headers, timeout=timeout, **kw)
            if r.status_code not in _BLOCKED:
                return r
            last = r
        except (requests.exceptions.SSLError, requests.exceptions.ConnectionError) as e:
            last = e
    if _creq is None or (not prof and (urllib.parse.urlparse(url).hostname or "").lower() in _STAY_OUT):
        if isinstance(last, Exception):
            raise last
        return last
    kw.pop("stream", None)
    # Impersonation mode drops our own User-Agent: curl_cffi sets a UA that matches the TLS profile,
    # and a Chrome UA on a Safari fingerprint is rejected (McKinsey 403, measured 2026-11-04).
    hdr = {k: v for k, v in (headers or {}).items() if k.lower() != "user-agent"}
    chain = ([prof] if prof else []) + [x for x in ("chrome", "safari") if x != prof]
    for px in chain:
        try:
            r = getattr(_creq, method)(url, headers=hdr, timeout=_as_timeout(timeout),
                                       impersonate=px, **kw)
            if r.status_code not in _BLOCKED:
                return r
            last = r
        except Exception as e:
            last = e
    if isinstance(last, Exception):
        raise last
    return last


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug",
                                        "sep", "oct", "nov", "dec"], 1)}


def page_date(html_text: str) -> str:
    """상세 페이지의 발행일(ISO). meta(article:published_time·date·citation_publication_date)·JSON-LD
    datePublished·<time datetime>·'Published Sep 16, 2026' 순으로 찾고 없으면 ''(→ 날짜 필터 통과).
    목록 소스의 skip_older_days(옛 보고서 백필 방지)와 노트 발행일에 쓴다(2026-11-03)."""
    head = html_text[:300000]
    pats = [r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)',
            r'"datePublished"\s*:\s*"([^"]+)"',
            r'name=["\'](?:date|DC\.date|dcterms\.date|citation_publication_date|publication_date|pubdate|publishdate|sailthru\.date)["\'][^>]*content=["\']([^"\']+)',
            r'<time[^>]*datetime=["\']([^"\']+)',
            r'(?:Published|Posted|Released)[:\s]+([A-Z][a-z]{2,8}\.? \d{1,2}, \d{4})']
    for pat in pats:
        for m in re.finditer(pat, head):
            v = m.group(1).strip()
            mm = re.match(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", v)
            if mm:
                y, mo, d = (int(x) for x in mm.groups())
            else:
                mm = re.match(r"([A-Za-z]{3,9})\.? (\d{1,2}), (\d{4})", v)
                if not mm:
                    continue
                mo = _MONTHS.get(mm.group(1)[:3].lower())
                d, y = int(mm.group(2)), int(mm.group(3))
                if not mo:
                    continue
            try:
                dt = datetime.date(y, mo, d)
            except ValueError:
                continue
            if dt > datetime.date.today() + datetime.timedelta(days=2) or y < 2000:
                continue
            return dt.isoformat()
    return ""


def _older(iso: str, days) -> bool:
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(iso[:10])).days > int(days)
    except Exception:
        return False


def url_date(u: str, pattern) -> str:
    """URL 속 날짜(YYYYMMDD 또는 YYYY-MM-DD)를 ISO 로. 없으면 ''."""
    if not pattern:
        return ""
    m = re.search(pattern, u)
    if not m:
        return ""
    ds = re.sub(r"\D", "", m.group(1))
    if len(ds) != 8:
        return ""
    try:
        return datetime.date(int(ds[:4]), int(ds[4:6]), int(ds[6:])).isoformat()
    except ValueError:
        return ""


def title_month_date(title: str) -> str:
    """제목의 월호 표기('海外情報 2018年7月号')에서 발행 연·월을 읽어 그 달 말일(ISO)로. 없으면 ''.
    주소에 날짜가 없는 월간지 항목의 구판 판정용 보조 날짜(2026-11-22 — JSIM 옛 월호 주소는 …-p08.pdf).
    말일로 잡는 까닭: 월호는 그 달 하순에 나오므로 1일로 잡으면 최신 호가 skip_older_days 에 걸릴 수 있다.
    노트 발행일로는 쓰지 않는다(일자가 추정값)."""
    m = re.search(r"(?<!\d)(\d{4})\s*年\s*(\d{1,2})\s*月\s*号", title or "")
    if not m:
        return ""
    y, mo = int(m.group(1)), int(m.group(2))
    if not (1990 <= y <= datetime.date.today().year + 1 and 1 <= mo <= 12):
        return ""
    return datetime.date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()

# 링크가 '보고서 PDF 다운로드'로 보이는지 판정 (NABO download.jsp 처럼 .pdf 로 안 끝나는 경우 포함)
DOWNLOAD_HINTS = ["download.jsp", "boarddownload", "filedown", "/download", "getfile",
                  "fileview", "gallerydownload"]  # KIEP(galleryDownload) 대응.
# 주: BOK 의 /fileSrc/ PDF 링크는 URL 이 .pdf 로 끝나 아래 endswith 로 이미 잡히므로
#     'filesrc' 힌트는 넣지 않는다(넣으면 같은 페이지의 .hwp 첨부까지 긁어옴).
def looks_like_pdf_link(href: str, text: str = "") -> bool:
    h = href.lower().split("?")[0]
    if h.endswith(".pdf"):
        return True
    hl, tl = href.lower(), (text or "").lower()
    # 첨부번호(atch_no)가 있는 다운로드 URL 은 파일 확정 (KDI 는 링크 텍스트가
    # 논문 제목이라 아래 텍스트 조건으로는 안 걸린다 — 2026-08-15 보강.
    # PDF 가 아닌 첨부(HWP 등)가 섞여도 extract_pdf 의 매직바이트 가드가 걸러냄)
    if "/download" in hl and "atch_no=" in hl:
        return True
    if any(k in hl for k in DOWNLOAD_HINTS) and ("pdf" in tl or "보고서" in tl or "다운로드" in tl):
        return True
    return False

def _filename_from(resp, url: str) -> str:
    # Content-Disposition 우선 → URL 경로 → 기본값
    cd = resp.headers.get("Content-Disposition", "")
    # 1) RFC 5987: filename*=UTF-8''<percent-encoded>
    m = re.search(r"filename\*\s*=\s*(?:UTF-8'')?([^;\r\n]+)", cd, re.I)
    if m:
        return urllib.parse.unquote(m.group(1).strip().strip('"'))
    # 2) 일반 filename="...": requests 는 헤더를 latin-1 로 디코딩하므로,
    #    한글 기관(KIEP 등)이 보낸 raw UTF-8 파일명은 mojibake 가 된다 → 재디코딩으로 복구.
    m = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', cd, re.I)
    if m:
        name = m.group(1).strip()
        try:
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        # 일부 기관(KIET 등)은 filename= 값 자체를 percent-encoding 해서 보냄
        if re.search(r"%[0-9A-Fa-f]{2}", name):
            name = urllib.parse.unquote(name)
        return name
    name = pathlib.Path(urllib.parse.urlparse(url).path).name
    return name or "report.pdf"

def download(url: str, source_name: str = "manual", title_hint: str = "") -> pathlib.Path | None:
    """title_hint(2026-11-08): 메일 앵커 텍스트 등 호출자가 아는 제목 — urls 색인에 title 로 기록돼 process 가 노트 제목으로 쓴다
    (PDF 첫 줄이 제목이 되던 한국은행 메일 첨부 "2026.11.3(화)" 사고 방지)."""
    # ★ 색인 키 정규화: BOK file-cdn 은 매일 바뀌는 서명 토큰이 쿼리에 붙어
    #   같은 파일이 매일 '새 URL'로 등록·재다운로드되던 것을 경로 기준으로 고정
    key = (url.split("?", 1)[0]
           if "file-cdn.bok.or.kr" in urllib.parse.urlparse(url).netloc else url)
    idx = load_index()
    if key in idx.get("urls", {}):
        print(f"  = 이미 수집됨: {key}")
        return None
    # 반복 실패 URL 은 3회까지만 시도하고 포기(매일 대용량 재시도로 시간 낭비 방지).
    # 포기 목록은 99_Logs/manual_fetch_needed.txt 에 남겨 사용자가 브라우저로 수동 수집.
    fail = idx.get("failed", {}).get(key, {})
    if fail.get("count", 0) >= 3:
        return None

    def record_fail(reason: str):
        f = idx.setdefault("failed", {}).setdefault(key, {"count": 0})
        f["count"] += 1
        f["at"] = datetime.datetime.now().isoformat(timespec="seconds")
        f["reason"] = reason[:200]
        save_index(idx)
        if f["count"] >= 3:
            note = folder("logs") / "manual_fetch_needed.txt"
            with open(note, "a", encoding="utf-8") as fh:
                fh.write(f"{f['at']}\t{source_name}\t{url}\t{reason[:120]}\n")
            print(f"  ! 3회 실패 — 자동 수집 포기, 수동 수집 목록에 기록: {url[:80]}")
    # 대용량 파일 전송을 ~12MB 쯤에서 일방적으로 끊는 서버(KIET) 대비:
    # 일반 요청 1회 → 실패 시 Range 이어받기(스트리밍·무압축)로 최대 8조각까지 이어붙인다.
    # (KIET 20MB+ 보고서가 IncompleteRead 로 매일 실패하던 문제 — 2026-08-15 보강)
    # ★ 벽시계 상한 10분: 바이트를 찔끔찔끔 흘리는 서버(KIEP)는 read timeout 에
    #   안 걸려 45분+ 매달렸다(2026-08-31 실제 발생 — 새벽 작업 위협).
    #   requests 의 timeout 은 '읽기 1회당'이라 총시간을 못 막으므로
    #   첫 시도부터 스트리밍 + 마감시각 검사로 받는다.
    import time as _time
    deadline = _time.time() + 600
    r = None
    try:
        prof = _imp_profile(url)
        if prof:                       # 지문 모드 호스트(RAND·OECD·McKinsey…)는 통째로 받는다(총 시간 상한)
            rr = http_get(url, timeout=(30, 600), impersonate=prof)
            rr.raise_for_status()
            r = type("R", (), {"content": rr.content, "headers": dict(rr.headers)})()
        else:
            buf = b""
            with requests.get(url, headers=ua(url), timeout=(30, 120), stream=True) as r0:
                r0.raise_for_status()
                hdr0 = dict(r0.headers)
                for chunk in r0.iter_content(1 << 16):
                    buf += chunk
                    if _time.time() > deadline:
                        raise TimeoutError("저속 드립 — 10분 초과")
            r = type("R", (), {"content": buf, "headers": hdr0})()
    except Exception as e0:
        # ★ 봇차단(403/429/연결 리셋)이면 Chrome 지문으로 1회 더 받아 본다(2026-11-03)
        code = getattr(getattr(e0, "response", None), "status_code", 0)
        if _creq is not None and (code in _BLOCKED or isinstance(
                e0, (requests.exceptions.SSLError, requests.exceptions.ConnectionError))):
            try:
                rr = http_get(url, timeout=(30, 600), impersonate="chrome")
                rr.raise_for_status()
                r = type("R", (), {"content": rr.content, "headers": dict(rr.headers)})()
            except Exception:
                r = None
    if r is None:
        content = b""
        expected = None
        headers_last = {}
        for piece in range(8):
            if _time.time() > deadline:
                print(f"  ! 다운로드 시간 초과(10분) {url[:70]}")
                record_fail("시간 초과(10분)")
                return None
            h = dict(HEADERS); h["Accept-Encoding"] = "identity"
            if content:
                h["Range"] = f"bytes={len(content)}-"
            try:
                with requests.get(url, headers=h, timeout=(30, 300), stream=True) as sr:
                    sr.raise_for_status()
                    headers_last = dict(sr.headers)
                    if content and sr.status_code != 206:
                        content = b""          # Range 미지원 → 처음부터 다시
                    if expected is None and sr.headers.get("Content-Length"):
                        expected = len(content) + int(sr.headers["Content-Length"])
                    for chunk in sr.iter_content(1 << 16):
                        content += chunk
                        if _time.time() > deadline:
                            break          # 저속 드립 차단 — 바깥 루프의 상한 검사가 마무리
                if expected is None or len(content) >= expected:
                    break                      # 완주
            except Exception as e:
                if piece == 7:
                    print(f"  ! 다운로드 실패 {url}: {e}")
                    record_fail(str(e))
                    return None
                continue                       # 받은 만큼 유지하고 이어받기
        if not content or (expected and len(content) < expected):
            print(f"  ! 다운로드 실패(불완전 수신) {url}")
            record_fail("불완전 수신")
            return None
        r = type("R", (), {"content": content, "headers": headers_last})()
    if not getattr(r, "content", b""):
        print(f"  ! 빈 응답(0바이트) — 저장 안 함: {url[:70]}")
        record_fail("빈 응답(0바이트)")       # METI 등 봇차단성 빈 200 대응(2026-09-13)
        return None
    # ★ pdf.js 뷰어 래퍼 해제(2026-09-14): .pdf 로 끝나는 URL 이 실은 뷰어 HTML 인 경우
    #   (NAFI /pdf/viewer.do 등 공공기관 공통 패턴) 내부의 실제 스트림 URL 을 1단계 추적
    if (r.content[:5] != b"%PDF-" and len(r.content) < 1 << 20
            and b"\x00" not in r.content[:512]):     # 텍스트성 응답(HWP 등 바이너리는 통과)
        mm = (re.search(rb"""viewer\.html\?file=([^"'&\s]+)""", r.content)
              or re.search(rb"""["']((?:https?://|/)[^"'\s]{3,200}?[Ss]treaming[^"'\s]{0,160})["']""",
                           r.content))
        if mm:
            nested = urllib.parse.unquote(mm.group(1).decode("ascii", "ignore"))
            nested = urllib.parse.urljoin(url, nested.replace("&amp;", "&"))
            try:
                nr = requests.get(nested, headers=HEADERS, timeout=120)
                nr.raise_for_status()
                if nr.content[:5] == b"%PDF-":
                    r = type("R", (), {"content": nr.content, "headers": dict(nr.headers)})()
                    dn = re.search(r"downname=([^&\s]+)", url + "&" + nested)
                    if dn:                       # 파일명이 'viewer.do'가 되는 것 방지
                        r._name_hint = urllib.parse.unquote(dn.group(1))
                    print(f"  · 뷰어 래퍼 해제 → 실제 PDF 확보")
            except Exception:
                pass
        if getattr(r, "content", b"")[:5] != b"%PDF-":
            print(f"  ! PDF 아님(뷰어/HTML) — 저장 안 함: {url[:70]}")
            record_fail("PDF 아님(뷰어 HTML)")
            return None
    idx.get("failed", {}).pop(key, None)       # 성공 시 실패 이력 삭제
    # ★ 내용 해시 중복 검사: 뉴스레터 추적링크 등 '다른 URL, 같은 PDF'가 매일 들어와도
    #   한 번만 저장한다. (URL 키만으로는 같은 보고서가 _1_2_3… 으로 쌓이는 사고가 났었음)
    import hashlib
    content_hash = hashlib.sha256(r.content).hexdigest()[:16]
    known = idx.setdefault("hashes", {})
    if content_hash in known and pathlib.Path(known[content_hash]).exists():
        idx.setdefault("urls", {})[key] = {
            "path": known[content_hash], "source": source_name,
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
            "hash": content_hash, "dup_of": content_hash, **({"title": title_hint} if title_hint else {}),
        }
        save_index(idx)
        print(f"  = 동일 내용 이미 보유(해시 일치): {pathlib.Path(known[content_hash]).name}")
        return None
    day = datetime.date.today()
    dest_dir = folder("raw") / f"{day:%Y}" / f"{day:%m}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = getattr(r, "_name_hint", "") or _filename_from(r, url)
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    # ★ 파일명 무해화: ':' 는 NTFS 대체 스트림이 되어 본체가 0바이트로 저장된다
    #   (2026-08-31 '…총괄보고서 V: 2035…' 실제 발생). 위키링크 금지문자도 함께 제거.
    from common import slugify
    name = (slugify(name[:-4]) or "report") + ".pdf"
    dest = dest_dir / name
    n = 1
    while dest.exists():
        dest = dest_dir / f"{dest.stem}_{n}.pdf"; n += 1
    dest.write_bytes(r.content)
    known[content_hash] = str(dest)
    idx.setdefault("urls", {})[key] = {
        "path": str(dest), "source": source_name,
        "at": datetime.datetime.now().isoformat(timespec="seconds"),
        "hash": content_hash,
        **({"title": title_hint} if title_hint else {}),
    }
    save_index(idx)
    print(f"  + 저장: {dest.name}  (출처: {source_name})")
    return dest

def unwrap_tracking(url: str) -> str:
    """뉴스레터 클릭추적 링크에서 실제 목적지 URL 추출.
    1) 쿼리 파라미터 방식(...&URL=<encoded>) — KIEP(mail.emerics.org) 등
    2) base64 경로 방식 — KDI 왓츠업(stibee): event.stibee.com/v2/click/{id}/{base64url(실URL)}
       (이걸 안 풀면 링크가 전부 stibee 주소로 보여 '보고서 링크' 판정이 불가능해
        KDI 수집이 통째로 누락된다 — 2026-08-15 실제 발생)"""
    q = urllib.parse.urlparse(url).query
    params = urllib.parse.parse_qs(q)
    for key in ("URL", "url", "link", "u"):
        if key in params and params[key][0].lower().startswith("http"):
            return urllib.parse.unquote(params[key][0])
    host = urllib.parse.urlparse(url).netloc.lower()
    if "stibee.com" in host:
        import base64
        for seg in reversed(urllib.parse.urlparse(url).path.split("/")):
            if len(seg) > 20:
                try:
                    pad = seg + "=" * (-len(seg) % 4)
                    real = base64.urlsafe_b64decode(pad).decode("utf-8", "ignore")
                    if real.lower().startswith("http"):
                        return real
                except Exception:
                    pass
    return url

def decode_html(content: bytes, content_type: str = "") -> str:
    """HTML 바이트를 올바른 문자셋으로 디코딩(2026-09-14).
    헤더에 charset 이 없으면(일본 IPA 등) requests 가 ISO-8859-1 로 잘못 디코딩해
    모지바케가 그대로 저장·노트화됐다 → 헤더 → <meta charset> → 자동감지 순."""
    m = re.search(r"charset=([\w\-]+)", content_type or "", re.I)
    enc = m.group(1) if m else None
    if not enc:
        mm = re.search(rb'charset=["\']?([\w\-]+)', content[:4096], re.I)
        enc = mm.group(1).decode("ascii", "ignore") if mm else None
    if not enc:
        try:
            from charset_normalizer import from_bytes
            best = from_bytes(content[:65536]).best()
            enc = best.encoding if best else "utf-8"
        except Exception:
            enc = "utf-8"
    try:
        return content.decode(enc, "ignore")
    except LookupError:
        return content.decode("utf-8", "ignore")


def smart_text(r) -> str:
    """requests 응답의 본문을 문자셋 오인 없이 텍스트로."""
    return decode_html(r.content, r.headers.get("Content-Type", ""))


def fetch_text(url: str, total: int = 180) -> str:
    """페이지 GET — 전체 수신 시간 상한(기본 3분). requests 의 timeout 은 읽기 1회당이라
    바이트를 찔끔찔끔 흘리는 서버(KIEP)는 못 막는다(2026-08-31 실제 20분+ 정지)."""
    import time as _time
    prof = _imp_profile(url)
    if prof:                                   # 지문 모드 호스트는 curl_cffi 로(총 시간 상한)
        r = http_get(url, timeout=(30, total), impersonate=prof)
        r.raise_for_status()
        return decode_html(r.content, r.headers.get("Content-Type", ""))
    deadline = _time.time() + total
    buf = b""
    try:
        with requests.get(url, headers=ua(url), timeout=(30, 60), stream=True) as r:
            r.raise_for_status()
            ct = r.headers.get("Content-Type", "")
            for chunk in r.iter_content(1 << 15):
                buf += chunk
                if _time.time() > deadline:
                    raise TimeoutError(f"페이지 수신 {total}s 초과")
    except (requests.exceptions.HTTPError, requests.exceptions.SSLError,
            requests.exceptions.ConnectionError) as e:
        code = getattr(getattr(e, "response", None), "status_code", 0)
        if _creq is None or (code and code not in _BLOCKED):
            raise
        r = http_get(url, timeout=(30, total), impersonate="chrome")   # 봇차단 → 지문 모드 재시도
        r.raise_for_status()
        return decode_html(r.content, r.headers.get("Content-Type", ""))
    return decode_html(buf, ct)


def page_pdf_links(page_url: str, html_text: str = None) -> list:
    """상세 페이지에서 보고서 PDF 후보 URL 목록을 추출(다운로드는 안 함).
    앵커·JS(onclick 의 download?atch_no=)·본문 내 .pdf 문자열을 모두 긁는다.
    html_text 를 주면 다시 받지 않는다(목록 크롤이 이미 받은 상세 페이지 재사용)."""
    page_url = unwrap_tracking(page_url)
    if html_text is not None:
        text = html_text
    else:
        try:
            text = fetch_text(page_url)
        except Exception as e:
            print(f"  ! 상세 페이지 접근 실패 {page_url}: {e}"); return []
    r = type("R", (), {"text": text})()
    soup = BeautifulSoup(r.text, "html.parser")
    pdfs = []
    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(page_url, a["href"])
        if looks_like_pdf_link(href, a.get_text()):
            pdfs.append(href)
    # ★ 앵커 밖(onclick·스크립트·data 속성)에 박힌 다운로드 URL 도 긁는다.
    #   KDI 경제동향/전망 페이지는 <a href> 없이 JS 로 '/file/download?atch_no=' 를 호출해
    #   앵커만 훑으면 0건이었다 (2026-08-23 확인).
    for m in re.finditer(r"""(?:https?://[^\s"'<>()]+)?/[^\s"'<>()]*?download\?atch_no=[^\s"'<>()&]+(?:&amp;|&)?[^\s"'<>()]*""", r.text):
        u = m.group(0).replace("&amp;", "&")
        u = urllib.parse.urljoin(page_url, u)
        if "title_image" in u or "/image" in u.lower():
            continue
        pdfs.append(u)
    for m in re.finditer(r"""https?://[^\s"'<>()]+?\.pdf(?:\?[^\s"'<>()]*)?""", r.text, re.I):
        pdfs.append(m.group(0))
    # ★ 따옴표 안 상대경로 .pdf URL (onclick·JS 변수 — NAFI viewer.do 등, 2026-09-14).
    #   국회미래연구원 133p 보고서가 eiec 소개문으로만 노트화된 원인.
    for m in re.finditer(r"""["']((?:https?://|/)[^"'\s<>]{3,240}\.pdf(?:[^"'\s<>]{0,160})?)["']""",
                         r.text, re.I):
        u = m.group(1).replace("&amp;", "&")
        if re.search(r"(pdf\.min\.js|/js/test\.pdf|title_image|/image)", u, re.I):
            continue
        pdfs.append(urllib.parse.urljoin(page_url, u))
    seen = set()
    return [x for x in pdfs if not (x in seen or seen.add(x))]


_GOV_SUFFIX = ("gov.uk", "go.jp", "go.kr", "gov.au", "europa.eu", "gc.ca", "gov.cn", "gov.hk",
               "admin.ch", "gouv.fr", "bund.de", ".gov", ".mil")
_CC2 = ("co.uk", "ac.uk", "org.uk", "or.kr", "re.kr", "co.kr", "ac.kr", "co.jp", "or.jp", "ac.jp",
        "ne.jp", "com.au", "org.au", "com.cn", "org.cn")


def _org(host: str) -> str:
    """호스트 → 조직 단위. 정부 접미사(gov.uk·go.jp·.gov…)는 통째로 한 조직(www.gov.uk 와
    assets.publishing.service.gov.uk, nsf.gov 와 whitehouse.gov 는 같은 조직으로 본다)."""
    h = (host or "").lower()
    for s in _GOV_SUFFIX:
        bare = s.lstrip(".")
        if h == bare or h.endswith("." + bare):
            return bare
    parts = h.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _CC2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else h


def same_org(page_url: str, pdf_url: str, extra_hosts=()) -> bool:
    """기사 페이지와 PDF 가 같은 조직의 것인가. 기사 본문이 인용한 외부 기관 PDF(슘페터 원서,
    OECD 2000년 논문, 법원 소장 등)를 '첨부'로 오인해 기사 제목 아래 저장하던 오귀속 방지
    (2026-10-08 ITIF 2건 실사고). 소스별 CDN(ITIF cdn.sanity.io 등)은 extra_hosts 로 허용."""
    ph = urllib.parse.urlparse(page_url).hostname or ""
    fh = (urllib.parse.urlparse(pdf_url).hostname or "").lower()
    if any(fh == e.lower() or fh.endswith("." + e.lower()) for e in (extra_hosts or ())):
        return True
    return _org(ph) == _org(fh)


def harvest_pdfs_from_page(page_url: str, source_name: str, limit: int = 10) -> int:
    """뉴스 기사/발간물 상세 페이지를 열어 그 안의 실제 보고서 PDF 링크를 따라가 다운로드.
    → '뉴스 링크는 입구, 진짜 지식은 첨부 PDF' 라는 2단계 수집의 핵심."""
    got = 0
    for href in page_pdf_links(page_url)[:limit]:
        if download(href, source_name):
            got += 1
    return got

def crawl_site(site: dict):
    print(f"[크롤링] {site['name']} - {site['list_url']}")
    try:
        r = http_get(site["list_url"], timeout=120)
        r.raise_for_status()
    except Exception as e:
        print(f"  ! 목록 페이지 접근 실패: {e}"); return
    soup = BeautifulSoup(decode_html(r.content, r.headers.get("Content-Type", "")), "html.parser")
    want = site.get("pdf_link_contains", ".pdf")
    links, atext = [], {}
    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(site["list_url"], a["href"])
        if want.lower() in href.lower():
            links.append(href)
            t = re.sub(r"\s+", " ", a.get_text(" ", strip=True).replace("\u3000", " ")).strip()
            if len(t) >= 4 and not re.fullmatch(r"(?i)(pdf|download|ダウンロード|다운로드|詳細|more)[\s\W]*", t):
                atext.setdefault(href, t)        # 앵커 텍스트 = 제목 후보(2026-11-04)
    seen = set(); links = [x for x in links if not (x in seen or seen.add(x))]
    # ★ URL 속 날짜로 옛 간행물 백필 차단(2026-11-03 — JSIM 海外情報 는 10년치 월호가 한 페이지에 있다)
    dpat, skip_old = site.get("url_date_pattern"), site.get("skip_older_days")
    # ★ require_date(소스 옵션, 2026-11-22): 발행일을 읽지 못한 항목은 받지 않는다. 이 옵션이 없으면 종전대로 날짜 없는
    #   주소는 판정 없이 통과한다 — 그래서 JSIM 옛 월호(…-p08.pdf·…-2010923_01.pdf)가 11-08~22 매일 1건씩 15건 들어왔다.
    #   주소 날짜에 더해 앵커 텍스트의 'YYYY年M月号' 도 읽고, 읽힌 날짜가 하나라도 기준보다 오래됐으면 구판으로 본다
    strict = bool(site.get("require_date"))
    got, undated = 0, []
    for href in links:
        if got >= site.get("max_new_per_run", 5):
            break
        d = url_date(href, dpat)
        td = title_month_date(atext.get(href, "")) if strict else ""
        if skip_old and any(_older(x, skip_old) for x in (d, td) if x):
            continue
        if strict and not (d or td):
            if looks_like_pdf_link(href):        # 문서 링크만 경고 대상(쪽 안 이동 링크 '#wrapper' 등은 조용히 건너뜀)
                undated.append(href)
            continue
        saved = download(href, site["name"])
        if saved:
            got += 1
            title = (site.get("title_prefix", "") + " " + atext.get(href, "")).strip() if atext.get(href) else ""
            if d or title:
                ix = load_index(); ent = ix.get("urls", {}).get(href)
                if ent is not None:
                    if d and not ent.get("date"):      # 노트 발행일 = URL 의 날짜
                        ent["date"] = d
                    cur = ent.get("title", "") or ""
                    # PDF 메타 제목이 파일명(…02.indd)이거나 비어 있거나 title_prefix 소스면 앵커 텍스트를 제목으로(2026-11-04 JSIM)
                    if title and (not cur or len(cur) < 4 or site.get("title_prefix")
                                  or re.search(r"\.(indd|pdf|docx?|pptx?|hwpx?)$", cur, re.I)):
                        ent["title"] = title
                    save_index(ix)
    if undated:      # 주소·제목 형식이 바뀌었을 수 있다 — 막기만 하고 조용히 0건이 되지 않게 '!' 로 남긴다(수집 현황에 잡힘)
        print(f"  ! 날짜 미판독 {len(undated)}건 건너뜀 — url_date_pattern·제목 형식 점검: "
              + ", ".join(x.rsplit("/", 1)[-1] for x in undated[:3]))
    print(f"  → 신규 {got}건")

_DEAD_HOSTS: set = set()      # 이번 실행에서 응답 없던 PDF 추정 호스트(2026-11-04)


def _wef_pdf_guess(page_url: str, title: str) -> list:
    """WEF 는 상세 페이지가 Angular 라 PDF 링크가 HTML 에 없다 → 관례(reports.weforum.org/docs/WEF_제목_연도.pdf)로
    후보를 만들어 HEAD 로 확인(2026-11-03). 못 찾으면 빈 목록(→ 기사 HTML 저장)."""
    base = re.sub(r"\s*\|.*$", "", title or "")
    words = [w for w in re.sub(r"[^A-Za-z0-9 ]+", " ", base).split() if w]
    slug = page_url.rstrip("/").split("/")[-1]
    sw = [w if w.isdigit() else w.capitalize() for w in slug.split("-") if w]
    year = datetime.date.today().year
    stems = []
    for ws in (words, sw):
        if not ws:
            continue
        st = "WEF_" + "_".join(ws)
        stems += [st] if re.search(r"20\d\d", st) else [st, f"{st}_{year}"]
    for st in dict.fromkeys(stems):
        for host in ("https://reports.weforum.org/docs/", "https://www3.weforum.org/docs/"):
            if host in _DEAD_HOSTS:
                continue
            cand = f"{host}{st}.pdf"
            try:
                h = http_get(cand, method="head", timeout=6, impersonate="chrome")
                if h.status_code == 200 and "pdf" in (h.headers.get("Content-Type") or "").lower():
                    return [cand]
            except Exception:
                # 타임아웃·연결오류 = 호스트가 HEAD 를 조용히 막는 것(2026-11-04 실측: 30s×8회로 WEF 16분 소요)
                _DEAD_HOSTS.add(host)
                print(f"  – PDF 추정 호스트 무응답, 이번 실행은 건너뜀: {host}")
                continue
    return []


# 회사안내·브로슈어·카탈로그 PDF 는 보고서가 아니다 — JRI 상세 페이지의 유일한 .pdf 가 会社案内(companyprofile)라
# 'EV 산업 경쟁력' 보고서 제목으로 노트화된 실사고(2026-11-05). 소스별 exclude_pdf_patterns 로 보강 가능
_PDF_NOISE = r"companyprofile|company[-_]?profile|/company/|brochure|pamphlet|会社案内|/catalog"


def _listing_item(site: dict, u: str, pre_title: str = "", pre_date: str = "", extra_links=()) -> bool:
    """목록 항목 1건: (목록 제목·날짜로 사전 선별) → 상세 페이지 → 제목·발행일 → 선별·오래됨·중복 차단 →
    같은 조직 PDF 다운로드, 없으면 기사 HTML 저장. 수집하면 True."""
    from ingest_rss import save_article          # 지연 import (순환 참조 회피)
    from process import similar_existing
    idx = load_index()
    if u in idx.get("urls", {}):
        return False
    incl = site.get("include_title_patterns", [])
    excl = site.get("exclude_title_patterns", [])

    def _filtered(t: str) -> bool:
        if site.get("list_titles"):                  # 목록에서 거를 때와 같은 기준(주제 패턴 포함, 2026-12-16)
            return bool(t) and not title_ok(site, t)
        return bool(t) and (any(re.search(pat, t) for pat in excl)
                            or (incl and not any(re.search(pat, t, re.I) for pat in incl)))

    def _mark(skip: str, **extra):
        ix = load_index()
        ix.setdefault("urls", {})[u] = {"path": "", "skip": skip, **extra}
        save_index(ix)

    skip_old = site.get("skip_older_days")
    if pre_title and _filtered(pre_title):           # 목록 제목으로 사전 차단 — 상세 요청 절약
        _mark("off_topic", title=pre_title[:80]); print(f"  – 선별 제외: {pre_title[:46]}"); return False
    if pre_date and skip_old and _older(pre_date, skip_old):
        _mark("too_old", title=pre_title[:80], date=pre_date); return False
    try:
        d = http_get(u, timeout=60)
        d.raise_for_status()
    except Exception as e:
        print(f"  ! 상세 실패 {u[:60]}: {e}"); return False
    dtext = decode_html(d.content, d.headers.get("Content-Type", ""))   # 문자셋 오인 방지
    t = (re.search(r'property=["\']og:title["\'][^>]*content=["\']([^"\']+)', dtext)
         or re.search(r"<title>([^<]+)</title>", dtext))
    title = _html.unescape(re.sub(r"\s+", " ", t.group(1)).strip()) if t else ""
    title = re.sub(r"\s*[|｜]\s*[^|｜]{2,40}$", "", title) or pre_title    # '… | 사이트명' 꼬리 제거
    if pre_title and site.get("list_titles") and not title_ok(site, title) and not any(re.search(p, title, re.I) for p in excl):
        title = pre_title                            # 상세 쪽 제목이 누리집 공통 제목인 곳 — 이미 통과한 목록 제목을 쓴다(2026-12-16)
    if _filtered(title):
        _mark("off_topic", title=title[:80]); print(f"  – 선별 제외: {title[:46]}"); return False
    pdate = pre_date or page_date(dtext)
    if not pdate and site.get("list_titles"):        # meta 가 없는 곳은 글 앞부분에 적힌 날짜(2026-12-16)
        pdate = text_date(re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<[^>]+>", " ", dtext)[:4000])
    if site.get("require_date") and not pdate:       # 소스 옵션(2026-11-22): 발행일을 읽지 못한 항목은 받지 않는다
        # 색인에 남기지 않는다 — 날짜 판독(패턴·meta)을 고치면 다음 실행에 다시 본다
        print(f"  ! 날짜 미판독 — 수집 안 함: {(title or u)[:46]}"); return False
    if skip_old and pdate and _older(pdate, skip_old):
        _mark("too_old", title=title[:80], date=pdate)
        print(f"  – 오래된 항목({pdate}): {title[:40]}"); return False
    dup = similar_existing(title) if title else None
    if dup:
        _mark("dup_title", of=dup); print(f"  = 제목 유사 중복: {title[:44]}"); return False
    # 기사와 다른 조직의 PDF(본문 인용 외부 문헌)는 첨부가 아니다 — 같은 조직만, 예외는 설정으로
    excl_pdf = [_PDF_NOISE] + list(site.get("exclude_pdf_patterns", []))
    cands = [x for x in page_pdf_links(u, dtext)
             if (site.get("allow_external_pdfs") or same_org(u, x, site.get("extra_pdf_hosts", ())))
             and not any(re.search(p, x, re.I) for p in excl_pdf)]
    if not cands and site.get("pdf_guess") == "wef":
        cands = _wef_pdf_guess(u, title)
    saved = None
    for x in cands[:2]:
        saved = download(x, site["name"])
        if saved:
            break
    if saved:
        ix = load_index()
        ix.setdefault("urls", {})[u] = {
            "path": str(saved), "source": site["name"], "title": title, "web_url": u,
            "date": pdate, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        save_index(ix)
        print(f"  + PDF: {title[:46]}")
        return True
    # 본문이 공문 표지뿐인 글(MIIT 通知 — '本文有删减')은 같은 사이트의 관련 해설·보도 페이지를 이어 붙인다
    for lu, lt in list(extra_links)[:2]:
        try:
            rr = http_get(lu, timeout=60); rr.raise_for_status()
            dtext += f"\n<hr><h2>관련: {_html.escape(lt)}</h2>\n" + decode_html(
                rr.content, rr.headers.get("Content-Type", ""))
        except Exception as e:
            print(f"  ! 관련 페이지 실패 {lu[:50]}: {e}")
    return bool(save_article(u, site["name"], title, html_text=dtext, pub_date=pdate))


_GENERIC_A = re.compile(r"(?i)^(?:pdf\S{0,12}|read more|more|details?|詳細.{0,6}|続きを読む|もっと見る|全文|查看.{0,4}|更多|lire la suite|en savoir plus)$")


def _ukey(u: str) -> str:
    """같은 쪽의 http·https, www 유무, 쪽 안 이동 표시 차이를 없앤 열쇠"""
    return re.sub(r"^https?://(?:www\.)?", "", u.split("#", 1)[0])


def list_titles(site: dict, base: str, text: str) -> dict:
    """목록 쪽의 링크 → 제목(2026-12-16, 소스 옵션 list_titles). 링크 글이 'PDF로 읽기' 따위면 둘레 글에서 찾는다.
    list_title_regex(묶음 1개)를 주면 그 묶음만 제목으로 쓴다."""
    out = {}
    rx = re.compile(site["list_title_regex"]) if site.get("list_title_regex") else None
    for a in BeautifulSoup(text, "html.parser").find_all("a", href=True):
        u = _ukey(urllib.parse.urljoin(base, a["href"]))
        s = re.sub(r"\s+", " ", a.get_text(" ", strip=True) or a.get("title", "")).strip()
        if len(s) < 8 or _GENERIC_A.match(s) or rx:
            q = a
            for _ in range(3):                        # 둘레 상자 글(날짜·분류·제목이 함께 있다)
                q = q.parent
                if q is None:
                    break
                z = re.sub(r"\s+", " ", q.get_text(" ", strip=True)).strip()
                if len(z) >= 14:
                    s = z if not (rx and rx.search(s)) else s
                    break
        if rx:
            m = rx.search(s)
            s = m.group(1).strip() if m else s
        s = s[:160]
        if len(s) > len(out.get(u, "")):
            out[u] = s
    return out


_MON = {w: i for i, ws in enumerate((
    "january janvier januar jan", "february février fevrier februar feb", "march mars märz mar", "april avril apr", "may mai", "june juin juni jun",
    "july juillet juli jul", "august août aout aug", "september septembre sept sep", "october octobre oktober oct okt",
    "november novembre nov", "december décembre decembre dezember dec dez"), 1) for w in ws.split()}


def text_date(s: str) -> str:
    """글에 적힌 날짜(2026.12.15 · 2026-12-15 · 2026年12月15日 · 14 octobre 2026 · 16. Dezember 2026 · December 16, 2026)"""
    s = s or ""
    m = re.search(r"(20\d\d)\s*[.\-/年]\s*(\d{1,2})\s*[.\-/月]\s*(\d{1,2})", s)
    e = re.search(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.\s?(20\d\d)(?!\d)", s)            # 독일 16.12.2026
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif e:
        y, mo, d = int(e[3]), int(e[2]), int(e[1])
    else:
        m = re.search(r"(?<!\d)(\d{1,2})(?:er)?\.?\s+([A-Za-zäéèûôà]{3,9})\.?\s+(20\d\d)", s)
        n = re.search(r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(20\d\d)", s)
        if m and m[2].lower() in _MON:
            y, mo, d = int(m[3]), _MON[m[2].lower()], int(m[1])
        elif n and n[1].lower() in _MON:
            y, mo, d = int(n[3]), _MON[n[1].lower()], int(n[2])
        else:
            return ""
    try:
        v = datetime.date(y, mo, d)
    except ValueError:
        return ""
    return v.isoformat() if v <= datetime.date.today() + datetime.timedelta(days=2) else ""


def list_dates(base: str, text: str) -> dict:
    """목록 쪽의 링크 → 둘레 상자에 적힌 날짜. 상자가 600자를 넘으면 다른 항목까지 든 것이라 보지 않는다."""
    out = {}
    for a in BeautifulSoup(text, "html.parser").find_all("a", href=True):
        u = _ukey(urllib.parse.urljoin(base, a["href"]))
        q = a
        for _ in range(4):
            z = re.sub(r"\s+", " ", q.get_text(" ", strip=True))
            if len(z) > 600:
                break
            d = text_date(z)
            if d:
                out.setdefault(u, d)
                break
            q = q.parent
            if q is None:
                break
    return out


def title_ok(site: dict, s: str) -> bool:
    """제외 · 문서 유형 · 주제 패턴(주제가 있으면 둘 다 맞아야 한다)"""
    f = lambda k: site.get(k) or []
    return bool(s) and not any(re.search(p, s, re.I) for p in f("exclude_title_patterns")) \
        and (not f("include_title_patterns") or any(re.search(p, s, re.I) for p in f("include_title_patterns"))) \
        and (not f("include_topic_patterns") or any(re.search(p, s, re.I) for p in f("include_topic_patterns")))


def pick_from_list(site: dict, base: str, text: str, urls: list) -> tuple[list, dict]:
    """목록 항목 가운데 기간 안이고 제목이 맞는 것만 → ([(주소, 제목, 날짜)], 거른 까닭별 건수). 상세 쪽을 열지 않는다."""
    ti, da, why, out = list_titles(site, base, text), list_dates(base, text), {}, []
    seen = load_index().get("urls", {})
    for u in urls:
        k0 = _ukey(u)
        s = ti.get(k0) or next((v for kk, v in ti.items() if kk.startswith(k0)), "")        # 주소 끝의 물음표·빗금 차이
        d = url_date(u, site.get("url_date_pattern")) or text_date(s) or da.get(k0) or next((v for kk, v in da.items() if kk.startswith(k0)), "")
        if not d and site.get("url_date_yy_pattern"):                # 주소의 YYMMDD
            m = re.search(site["url_date_yy_pattern"], u)
            d = text_date(f"20{m[1][:2]}-{m[1][2:4]}-{m[1][4:6]}") if m else ""
        k = ("이미 본 것" if u in seen else "기간 밖" if d and _older(d, site.get("skip_older_days") or 10 ** 6)
             else "날짜 없음" if not d and site.get("list_date_only") else "제목 없음" if not s else "제목 안 맞음" if not title_ok(site, s) else "")        # 제목 없는 링크는 화면에 안 보이는 것(국가에너지국 — 전부 404)
        if k:
            why[k] = why.get(k, 0) + 1
        else:
            out.append((u, s, d))
    return out, why


def _listing_pdf(site: dict, u: str, title: str, d: str) -> bool:
    """목록이 PDF 를 바로 가리키는 곳(연구소 간행물 목록)"""
    from process import similar_existing
    title = re.sub(r"\s*[\[(（]\s*[\d.]+\s*[KM]B\s*[\])）]\s*$", "", title).strip()       # 파일 크기 표시
    if similar_existing(title):
        ix = load_index(); ix.setdefault("urls", {})[u] = {"path": "", "skip": "dup_title", "title": title[:80]}; save_index(ix)
        print(f"  = 제목 유사 중복: {title[:44]}"); return False
    if not download(u, site["name"], title_hint=title):
        return False
    ix = load_index(); ent = ix.get("urls", {}).get(u)
    if ent is not None:
        ent["title"] = title
        if d:
            ent["date"] = d
        save_index(ix)
    print(f"  + PDF: {title[:46]}")
    return True


def crawl_listing(site: dict, dry: bool = False):
    """제네릭 목록 크롤 (해외 기관용, 2026-08-31): RSS 가 없는 사이트의 목록 페이지에서
    item_pattern(정규식)에 맞는 기사/보고서 링크를 뽑아 ①상세 페이지의 PDF 수집
    ②PDF 없으면 기사 HTML 저장. 제목 유사 중복은 다운로드 전에 차단.
    설정: {name, handler: listing, list_url 또는 list_urls[], item_pattern, max_new_per_run,
          include/exclude_title_patterns, skip_older_days(상세 페이지 발행일 기준),
          url_date_pattern(URL 속 날짜), pdf_guess: wef}  (2026-11-03 확장)
          require_date: true 면 URL·상세 페이지 어디서도 발행일을 못 읽은 항목은 받지 않는다(2026-11-22, 기본 false)"""
    urls = site.get("list_urls") or [site["list_url"]]
    print(f"[크롤링] {site['name']} - {urls[0]}" + (f" 외 {len(urls) - 1}" if len(urls) > 1 else ""))
    items, picked, why = [], [], {}
    for lu in urls:
        try:
            r = http_get(lu, timeout=60)
            r.raise_for_status()
        except Exception as e:
            print(f"  ! 목록 접근 실패 {lu[:60]}: {e}"); continue
        text = decode_html(r.content, r.headers.get("Content-Type", ""))
        new = []
        for m in re.finditer(site["item_pattern"], text):
            u = urllib.parse.urljoin(lu, m.group(0))
            if u not in items:
                items.append(u); new.append(u)
        if site.get("list_titles"):                  # 목록의 제목·날짜로 먼저 거른다(상세 쪽을 열지 않는다, 2026-12-16)
            p, w = pick_from_list(site, lu, text, new)
            picked += p
            for k, n in w.items():
                why[k] = why.get(k, 0) + n
    if not items:
        print("  ! 목록에서 항목 0건 — item_pattern 점검 필요"); return
    if site.get("list_titles"):
        print(f"  · 목록 {len(items)}건 중 {len(picked)}건이 기준에 맞음"
              + ("(" + " · ".join(f"{k} {n}" for k, n in why.items()) + ")" if why else ""))
    if dry:
        for u, s, d in picked[:8]:
            print(f"    {d or '날짜?'} | {s[:80]} | {u[-70:]}")
        return
    got, t0, budget, limit = 0, _time.time(), site.get("time_budget_s", 240), room(site)
    if not limit:
        print("  → 신규 0건 (묶음 하루 상한 — 남은 것은 다음 실행에)"); return
    todo = picked if site.get("list_titles") else [(u, "", url_date(u, site.get("url_date_pattern"))) for u in items]
    for i, (u, s, d) in enumerate(todo):
        if got >= limit:
            break
        if _time.time() - t0 > budget:            # 소스 하나가 새벽 파이프라인을 잡아먹지 않게(2026-11-04)
            print(f"  ! 시간 예산 {budget}s 초과 — 남은 {len(todo) - i}건은 다음 실행에"); break
        if s and u.lower().endswith(".pdf"):
            ok = _listing_pdf(site, u, s, d)
        else:
            ok = _listing_item(site, u, pre_title=s, pre_date=d)
        if ok:
            got += 1
    took(site, got)
    print(f"  → 신규 {got}건")


def crawl_sitemap(site: dict):
    """사이트맵 기반 목록(2026-11-03, Brookings): 목록·토픽 페이지가 JS 렌더라 article-sitemap 의
    <lastmod> 로 최근 글을 고른다. 설정: list_url(사이트맵 인덱스), sitemap_pattern, sitemap_take,
    sitemap_recent_days(lastmod 기준 사전 선별), item_pattern(URL), skip_older_days(상세 발행일),
    max_new_per_run + 제목 포함/제외 패턴."""
    print(f"[크롤링] {site['name']} - {site['list_url']}")
    try:
        r = http_get(site["list_url"], timeout=60)
        r.raise_for_status()
    except Exception as e:
        print(f"  ! 사이트맵 접근 실패: {e}"); return
    t = r.content.decode("utf-8", "ignore")
    subs = re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", t)
    pat = site.get("sitemap_pattern", r"sitemap\d*\.xml")
    subs = sorted([x for x in subs if re.search(pat, x[0])], key=lambda x: x[1])
    subs = subs[-int(site.get("sitemap_take", 1)):]
    cutoff = datetime.date.today() - datetime.timedelta(days=int(site.get("sitemap_recent_days", 3)))
    items = []
    for su, _ in subs:
        try:
            rr = http_get(su, timeout=60)
            rr.raise_for_status()
        except Exception as e:
            print(f"  ! 사이트맵 실패 {su[:60]}: {e}"); continue
        for u, lm in re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>",
                                rr.content.decode("utf-8", "ignore")):
            if not re.search(site["item_pattern"], u):
                continue
            try:
                if datetime.date.fromisoformat(lm[:10]) < cutoff:
                    continue
            except ValueError:
                pass
            items.append((u, lm[:10]))
    items.sort(key=lambda x: x[1], reverse=True)
    got, t0, budget, limit = 0, _time.time(), site.get("time_budget_s", 240), room(site, 2)
    for i, (u, _) in enumerate(items):
        if got >= limit:
            break
        if _time.time() - t0 > budget:
            print(f"  ! 시간 예산 {budget}s 초과 — 남은 {len(items) - i}건은 다음 실행에"); break
        if _listing_item(site, u):
            got += 1
    took(site, got)
    print(f"  → 신규 {got}건 (사이트맵 후보 {len(items)}건)")


def crawl_jpaas(site: dict):
    """jpaas CMS(중국 정부 사이트 — MIIT 등) 목록(2026-11-03): 페이지가 JS 로 그리는 목록을
    그 API(JSON) 로 직접 받는다(X-Requested-With·Referer 필수). 설정: api_url, query{…}, referer, base,
    item_pattern, max_new_per_run, skip_older_days, 제목 포함/제외 패턴.
    공문 표지만 있는 글은 블록 안의 '相关解读/相关新闻' 링크를 이어 붙여 저장."""
    print(f"[크롤링] {site['name']} - {site['api_url']}")
    hx = dict(HEADERS)
    hx.update({"X-Requested-With": "XMLHttpRequest", "Referer": site.get("referer", site["api_url"])})
    try:
        r = http_get(site["api_url"], headers=hx, params=site.get("query", {}), timeout=60)
        r.raise_for_status()
        html_list = json.loads(r.content.decode("utf-8", "ignore"))["data"]["html"]
    except Exception as e:
        print(f"  ! 목록 API 실패: {e}"); return
    base = site.get("base", site["api_url"])
    items = []
    for blk in re.split(r"<li\b", html_list)[1:]:
        m = re.search(r'href="([^"]+)"[^>]*title="([^"]+)"', blk)
        if not m or not re.search(site["item_pattern"], m.group(1)):
            continue
        u = urllib.parse.urljoin(base, m.group(1))
        if any(u == x[0] for x in items):
            continue
        dm = re.search(r"(\d{4}-\d{2}-\d{2})", blk)
        rel = [(urllib.parse.urljoin(base, a), _html.unescape(tt))
               for a, tt in re.findall(r'href="([^"]+)"[^>]*title="([^"]+)"', blk)[1:]
               if re.search(r"art_[0-9a-f]+\.html", a)]
        items.append((u, _html.unescape(m.group(2)), dm.group(1) if dm else "", rel))
    if not items:
        print("  ! 목록 API 에서 항목 0건 — query/item_pattern 점검 필요"); return
    got = 0
    for u, ttl, dte, rel in items:
        if got >= site.get("max_new_per_run", 3):
            break
        if _listing_item(site, u, pre_title=ttl, pre_date=dte, extra_links=rel):
            got += 1
    print(f"  → 신규 {got}건")


def crawl_kiet(site: dict):
    """KIET 산업연구원 전용: PDF가 javascript(filedownload) 뒤에 있어
    상세페이지를 따라가 다운로드 URL(/common/file/userDownload)을 조립해 수집."""
    print(f"[크롤링] {site['name']} - {site['list_url']}")
    try:
        r = requests.get(site["list_url"], headers=HEADERS, timeout=120)
        r.raise_for_status()
    except Exception as e:
        print(f"  ! 목록 페이지 접근 실패: {e}"); return
    nos = list(dict.fromkeys(re.findall(r"report_no=(\d+)", r.text)))
    base = "https://www.kiet.re.kr"
    limit = site.get("max_new_per_run", 5)
    got = 0
    for no in nos:
        if got >= limit: break
        try:
            d = requests.get(f"{base}/research/reportView?report_no={no}",
                             headers=HEADERS, timeout=120)
            d.raise_for_status()
        except Exception as e:
            print(f"  ! 상세 페이지 실패(report_no={no}): {e}"); continue
        m = re.search(r"filedownload\('([^']+)'\s*,\s*'([^']+)'\s*,"
                      r"\s*'([^']+)'\s*,\s*'([^']+)'\)", d.text)
        if not m:
            continue
        fno, menu, lang, rpt = m.groups()
        dl = f"{base}/common/file/userDownload?atch_no={fno}&menu_cd={menu}&lang={lang}&no={rpt}"
        dest = download(dl, site["name"])
        if dest:
            got += 1
            # 노트 제목용: 상세페이지 og:title(없으면 <title>)을 index에 저장
            t = (re.search(r'property=["\']og:title["\']\s+content=["\']([^"\']+)', d.text)
                 or re.search(r"<title>([^<]+)</title>", d.text))
            if t:
                # 사이트명·메뉴 경로 꼬리표 제거 ("... - KIET 산업연구원 - 연구 - ...")
                title = re.sub(r"\s*-\s*KIET.*$", "", t.group(1).strip())
                idx = load_index()
                if dl in idx.get("urls", {}):
                    idx["urls"][dl]["title"] = title
                    save_index(idx)
    print(f"  → 신규 {got}건")

def dry_run(names: list):
    """받지 않고 보기: 이름에 그 글이 든 수집처가 지금 무엇을 고를지 보여 준다(목록 쪽만 한 번 연다, 2026-12-16)"""
    for site in SOURCES.get("web_sources", []):
        if any(n in site["name"] for n in names) and site.get("handler") == "listing":
            crawl_listing(site, dry=True)
    for feed in SOURCES.get("rss_sources", []):
        if not any(n in feed["name"] for n in names):
            continue
        import feedparser
        try:
            es = feedparser.parse(http_get(feed["feed_url"], timeout=60).content).entries
        except Exception as e:
            print(f"[RSS] {feed['name']}  ! {e}"); continue
        ok = []
        for e in es:
            pp = e.get("published_parsed") or e.get("updated_parsed")
            d = f"{pp.tm_year}-{pp.tm_mon:02d}-{pp.tm_mday:02d}" if pp else ""
            if title_ok(feed, e.get("title") or "") and not (d and _older(d, feed.get("skip_older_days") or 10 ** 6)):
                ok.append((d, e.get("title") or ""))
        print(f"[RSS] {feed['name']} — {len(es)}건 중 {len(ok)}건이 기준에 맞음")
        for d, s in ok[:8]:
            print(f"    {d or '날짜?'} | {s[:110]}")


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--dry":
        dry_run(sys.argv[2:]); return
    if len(sys.argv) > 1:                      # 반자동: 링크 직접 투입
        for url in sys.argv[1:]:
            download(url, "manual")
        return
    for site in rotate(SOURCES.get("web_sources", [])): # 완전자동: 사이트 순회
        if site.get("handler") == "kiet":
            crawl_kiet(site)
        elif site.get("handler") == "listing":
            crawl_listing(site)
        elif site.get("handler") == "sitemap":
            crawl_sitemap(site)
        elif site.get("handler") == "jpaas":
            crawl_jpaas(site)
        else:
            crawl_site(site)
    for feed in SOURCES.get("rss_sources", []):
        import feedparser
        print(f"[RSS] {feed['name']}")
        d = feedparser.parse(feed["feed_url"])
        for e in d.entries[:10]:
            for link in ([e.get("link")] + [l.get("href") for l in e.get("links", [])]):
                if link and link.lower().endswith(".pdf"):
                    download(link, feed["name"])

if __name__ == "__main__":
    main()
