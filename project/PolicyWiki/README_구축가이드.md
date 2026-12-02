# LLM 정책 위키 구축 가이드 (Obsidian + Claude API, Windows)

> 목표: **매일 오는 메일링·내가 지정한 사이트의 정책보고서 PDF를 자동으로 모으고 →
> 문서마다 1회만 요약해 Obsidian에 쌓고 → 내가 원하는 방식으로 산업을 묶어 →
> 필요할 때 요약·설명·보고서를 뽑아내는** 개인용 지식 파이프라인.
> 설계 전반이 **토큰 최소화**를 1순위로 맞춰져 있습니다.

---

## 0. 이미 구축해 둔 것 (당신의 받은 편지함 기준)

당신의 Gmail을 분석해 **정책 뉴스레터 6개 발신처**를 찾아 자동 세팅해 두었습니다:
NABO(국회예산정책처), KIEP(대외경제정책연구원) 3개 채널, BOK(한국은행), KDI(한국개발연구원).

- `config/sources.yaml` 의 이메일 발신자 목록이 이미 채워져 있습니다.
- 최근 메일에서 **정책보고서 19건**을 추출해 `config/inbox_catalog.yaml` 카탈로그와
  `20_Notes/` 시드 노트(제목·목차·산업분류 포함, LLM 비용 0)로 만들어 두었습니다.
- `40_Reports/_카탈로그_대시보드.html` 로 한눈에 볼 수 있습니다.

**중요 개념 — 뉴스는 입구, 지식은 PDF 전문.**
메일/뉴스는 대부분 요약·링크만 담고 있어, 실제 보고서 PDF는 그 링크를 눌러 받아야 합니다.
그래서 파이프라인은 **2단계 수집**을 합니다: ① 메일/기사에서 링크를 찾고 →
② 그 상세페이지 안의 **보고서 PDF까지 따라가 다운로드**(`harvest_pdfs_from_page`).
NABO처럼 본문에 직접 PDF 링크(`download.jsp?fCode=`)가 있으면 바로 받습니다.

**지금 바로 실제 PDF 전문까지 쌓으려면(Windows에서):**
```powershell
python scripts\ingest_catalog.py   # 카탈로그의 보고서 PDF 일괄 다운로드 → 10_Raw
python scripts\process.py          # PDF 전문 요약으로 시드 노트 대체
```

수집 스크립트는 네 종류입니다:
`ingest_email.py`(메일링) · `ingest_rss.py`(NSF·WTO 등 RSS) ·
`ingest_web.py`(사이트/링크 직접) · `ingest_catalog.py`(받은편지함 카탈로그 일괄).

---

## 0-b. 요약 방식 — 유료 API 없이 2단계로 운영 (현재 설정)

이 위키는 **유료 Claude API 키 없이** 돌아가도록 설정돼 있습니다(`config/settings.yaml`의 `summary.mode: rough`).
요약은 두 단계로 나뉩니다.

- **Tier 1 · 매일 자동 (무료·무인)** — 새로 수집되는 모든 문서는 `process.py`가
  **비-LLM 추출요약**(핵심 문장 자동 선별)으로 "대략적인 내용"을 노트에 채웁니다.
  API도, 사람도 필요 없습니다. 노트 상단 `status: auto_rough` 로 표시됩니다.
- **Tier 2 · 요청 시 (정밀요약)** — 자세히 보고 싶은 문서는 **Claude(대화)에게**
  "이 문서 정밀 요약해줘"라고 요청하면, Claude가 원문을 읽어 `한줄요약·핵심내용·정책적
  시사점·키워드` 구조의 상세 노트로 업그레이드합니다(`status: detailed`).

대시보드(`00_Dashboard.md`)와 각 산업 MOC에 **"정밀요약이 필요한 문서(auto_rough)"** 목록이
자동으로 떠서, 무엇을 정밀요약 요청할지 한눈에 보입니다.

