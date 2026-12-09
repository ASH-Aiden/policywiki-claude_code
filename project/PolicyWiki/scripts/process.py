"""
process.py - raw 폴더의 신규 PDF를 처리해 Obsidian 노트로 변환
  1) PDF 텍스트/메타 추출(pymupdf, 토큰 0)
  2) map-reduce 요약(Haiku, 문서당 1회만 → 영구 캐시)
  3) 산업 분류(규칙 우선, 애매하면 LLM)
  4) 20_Notes 에 YAML frontmatter 노트 작성
이미 처리한 PDF(index.json)는 건너뛰어 재요약 비용 0.
"""
import datetime, pathlib, re
import yaml
from common import (ROOT, folder, load_index, save_index, file_hash, extract_file,
                    summarize_document, rough_summary, koreanize_rough, classify_rule,
                    classify_llm, write_note, log_usage, SETTINGS, TAXONOMY, vault,
                    _hangul_ratio)
from common import SOURCES as SOURCES_CFG     # KDI 발행기관 allow 규칙(게이트② 엄격 모드) 참조

def load_catalog_meta() -> dict:
    """inbox_catalog.yaml 의 url→항목(제목·시리즈 등) 매핑.
    일부 PDF 는 내부 메타 제목이 깨져있어(예: 'www.kiep.go.kr') 카탈로그 제목을 우선 사용."""
    p = ROOT / "config" / "inbox_catalog.yaml"
    if not p.exists():
        return {}
    cat = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {it["url"]: it for it in cat.get("items", []) if it.get("url")}

def already_done(idx, h):
    return h in idx.get("processed", {})

# ---------- 제목 유사 중복 방지 ----------
#  같은 보도자료가 '(참고자료)…' / '부서명, …' / 첨부 PDF 로 2~4번 노트화되던 문제(2026-08-23).
#  제목을 정규화해 기존 노트와 거의 같으면(유사도 0.9+) 새 노트를 만들지 않는다.
def _norm_title(t: str) -> str:
    t = re.sub(r"^\s*[\(\[（【][^\)\]）】]{1,20}[\)\]）】]\s*", "", t)      # (참고자료)·[보도자료] 접두
    t = re.sub(r"^\d{6,8}[_\-\s]+", "", t)                                 # 260820_ 날짜 접두
    t = re.sub(r"^[^,，]{2,14}[과팀관실국],\s*", "", t)                       # '지역경제진흥과, ' 부서 접두
    # ── 카페식 장식 제거(2026-09-13): 카페 재공유 글이 부처 원문과 다른 제목으로 보여
    #    유사도 검사를 빠져나가던 문제 — 배포시점·서명·해시태그·붙임 표기를 벗겨서 비교
    #   요일은 반드시 괄호와 함께 있어야 배포시점으로 본다 — '2026.2월'의 '월'(month)이
    #   월요일로 오인돼 다른 문서가 합쳐지는 오탐 방지(2026-09-13 실제 발생, 즉시 수정)
    t = re.sub(r"\(\s*\d{1,2}\s*\.\s*\d{1,2}\s*\.?\s*\(?[월화수목금토일]\)?\s*"
               r"(조간|석간|즉시)?\s*\)", " ", t)                            # (8.26.(화) 조간)
    t = re.sub(r"\d{1,2}\s*\.\s*\d{1,2}\s*\.?\s*\(\s*[월화수목금토일]\s*\)\s*"
               r"(조간|석간|즉시)?", " ", t)                                 # 8.26.(화) 석간
    t = re.sub(r"#\S+", " ", t)                                            # 해시태그
    t = re.sub(r"[\-_\s]*(ideafinder|아이디어파인더|과찾남|박문수\s*박?사?)[\s\S]*$",
               "", t, flags=re.I)                                          # 카페 서명 꼬리
    t = re.sub(r"[\(\[]\s*(붙임|첨부|별첨)[^\)\]]*[\)\]]\s*", " ", t)          # (붙임1) 표기
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t).lower()

_TITLE_CACHE = None
_URL_CACHE = None


