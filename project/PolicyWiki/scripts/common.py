"""
common.py - 공통 유틸리티
- 설정 로딩, Claude 클라이언트, PDF 텍스트 추출(LLM 토큰 0),
  map-reduce 요약, 규칙기반 산업 분류, Obsidian 노트 입출력, 중복 색인
"""
from __future__ import annotations
import os, sys, re, json, hashlib, datetime, pathlib
import yaml
from dotenv import load_dotenv

# Windows 한글 콘솔(cp949)에서 「」·em-dash 등 비-cp949 문자를 print 할 때
# UnicodeEncodeError 로 스크립트가 죽는 것을 방지 (모든 스크립트가 common 을 import).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# ---------- 설정 로딩 ----------
def load_yaml(name: str) -> dict:
    with open(ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)

SETTINGS = load_yaml("settings.yaml")
TAXONOMY = load_yaml("taxonomy.yaml")
SOURCES  = load_yaml("sources.yaml")

def vault() -> pathlib.Path:
    # 개발 중에는 이 프로젝트 폴더를 그대로 Vault로 사용.
    # 실제 배포 시 settings.yaml 의 vault_root 로 바꾸세요.
    vr = SETTINGS.get("vault_root", "")
    p = pathlib.Path(vr) if vr and pathlib.Path(vr).exists() else ROOT
    return p

def folder(key: str) -> pathlib.Path:
    p = vault() / SETTINGS["folders"][key]
    p.mkdir(parents=True, exist_ok=True)
    return p

# ---------- 중복 색인 (같은 PDF 재처리·재요약 방지 = 토큰 절감) ----------
INDEX_PATH = lambda: folder("logs") / "index.json"

def load_index() -> dict:
    p = INDEX_PATH()
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}

def save_index(idx: dict):
    INDEX_PATH().write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

def file_hash(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]

def rebuild_hash_index() -> int:
    """10_Raw 실물 기준으로 index.json 의 hashes 맵을 재구축(자가치유).
    과거 lost-update 로 해시 항목이 빠지면 같은 보고서가 다른 URL 로 올 때
    중복 저장되는 사고가 났다(2026-08-16 실제 발생) — 매일 시작 시 호출."""
    idx = load_index()
    hashes = {}
    for p in folder("raw").rglob("*"):
        if p.is_file() and p.name != ".gitkeep" and p.stat().st_size > 0:
            hashes[file_hash(p)] = str(p)
    idx["hashes"] = hashes
    save_index(idx)
    return len(hashes)

# ---------- Claude 클라이언트 ----------
_client = None
def claude():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    return _client

def ask_claude(system: str, user: str, model: str, max_tokens: int,
               cache_system: bool = False) -> tuple[str, dict]:
    """Claude 호출. cache_system=True면 system 프롬프트를 프롬프트캐시에 올림(반복 시 90% 할인)."""
    sys_block = [{"type": "text", "text": system}]
    if cache_system and SETTINGS["token_saving"]["use_prompt_cache"]:
        sys_block[0]["cache_control"] = {"type": "ephemeral"}
    resp = claude().messages.create(
        model=model,
        max_tokens=max_tokens,
        system=sys_block,
        messages=[{"role": "user", "content": user}],
    )
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    usage = {
        "in": resp.usage.input_tokens,
        "out": resp.usage.output_tokens,
        "cache_read": getattr(resp.usage, "cache_read_input_tokens", 0),
        "cache_write": getattr(resp.usage, "cache_creation_input_tokens", 0),
    }
    return text.strip(), usage