> 참고: 나중에 유료 API로 자동 정밀요약을 쓰고 싶으면 `settings.yaml`의 `summary.mode`를
> `llm`으로 바꾸면 됩니다(그때만 `.env`의 `ANTHROPIC_API_KEY` 필요). 기본은 `rough`.

---

## 1. 한눈에 보는 구조

```mermaid
flowchart TD
    A1[매일 오는 메일링<br/>Gmail] -->|IMAP| B[raw 폴더에 PDF 저장]
    A2[지정 사이트<br/>발간물 목록] -->|자동 크롤링| B
    A3[내가 던지는 링크 1건] -->|반자동| B
    B --> C[PDF 텍스트·메타 추출<br/>pymupdf · 토큰 0]
    C --> D[문서당 1회 요약<br/>Claude Haiku · map-reduce]
    D --> E[산업 자동 분류<br/>규칙 우선 → 애매하면 LLM]
    E --> F[(20_Notes<br/>요약 노트 = 토큰 캐시)]
    F --> G[Obsidian<br/>Dataview 대시보드·산업별 MOC]
    F -->|필요할 때만| H[산업/주제 보고서 생성<br/>Claude Sonnet · 요약본만 투입]
    H --> I[(40_Reports)]
```

핵심은 **"원문 PDF를 LLM에 두 번 보내지 않는다"** 입니다.
- PDF → 텍스트 변환은 프로그램(pymupdf)이 하니 **토큰 0**.
- 각 문서는 **최초 1회만** 저렴한 모델(Haiku)로 요약해 Obsidian 노트에 저장.
- 보고서를 만들 때는 원문이 아니라 **이미 만들어둔 짧은 요약 노트들만** 모아 투입.
  → 문서가 수백 건이어도 입력 토큰은 요약 몇 장 수준.

---

## 2. 왜 이 구조가 토큰을 아끼는가 (설계 원리)

| 전략 | 내용 | 효과 |
|---|---|---|
| 비-LLM 파싱 | PDF→텍스트/메타데이터를 pymupdf로 추출 | 파싱에 드는 토큰 **0** |
| 1회 요약·영구 캐시 | 문서별 요약을 노트에 저장, 재처리 시 색인으로 건너뜀 | 같은 문서 **재요약 0원** |
| 모델 계층화 | 요약·태깅=Haiku($1/$5), 최종 보고서=Sonnet | 대부분의 호출을 최저가로 |
| 요약본만 종합 | 보고서 생성 시 원문 대신 요약 노트만 투입 | 입력 토큰 **10~50배↓** |
| 규칙 기반 분류 | 키워드로 1차 산업 태깅, 애매할 때만 LLM | 분류 호출 대부분 **0원** |
| 프롬프트 캐싱 | 시스템 프롬프트/분류체계를 캐시 | 캐시 읽기 **90% 할인** |
| 배치 API(선택) | 급하지 않은 대량 요약은 배치 처리 | 추가 **50% 할인** |
| 로컬 임베딩(선택) | 관련 노트 top-K만 골라 보고서에 투입 | 무관 문서 토큰 제거 |

> 2026-08 기준 모델가: Haiku 4.5 = 입력 $1 / 출력 $5 (100만 토큰당), Sonnet 5 = $2/$10(도입가),
> Opus 5 = $5/$25. 프롬프트 캐시 읽기는 입력가의 0.1배, 배치는 전 항목 0.5배.
> (출처는 문서 맨 아래 참고 링크)

---

## 3. 사전 준비 (1회 설치)

### 3-1. 프로그램 설치
1. **Python 3.11+** — https://www.python.org/downloads/windows/ (설치 시 *Add Python to PATH* 체크)
2. **Obsidian** — https://obsidian.md/download
3. (선택) **VS Code** — https://code.visualstudio.com/ — 스크립트·설정 편집에 편리

### 3-2. Claude API 키 발급
1. https://console.anthropic.com 접속 → 로그인
2. 좌측 **API Keys** → *Create Key* → 키 복사(`sk-ant-...`)
3. 결제수단 등록(Billing). 처음엔 소액 한도로 시작해도 충분합니다.

