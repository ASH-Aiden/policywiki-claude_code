"""
ingest_kdi_policy.py - KDI 경제정보센터(eiec) '경제정책정보' 직접 수집 (LLM 토큰 0)

배경(2026-08-31): 사용자가 회사에서 받는 'KDI 경제정책정보' 묶음 메일(주요 경제정책/
국내외 연구자료/산업/환경·자원/과학기술 20~30건)은 coxckiat@gmail.com 으로 오지 않는다
(전체 메일함 재확인 — KDI 발신은 주 1회 왓츠업뿐). 메일 구독에 의존하지 않도록
그 메일의 원천인 eiec.kdi.re.kr 목록 3종을 매일 직접 크롤링한다:
  domestic(국내연구자료) · international(해외연구자료) · material(정책자료)

항목별 처리:
  1) 목록에서 제목·상세링크(ac 번호) 수집 — 이미 처리한 ac 는 건너뜀
  2) ★중복 사전차단: KDI 는 타 기관(KIEP·NABO·부처…) 자료를 모아오므로,
     제목이 기존 노트와 유사하면(process.similar_existing) 다운로드 없이 스킵 등록
  3) 상세 페이지의 '원문보기'(원 기관 페이지)를 따라가 보고서 PDF 2단계 수집
     — 내용해시 중복(download)이면 스킵 등록 (같은 보고서 절대 2건 안 됨)
  4) PDF 가 없는 항목(웹 기사·안내형)은 eiec 상세 본문을 최소 HTML 로 저장
     (process 가 md 사본을 만들어 노트화)
  5) 노트 제목=eiec 제목, source_url=원문보기 URL(없으면 eiec 상세)

설정: config/sources.yaml 의 kdi_policy { enabled, lists, max_new_per_run, lookback_days, pages, max_pages, max_seconds }
사용법: python scripts/ingest_kdi_policy.py [목록당최대건수] [--days N] [--dry]
        --days N  최근 N일 발행분까지(설정의 lookback_days 대신. 0 이면 종전처럼 맨 위 pages 쪽만)
        --dry     받지 않고 '아직 안 본 것'만 센다(색인·원본을 건드리지 않는다)

훑는 범위 — 날짜 기준(2026-12-09 사용자 지시 "평소 KDI 수집을 날짜 기준(최근 3일 발행분까지)으로 바꿔"):
  세 목록은 발행일 내림차순이고(한 쪽 20건), 전날·주말 자료가 다음 근무일에 그 날짜 자리로 끼어든다.
  '정책자료'(부처 보도자료)는 평일 하루 60~90건이라, 종전처럼 맨 위 2쪽(40건)만 보면 그날 것도 다 못 보고
  뒤늦게 끼어든 전날 것은 아예 보지 못했다(12-09 실측: 12-08 발행 60건 중 21건, 12-07 발행 61건 중 15건이
  아직 안 본 것으로 남아 있었다).
  → 목록마다 1쪽부터 뒤로 넘기며 최근 lookback_days(3)일 발행분이 있는 쪽까지 본다(scan_since).
    맨 위 pages(2)쪽은 종전처럼 발행일과 관계없이 본다. 이미 본 항목은 통신 없이 지나간다.
    3일보다 긴 공백(컴퓨터가 며칠 꺼져 있던 경우)은 catchup.py 가 같은 함수로 더 깊이 훑는다.
"""
import sys, re, time, datetime, hashlib, collections, urllib.parse
import requests
from bs4 import BeautifulSoup
from common import SOURCES, folder, load_index, save_index, slugify
from ingest_web import download, page_pdf_links, looks_like_pdf_link, HEADERS

BASE = "https://eiec.kdi.re.kr"
LISTS = {"domestic": "국내연구자료", "international": "해외연구자료", "material": "정책자료"}
IDPARAM = {"domestic": "ac", "international": "ac", "material": "num"}  # material 만 num=


def canon(kind: str, item_id: str) -> str:
    return f"{BASE}/policy/{kind}View.do?{IDPARAM.get(kind, 'ac')}={item_id}"