def _norm_url(u: str) -> str:
    """source_url 정규화 — 추적 파라미터·fragment·꼬리 구두점 제거 후 소문자."""
    u = (u or "").split("#", 1)[0]
    u = re.sub(r"[?&](utm_[^=&]+|fbclid)=[^&]*", "", u)
    return u.rstrip("/&?").lower()


def _build_caches():
    global _TITLE_CACHE, _URL_CACHE
    _TITLE_CACHE, _URL_CACHE = {}, {}
    for p in folder("notes").glob("*.md"):
        try:
            head = p.read_text(encoding="utf-8")[:700]
        except Exception:
            continue
        m = re.search(r'^title:\s*"([^"\n]*)"', head, re.M)
        if m:
            _TITLE_CACHE[_norm_title(m.group(1))] = p.stem
        u = re.search(r'^source_url:\s*"([^"\n]*)"', head, re.M)
        if u and u.group(1).strip():
            _URL_CACHE[_norm_url(u.group(1))] = p.stem


def _title_index() -> dict:
    if _TITLE_CACHE is None:
        _build_caches()
    return _TITLE_CACHE


def _url_index() -> dict:
    """source_url → 노트 stem. 같은 원문 URL 문서의 재노트화 차단용(2026-09-13).
    정밀요약이 제목을 한글로 바꾸면 제목 기반 차단이 뚫리는 구멍을 막는다
    (백악관 행정명령이 이틀 연속 2중 노트화된 실제 사고)."""
    if _URL_CACHE is None:
        _build_caches()
    return _URL_CACHE

def similar_existing(title: str):
    """정규화 제목이 기존 노트와 같거나(포함 관계 포함) 유사도 0.9 이상이면 그 노트 stem 반환.
    ★ 숫자열이 다르면 중복이 아니다 — '2/4분기 vs 3/4분기', '7월호 vs 8월호' 같은
      연속 간행물이 유사도 오탐으로 스킵되던 문제(2026-08-31 BOK 주력산업 실제 발생)."""
    import difflib
    n = _norm_title(title)
    if len(n) < 8:
        return None
    nd = re.findall(r"\d+", n)
    cache = _title_index()
    if n in cache:
        return cache[n]
    for k, stem in cache.items():
        if len(k) < 8:
            continue
        kd = re.findall(r"\d+", k)
        if kd and nd and kd != nd:
            continue                     # 양쪽 다 숫자가 있는데 다르면(분기·호수) 다른 문서.
                                         # 한쪽만 숫자(배포일 장식 등)면 유사 비교 진행(2026-09-13)
        if (n in k or k in n) and min(len(n), len(k)) / max(len(n), len(k)) >= 0.6:
            return stem
        if abs(len(n) - len(k)) <= 12 and difflib.SequenceMatcher(None, n, k).ratio() >= 0.9:
            return stem
    return None

def summary_mode() -> str:
    """rough(비-LLM 자동요약, 기본·무료·무인) | llm(유료 API)."""
    return (SETTINGS.get("summary", {}) or {}).get("mode", "rough")

def html_companion(raw: pathlib.Path, info: dict, source: str, source_url: str) -> pathlib.Path:
    """HTML 원본은 Obsidian 에서 열 수 없으므로, 추출한 본문을 같은 위치에
    md 사본({원본이름}.md)으로 저장하고 노트는 이 사본을 '원본 파일'로 링크한다."""
    comp = raw.with_suffix(".md")
    if not comp.exists() or comp.stat().st_size == 0:
        head = f"# {info['title']}\n\n"
        if source_url or source:
            head += ("> " + "  |  ".join(x for x in (
                f"[웹 원문]({source_url})" if source_url else "",
                f"출처: {source}" if source else "") if x) + "\n\n---\n\n")
        comp.write_text(head + info["text"] + "\n", encoding="utf-8")
    return comp