### 3-3. 프로젝트 폴더 배치
1. 이 압축을 풀어 나온 `PolicyWiki` 폴더를 원하는 위치에 둡니다.
   예: `C:\Users\안승환\Documents\PolicyWiki`
2. **이 폴더 자체가 Obsidian Vault이자 스크립트 실행 폴더**입니다.

### 3-4. 파이썬 패키지 설치 (PowerShell 또는 명령프롬프트)
```powershell
cd C:\Users\안승환\Documents\PolicyWiki
python -m venv .venv                # 가상환경(권장)
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 3-5. API 키 등록
`.env.example` 파일을 복사해 이름을 **`.env`** 로 바꾸고 값을 채웁니다.
```
ANTHROPIC_API_KEY=sk-ant-...(발급받은 키)
```
이메일 수집을 쓸 거면 `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`도 채웁니다
(Gmail은 일반 비번이 아니라 **앱 비밀번호**: 구글계정→보안→2단계인증→앱 비밀번호에서 발급).

---

## 4. 폴더 구조

```
PolicyWiki/                     ← Obsidian Vault 루트 + 실행 폴더
├─ .env                         ← API 키 (직접 생성, 절대 공유 금지)
├─ requirements.txt
├─ run_daily.bat               ← 스케줄러가 부르는 실행 파일
├─ 00_Dashboard.md            ← Dataview 대시보드(첫 화면)
├─ config/
│   ├─ settings.yaml           ← 경로·모델·토큰절감 스위치
│   ├─ taxonomy.yaml           ← ★산업 분류 기준(자유 편집)
│   └─ sources.yaml            ← 수집 대상(사이트·이메일)
├─ scripts/
│   ├─ common.py               ← 공통 로직
│   ├─ ingest_web.py           ← 웹 크롤링 / 링크 직접 수집
│   ├─ ingest_email.py         ← 메일링 수집
│   ├─ process.py              ← PDF→요약→분류→노트
│   ├─ build_report.py         ← 보고서 생성(필요할 때)
│   └─ daily.py                ← 매일 자동 실행 묶음
├─ 10_Raw/                     ← 원본 PDF (연/월 폴더 자동생성)
├─ 20_Notes/                   ← 문서별 요약 노트 = 지식 자산
├─ 30_Industries/              ← 산업별 지도(MOC) — 반도체.md 제공
├─ 40_Reports/                 ← 생성된 보고서
├─ 90_Templates/               ← Templater용 노트 템플릿
└─ 99_Logs/                    ← 처리 색인(index.json)·토큰사용량(usage.tsv)
```

---

## 5. 설정 파일 편집법 (여기가 "내가 원하는 방식")

### 5-1. `config/taxonomy.yaml` — 산업을 어떻게 묶을지
가장 중요합니다. **산업 그룹 이름과 키워드**만 바꾸면 분류 기준이 즉시 바뀝니다.
```yaml
industries:
  반도체:
    keywords: [반도체, 파운드리, HBM, 소부장, foundry, ...]
  이차전지:
    keywords: [배터리, 양극재, 전고체, ...]