def split_title(title: str):
    """목록 제목 꼬리의 '기관명 YYYY.MM.DD [Np]' 를 분리 → (제목, 기관, 날짜ISO).
    기관명은 공백 없는 한 토큰만(그리디 제목이 최대한 가져감) — 제목 잘림 방지."""
    m = re.search(r"^(.*)\s+(\S{2,25})\s+(20\d{2})\.(\d{2})\.(\d{2})\.?(?:\s+\d+p)?$", title)
    if m and len(m.group(1)) >= 6:
        return m.group(1).strip(), m.group(2).strip(), f"{m.group(3)}-{m.group(4)}-{m.group(5)}"
    return re.sub(r"\s+\d+p$", "", title), "", ""


def page_rows(kind: str, pg: int):
    """목록 한 쪽의 (id, 제목, 기관, 발행일) — 접근 실패는 예외로 올린다(부르는 쪽이 처리).
    한 쪽에는 본 목록(ul.policy_material_list 20건 — 제목 꼬리에 '기관 YYYY.MM.DD') 말고도 제목만 있는 줄이 있다
    (2026-12-09 실측): 맨 위 강조 항목(div.toon_top — 본 목록의 한 항목을 한 번 더 실은 것)과 곁 목록
    (div.side_tab — 예전 항목 7건, 쪽마다 같다). 한 쪽에 같은 번호가 두 번 나오면 날짜가 있는 줄을 쓴다 —
    먼저 나온 제목만 있는 줄을 쓰면 그 항목이 '기관 미상'으로 판정된다. 곁 목록 항목은 날짜 없이 그대로 나가고
    scan_since 가 맨 끝으로 미룬다."""
    url = f"{BASE}/policy/{kind}List.do" + (f"?pg={pg}" if pg > 1 else "")
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    rows, pos = [], {}
    for a in soup.select(f'a[href*="{kind}View.do?"]'):
        m = re.search(r"[?&](?:ac|num)=(\d+)", a.get("href", ""))
        if not m:
            continue
        st = a.find("strong")
        raw = (st.get_text(" ", strip=True) if st
               else a.get_text(" ", strip=True))
        raw = re.sub(r"\s+", " ", raw).strip()
        if len(raw) < 6:                        # 이미지·페이징 등 잡링크
            continue
        row = (m.group(1), *split_title(raw))
        if m.group(1) in pos:
            if row[3] and not rows[pos[m.group(1)]][3]:
                rows[pos[m.group(1)]] = row
            continue
        pos[m.group(1)] = len(rows)
        rows.append(row)
    return rows


def list_items(kind: str, pages: int = 1):
    """목록 맨 위 pages 쪽의 (id, 제목, 기관, 발행일) — 종전 방식(_run_pages)이 쓴다."""
    items, seen = [], set()
    for pg in range(1, pages + 1):
        try:
            rows = page_rows(kind, pg)
        except Exception as e:
            print(f"  ! 목록 접근 실패({kind} p{pg}): {e}")
            break
        for row in rows:
            if row[0] not in seen:
                seen.add(row[0])
                items.append(row)
    return items


_EIEC_FAILS = 0        # ★ 회로차단기: eiec 가 과요청 차단(60s 타임아웃)에 들어가면
                       #   나머지 항목을 빠르게 포기해 새벽 작업 시간을 지킨다(2026-09-01 실제 발생)


def eiec_tripped() -> bool:
    return _EIEC_FAILS >= 3


def item_detail(kind: str, item_id: str):
    """상세 페이지에서 (원문보기 URL, 본문 HTML, 페이지 제목) 추출."""
    global _EIEC_FAILS
    try:
        r = requests.get(canon(kind, item_id), headers=HEADERS, timeout=60)
        r.raise_for_status()
        _EIEC_FAILS = 0
    except Exception as e:
        _EIEC_FAILS += 1
        print(f"  ! 상세 접근 실패(id={item_id}): {e}")
        if eiec_tripped():
            print("  ⚠ eiec 연속 실패 3회 — 서버 차단/과부하로 보고 이번 실행의 잔여 eiec 수집 중단")
        return None, "", ""
    soup = BeautifulSoup(r.text, "html.parser")
    org = soup.find("a", class_=re.compile(r"related_go"))
    origin = org["href"].strip() if org and org.get("href", "").startswith("http") else None
    body = soup.find("div", class_="view_body")
    t = re.search(r'property=["\']og:title["\'][^>]*content="([^"]+)"', r.text)
    page_title = (t.group(1).split("|")[0].strip() if t else "")
    return origin, (str(body) if body else ""), page_title