def process_one(pdf: pathlib.Path, source: str, source_url: str, idx: dict,
                preferred_title: str = "", series: str = "", pub_date: str = "",
                preset_industries: list = None) -> bool:
    h = file_hash(pdf)
    if already_done(idx, h):
        return False
    print(f"[처리] {pdf.name}")
    info = extract_file(pdf)          # PDF/HTML 자동 판별
    if info["chars"] < 200:
        print("  ! 텍스트가 거의 없음(스캔본/빈 기사?) — 건너뜀");
        idx.setdefault("processed", {})[h] = {"skip": "no_text", "file": str(pdf)}
        return False

    # 카탈로그에 확인된 제목이 있으면 우선(깨진 PDF 메타 제목 방지)
    title = preferred_title or info["title"]
    # 메타 제목이 빈약하고 파일명이 한글 정식 제목이면 파일명을 쓴다
    # (BOK 첨부 '…AI와 R-star.pdf' 의 메타가 'AI 와 R' 로 깨져 있던 사례 — 2026-08-15)
    if not preferred_title:
        import re as _re
        stem = _re.sub(r"^\d{1,2}[.)]\s*", "", pdf.stem).strip()   # 앞 번호("2. ") 제거(연도는 보존)
        informative = len(_re.findall(r"[가-힣A-Za-z]", title))
        if len(_re.findall(r"[가-힣]", stem)) >= 4 and (
                len(stem) > len(title) + 4 or informative < 5):
            title = stem

    # 전역 1차 선별(2026-09-15 사용자 지시): 행사·수상·의전·정기통계·무관 학술 등
    # 산업정책 아카이브 기준 미달 제목은 어떤 소스로 와도 노트화하지 않는다
    for pat in (SETTINGS.get("global_exclude_title_patterns") or []):
        if re.search(pat, title):
            print(f"  – 선별 제외(전역): {title[:46]}")
            idx.setdefault("processed", {})[h] = {"skip": "off_topic", "file": str(pdf)}
            save_index(idx)
            return False
    def _skip(reason: str, label: str) -> bool:
        print(f"  – 선별 제외({label}): {title[:46]}")
        idx.setdefault("processed", {})[h] = {"skip": reason, "label": label[:40], "file": str(pdf),
                                              "at": datetime.datetime.now().isoformat(timespec="seconds")}
        save_index(idx)
        return False

    # ── 게이트②(2026-10-20 사용자 승인 — 범용어 화이트리스트 폐지): 산업기술 '복합어' 신호 점수.
    #   30p 미만 문서는 제목에 신호 1종 이상 또는 본문(3,000자)에 서로 다른 신호 2종 이상이어야 한다.
    #   KDI 정책정보의 비(非)지정 기관(재경부·공정위·금융위·국토부·행안부 등)은 둘 다 충족해야 한다.
    #   큐레이션 소스(gate2_exempt_sources)·30p+ 보고서는 면제. 패턴은 settings.industry_signal_patterns.
    sigs = [re.compile(p, re.I) for p in (SETTINGS.get("industry_signal_patterns") or [])]
    exempt_tokens = SETTINGS.get("gate2_exempt_sources") or []
    is_exempt = any(tok.lower() in f"{source} {series}".lower() for tok in exempt_tokens)
    pages_n = int(info.get("pages") or 0)
    if sigs and pages_n < 30 and not is_exempt:
        body = info["text"][:3000]
        t_hits = sum(1 for rx in sigs if rx.search(title))
        b_hits = sum(1 for rx in sigs if rx.search(body))
        kdi_cfg = (SOURCES_CFG.get("kdi_policy") or {})
        # KDI 비지정 기관(기관 미상 포함)은 제목·본문 모두 필요 — 단 본문 신호가 5종 이상이면 통과(강한 본문 증거)
        strict = bool(source.startswith("KDI") and not (series and kdi_cfg.get("series_allow")
                                                        and re.search(kdi_cfg["series_allow"], series)))
        ok = ((t_hits >= 1 and b_hits >= 2) or b_hits >= 5) if strict else (t_hits >= 1 or b_hits >= 2)
        if not ok:
            return _skip("off_topic", f"게이트② 신호 부족 제목{t_hits}/본문{b_hits}{' 비지정기관' if strict else ''}")
    # 발행기관별 주제 조건(2026-10-20): 기후에너지환경부 자료는 에너지·탄소 주제만 등
    for rule in (SETTINGS.get("agency_topic_rules") or []):
        if series and re.search(rule["series"], series) and not re.search(
                rule["require"], title + " " + info["text"][:1500], re.I):
            return _skip("off_topic", f"기관 주제 조건({series[:10]})")

    # 비한국어 제목은 수집 시점에 즉시 '한글 (원제)' 병기(2026-10-07 사용자 지시 —
    # 영문 포함 전 언어; 새벽 소급에 의존하지 않는다. 번역 실패 시 원제 유지→새벽 재시도)
    if _hangul_ratio(title) < 0.3 and len(title) >= 8:
        kt = koreanize_rough(title).strip().replace('"', "'")
        if kt and kt != title and _hangul_ratio(kt) >= 0.3:
            title = f"{kt} ({title[:55]})".replace('"', "'")

    dup = similar_existing(title)
    if dup:
        print(f"  = 제목 유사 중복 — 노트 생성 안 함 (기존: {dup[:50]})")
        idx.setdefault("processed", {})[h] = {"skip": "dup_title", "of": dup, "file": str(pdf)}
        save_index(idx)
        return False
    if source_url:
        udup = _url_index().get(_norm_url(source_url))
        if udup:
            print(f"  = 같은 원문 URL — 노트 생성 안 함 (기존: {udup[:50]})")
            idx.setdefault("processed", {})[h] = {"skip": "dup_url", "of": udup, "file": str(pdf)}
            save_index(idx)
            return False

    mode = summary_mode()

    def _make_summary():
        if mode == "llm":                               # 유료 API (명시적으로 켰을 때만)
            s, usage = summarize_document(title, info["text"])
            log_usage("summary", usage, note=pdf.name)
            return s, "detailed"
        k = (SETTINGS.get("summary", {}) or {}).get("rough_sentences", 7)
        # ★ 대형 보고서는 문장 수를 페이지에 비례 확대(2026-09-14 사용자 지시 —
        #   133p 보고서에 7문장 요약은 무의미). 최대 24문장.
        k = max(k, min(24, 7 + int(info.get("pages") or 0) // 8))
        s = rough_summary(title, info["text"], k)
        return koreanize_rough(s), "auto_rough"          # 영문 문서면 무료 기계번역(토큰 0)

    # ★ 분류를 요약보다 먼저(2026-10-20): 미분류로 떨어질 문서에 번역 요청을 쓰지 않는다
    summary = status = None
    if preset_industries:                    # 카탈로그에 큐레이션된 분류가 있으면 우선(정확)
        inds = preset_industries
    else:                                    # 신규(RSS/웹) 문서만 규칙 분류
        inds = classify_rule(info["text"], title)
        if inds == [TAXONOMY["default_industry"]]:
            # 일어·중국어 원문은 키워드(한·영)가 안 걸려 미분류로 빠짐 →
            # 한글화된 요약으로 1회 재분류 (2026-08-31, 해외 수집원 확장 대응)
            summary, status = _make_summary()
            retry = classify_rule(summary, title)
            if retry != [TAXONOMY["default_industry"]]:
                inds = retry
        if (inds == [TAXONOMY["default_industry"]]
                and SETTINGS["token_saving"]["rule_based_classify"]
                and mode == "llm"):
            inds = classify_llm(title, summary)  # 규칙 실패 시에만, 그리고 LLM 모드에서만
    inds = inds[:1]   # ★ 산업 분류는 문서당 정확히 1개 (2026-08-11 규칙 — 집계 중복 방지)
    # ── 미분류 폐지(2026-10-20 사용자 승인): 어떤 산업에도 안 걸리면 산업정책 문서가 아니다
    if inds == [TAXONOMY["default_industry"]]:
        return _skip("no_industry", "산업 분류 불가")
    # ── 산업별 소스 허용(거시경제·금융은 지정 기관의 전망·동향 시리즈만 — 2026-10-20)
    allow = (SETTINGS.get("industry_source_allow") or {}).get(inds[0])
    allow_hay = f"{series} {title} {'' if source.startswith('KDI') else source}"   # 소스명 'KDI정책정보'는 대조 제외
    if allow and not is_exempt and not re.search(allow, allow_hay, re.I):
        return _skip("off_topic", f"{inds[0]} 비허용 출처")
    if summary is None:
        summary, status = _make_summary()

    # HTML 은 Obsidian 에서 못 여니 본문 md 사본을 만들어 그것을 링크한다
    link_target = pdf
    if pdf.suffix.lower() in (".html", ".htm"):
        link_target = html_companion(pdf, info, source, source_url)
    try:
        pdf_rel = str(link_target.relative_to(vault())).replace("\\", "/")
    except ValueError:
        pdf_rel = link_target.name

    # ★ 미래 날짜 가드(2026-11-08): OECD 등 상세 페이지 meta 날짜가 발행 예정일이면 브리핑·정렬이 꼬인다 → 수집일로
    _today = datetime.date.today().isoformat()
    if pub_date and re.match(r"\d{4}-\d{2}-\d{2}$", str(pub_date)) and str(pub_date) > _today:
        print(f"  · 미래 발행일 {pub_date} → {_today} 로 보정")
        pub_date = _today
    meta = {
        "title": title,
        "date": pub_date or datetime.date.today().isoformat(),  # 문서 발행일 우선
        "source": source, "source_url": source_url, "series": series,
        "pdf_rel": pdf_rel, "pages": info["pages"], "industries": inds,
        "status": status,
    }
    note = write_note(meta, summary)
    _title_index()[_norm_title(title)] = note.stem          # 같은 실행 내 후속 중복도 차단
    if source_url:
        _url_index()[_norm_url(source_url)] = note.stem
    idx.setdefault("processed", {})[h] = {
        "note": str(note), "industries": inds, "file": str(pdf), "status": status,
        "at": datetime.datetime.now().isoformat(timespec="seconds")}
    save_index(idx)
    print(f"  → 노트: {note.name}  | 산업: {', '.join(inds)}  | {status}")
    return True

def _held_files(files) -> set:
    """수집이 적은 날에 처리하려고 받아 둔 원본(catchup.py reserve — 2026-12-09 사용자 지시) 가운데 아직 풀리지 않은 것.
    풀렸거나 기한이 됐으면, 또는 상태를 읽지 못하면 빈 집합(= 전부 처리한다)."""
    try:
        import catchup
        hold = catchup.held()
        return {f for f in files if catchup.rel(f) in hold} if hold else set()
    except Exception:
        return set()


def main():
    idx = load_index()
    cat = load_catalog_meta()                    # url → 카탈로그 항목(제목·시리즈)
    # raw 파일 경로 → (출처, 웹 원문 URL, 제목, 시리즈) 매핑
    url_map = {}
    for k, v in idx.get("urls", {}).items():
        web = v.get("web_url") or (k if str(k).startswith("http") else "")
        item = cat.get(k, {})
        url_map[v["path"]] = (v.get("source", ""), web,
                              item.get("title", "") or v.get("title", ""),
                              item.get("series", "") or v.get("series", ""),
                              str(item.get("date", "") or v.get("date", "")),
                              item.get("industries") or None)
    raw = folder("raw")
    files = sorted([p for ext in ("*.pdf", "*.html", "*.htm")
                    for p in raw.rglob(ext)])
    hold = _held_files(files)                    # 수집이 적은 날에 처리하려고 받아 둔 원본(catchup.py reserve)
    if hold:
        files = [f for f in files if f not in hold]
        print(f"  받아 둔 자료 {len(hold)}건은 이번에 처리하지 않는다(수집이 적은 날에 처리 — python scripts/catchup.py status)")
    done = 0
    for f in files:
        src, url, title, series, pdate, inds = url_map.get(
            str(f), ("manual", "", "", "", "", None))
        if process_one(f, src, url, idx, preferred_title=title, series=series,
                       pub_date=pdate, preset_industries=inds):
            done += 1
    # ★ 깔때기 집계(2026-10-20): 오늘 이 단계에서 걸러진 사유별 건수 — 필터 v3 의 효과를 매일 로그로 확인
    today = datetime.date.today().isoformat()
    funnel = {}
    for v in idx.get("processed", {}).values():
        if isinstance(v, dict) and v.get("skip") and str(v.get("at", "")).startswith(today):
            k = (v.get("label") or v["skip"]).split(" ")[0]
            funnel[k] = funnel.get(k, 0) + 1
    print(f"\n완료: 신규 {done}건 처리  (요약 모드: {summary_mode()})  | 오늘 선별 제외: {funnel or 0}")

if __name__ == "__main__":
    main()