```
- 새 그룹을 넣고 싶으면 블록을 추가하고, 대응하는 MOC 파일을
  `30_Industries/그룹이름.md` 로 만들면 됩니다(반도체.md 복제 후 `industry:` 값만 변경).

### 5-2. `config/sources.yaml` — 어디서 모을지
- **완전 자동 크롤링**: `web_sources`에 각 기관의 *발간물/보도자료 목록 페이지 URL*을 넣습니다.
  스크립트가 그 페이지의 `.pdf` 링크를 찾아 신규만 내려받습니다.
  (샘플 URL은 형식 예시이니 실제 기관 페이지로 교체하세요.)
- **RSS**: 기관이 RSS를 주면 `rss_sources`가 더 안정적입니다.
- **이메일**: `email.enabled: true` + 발신자/제목 필터를 넣으면 메일링에서 자동 수집.

### 5-3. `config/settings.yaml` — 경로·모델·절감 스위치
- `vault_root`: 실제 폴더 경로로 수정(처음엔 비워두면 프로젝트 폴더를 그대로 사용).
- `models`: 요약=Haiku, 보고서=Sonnet(기본). 아주 중요한 보고서만 `--premium`으로 Opus.
- `token_saving`: 캐싱·배치·규칙분류 on/off.

---

## 6. 일상 사용법 (세 가지 시나리오)

### 시나리오 A — 링크 하나를 지금 바로 넣고 싶다 (반자동, 가장 자주 씀)
```powershell
.\.venv\Scripts\activate
python scripts\ingest_web.py https://기관.go.kr/보고서.pdf   # 다운로드
python scripts\process.py                                     # 요약·분류·노트화
```
→ `20_Notes`에 요약 노트가 생기고, Obsidian 대시보드·해당 산업 MOC에 자동 표시됩니다.

### 시나리오 B — 매일 알아서 (완전 자동)
`run_daily.bat`이 이메일 수집 → 웹 크롤링 → 처리를 한 번에 수행.
아래 8장에서 작업 스케줄러에 등록하면 매일 정해진 시각에 자동 실행됩니다.

### 시나리오 C — 보고서/요약/설명이 필요하다

**현재 구성(유료 API 안 씀)에서는 Claude에게 대화로 요청하는 방식입니다:**
- 개별 문서 정밀요약: "○○ 문서 정밀 요약해줘" → 해당 노트가 `status: detailed`로 업그레이드
- 산업 종합 브리핑: "반도체 산업 브리핑 만들어줘" → Claude가 그 산업 노트들을 종합해 `40_Reports`에 저장
- 개별 문서를 그냥 읽고 싶으면 `20_Notes`의 노트를 Obsidian에서 열면 됩니다(추가 비용 0).

> (참고) 아래 `build_report.py`는 **유료 API 모드 전용**입니다. `settings.yaml`의
> `summary.mode: llm` + `.env`에 실제 `ANTHROPIC_API_KEY`를 넣은 경우에만 작동합니다:
> ```powershell
> cd "D:\Claude\LLM 위키\산업정책\PolicyWiki"
> python scripts\build_report.py 반도체
> python scripts\build_report.py 반도체 --since 2026-01-01
> ```

---

## 7. Obsidian에 적용하기

### 7-1. Vault 열기
Obsidian 실행 → **Open folder as vault** → `PolicyWiki` 폴더 선택.

### 7-2. 플러그인 설치 (설정 → 커뮤니티 플러그인 → 제한 모드 끄기 → 탐색)
- **Dataview** — 대시보드·MOC의 표를 자동 렌더링 (필수)
- **Templater** — 수동으로 노트 만들 때 템플릿 사용 (선택)
설치 후 각 플러그인을 **활성화(Enable)** 합니다.

### 7-3. 작동 원리
- 각 요약 노트 맨 위 **YAML frontmatter**(`industries`, `date`, `source` 등)가
  Dataview의 "데이터베이스 필드" 역할을 합니다.
- `00_Dashboard.md`를 열면: 최근 문서, 산업별 문서 수, 보고서 목록이 표로 뜹니다.
- `30_Industries/반도체.md`처럼 각 산업 MOC는 해당 산업 문서를 자동 모아 보여줍니다.
- Templater를 켜면 `90_Templates/policy-note.md`로 수동 노트도 같은 형식으로 만들 수 있습니다.

### 7-4. 산업 MOC 추가하기
`30_Industries/반도체.md`를 복사 → 파일명과 frontmatter의 `industry:` 값만 바꾸면
그 산업 전용 지도가 완성됩니다.

---

## 8. 완전 자동화 — Windows 작업 스케줄러

**방법 A: 명령 한 줄로 등록** (관리자 권한 PowerShell)
```powershell
schtasks /Create /TN "PolicyWiki_Daily" /TR "C:\Users\안승환\Documents\PolicyWiki\run_daily.bat" /SC DAILY /ST 08:30
```
매일 오전 8:30에 수집·처리가 자동 실행됩니다. (경로·시각은 본인 것으로 수정)

**방법 B: GUI**
1. 시작 → "작업 스케줄러" 실행
2. *기본 작업 만들기* → 이름 `PolicyWiki_Daily`
3. 트리거: 매일 / 시간 지정
4. 동작: *프로그램 시작* → 프로그램에 `run_daily.bat` 전체 경로 지정
5. 마침. (테스트: 목록에서 우클릭 → 실행)

실행 로그는 `99_Logs\daily_run.log`, 토큰 사용량은 `99_Logs\usage.tsv`에 쌓입니다.

---

## 9. 비용 감 잡기 (예시)

가정: 하루 10건, 문서 평균 15페이지(약 1.5만 토큰) 수집.
- 요약: Haiku로 문서당 입력 ~1.5만 + 출력 ~0.09만 토큰.
  → 하루 10건 ≈ 입력 15만·출력 0.9만 토큰 ≈ **$0.15 + $0.045 ≈ 약 $0.2/일**.
- 보고서(주 2회, 요약 30건 종합, Sonnet): 회당 입력 ~3만·출력 ~0.3만 ≈ $0.09.
- **월 총액 대략 $6~8 수준** (환율·사용량 따라 변동).
프롬프트 캐싱·배치·규칙분류를 켜면 여기서 더 내려갑니다.
※ 정확한 값은 항상 콘솔의 Usage와 `usage.tsv`로 확인하세요.

---

## 10. 확장 옵션 (원할 때)

- **로컬 임베딩 선별**: `pip install sentence-transformers`, `settings.yaml`의
  `use_embedding_filter: true`. 보고서 생성 시 관련 노트만 골라 토큰을 더 아낍니다.
  (선별 자체는 로컬·무료)
- **배치 API**: 급하지 않은 대량 과거자료 일괄 요약 시 50% 할인. `use_batch_api: true`.
- **스캔 PDF(OCR)**: 텍스트가 안 잡히는 스캔본은 `ocrmypdf`로 전처리 후 raw에 넣으세요.
- **로컬 LLM 병행**: 1차 요약만 Ollama로 돌리고 최종 보고서만 Claude로 → 비용 추가 절감.

---

## 11. 트러블슈팅

| 증상 | 원인/해결 |
|---|---|
| 대시보드 표가 안 보임 | Dataview 미설치/미활성. 커뮤니티 플러그인에서 활성화 |
| `ANTHROPIC_API_KEY` 오류 | `.env` 파일명/키 확인. 파일이 프로젝트 루트에 있어야 함 |
| PDF 요약이 비어있음 | 스캔본(텍스트 없음). OCR 필요(10장 참고) |
| 크롤링이 0건 | `sources.yaml`의 목록 페이지 URL/`pdf_link_contains` 확인 |
| 이메일 수집 실패 | 앱 비밀번호 사용 여부, `email.enabled:true`, 필터 확인 |
| 같은 문서가 또 요약됨 | `99_Logs/index.json`이 지워졌는지 확인(중복 색인 파일) |

---

## 12. 참고 링크 (검증됨, 2026-08-07 기준)

- Claude 모델 개요/ID: https://platform.claude.com/docs/en/about-claude/models/overview
- 프롬프트 캐싱: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- 배치 처리(50% 할인): https://platform.claude.com/docs/en/build-with-claude/batch-processing
- Anthropic Console(키 발급): https://console.anthropic.com
- Obsidian Dataview: https://github.com/blacksmithgu/obsidian-dataview
- Obsidian Templater: https://github.com/SilentVoid13/Templater
- PyMuPDF(PDF 추출): https://pymupdf.readthedocs.io/
```