def save_body_html(title: str, body_html: str, idx: dict) -> str:
    """PDF 없는 항목의 본문을 최소 HTML 로 raw 저장. 내용해시 중복이면 ""(스킵)."""
    html = (f"<html><head><meta charset='utf-8'><title>{title}</title></head>"
            f"<body><h1>{title}</h1>{body_html}</body></html>").encode("utf-8")
    h = hashlib.sha256(html).hexdigest()[:16]
    known = idx.setdefault("hashes", {})
    import pathlib
    if h in known and pathlib.Path(known[h]).exists():
        return ""
    day = datetime.date.today()
    dd = folder("raw") / f"{day:%Y}" / f"{day:%m}"
    dd.mkdir(parents=True, exist_ok=True)
    dest = dd / f"{slugify(title)[:80]}.html"
    n = 1
    while dest.exists():
        dest = dd / f"{slugify(title)[:80]}_{n}.html"; n += 1
    dest.write_bytes(html)
    known[h] = str(dest)
    return str(dest)


def collect_item(kind: str, item_id: str, title: str = "",
                 series: str = "", pub_date: str = "") -> str:
    """eiec 항목 1건 수집 (목록 크롤·epic 메일 링크 공용).
    반환: 'new'(신규 수집) | 'skip'(중복·무내용) | 'done'(기처리) | 'fail'"""
    if eiec_tripped():
        return "fail"                                  # 서버 차단 중 — 빠른 포기(다음 실행에 재시도)
    name = SOURCES.get("kdi_policy", {}).get("name", "KDI정책정보")
    from process import similar_existing               # 제목 유사 중복 사전차단
    idx = load_index()
    key = canon(kind, item_id)
    if key in idx.get("urls", {}):
        return "done"                                  # 이미 처리한 항목
    urls = idx.setdefault("urls", {})
    stamp = datetime.datetime.now().isoformat(timespec="seconds")

    origin = body_html = None
    if not title:                                      # 메일 링크 등 제목 없이 온 경우
        origin, body_html, page_title = item_detail(kind, item_id)
        title, s2, d2 = split_title(page_title)
        series, pub_date = series or s2, pub_date or d2
        if not title:
            return "fail"

    # ★ 1차 선별(2026-09-13 사용자 지시): 정책·법령·제도와 무관한 행사·수상·홍보성
    #   항목과 부처 '설명자료(언론보도 반박)'는 수집하지 않는다. 패턴은 sources.yaml.
    for pat in SOURCES.get("kdi_policy", {}).get("exclude_title_patterns", []):
        if re.search(pat, title):
            urls[key] = {"path": "", "skip": "off_topic", "at": stamp}
            save_index(idx)
            print(f"  – 선별 제외: {title[:46]}")
            return "skip"
    # ★ 발행기관 게이트(2026-10-20 사용자 승인 — KDI 잡음률 77% 대응): series_deny 기관(복지·고용·
    #   행안·농림·금융감독·학술 WP 등)은 차단, series_allow(산업기술 기관·싱크탱크)는 통과, 그 외
    #   기관·기관 미상은 제목에 산업기술 복합어 신호(settings.industry_signal_patterns)가 있어야 다운로드.
    kcfg = SOURCES.get("kdi_policy", {})
    from common import SETTINGS as _ST
    _sigs = [re.compile(p, re.I) for p in (_ST.get("industry_signal_patterns") or [])]
    if series and kcfg.get("series_deny") and re.search(kcfg["series_deny"], series):
        urls[key] = {"path": "", "skip": "off_topic_agency", "at": stamp, "title": title[:80]}
        save_index(idx)
        print(f"  – 기관 제외({series[:8]}): {title[:40]}")
        return "skip"
    if not (series and kcfg.get("series_allow") and re.search(kcfg["series_allow"], series)):
        if _sigs and not any(rx.search(title) for rx in _sigs):
            urls[key] = {"path": "", "skip": "off_topic_agency", "at": stamp, "title": title[:80]}
            save_index(idx)
            print(f"  – 비지정 기관·제목 신호 없음({(series or '기관미상')[:8]}): {title[:40]}")
            return "skip"

    dup = similar_existing(title)
    if dup:
        urls[key] = {"path": "", "skip": "dup_title", "of": dup, "at": stamp}
        save_index(idx)
        print(f"  = 제목 유사 중복 — 스킵: {title[:46]}")
        return "skip"

    if body_html is None:
        origin, body_html, _ = item_detail(kind, item_id)
    web_url = origin or key
    meta = {"source": name, "title": title, "web_url": web_url, "at": stamp}
    if series:
        meta["series"] = series
    if pub_date:
        meta["date"] = pub_date

    # 1) 원문 페이지에서 보고서 PDF 시도
    saved = None
    dup_content = False
    if origin:
        cands = ([origin] if looks_like_pdf_link(origin)
                 else page_pdf_links(origin))
        for u in cands[:3]:
            saved = download(u, name)
            if saved:
                break
            e = load_index().get("urls", {}).get(u, {})
            if e.get("dup_of") or e.get("path"):
                dup_content = True
                break
    idx = load_index()
    urls = idx.setdefault("urls", {})
    if saved:
        urls[key] = dict(meta, path=str(saved))
        save_index(idx)
        print(f"  + PDF 수집: {title[:46]}")
        return "new"
    if dup_content:
        urls[key] = {"path": "", "skip": "dup_content", "at": stamp}
        save_index(idx)
        print(f"  = 동일 내용 이미 보유 — 스킵: {title[:46]}")
        return "skip"

    # 2) PDF 없음 → eiec 본문 저장(기사·안내형)
    if len(re.sub(r"<[^>]+>", "", body_html or "")) < 300:
        urls[key] = {"path": "", "skip": "no_content", "at": stamp}
        save_index(idx)
        return "skip"
    p = save_body_html(title, body_html, idx)
    if not p:
        urls[key] = {"path": "", "skip": "dup_content", "at": stamp}
        save_index(idx)
        return "skip"
    urls[key] = dict(meta, path=p)
    save_index(idx)
    print(f"  + 본문 수집: {title[:46]}")
    return "new"