# ---------- PDF 텍스트/메타데이터 추출 (LLM 사용 안 함) ----------
def extract_pdf(path: pathlib.Path) -> dict:
    import fitz  # pymupdf
    # 확장자만 .pdf 이고 실제로는 HWP/HTML 등인 파일이 섞여 들어와도 죽지 않도록 방어.
    # (일부 기관 페이지는 PDF 와 HWP 를 함께 링크 → 잘못 .pdf 로 저장될 수 있음)
    with open(path, "rb") as _fh:
        if _fh.read(5) != b"%PDF-":
            return {"title": path.stem, "pages": 0, "text": "", "chars": 0}
    doc = fitz.open(path)
    meta = doc.metadata or {}
    pages = [p.get_text("text") for p in doc]
    full = "\n".join(pages)
    doc.close()
    # 제목 추정: 메타데이터 title > 첫 페이지 첫 줄. 두 경로 모두 동일하게 청소한다.
    def _clean_title(t: str) -> str:
        t = re.sub(r"[\x00-\x1f\x7f]", " ", t or "").strip()   # 제어문자 → 파일명 사고 방지
        # 일부 기관(BOK 등) PDF 는 메타 제목이 EUC-KR 바이트의 hex 문자열로 깨져 있음
        # (예: '<34BFF9...' → '4월...'). 제목 대부분이 hex 덩어리면 복원 시도, 실패 시 폐기.
        m = re.search(r"[0-9A-Fa-f]{16,}", t)
        if m and len(m.group(0)) >= len(t) * 0.8:
            h = m.group(0)[: len(m.group(0)) // 2 * 2]
            try:
                t = bytes.fromhex(h).decode("cp949", "ignore").strip()
            except Exception:
                t = ""
        t = re.sub(r"\.pdf$", "", t, flags=re.I).strip()
        # '특 별 대 담'·'특/별/대/담' 처럼 글자마다 구분자가 낀 자간 잔재 정리
        for _ in range(2):
            t = re.sub(r"\b(\w)[/ ](?=\w\b)", r"\1", t)
        t = re.sub(r"\s+", " ", t).strip()
        # 제목이 될 수 없는 것들: 도메인/URL, 면책 문구(NSF), '(붙임 2) 통계표' 류 → 버리고 폴백
        if re.match(r"^(www\.|https?://)", t, re.I) or \
           re.match(r"^(The opinions, findings|Any opinions, findings)", t, re.I) or \
           re.match(r"^\(?\s*붙임\s*\d*\s*\)?\s*$", t) or len(t) < 3:
            return ""
        return t

    title = _clean_title(meta.get("title") or "")
    if not title:
        first = pages[0] if pages else ""
        for line in first.splitlines():
            cand = _clean_title(line)
            if len(cand) >= 6:                 # 청소 후 기준으로 판단('특/별/대/담' 같은 짧은 라벨 건너뜀)
                title = cand
                break
    return {"title": title or path.stem, "pages": len(pages),
            "text": full, "chars": len(full)}

# ---------- HTML 기사 본문 추출 (뉴스/RSS용, LLM 사용 안 함) ----------
def extract_html(path: pathlib.Path) -> dict:
    from bs4 import BeautifulSoup
    html = path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    # 제목: <title> > og:title > 첫 h1
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"].strip()
    if not title and soup.find("h1"):
        title = soup.find("h1").get_text(strip=True)
    # 잡음 제거 후 본문 텍스트
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = re.sub(r"\n{3,}", "\n\n", main.get_text("\n", strip=True))
    return {"title": title or path.stem, "pages": 1,
            "text": text, "chars": len(text)}

def extract_file(path: pathlib.Path) -> dict:
    """확장자에 따라 PDF/HTML 추출기를 자동 선택."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in (".html", ".htm"):
        return extract_html(path)
    if suffix in (".txt", ".md"):
        t = path.read_text(encoding="utf-8", errors="ignore")
        return {"title": path.stem, "pages": 1, "text": t, "chars": len(t)}
    raise ValueError(f"지원하지 않는 형식: {suffix}")

# ---------- map-reduce 요약 (긴 문서를 청크로 나눠 저비용 요약) ----------
def chunk_text(text: str, size: int) -> list[str]:
    return [text[i:i+size] for i in range(0, len(text), size)]

SUMMARY_SYSTEM = (
    "당신은 산업기술정책 전문 애널리스트입니다. 정책보고서를 정확하고 간결하게 요약합니다. "
    "추측하지 말고 문서에 있는 사실만 씁니다. 수치·기관명·연도는 그대로 보존합니다."
)

def summarize_document(title: str, text: str) -> tuple[str, dict]:
    """긴 문서는 청크 요약 후 통합. 최종 결과는 짧은 구조화 요약."""
    ts = SETTINGS["token_saving"]
    model = SETTINGS["models"]["extract"]
    total = {"in":0,"out":0,"cache_read":0,"cache_write":0}
    chunks = chunk_text(text, ts["chunk_chars"])

    if len(chunks) == 1:
        source = text
    else:
        partials = []
        for i, c in enumerate(chunks):
            s, u = ask_claude(
                SUMMARY_SYSTEM,
                f"[문서 '{title}' 부분 {i+1}/{len(chunks)}] 핵심만 8줄 이내로 요약:\n\n{c}",
                model=model, max_tokens=500, cache_system=True)
            partials.append(s)
            for k in total: total[k]+=u[k]
        source = "\n\n".join(partials)

    final_prompt = f"""아래 내용을 바탕으로 '{title}' 문서를 다음 형식으로 요약하세요.

## 한줄요약
(1문장)

## 핵심내용
- (5~8개 불릿, 각 1문장, 수치 포함)

## 정책적 시사점
- (2~3개)

## 키워드
쉼표로 5~8개

원문/부분요약:
{source}"""
    summary, u = ask_claude(SUMMARY_SYSTEM, final_prompt, model=model,
                            max_tokens=ts["per_doc_summary_tokens"], cache_system=True)
    for k in total: total[k]+=u[k]
    return summary, total

# ---------- 비-LLM 추출 요약 (매일 자동·무인·무료 = Tier 1) ----------
#  API 도, 사람도 개입하지 않고 '대략적인 내용'을 노트에 채운다.
#  핵심 문장을 빈도·위치·수치 기반으로 골라 뽑는 고전적 extractive 방식.
_KOR_STOP = set((
    "그리고 그러나 그런데 또한 이는 이를 이에 등 및 통해 위해 관련 대한 대해 있다 없다 "
    "하는 되는 이번 지난 우리 그는 대한민국 경우 때문 이후 이상 이하 최근 각각 모든 다양한 "
    "the and for that with this from are was were will has have").split())

def _sentences(text: str) -> list[str]:
    sents = []
    for chunk in re.split(r"[\n]+", text):
        chunk = chunk.replace("。", "。 ")   # 일문은 마침표 뒤 공백이 없어 분리 보정
        for s in re.split(r"(?<=[.!?。])\s+", chunk.strip()):
            s = re.sub(r"\s+", " ", s).strip(" ·▪-‑–—•\t")
            if 15 <= len(s) <= 400:
                sents.append(s)
    return sents

_WORD = r"[가-힣A-Za-z぀-ヿ一-鿿]"   # 한글·영문·일문(가나/한자) 문자

def rough_summary(title: str, text: str, k: int = 7) -> str:
    """수치·기관명 보존을 노린 간단 extractive 요약 (LLM 미사용).
    일본어 문서도 문장을 추출한다(이후 koreanize_rough 가 한국어로 번역)."""
    from collections import Counter
    sents = _sentences(text)
    # 첨부파일 안내 등 잡음 문장 제거 ('xxx.pdf [441.6 KB]', '바로가기' 류)
    junk = re.compile(r"\[\s*\d+(\.\d+)?\s*(KB|MB)\s*\]|\.(pdf|hwpx?|xlsx?|zip)\b|"
                      r"바로가기|첨부파일|다운로드\s*$", re.I)
    sents = [s for s in sents if not junk.search(s)]
    if not sents:
        return "## 대략 요약 (자동)\n- (본문에서 문장을 추출하지 못했습니다. 상세 요약 필요)"
    words = re.findall(_WORD + r"{2,}", text)
    freq = Counter(w for w in words if w.lower() not in _KOR_STOP)
    title_terms = set(re.findall(_WORD + r"{2,}", title))
    scored = []
    for i, s in enumerate(sents[:500]):
        toks = re.findall(_WORD + r"{2,}", s)
        if not toks:
            continue
        # 표 조각·숫자 나열(예: '300억원/400억원/600억원') 걸러내기:
        letter_ratio = len(re.findall(_WORD, s)) / max(1, len(s))
        if letter_ratio < 0.45 or len(toks) < 4:
            continue
        score = sum(freq.get(w, 0) for w in toks) / (len(toks) ** 0.6)
        score *= 1.0 + max(0, 40 - i) / 80.0          # 앞부분 가중(개요·결론)
        if re.search(r"\d", s):      score *= 1.12      # 수치 포함 문장 소폭 가중
        if title_terms & set(toks):  score *= 1.15      # 제목어 포함 가중
        if re.search(r"(다|음|함|됨|임|것|나타|분석|전망|평가|제시|필요)[\.\s]", s):
            score *= 1.15                               # 서술형 문장 가중
        scored.append((score, i, s))
    scored.sort(reverse=True)
    picks = sorted(scored[:k], key=lambda x: x[1])       # 원문 순서로 복원
    bullets = "\n".join(f"- {s}" for _, _, s in picks)
    kw = ", ".join(w for w, _ in freq.most_common(8))
    return (f"## 대략 요약 (자동·비-LLM 추출)\n{bullets}\n\n"
            f"## 키워드(자동)\n{kw}\n\n"
            f"> ⏳ 자동 추출 요약입니다. 정밀 요약이 필요하면 Claude에게 이 문서 요약을 요청하세요.")

# ---------- 비한국어 요약 한글화 (무료 기계번역, LLM 토큰 0) ----------
def _hangul_ratio(s: str) -> float:
    # 일문(가나·한자)도 글자 수에 포함 — 일본어 문서가 '한국어'로 오인돼
    # 번역을 건너뛰던 문제 방지 (2026-08-15)
    letters = re.findall(r"[A-Za-z가-힣぀-ヿ一-鿿]", s)
    if not letters:
        return 1.0
    return sum("가" <= c <= "힣" for c in letters) / len(letters)

def koreanize_rough(summary: str) -> str:
    """rough 요약이 비한국어(영어 등)면 deep-translator(구글 무료 엔드포인트)로
    불릿·키워드를 한국어로 번역한다. LLM 토큰 0. 실패하면 원문 그대로 반환."""
    if _hangul_ratio(summary) >= 0.3:
        return summary
    try:
        from deep_translator import GoogleTranslator
        tr = GoogleTranslator(source="auto", target="ko")

        # ★ 블록 번역(2026-09-13): 줄마다 1요청이던 방식이 구글 무료 한도(5req/s)를
        #   소진시켜 IP 가 하루 단위로 차단됐다 → 대상 줄을 개행으로 묶어 요청 1~2회로.
        #   구글이 과부하면 예외 대신 오류 페이지 '텍스트'를 주기도 한다(2026-08-31
        #   실제 19건 오염) → 오류 텍스트·줄수 불일치 시 해당 블록은 원문 유지.
        lines = summary.splitlines()
        targets = []                          # (줄번호, 불릿여부, 원문)
        for i, line in enumerate(lines):
            s = line.strip()
            if (not s or s.startswith("#") or s.startswith(">")
                    or _hangul_ratio(s) >= 0.3):
                continue
            bullet = s.startswith("- ")
            targets.append((i, bullet, (s[2:] if bullet else s)[:1500]))
        out = lines[:]
        k = 0
        while k < len(targets):
            chunk = []
            size = 0
            while k < len(targets) and size + len(targets[k][2]) < 4200:
                chunk.append(targets[k])
                size += len(targets[k][2]) + 1
                k += 1
            block = "\n".join(t[2] for t in chunk)
            res = None
            try:
                res = tr.translate(block)
            except Exception:
                pass
            if (not res or "Error 500" in res or "That’s an error" in res
                    or "!!1" in res):
                # 폴백: gtx 무료 엔드포인트 — /m 이 IP 제한에 걸려도 대부분 동작(2026-09-14 확인)
                try:
                    import requests as _rq
                    rr = _rq.get("https://translate.googleapis.com/translate_a/single",
                                 params={"client": "gtx", "sl": "auto", "tl": "ko",
                                         "dt": "t", "q": block},
                                 headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
                    rr.raise_for_status()
                    res = "".join(seg[0] for seg in rr.json()[0] if seg and seg[0])
                except Exception:
                    res = None
            if not res:
                continue                      # 이 블록은 원문 유지
            parts = [p.strip() for p in res.splitlines() if p.strip()]
            if len(parts) != len(chunk):
                continue                      # 줄수 불일치 → 원문 유지(다음 날 재시도)
            for (i, bullet, _), p in zip(chunk, parts):
                out[i] = ("- " + p) if bullet else p
        return "\n".join(out)
    except Exception as e:
        print(f"  ! 기계번역 실패(영문 요약 유지): {e}")
        return summary

# ---------- 규칙 기반 산업 분류 (LLM 없이 1차) ----------
def _kw_hit(kw: str, hay: str) -> bool:
    """키워드 매칭. 영문/짧은 키워드는 단어 경계로 매칭해
    'AI'가 certain, 'EV'가 developing 같은 영단어 속에서 걸리는 오분류를 방지."""
    k = kw.lower()
    if re.fullmatch(r"[a-z0-9&\-\s]+", k):          # 순수 영문·숫자 키워드
        return re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", hay) is not None
    return k in hay                                   # 한글 포함 키워드는 부분일치 유지

def classify_rule(text: str, title: str) -> list[str]:
    """복합어 키워드 가중 점수 분류(2026-10-20 개정): 키워드당 최고 1회 — 제목 적중 3점 ·
    첫 단락(600자) 2점 · 본문(8,000자) 1점. taxonomy 의 `negatives` 가 제목에 있으면 그 산업은
    0점(조선시대→조선, 양자면담→양자, 항공운임→항공 동음이의 오분류 방지 — 2026-10-08 재감사 교훈).
    1·2위가 동점이면 범부처 성격으로 보고 '정책·거버넌스'. 어떤 산업도 0점이면 default(미분류)를
    돌려주고 process 는 그 문서를 노트화하지 않는다(산업이 안 잡히면 산업정책 문서가 아니다).
    (예전 '먼저 걸린 산업' 방식은 본문에 스치듯 나온 단어 하나로 SMR 원전 기사가 '반도체'가
    되는 오분류를 냈다 — 2026-08-15 점수제, 2026-10-20 가중·네거티브)"""
    t_hay = title.lower()
    l_hay = text[:600].lower()
    b_hay = text[:8000].lower()
    scores = {}
    for name, spec in TAXONOMY["industries"].items():
        if any(_kw_hit(n, t_hay) for n in (spec.get("negatives") or [])):
            continue
        score = 0
        for kw in spec["keywords"]:
            if _kw_hit(kw, t_hay):
                score += 3
            elif _kw_hit(kw, l_hay):
                score += 2
            elif _kw_hit(kw, b_hay):
                score += 1
        if score:
            scores[name] = score
    if not scores:
        return [TAXONOMY["default_industry"]]
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if (len(ranked) > 1 and ranked[0][1] == ranked[1][1]
            and "정책·거버넌스" in TAXONOMY["industries"]):
        return ["정책·거버넌스"]
    return [ranked[0][0]]

def classify_llm(title: str, summary: str) -> list[str]:
    names = list(TAXONOMY["industries"].keys())
    sys = "문서를 주어진 산업 분류 중 1~2개로만 분류합니다. 목록에 없는 값은 만들지 않습니다."
    prompt = (f"산업 목록: {names}\n\n제목: {title}\n요약: {summary}\n\n"
              f"가장 적합한 산업을 최대 2개, 쉼표로만 답하세요.")
    out, _ = ask_claude(sys, prompt, model=SETTINGS["models"]["extract"], max_tokens=30)
    picked = [x.strip() for x in re.split(r"[,\n]", out) if x.strip() in names]
    return picked or [TAXONOMY["default_industry"]]

# ---------- Obsidian 노트 쓰기 ----------
def slugify(s: str) -> str:
    # 제어문자(\x00-\x1f)는 파일 생성 자체를 실패시키고(OSError),
    # 대괄호·#·^ 는 Obsidian 위키링크를 깨뜨리고(#/^ 는 앵커 구분자 — '#과찾남' 제목 사고),
    # 끝 공백은 링크 불일치를 만들므로 전부 제거.
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    # ★ 2026-11-08: 경로에 '~' 가 있으면 Claude 예약 세션의 Write 가 승인 대기로 빠져 새벽 작업이 멈춘다
    #   (10-03·06·07·31, 11-04·05 여섯 밤 실측 — 2026~2030 같은 연도 범위 제목). 새 파일명에서는 '-' 로 치환.
    s = s.replace("~", "-")
    s = re.sub(r"[\\/:*?\"<>|\[\]#^]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)[:80].strip()

def write_note(meta: dict, summary: str) -> pathlib.Path:
    """YAML frontmatter + 요약본. frontmatter가 Dataview의 '데이터베이스' 역할."""
    industries = meta["industries"]
    # 경로는 반드시 슬래시(/): 역슬래시는 ①YAML 큰따옴표 안에서 잘못된 이스케이프(\2 등)가 되어
    # Obsidian 속성 패널이 깨지고 ②위키링크가 안 열린다.
    rel = meta.get("pdf_rel", "").replace("\\", "/")
    # YAML 큰따옴표 스칼라 안의 큰따옴표·역슬래시는 이스케이프해야 한다 — 메일 From 의 "kiep" 같은
    # 따옴표가 그대로 들어가 노트 22건의 frontmatter 전체가 파싱 실패했던 사고(2026-10-21) 재발 방지
    def _yq(s) -> str:
        return str(s or "").replace("\\", "\\\\").replace('"', '\\"')
    fm = [
        "---",
        f"title: \"{_yq(meta['title'])}\"",
        f"date: {meta['date']}",
        f"source: \"{_yq(meta.get('source','').replace(chr(34), ''))}\"",
        f"source_url: \"{_yq(meta.get('source_url',''))}\"",
        f"file: \"{rel}\"",
        f"series: \"{_yq(meta.get('series',''))}\"",
        f"status: {meta.get('status','auto_rough')}",   # auto_rough(자동추출) | detailed(정밀)
        "industries:",
        *[f"  - {i}" for i in industries],
        "tags:",
        *[f"  - 정책/{i}" for i in industries],
        f"pages: {meta.get('pages',0)}",
        f"added: {datetime.date.today().isoformat()}",
        "---",
        "",
        f"# {meta['title']}",
        "",
        summary,
        "",
        "---",
        (f"> 원본 파일: [[{rel}]]"
         + (f"  |  [웹 원문]({meta['source_url']})" if meta.get('source_url') else "")
         + f"  |  출처: {meta.get('source','')}"),
    ]
    fname = f"{meta['date']}_{slugify(meta['title'])}.md"
    path = folder("notes") / fname
    # 같은 날짜·같은 제목의 다른 문서(예: WTO 본문/부속서)가 덮어쓰지 않도록 충돌 회피.
    # allow_overwrite 가 명시된 경우(정밀요약 업그레이드 등)만 덮어씀.
    if path.exists() and not meta.get("allow_overwrite"):
        n = 2
        while path.exists():
            path = folder("notes") / f"{meta['date']}_{slugify(meta['title'])}_{n}.md"
            n += 1
    path.write_text("\n".join(fm), encoding="utf-8")
    return path

def log_usage(stage: str, usage: dict, note: str = ""):
    line = (f"{datetime.datetime.now().isoformat(timespec='seconds')}\t{stage}\t"
            f"in={usage.get('in',0)}\tout={usage.get('out',0)}\t"
            f"cache_read={usage.get('cache_read',0)}\t{note}\n")
    with open(folder("logs") / "usage.tsv", "a", encoding="utf-8") as f:
        f.write(line)