def collect_view_url(url: str) -> bool:
    """eiec 상세(View) URL 직접 수집 — epic@kdi.re.kr 메일의 링크 처리용(2026-08-31).
    산업·과학기술 등 카테고리와 무관하게 View 페이지면 원문 PDF까지 수집한다."""
    m = re.search(r"/policy/([a-z]+)View\.do[^\s]*?[?&](?:ac|num)=(\d+)", url)
    if not m:
        return False
    return collect_item(m.group(1), m.group(2)) == "new"


def scan_since(kind: str, since: str, first: int = 1, last: int = 40, cap: int = 40,
               deadline: float = None, dry: bool = False, floor_pages: int = 0, until: str = "") -> dict:
    """kind 목록을 first 쪽부터 뒤로 넘기며 since(YYYY-MM-DD) 이후 발행분을 collect_item 에 넘긴다.
    평소 수집(run)과 보충 수집(kdi_backfill.scan → catchup.py)이 함께 쓴다.

    · 이미 본 항목(색인에 있는 것)은 통신 없이 지나간다 — 1쪽부터 훑어도 싸다.
    · floor_pages: 맨 위 이 쪽수는 발행일과 관계없이 본다(종전의 '맨 위 N쪽' 방식을 바닥으로 남긴 것).
    · 날짜 없는 줄(제목만 실린 줄)은 날짜 있는 줄을 끝까지 본 뒤에 본다 — 같은 항목이 뒤쪽에 날짜·기관과 함께
      나오면 그 줄로 판정되게. 끝까지 봐도 색인에 없으면 종전처럼(기관 없이) 판정한다.
    멈추는 곳: 한 쪽이 통째로 since 앞(끝까지 훑음) · 목록 끝 · 신규 cap 건 · deadline(time.time() 값) ·
               eiec 연속 실패 · 목록 접근 실패 · last 쪽.
    dry=True 면 수집하지 않고 '아직 안 본 것'만 센다(색인·원본을 건드리지 않는다 — 시험·점검용).
    until(YYYY-MM-DD)을 주면 그 날짜 뒤 발행분과 날짜 없는 줄은 건드리지 않는다 — 받아 두기(catchup.py reserve)가
      지난 기간만 훑을 때 쓴다(그 뒤 발행분은 평소 수집의 몫). 그렇게 지나친 건수가 반환의 later 에 실린다.
    반환: {new, skip, done, fail, old(기간 밖), old_unseen(기간 밖인데 처음 보는 것), unseen,
           pages(읽은 쪽 수), complete(끝까지 훑었는가), why(멈춘 까닭)}
    """
    count = collections.Counter()
    why, complete, pages = "", False, 0
    late, handled = [], set()

    def take(item_id, title, series, pub):
        """아직 안 본 항목 하나를 처리한다. 여기서 멈춰야 하면 그 까닭을 돌려준다."""
        if dry:
            count["unseen"] += 1
            return ""
        if eiec_tripped():
            return "eiec 연속 실패"
        if count["new"] >= cap:
            return f"신규 상한 {cap}건"
        if deadline and time.time() >= deadline:
            return "시간"
        t0 = time.time()
        count[collect_item(kind, item_id, title, series, pub)] += 1
        if time.time() - t0 > 0.25:                    # 통신을 한 항목 뒤에만 쉰다(제목만 보고 거른 것은 통신이 없다)
            time.sleep(0.8)
        return ""

    for pg in range(first, last + 1):
        if deadline and time.time() >= deadline:
            why = "시간"
            break
        try:
            rows = page_rows(kind, pg)
        except Exception as e:
            print(f"  ! 목록 접근 실패({kind} {pg}쪽): {type(e).__name__}")
            why = "목록 접근 실패"
            break
        pages += 1
        if not rows:
            complete, why = True, "목록 끝"
            break
        dated = [d for _, _, _, d in rows if d]
        floor = pg <= floor_pages
        if dated and max(dated) < since and not floor:
            complete, why = True, "기간 끝"
            break
        urls = load_index().get("urls", {})            # 쪽마다 한 번 읽는다 — 이미 본 항목은 collect_item 을 부르지 않는다
        for item_id, title, series, pub in rows:
            if not pub and dated:                      # 날짜 없는 줄은 뒤로 미룬다
                late.append((item_id, title, series, pub))
                continue
            handled.add(item_id)
            if until and (not pub or pub > until):         # 받아 두기: 그 뒤 발행분·날짜 모르는 줄은 평소 수집의 몫
                count["later"] += 1
                continue
            key = canon(kind, item_id)
            if pub and pub < since and not floor:
                count["old"] += 1
                if key not in urls:
                    count["old_unseen"] += 1
                continue
            if key in urls:
                count["done"] += 1
                continue
            why = take(item_id, title, series, pub)
            if why:
                break
        if why:
            break
        if pg == floor_pages and dated and max(dated) < since:
            complete, why = True, "기간 끝"            # 바닥 쪽까지 봤고 그 쪽이 이미 기간 밖 — 다음 쪽은 읽지 않는다
            break
        time.sleep(0.5)
    else:
        why = f"{last}쪽 한도"

    if late and complete and not until:                              # 날짜 있는 줄을 끝까지 본 뒤에만
        urls = load_index().get("urls", {})
        for item_id, title, series, pub in late:
            if item_id in handled:                     # 이번에 날짜 있는 줄로 이미 본 항목(또는 앞에서 처리한 사본)
                continue
            handled.add(item_id)
            if canon(kind, item_id) in urls:
                count["done"] += 1
                continue
            stop = take(item_id, title, series, pub)
            if stop:
                why, complete = stop, False
                break
    out = {k: count[k] for k in ("new", "skip", "done", "fail", "old", "old_unseen", "unseen")}
    if until:
        out["later"] = count["later"]
    out.update(pages=pages, complete=complete, why=why)
    return out


def _run_pages(kinds, cap: int, pages: int):
    """종전 방식 — 목록마다 맨 위 pages 쪽만 본다(lookback_days 가 0 일 때)."""
    for kind in kinds:
        if eiec_tripped():
            print("[KDI정책정보] eiec 차단 감지 — 이번 실행 중단(다음 실행에 재시도)")
            break
        print(f"[KDI정책정보] {LISTS.get(kind, kind)} 목록")
        new = 0
        for item_id, title, series, pub_date in list_items(kind, pages):
            if new >= cap or eiec_tripped():
                break
            if collect_item(kind, item_id, title, series, pub_date) == "new":
                new += 1
            time.sleep(0.8)                # 과요청 차단 재발 방지(정중한 간격)
        print(f"  → 신규 {new}건")


def run(max_override: int = None, days: int = None, dry: bool = False):
    cfg = SOURCES.get("kdi_policy", {})
    if not cfg.get("enabled"):
        print("[KDI정책정보] 비활성화됨(sources.yaml kdi_policy.enabled)")
        return
    kinds = cfg.get("lists", list(LISTS))
    cap = max_override or cfg.get("max_new_per_run", 12)
    days = int(cfg.get("lookback_days") or 0) if days is None else int(days)
    if days <= 0:
        _run_pages(kinds, cap, cfg.get("pages", 1) if max_override is None else 3)
        return

    # 날짜 기준(2026-12-09): 최근 days 일 발행분이 있는 쪽까지. 맨 위 pages 쪽은 종전처럼 날짜와 관계없이 본다.
    since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    floor = int(cfg.get("pages") or 1)
    last = max(floor, int(cfg.get("max_pages") or 25))
    budget = float(cfg.get("max_seconds") or 0)
    deadline = (time.time() + budget) if budget > 0 else None
    for kind in kinds:
        if eiec_tripped():
            print("[KDI정책정보] eiec 차단 감지 — 이번 실행 중단(다음 실행에 재시도)")
            break
        print(f"[KDI정책정보] {LISTS.get(kind, kind)} 목록")
        t0 = time.time()
        r = scan_since(kind, since, 1, last, cap, deadline, dry=dry, floor_pages=floor)
        note = (f"{since[5:]} 이후 발행분 · {r['pages']}쪽 읽음 · 거름 {r['skip']}건"
                f" · 이미 본 것 {r['done']}건 · {time.time() - t0:.0f}초")
        if dry:
            print(f"  → 신규 0건 (세기만 함 — 아직 안 본 것 {r['unseen']}건 · {note})")
        else:
            print(f"  → 신규 {r['new']}건 ({note})")
        if r["old_unseen"]:
            print(f"  · 기간 밖({since[5:]} 앞) 발행분 중 처음 보는 것 {r['old_unseen']}건 — 받지 않음")
        if r["why"].startswith("신규 상한"):
            print(f"  · {r['why']}에 닿아 멈춤 — 남은 것은 다음 실행이 이어서 본다")
        elif r["why"] == "시간":
            print(f"  ! 시간 예산 {budget:.0f}초를 넘겨 덜 훑음 — 남은 것은 다음 실행이 이어서 본다")
        elif r["why"].endswith("쪽 한도"):
            print(f"  ! {r['why']}까지 읽고도 기간 끝에 닿지 못함(sources.yaml kdi_policy.max_pages)")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    _cap = _days = None
    _dry = False
    _it = iter(sys.argv[1:])
    for _x in _it:
        if _x == "--dry":
            _dry = True
        elif _x == "--days":
            _days = int(next(_it))
        elif _x.isdigit():
            _cap = int(_x)
    run(_cap, days=_days, dry=_dry)
