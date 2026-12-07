---
name: policywiki-project
description: PolicyWiki 정책보고서 자동수집·요약 파이프라인의 위치·상태·설계
metadata: 
  node_type: memory
  type: project
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-11-04T17:00:00.000Z
---

사용자가 Claude 채팅으로 설계한 **개인용 정책보고서 지식 파이프라인**. Windows + Claude API + Obsidian(Dataview) 기반. 국내외 정책기관 뉴스레터/사이트에서 PDF를 자동 수집 → Haiku로 문서당 1회 요약 → 산업 자동분류 → 20_Notes 노트로 축적 → 필요시 Sonnet으로 산업별 보고서 생성. 설계 원칙은 **토큰 최소화**(PDF파싱=pymupdf 토큰0, 1회요약 영구캐시, 요약본만 보고서 투입, 규칙기반 분류).

**작업본 위치**: `D:\Claude\LLM 위키\산업정책\PolicyWiki` (원본 zip은 `C:\Users\coxc2\Downloads\PolicyWiki_1.zip`). 이 폴더 자체가 Obsidian Vault이자 실행 폴더.

**2026-08-07 세션에서 완료한 것 (A·B·C)**:
- C(코드버그): ingest_web.py `re` import 누락 수정(다운로드 NameError), Windows cp949 콘솔 크래시 방지(common.py에서 stdout utf-8 고정), KIEP 파일명 mojibake 수정(latin-1→utf-8 재디코딩), non-PDF(HWP) 파일에 extract_pdf magic-byte 가드 추가, requests timeout 60→120.
- B(URL보강): inbox_catalog.yaml의 홈페이지-only URL들을 실제 직접-PDF로 교체. KIEP=galleryDownload.es?bid=XXXX&list_no=XXXX&seq=1 (세계경제포커스 bid=0004, 오늘의세계경제 bid=0003, WEB Brief 0007, Opinion 0008), KDI=/file/download?atch_no=..., BOK=상세 view.do(harvest가 /fileSrc/*.pdf 추종).
- A(실가동): 파이썬 패키지 전부 설치 완료(Python 3.14, pymupdf 1.28.2 동작). **카탈로그 19건 전부 실제 PDF 다운로드 완료**(10_Raw, 총 90.6만자, 추출 0오류).

**요약 방식 = 유료 API 안 씀, 2단계 (사용자 결정)**:
- Tier 1(매일 자동·무료·무인): `settings.yaml` summary.mode=rough → process.py가 **비-LLM 추출요약**(common.py `rough_summary`)으로 대략 내용을 노트에 채움. status: auto_rough.
- Tier 2(요청 시): 사용자가 "이 문서 정밀요약" 요청하면 **Claude(대화, 즉 나)**가 원문 읽고 상세 노트로 업그레이드. status: detailed.
- process.py는 카탈로그 제목·발행일·큐레이션 산업분류를 우선 사용. 신규(RSS/웹) 문서만 classify_rule.

**2026-08-08 산업분류 확장 + Claude 예약자동화(A+B)**: taxonomy 17개로 확장 — 신설: 배터리·이차전지(←이차전지), 로봇(←로봇·기계), 바이오·헬스케어(←바이오·헬스), 자동차/조선/철강/양자(신규), 항공·방산(←이동수단 재편). settings.yaml에 priority_industries 11개(에너지·탄소, 반도체, AI·디지털, 배터리·이차전지, 로봇, 바이오·헬스케어, 조선, 철강, 자동차, 양자, 소재·화학). 기존 노트 8건 산업명 마이그레이션, MOC 17개 재생성, 대시보드 갱신. **Claude Code 앱 예약작업 2개 등록**: `policywiki-daily-detailed`(매일 09:00경, 우선산업 auto_rough→detailed 자동 업그레이드, 회당 최대 10건), `policywiki-weekly-briefing`(금 09:30경, 주간브리핑→40_Reports). 앱이 켜져 있어야 실행(꺼져 있으면 다음 실행 시 따라잡음). 참고: 터미널 CLI(claude.exe, C:\Users\coxc2\.local\bin)는 로그인 안 돼 있어 Windows 스케줄러 직접 연동은 불가 상태 — 사용자가 `claude /login` 하면 전환 가능. build_report.py는 유료 API 전용이라 현 구성 미사용(MOC·README 안내 수정됨).

**2026-08-08 자동화 가동**: Windows 작업 스케줄러에 `PolicyWiki_Daily` 등록됨(매일 08:30, StartWhenAvailable=놓치면 부팅 후 실행, run_daily.bat). 첫 실행 검증완료 — RSS(NSF·WTO)에서 16건 자동수집·rough노트 생성. 이때 고친 버그: classify_rule 영문 짧은 키워드(AI·EV)가 영단어 부분문자열에 걸리는 오분류(→단어경계 매칭), write_note 동일제목 파일명 충돌(→_2 suffix, allow_overwrite 플래그). Gmail 앱비밀번호 .env 입력완료(2026-08-08) — 이메일 수집 검증됨: IMAP 로그인 OK, 최근 7일 59건 중 신규 PDF 수집(KIEP 오세경·세경포, BOK 이슈노트·보도자료 등), 총 raw 46건·신규노트 12건, 해시 중복제거 작동(같은 PDF 3회 다운로드→노트 1개). 알려진 한계: 카탈로그 없는 이메일 수집분은 PDF 메타 제목이라 제목이 잘리거나 '무제'가 될 수 있음, 한글 장문은 키워드 과다태깅 경향(rough 단계 특성). sources.yaml의 web_sources(KIET·MOTIE)는 예시 URL이라 404 — 실제 발간물 목록 URL로 교체 필요.

**2026-08-10 완전 무인화**: 아침 8시 BIOS RTC 알람 자동부팅(ASRock X370M Pro4, 사용자 설정완료·작동확인) → 08:30 `PolicyWiki_Daily`를 **SYSTEM 계정으로 전환**(로그인 불필요, StartWhenAvailable 유지) → 11:00 `AutoShutdown` 작업(SYSTEM, shutdown /s /f /t 60) 자동종료. run_daily.bat에 SYSTEM 대비 수정: 사용자 파이썬 절대경로(AppData\Local\Programs\Python\Python314) + APPDATA 고정. SYSTEM 시험실행 검증완료(신규 4건 수집·노트 생성). 주의: Claude Code 앱 예약작업 2개(daily-detailed 09:00, weekly-briefing)는 앱 실행=로그인 필요라 무인 상태에선 안 돌고 다음 앱 실행 시 따라잡음 — 완전 자동화하려면 netplwiz 자동로그인 필요. 참고: 휴대폰 WOL 원격부팅은 집 네트워크 구조상 불가 판정(SKB 게이트웨이가 유선 192.168.75.x/무선 192.168.45.x 완전 격리, PC는 모뎀 직결·Wi-Fi공유기는 거실 별도) — 대안은 스마트플러그+BIOS 'Restore on AC Power Loss'.

**2026-08-10 추가**: ① 사용자가 netplwiz 자동로그인 설정(확인: AutoAdminLogon=1) + Claude 앱(MSIX, AUMID `Claude_pzs8sxrjxfjjc!Claude`) 시작프로그램 바로가기 생성 → 앱 예약작업 2개도 무인 실행 가능해짐. ② **산업통상부 수집 복구**: 2025 조직개편으로 motie.go.kr→motir.go.kr(산업통상부) 변경. 첨부 직접다운로드(/attach/down/)는 세션·Referer 붙여도 404 차단 → **RSS 전환**(feed_url `https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/rss`, POST 전용이라 ingest_rss.py에 `method: post` 옵션 추가, sources.yaml의 web_sources에서 MOTIE 제거). ③ RSS 기사 제목 버그 수정: save_article이 title_hint를 index에 저장 + process.py가 카탈로그 제목 없으면 index title 사용(이전엔 HTML <title>=사이트명이 노트 제목이 됨). 검증: 보도자료 5건 정상 제목으로 노트 생성. ④ **KIET 수집 해결**: PDF가 javascript(`filedownload(fno,menu,lang,no)`) 뒤에 있음 → 다운로드 URL은 `/common/file/userDownload?atch_no={fno}&menu_cd=&lang=&no=` 로 조립 가능(토큰은 고정이라 URL 중복제거 유효). ingest_web.py에 `crawl_kiet()` 전용 핸들러 추가(sources.yaml `handler: kiet`), 상세페이지 og:title을 index title로 저장(KIET 꼬리표 제거), percent-encoded 한글 filename 복원, 다운로드 1회 재시도 추가. 검증: 보고서 7건 수집·노트 생성. 알려진 한계: KIET 서버가 대용량(10MB+) 전송을 가끔 끊음(IncompleteRead) → 실패분은 인덱스에 안 남아 매일 자동 재시도됨.

**2026-08-11 대청소 + 변질방지 프레임워크 구축**: 사용자가 중복(raw에 같은 보고서 15회 저장, 노트 12쌍 중복)과 MOC 정리 소실, 세션마다 위키가 변질되는 문제를 지적. 조치: ①중복 전부 삭제(raw 120→83, 노트 95→83, 전부 고유 해시) ②원인 수정 — download()/이메일첨부에 **내용해시 중복검사** 추가(index.json에 `hashes` 맵), 예전엔 URL키만 검사해 추적링크가 매일 다른 URL로 같은 PDF를 가리키면 _1_2_3 누적됐음 ③`scripts/refresh_wiki.py` 신설 — 대시보드·MOC의 목록/집계를 노트 frontmatter에서 **결정론적 재생성**(에이전트 수동편집 금지), MOC의 `<!-- overview:start/end -->` 블록(Claude 작성 산업정리)만 보존 ④`scripts/check_integrity.py` 신설 — raw/노트 중복, 산업1개 규칙, index 정합, 깨진 위키링크 검사, 문제시 exit 1 + 99_Logs/integrity_last.txt ⑤daily.py 5·6단계로 둘 다 자동실행 ⑥**`D:\Claude\LLM 위키\산업정책\CLAUDE.md`가 운영 헌법** — 구조는 스크립트가/내용은 Claude가, 정밀요약은 기존 노트 제자리 덮어쓰기(파일명 변경·새 파일 금지: 과거 제목교정하며 새 파일 만들어 12건 중복된 사고), 예약작업 2개 프롬프트도 이에 맞게 갱신됨 ⑦17개 MOC에 산업별 동향정리(overview) 작성 완료, 파일명 위생(대괄호·끝공백·NFD) 정리 및 slugify 보강.

**2026-08-11 대시보드 간소화 + 데일리브리핑 체계**: 사용자 요청("대시보드 난잡·중복", "데일리브리핑 파일 + 40_Reports를 주간/데일리 폴더로 분리")으로: ①대시보드를 개요형으로 재설계 — 한눈에(통계 1줄)/최근 10건/산업별 현황표/정밀요약 대기(최신 8건만)/브리핑(데일리·주간 분리)/MOC 바로가기. **전체 문서 나열(industry-docs) 섹션 폐지**(그건 MOC의 몫) ②`40_Reports/데일리브리핑/`·`40_Reports/주간브리핑/` 폴더 분리, 데일리 파일명은 `{yy_mm_dd} 데일리브리핑.md`(사용자 지정 형식) ③`scripts/build_daily_brief.py` 신설 — 그날 added된 노트를 산업별 목록+한줄발췌로 자동 생성(비-LLM), `<!-- summary:start/end -->` 블록만 Claude가 종합 코멘트 작성(재생성 시 보존), 신규 없으면 파일 안 만듦, daily.py 5단계로 자동 실행 ④8/7~8/10 데일리브리핑 4건 백필, 8/10자에 종합 작성 ⑤예약작업 2개 프롬프트에 반영(주간은 주간브리핑 폴더 저장, 데일리 작업은 summary 블록 보강 추가).

**2026-08-11 새벽 3시 체제로 전면 이동 (사용자: PC를 03:00 자동기동, ~04:00 종료 예정)**: 03:05 `PolicyWiki_Daily`(수집 전체+전날 밀린 메일 catchup) → 03:17경 Claude `policywiki-daily-detailed`(cron 03:10, 정밀요약+데일리 종합 작성, 메일 안 보냄) → 금 03:32경 `policywiki-weekly-briefing`(메일 안 보냄) → **03:50 `PolicyWiki_Mail`(신규 Windows 작업, run_mail.bat → send_brief_mail.py all, PC 종료 10분 전 발송)**. PolicyWiki_Daily 트리거 변경은 관리자 권한 필요해 UAC 승인으로 처리함(schtasks /change). 테스트 발송 완료: '26_08_10 데일리브리핑' → policy_research@kiat.or.kr 성공(2026-08-11). 주의: Claude 예약작업은 새벽에 앱이 실행 중이어야 정시 실행 — 아니면 다음 앱 실행 때 따라잡고, 03:50 메일은 종합 없는 목록판이라도 나감. **04:00 종료는 Windows 작업 `AutoShutdown_4AM`(SYSTEM, 매일 04:00, shutdown /s /f /t 60)로 등록됨. → 2026-12-08 사용자 지시로 트리거를 04:30 으로 늦춤(이름은 그대로, 관리자 권한에서만 보임 — 정밀요약이 04:00 직전까지 도는 날이 있어서). 기존 11:00 `AutoShutdown` 작업은 사용자 지시로 삭제(2026-08-10 밤). netplwiz 자동로그인 실패 원인은 Microsoft 계정이라 PIN이 아닌 MS 계정 암호를 넣어야 했던 것 — 사용자가 재설정해 해결했다고 확인(8/10 아침엔 이 문제로 로그인 화면에 멈춰 09:07 정밀요약이 안 돌았음).

**2026-08-11 브리핑 메일 자동발송**: `scripts/send_brief_mail.py` 신설 — SMTP(smtp.gmail.com:465, .env의 GMAIL_* 계정)로 브리핑을 발송, **LLM 토큰 0**. 제목=파일명, **md 파일 첨부 방식**(본문 삽입은 하이퍼링크가 죽어 사용자 지시로 폐기, 본문엔 안내 1줄만). 데일리브리핑 목록에서 정밀/대략 표기도 사용자 지시로 제거(형식: `[[노트]] (출처) — 한줄요약`). 수신자는 settings.yaml `briefing_mail.to`(policy_research@kiat.or.kr, enabled: true). 재발송 방지: 99_Logs/mail_log.json에 파일 경로 키로 기록(기존 8/7~8/9 데일리+8/8 주간은 기준선 처리해 발송 안 함). 흐름: 09:07 Claude 작업이 데일리 종합 작성 후 `send_brief_mail.py daily`, 금요일 작업이 `weekly`, daily.py 8단계 catchup이 전날 놓친 것 발송. Claude는 메일 내용을 쓰지 않음(스크립트 전용) — CLAUDE.md에 명문화.

**2026-08-23 추가 (사용자 후속 지시)**: ①서브에이전트는 다시 **Fable 기본**(Sonnet 은 한도 비상시만). ②무인 권한 실증: 1회성 예약작업(fireAt)으로 Write/Edit/Bash 무승인 실행 확인(`perm_test.txt`=EDIT_OK) → 3중 settings 수정이 유효. ③메일 누락 점검: Gmail 9일치(KIEP 4·BOK 3·KDI 1·NABO 0)와 대조 — KIEP·BOK 은 이미 수집됨, **KDI 왓츠업 링크만 누락** → 원인은 KDI 페이지가 PDF 를 `<a href>` 없이 JS(`download?atch_no=`)로 제공 → `harvest_pdfs_from_page` 가 HTML 원문 정규식으로도 URL 수집하도록 보강, 경제동향 8월호 회수(영문판은 중복으로 제거). ④**"KDI 20~30건 묶음 메일"은 이 Gmail 에 안 옴** — 사용자에게 재구독/전달 안내. ⑤교차출처 중복 3중 방어(해시·정규화제목·integrity 검사) 명문화. 참고: 카페 클리핑 필터 실동작 확인(10건 중 9건 제외).

**2026-08-23 "일주일이 무의미했다" 전수 진단·수리**: 8/18~23 수집·발송은 매일 돌았으나 **Claude 층(정밀요약·종합·주간브리핑)은 7일 연속 사망** — 세션 jsonl 분석 결과 매일 03:17 시작 → Read/일부 Bash 는 되고 **Write 호출에 tool_result 가 영영 없음** = 승인 대기 hang → 04:00 종료 사망. 원인: 프로젝트 `.claude/settings.json` 의 allow 가 새벽 세션에 적용 안 됨(앱이 기록한 `settings.local.json` 의 Bash 패턴만 적용되던 것). 조치: `settings.local.json` + 프로젝트 `settings.json` + 사용자 전역 `~/.claude/settings.json` 세 곳 모두에 allow 목록 + `defaultMode: acceptEdits`. 내용 문제: 카페 **뉴스클리핑 88건**이 위키·브리핑을 뒤덮음 + 글/첨부·부서명변형 중복 + 쓰레기 제목(www.kiep.go.kr, The opinions…, (붙임 2) 통계표). 조치: ingest_navercafe 에 `is_clipping()`(언론사 링크≥2 또는 헤드라인 이어붙임 제목) 제외·첨부 있는 글은 첨부만 저장(url 은 skip 등록), process.py `similar_existing()` 제목유사 중복 차단(접두·부서명 정규화, 유사도 0.9), `_clean_title` 도메인/면책문구/붙임 블랙리스트. 정리: 잡음 노트 50건 삭제(클리핑 36·글첨부중복 13·제목중복 1), 브리핑 6일치 재생성, 우선순위 백로그 17건 Sonnet 에이전트 정밀요약, 8/21 주간브리핑 소급. **자가진단**: send_brief_mail 이 종합 없는 브리핑 발송 시 ⚠️ 경고를 본문 상단에 삽입 + 99_Logs/health.log. 교훈: 무인 작업은 '실행됨' 기록만 믿지 말고 산출물(종합 존재·detailed 증가)로 확인해야 한다.

**2026-08-17 이틀 공백 복구 + 자가치유 보강**: 8/16·17 새벽 03:17 Claude 작업이 또 무산(수집·발송은 정상) — **원인은 Fable 사용량 한도 추정**(같은 시기 세션 에이전트도 "Fable 5 limit" 에러로 중단; Sonnet 모델 에이전트로 우회 성공). 조치: ①이틀 백로그 16건 Sonnet 에이전트로 정밀요약(뉴스클리핑 제목 "뉴스클리핑: ..." 규격화) → **우선순위 미정밀 0건, 정밀 총 85건/148** ②브리핑 종합 2일치 소급(15·16일) ③**빈 제목 링크 사고**: 카페 글 제목이 `#`으로 시작(#과찾남) → 위키링크가 앵커로 해석돼 깨짐+유령노트 → slugify 에 `#^` 제거 추가, 해당 노트·raw 개명 ④**raw 중복 재발 근본 대책**: 8/15 새벽 lost-update 로 해시맵에서 빠진 항목이 다른 URL 재수집을 유발 → daily.py 0단계 `rebuild_hash_index()`(10_Raw 실물 기준 매일 재구축, 자가치유) 신설 ⑤메일 정밀요약 첨부 dry-run 검증(26_08_16, 첨부 9건). 교훈: **새벽 Claude 작업은 구독 사용량 한도에 취약** — 실패해도 다음날 카탈로그/브리핑 재발송 구조가 받쳐주지만, 한도 상습 도달 시 앱 기본 모델 하향(Sonnet) 검토를 사용자에게 안내함.

**2026-08-15 저녁 대개편 (사용자 5개 지시: 정밀요약 재가동·노트 품질·MOC 매일 갱신·대시보드 개선·메일 첨부)**: ①정밀요약 백로그 16건 완주 → **우선순위 12개 산업 정밀요약률 100%**(전체 131건 중 정밀 69). 중단 원인은 기존 권한 문제 + 하루 10건 한도에 밀린 8/9~11 잔여분 방치 ②노트 품질: 일본어 문서 요약 실패(문장추출기 한글·영문만 인식) → `_WORD`에 CJK 추가+`。` 분리 보정+`_hangul_ratio` CJK 포함(일어→한국어 기계번역 작동), 첨부파일명 잡음("xxx.pdf [441KB]") 필터, 잡음 노트 6건 재생성 ③**MOC 매일 갱신 체제**: 17개 MOC overview 전면 재작성(형식: 한눈에/주요 흐름/관전 포인트/_정리 기준_), 일일 예약작업 6단계로 "그날 브리핑에 실린 산업 전부 갱신" 명문화 ④**대시보드 재설계**: 산업별 현황 확장표(문서/정밀/7일신규/최신문서), `<!-- trend -->` 전체 동향 블록(Claude 매일 갱신, refresh_wiki 보존), **표 앞 HTML 주석 금지**(Obsidian 이 표를 렌더링 안 함 — 마커는 trend 만 유지) ⑤메일: 데일리브리핑 발송 시 그날 정밀요약 노트 md 자동 첨부(≤15)+본문에 '제목—원문 URL' 목록(send_brief_mail._brief_detail_notes). 비고: Fable 사용량 한도로 에이전트 1개 중단 → **Sonnet 모델로 재시도 성공 패턴** 확보.

**2026-08-15 네이버카페 수집기 가동 (`scripts/ingest_navercafe.py`)**: 회원 전용 카페(`cafe.naver.com/rnd`, R&D 정책 카페)를 **쿠키 세션 방식**으로 수집(ID/PW 로그인은 네이버 봇차단+보안상 금지 — CLAUDE.md 명문화. 쿠키는 .env NAVER_NID_AUT/NAVER_NID_SES, 만료 시 로그 경고→재로그인 후 값 교체). daily.py 3.5단계: ArticleListV2 JSON 목록→신규 글 본문 .html 저장+첨부 PDF(해시 중복차단)→기존 노트·브리핑·정밀요약 흐름 합류. **첫 수집 검증 완료**: 글 10건+첨부 PDF 6건→노트 16건(지식재산 경영인증, 일본 가스시스템 개혁, 日 문부과학성 Science for AI, LP성장펀드 1조, AI반도체 혁신조달 등). 구현 교훈: ①첨부 name 은 표시용 말줄임이라 응답 Content-Disposition 의 실제 파일명 사용 ②해시 중복이어도 url 키는 등록해야 재조회 안 함 ③글 단위 skip 이라 기존 글의 새 첨부는 안 잡힘(한계). sources.yaml naver_cafe: menus 비우면 전체 최신글, max_new_per_run: 10.

**2026-08-15 이상기간(8/12~15) 소급 정리 완료 (사용자 지시 "이상 생긴 때부터 다시 정리해서 추가")**: ①우선순위 주제 14건 병렬 에이전트 정밀요약(분류 교정 포함: UAS관세·국방AI·북한군수→항공·방산 3건 신설, 테라파워SMR·석유수급·인도E&P→에너지·탄소, ICT동향→반도체, 폴리실리콘→소재·화학, 7대SEED·사업재편→정책·거버넌스) ②데일리브리핑 4일치(8/12~15) '오늘의 종합' 소급 작성 + 개명노트 중복수록 3건 제거 ③MOC 9개 산업 overview 에 '8월 2주 갱신' 단락 추가 ④완성본 8/12·13 재발송(--force), 8/14·15는 익일 03:50 자동 재발송(recent-2 해시 규칙). 주의: 노트 개명 시 이미 생성된 브리핑의 수록 링크도 함께 치환해야 함(안 하면 ledger 가 개명 노트를 미수록으로 오인해 다음 브리핑에 중복 수록됨 — 이번에 실제 발생).

**2026-08-15 자동화 4일 공백 진단·수리 (사용자: "자동화가 안 되고 산업부만 쌓임, KDI 수십건이 정리 안 됨")**: 근본원인 5개 — ①**Claude 예약작업이 무인 새벽 실행에서 도구 권한 승인창에 걸려 매일 무산**(세션이 첫 Write/PowerShell에서 멈춘 채 04:00 종료로 사망 → 정밀요약·종합·주간브리핑 나흘 0건). 해결: `D:\Claude\LLM 위키\산업정책\.claude\settings.json`에 permissions.allow=[Read,Glob,Grep,Edit,Write,Bash,PowerShell] ②**KDI 왓츠업(주1회 목, newsletter@kdi.re.kr)의 모든 링크가 stibee 추적링크(경로에 base64)** → unwrap_tracking에 base64 해제 추가 + looks_like_pdf_link에 "atch_no=" 인정(KDI는 링크텍스트가 논문제목) + pub_no 힌트, harvest_max_links 6→10. 검증: 북한경제리뷰 4건 수집 성공 ③**ingest_email의 stale index 덮어쓰기(lost update)** — 메일 루프가 오래된 idx 복사본을 저장해 download()의 url/hash 기록을 지움 → _1 중복 재발의 진짜 원인. 메일마다 load_index() 재로딩으로 해결 ④IMAP EOF 크래시로 그날 수집 중단(8/12) → fetch당 재접속·재시도, 메일 1통 실패 무시 ⑤KIET 대용량(20MB+)은 서버가 ~12MB/60초에서 강제절단 — Range도 무시라 수복 불가 → **3회 실패 시 포기 + 99_Logs/manual_fetch_needed.txt 기록**(2건 등록, 브라우저 수동 수집 필요). 부수 수리: classify_rule을 점수제(제목 3점+본문 1점, argmax)로 교체(SMR→반도체 같은 오분류 14건 재분류), PDF 제목 클리너 일원화(제어문자·hex(EUC-KR) 복원·낱글자 자간(특/별/대/담)·파일명 우선 휴리스틱), slugify 제어문자 제거(OSError 크래시 방지). 밀린 주간브리핑(2026-08-14) 작성·발송. 교훈: **예약작업은 등록 후 반드시 무인 권한(허용목록 or Run now 승인 저장)을 확인할 것.**

**2026-08-11 브리핑 날짜 규칙 확정 (사용자)**: "새벽 3시 작업이 수집하는 건 전날 도착분이므로 **브리핑은 전날 날짜로 만들어 보내야 한다**" — build_daily_brief.py 전면 개정: `target_day()`=06시 이전 실행이면 전날, 수록 기준은 added 날짜가 아니라 **"아직 어떤 데일리브리핑의 '## 수집 문서' 절에도 안 실린 노트 전부"**(브리핑 파일 자체가 수록 이력 — 별도 상태파일 없음, PC 하루 꺼져도 누락 없음). 명시 날짜 인자로 실행하면 기존 수록 목록 유지 재생성. send_brief_mail: catchup(03:05)은 오늘·어제 데일리 스킵, all(03:50)은 **최근 2일분에 한해 발송 후 해시가 바뀐 브리핑을 재발송**(새벽 병합·종합 작성 반영). 예약작업 프롬프트에 날짜 개념 명시.

**2026-08-11 마무리 정비 (사용자 4개 지시)**: ①우선순위 산업에 **항공·방산 추가(총 12개)** — 정밀요약 자동화는 우선순위 산업만, 비우선순위는 auto_rough 유지(요청 시만 정밀). ②**비한국어 요약 한글화를 Claude→파이썬 기계번역으로 전환**: common.py `koreanize_rough()`(deep-translator, 구글 무료 엔드포인트, LLM 토큰 0, 실패 시 영문 유지)를 process.py rough 단계에 삽입 — 예약작업의 한글화 단계 제거. 기존 34건은 에이전트 한글화 완료본 유지(기계번역보다 고품질). ③MOC 템플릿에서 운영 안내문 2종(자동생성 문구, "산업 브리핑 만들어줘" 안내) 제거, 헤딩 "📌 동향 정리"로 단순화. ④8/11 데일리브리핑 실발송 시작(policy_research@kiat.or.kr, 첨부 방식). 참고: 16진수 제목이던 BOK 노트는 에이전트가 시프트 해독으로 실제 제목 복원("BOK 경제연구 제2026-13호: Good Housing Booms, Bad Housing Booms").

**2026-08-11 노트 품질 대수리 (3건 사용자 지적)**: ①**속성 깨짐 원인 = frontmatter `file:` 의 역슬래시 경로** — YAML 큰따옴표 안 `\2` 가 잘못된 이스케이프라 frontmatter 파싱 실패 → Obsidian 속성 패널 미표시(8/8 이후 노트 58건). 슬래시로 전량 교정 + write_note 가 항상 `/` 출력하도록 수정. 83건 전부 YAML 파싱 검증 통과. ②**"629R.pdf 못 읽음" = 역슬래시 위키링크가 안 열려서**(파일은 정상 PDF). 부작용: 깨진 링크 클릭 시 Obsidian 이 0바이트 유령노트(`629R.pdf.md` 등 5개) 생성했었음 — 삭제, check_integrity 의 0바이트 검사가 이걸 잡음. ③**HTML 원본은 Obsidian 열람 불가** → process.py 에 `html_companion()` 추가: 추출 본문을 `{stem}.md` 사본으로 저장하고 노트가 사본을 링크(기존 html 노트 35건 백필). ④**영어 auto_rough 요약 34건 한글화**(병렬 에이전트 3개, frontmatter·파일명 불변, `## 대략 요약` 한국어 불릿 + `## 키워드` 교체) + 일일 예약작업에 한글화 단계(최대 15건/일) 추가. ⑤데일리브리핑 양식 개정(사용자 지시): 헤더 안내문·`<!-- summary -->` 마커 제거, '## 오늘의 종합' 헤딩 기반 보존으로 전환, 목록에 원문 URL 하이퍼링크 명기(`[[노트]] ([출처](url)) — 한줄요약`). 테스트 발송 종료 선언, 8/11부터 실발송 운영.

**2026-08-07 현재 상태**: 19건 rough 자동요약 노트 생성완료 후, 사용자 요청으로 **19건 전부를 내가 상세요약(detailed)으로 업그레이드 진행**(서브에이전트로 원문 통독→노트 작성). 산업 MOC 13개 생성(30_Industries), 대시보드에 요약상태 뷰 추가.
주의: KDI AI 항목(왓츠업 Vol.78)의 매핑 PDF는 2023년 원보고서(pub_no=18370)라 발행연도 불일치 — 추후 정확한 원문으로 교체 가능. build_report.py로 산업별 보고서 생성 가능(그건 llm 모드 필요).

**2026-08-31 (심야 세션)**: ①웹사이트 개편 — 사이드바 산업명만 표시, 대시보드에 사이트 전용
'산업별 원문 모음' 섹션(전 문서 원문 링크, 산업·최신순), 원문/외부 링크 새 탭(newtab.js),
NFC/NFD 한글 파일명 링크 버그 수정. ②메일 개정(사용자 지시) — 데일리브리핑 메일은 브리핑 md
하나만 첨부, 본문에 '오늘의 종합' 전문+수록 문서 '제목—원문 URL' 전체 목록(50건 초과는 "외 N건").
③**KDI 경제정책정보 해결** — 그 묶음 메일은 이 Gmail 에 안 옴(전 메일함 재확인). 구독 대신
`ingest_kdi_policy.py` 신설: eiec.kdi.re.kr 3개 목록(domestic/international/material — material 만
`num=` 파라미터) 크롤 → '원문보기'(a.related_go) 원 기관 페이지에서 PDF 2단계 수집, 없으면 eiec
본문 저장. **다운로드 전 제목 유사 사전차단**으로 타 기관 중복 원천 봉쇄(실동작: 지식재산처
보도자료·창업기업동향·KREI 마늘 등 스킵 확인). 교훈: 목록 제목 꼬리 '기관 YYYY.MM.DD [Np]'
분리 정규식에서 기관명은 `\S{2,25}` 한 토큰만(공백 포함 `.{1,29}?`는 제목을 잘라먹음 — 실제 사고,
109건 재수집으로 복구). NBER/CEPR/ADB/IMF/OECD/RAND 는 봇 403 → eiec 본문 fallback 으로 수록됨.
④BOK RSS 2종 추가(주력산업 모니터링 B0000357, 국회 업무보고 P0002432 — 사용자 제공).
⑤스크래치패드에 stdlib 같은 이름 파일(inspect.py) 만들면 안 됨 — 파이썬 스크립트 실행이 깨짐(실제 사고).
⑥새벽 1시 세션 주의: '오늘 03:05 작업 미실행'처럼 보이는 건 아직 시각이 안 된 것일 수 있음 — Get-Date 먼저.

**2026-10-07 (카페 중단·제목 한글화·원문 레퍼런스)**: ①네이버카페 수집 중단(enabled:false, 노트 유지)
②비한국어 제목은 **수집 시점 즉시** '한글 (원제)' — process 에 내장. 교훈: 새벽 제목 변환이 CJK 한정
조건이라 영문 제목 563건이 방치돼 있었음(조건 제거) ③원문 레퍼런스 의무화 — 유럽의회 mailbody 노트
45건에 europarl 원문 URL 주입(+본문 꼬리 '웹 원문'), AI 검색 출처에 '원문↗' 링크(metadata u, 해시에
URL 포함시켜 전량 재업서트 유도). manual 투입 9건은 URL 없음(원본 파일 참조만 — 정상).
**사고·교정**: 첫 주입이 '본문 첫 europarl 링크'라 45건 전부 공통 뉴스룸 홈 링크
(news/en/press-room)가 됐고 integrity '같은 source_url 중복'에 걸림 → `ingest_email.
europarl_article_url`(기사 ID 별 묶음 + 제목↔slug 토큰 대조 + 다국어 발행 빈도 5회+,
확신 없으면 빈값)로 재추출해 43건 기사 URL·2건 빈값 복원, integrity 이상 없음. 교훈:
**메일 뉴스레터의 '첫 링크'는 거의 항상 공통 헤더 링크다 — 제목 대조 없이 쓰지 말 것.**

**2026-10-07 (동향워치 기준 정렬)**: 10월호 KIAT 동향워치로 골드스탠더드 확정 — 분야(AI 31·기후에너지
17·반도체 13·IoT 11·미래차·로봇…), 기관(MIIT·WEF·DOE·CAICT·맥킨지·CSIS·RAND·미쓰비시종연·JETRO·ITIF).
corpus 2,035건 채점(경계 영문약어+네거티브 토픽) → 무관 후보 98건 중 81건 삭제(17건 오탐 보호: NSF
혁신엔진·METI 배터리포털·EU CRA·ITIF 규제·중국 발개위 원가규정 등). **relevance_keywords 화이트리스트**
신설(보도자료성 소스 한정, 30p+ 면제) + 민생·사회 전역 블랙리스트 확대. 교훈: ①짧은 영문 약어(AI·EV)는
단어경계 필수(아니면 said/chain 매칭) ②화이트리스트는 연구보고서에 걸면 안 됨(제목 무신호 정책연구 존재)
③사용자 기준 = 산업기술 정책, 거시금융 학술·한은 국감자료·민생 행정은 전부 범위 밖.

**2026-10-08 (예약작업 모델 Opus 5.5 고정)**: 사용자 질문 "정밀요약 모델이 뭐야" → 세션 jsonl 역추적:
새벽 예약작업은 앱 기본 모델을 따라 Opus 5(8/9~9/22)→Opus 5.5(9/23~29)→Fable 5.1(9/30~)로 바뀌어
왔고, 대화 세션은 Fable 5(한도 시 Sonnet 5 임시 — 8/15·17·23). 사용자 지시로 Opus 5.5 고정.
**실측 결론**: settings(.local).json `model` 키는 예약 세션에 무시됨(더미 1회성 작업이 Fable 5.1 로
실행) / **SKILL.md 머리말 `model: claude-opus-5-5` 는 적용됨**(2차 더미 실행 Opus 5.5 확인) →
`policywiki-daily-detailed` SKILL.md 에 적용, settings 의 model 키는 되돌림. 주간브리핑 작업은
미고정(앱 기본). 검증 기법: fireAt 더미 작업('OK'만 답하기) → `~/.claude/projects/<proj>/<세션>.jsonl`
의 "model" 필드 grep. 교훈: 앱 설정이 어디에 적용되는지는 문서보다 더미 실행 실측이 빠르고 확실하다.

**2026-10-08 (정밀요약 백로그 382건 정리·일괄 정밀요약)**: 사용자 "필터 기준으로 필요없는 건 제외하고
나머지 전부 요약" → 필터 드라이런 3회 반복(1차 151 제외 → 키워드 보강 후 과구제 38건 → AI 복합어·행사
패턴으로 재조정 132 제외) + 유지분 250건 수동 전수검토에서 151건 추가 제외(KDI 해외연구 학술 초록이
범용어 'technology/standard/에너지' 로 통과) = **282건 삭제**(816파일, 브리핑 30일치 재생성), 잔여 97건을
에이전트 11개(대형 1건=1에이전트, 소형 15건/배치)로 정밀요약. 발견: ①ITIF 기사 2건의 원본이 기사 인용
외부 PDF(슘페터 원서 460p, OECD 2000 논문)였음 → `ingest_web.same_org` 가드(정부 접미사=한 조직,
extra_pdf_hosts/allow_external_pdfs 예외) + 2건 삭제·기사 URL 색인 삭제로 재수집 유도 ②bash
`while read` 는 끝 개행 없는 마지막 줄을 버림(배치 1건 유실) — 파이썬으로 처리 ③YAML `>-` 접힘이
`|` 뒤 공백을 끼워 각 줄 첫 키워드가 약화 → process 에서 정규화. 교훈: **화이트리스트는 1차 필터,
학술·보도자료는 사람/Claude 2차 판단 필수** → 새벽 SKILL 에 offtopic_candidates 기록 단계 추가.
**최종 결과(10-08 13:53)**: 백로그 97건 전부 detailed(에이전트 세션 한도 중단 2회 → 재배분 재투입으로 완주) + 당일 신규 유입 16건 중 무관 5건 삭제·11건 detailed → 대시보드 '정밀요약 대기 0건', detailed 664/auto_rough 1,029, integrity 이상 없음. 새벽 Claude 결번 3일(26_10_05~07)의 '오늘의 종합' 수동 백필. 사이트 2회 재배포. 에이전트 배분 교훈: 대형 1건=1에이전트, 소형 3~6건/에이전트가 한도·종료 사고에 가장 강함(15건 배치는 중단 시 손실 큼).
**2026-10-08 전 산업 재감사**: 사용자 "조선에 한글날이 들어있다, 모든 산업군 다시 살펴 필요없는 건 지우고 재배열" →
1,693건 6묶음 전수 검토(제목 기준, 산업별 덤프 → 인덱스 결정 파일 audit_decisions.py) → 1,054건 삭제·106건 재분류,
잔존 639건(detailed 비중 급상승). 거시경제·금융 340→38, 과학기술·R&D 318→~90, 통상·무역 383→~150. taxonomy
bare 키워드(조선·양자·항공·요소) 복합어로 교정. 교훈: ①수집 폭을 넓힌 소스(DBT·DSIT·CRS·UKRI·NSF)는 기관의 모든
게시물이 들어와 90%가 잡음 — 소스별 include 패턴이 필요 ②교차출처 중복은 '풍부한 쪽(첨부 PDF)' 유지 ③감사 결정은
인덱스 파일로 남겨 재현 가능하게.

**2026-10-20 수집 필터 v3 + 전량 정밀요약(사용자 승인 5건 전부)**: 근거 — 12일간 유입 31건/일(KDI 60%), 새벽 15건 용량으로
대기 326건 누적, 통과분에 다회용 컵·개인정보 생활 실천 등 잡음; 재감사 소스 잡음률 KDI 77·DBT 95·DSIT 88·CRS 88·UKRI 94·
WTO 86·유럽의회 78%. 설계 — 게이트①(제목·메타: 전역 제외 + 소스별 include + KDI 발행기관 allow/deny) → 게이트②(본문: 복합어
신호 제목1 or 본문2종, KDI 비지정 기관은 둘 다; 미분류·거시 비허용·기후부 비에너지 탈락) → 게이트③(새벽 Opus 2차 판단 → drop_note.py
표준 삭제). 중단 소스: NSF·UKRI·DBT. 분류기: 복합어+negatives+가중(3/2/1)+동점→정책·거버넌스. 전 산업 전량 정밀(상한 40),
≤3p 압축형 포맷. 교훈: ①Bash 히어독은 `\`를 접으므로 정규식 든 설정은 Edit/Write 도구로만(settings.yaml 깨짐 사고)
②화이트리스트는 '기관·유형·복합어' 3축이어야 함 — 범용어 1축은 60%가 뚫림 ③분류 전에 요약하면 탈락 문서에 번역 토큰 낭비.
소급 결과: retro_filter.py 드라이런 3회(필터 보정: 2글자 토큰 '기부'→중기부 오매칭, 허용규칙 'KDI'가 소스명에 걸림, 부처는 차단이
아니라 조건부로 환원) 후 --apply → 삭제 174·재분류 28·유지 124, integrity 이상 없음(686건). 잔여 152건은 에이전트 2파(10+12)로
압축형(≤3p, 8건/배치)·표준형(4~29p, 5건/배치) 일괄 정밀요약. 재발 사고: 삭제 노트를 참조하는 다른 노트 본문의 위키링크가 브리핑
재생성 시 되살아남 → drop_note 가 20_Notes 본문 링크도 치환하도록 보강.

**2026-09-15 (대기열 전수 선별)**: 정밀요약 대기 387건을 전수 검토해 **251건 삭제**(일반뉴스·행사·
수상·의전·민생잡보·산업 무관 학술논문·정기통계·부실). 재발 방지: settings.yaml
`global_exclude_title_patterns`(전 소스, process 적용) + WH/CRS 피드 제외 패턴 + CSIS
skip_older_days 60(2010년대 행사 유입) + 유럽의회 예고성 메일 제외 + Fraunhofer 피드 제거.
Vectorize 대량 삭제는 100건 단위(251건 일괄은 실패). 사용자 큐레이션 기준: **정책·법령·제도·
산업기술 동향만** — 의심되면 빼는 쪽. 잔여 대기열 ~135건은 새벽 15건/일로 소화(~9일).

**2026-09-15 (소스 큐레이션)**: 사용자 지시 — ①과기일보 수집 중단+전량 삭제(45건, 일반 과학기사)
②JETRO 단순 경제지표 단신(케냐 CPI 등) 제외 필터 + 기존 5건 삭제. crawl_listing 에
exclude_title_patterns 지원 추가. 소스 추가 시 교훈: **해외 뉴스성 소스는 '정책 관련성' 필터를
처음부터 달 것** — 사용자 기준은 '정책·법령·제도'이며 일반 기사·지표 속보는 잡음.

**2026-09-14 (AI 검색 구축)**: 사이트에 RAG 챗봇 완성 — Cloudflare 무료 티어(bge-m3 임베딩 1024d +
Vectorize `policywiki-notes` + llama-3.3-70b, Pages Function `/api/ask`), 노트 1311건 색인, 답변에
[번호] 출처 인용, '검색만' 모드 별도. 사용자 토큰에 Workers AI·Vectorize Edit 권한 추가함.
증분 색인은 publish_site 끝에 자동(배포 실패 방지용 바인딩 폴백 내장). 실측: "최근 AI 동향" 질문에
11초, 12건 근거 다단락 브리핑. 주의: ①bge-m3 REST 배치 400 시 이등분 탐색 ②구글 번역(m/gtx 모두)은
하루 사용량 소진되면 다음날까지 차단 — 대량 번역은 하루 나눠서 ③mailbody/승격 PDF 처럼 process 밖에서
raw 를 만들면 **반드시 processed 에 등록**해야 재노트화 안 됨(9/14 새벽 중복 6건 실사고) ④'_1' 접미
일괄 삭제 금지 — 정당한 슬러그 충돌 파일도 _1 을 씀(과기일보 3건 오삭제→원문 재수신 복원).

**2026-09-14 (대형 보고서 요약 품질)**: 사용자 지적 — NAFI(국회미래연구원) 133p 보고서의 '정밀요약'이
실은 KDI eiec 소개문(1p) 기반이었음. 원인: NAFI 류 사이트는 PDF 를 JS(cmmn_file_down)+pdf.js 뷰어
(/pdf/viewer.do→/pdfStreaming.do) 뒤에 숨겨 하베스트 0건 → eiec 본문 fallback. 수리: ①page_pdf_links 에
따옴표 안 상대경로 .pdf URL 패턴 추가 ②download() 에 **pdf.js 뷰어 래퍼 해제**(비-PDF 텍스트 응답이면
viewer.html?file=·Streaming URL 1단계 추적; 텍스트 판정은 <html> 태그가 아니라 널바이트 부재 — 조각
HTML 대응) + PDF 아니면 저장 거부 ③rough 문장수 페이지 비례(7+pages//8, 최대 24) ④KDI 소개문 기반
노트 103건 재하베스트 → 원문 승격 4건(대부분은 원문 무PDF/차단 — 정직한 수치) ⑤대형 auto_rough 146건
요약 확대 재생성 ⑥**정밀요약 대상에 pages≥30 산업 무관 추가**(새벽 15건/일, 대형 우선 — 백로그 ~80건은
1주 내 소화) + 12건은 즉시 에이전트 백필. 교훈: '정밀요약이 이상하게 얕으면 원문이 소개문인지 의심'.

**2026-09-14 (다국어 인식 수리)**: 일본 IPA 22건이 완전 모지바케(charset 헤더 없는 응답을 requests 가
ISO-8859-1 로 디코딩) → ingest_web 에 decode_html/smart_text(헤더→meta→charset_normalizer) 신설,
fetch_text·save_article·crawl_listing 전부 경유. 깨진 22건은 source_url 재수집으로 복구(연도 색인
페이지 3건은 삭제, IPA item_pattern 에 index 제외). 구글 /m 번역 IP 차단은 **gtx 폴백**
(translate.googleapis.com/translate_a/single?client=gtx — 무키·줄바꿈 보존)으로 해결: 영문·일문 잔량
110건 일괄 한글화 + 비한국어 제목 26건 '한글 (원제)' 병기(koreanize_backlog 에 제목 번역 내장).
교훈: 언어 문제는 ①인코딩(모지바케) ②번역 실패(원어 잔류)를 구분해 진단할 것.

**2026-09-13 (카페 중복 차단 강화)**: 카페 글=부처 자료 재공유가 많다는 사용자 지적 → ①_norm_title 에
카페 장식 제거(배포시점·해시태그·서명꼬리·붙임표기 — 요일은 반드시 괄호 동반 조건: '2026.2월'의
'월'이 요일로 오인돼 BOK 노트가 오삭제된 실사고, .site/src 빌드 사본에서 복원) ②숫자 가드 완화
(한쪽만 숫자면 유사 비교 진행) ③ingest_navercafe 에 첨부·글 모두 similar_existing 사전 차단
④소급 정리 3건. 교훈: **삭제성 정리는 .site/src(퍼블리시 빌드 사본)가 사실상의 백업** — 실수 복원 가능.

**2026-09-13 (12일 무인운영 점검·정비)**: 골격(수집→종합→메일→배포)은 12일 연속 무결(9/7 새벽
Claude 1회 결번도 ⚠️경고→익일 소급으로 자가복구 확인). 발견·수리한 6+3건: ①유럽의회 메일 무한
재저장(write_text 의 CRLF 변환으로 파일해시≠본문해시 → write_bytes 로. raw 저장은 무조건 바이트
모드!) ②BOK 국회 RSS 10년치 백필(skip_older_days 400) ③정밀요약이 제목을 한글화하면 제목 중복차단이
뚫림 → **source_url 정규화 중복차단**을 process 에 추가(불변식 승격) ④METI 빈 200 응답 → 0바이트
가드 + slug 에 일문·한자 보존 ⑤영문 잔류 요약 12% → koreanize_backlog.py 매일 40건(daily 4.6단계)
⑥bat 이 LF 개행으로 저장돼 cmd 오파싱(Edit 도구로 bat 수정 시 CRLF 재저장 필수!). 사용자 추가 지시:
KDI 1차 선별(exclude_title_patterns — 행사·수상·홍보·채용·입찰 제외), 산업부 '(설명자료)' 전면 제외.
대청소 216파일(중복 59·0바이트 23·BOK 32·설명자료 17·교차중복 노트 15) + 브리핑 19일치 재생성. 용역사 'KIAT Policy Brief 동향워치' 엑셀(월 70건, 영·일·중·독)을
분석해 같은 출처군을 직접 수집하도록 확장. RSS 11종(METI·White House·DOE·CSET·CSIS·EU집행위·
CRS=everycrsreport 미러·UKRI·DSIT·DBT·Fraunhofer) + 제네릭 목록 크롤러 `crawl_listing`(정규식
item_pattern) 5종(JETRO·과기일보·IPA·KPMG재팬·ITIF). 보류: Brookings/RAND/OECD/WEF/BCG/NRI/
BMWE/MIIT/CAICT — requests 로는 TLS 지문 차단(UA 무관 403)이거나 JS 렌더. 정밀요약 한도 15건/일.
미분류 문서는 한글화 요약으로 재분류. BOK 분기물 교훈: 제목 유사도는 숫자열 다르면 중복 아님 처리,
RSS 는 게시글에 PDF 후보가 있으면 기사 HTML 저장 금지(이중 노트 방지), file-cdn 토큰 URL 은 경로만
색인 키로. 사용자 답변: 컨설팅사까지 전부 시도(→실측상 대부분 보류), 정밀요약 15건 확대 선택.

**2026-10-21 — 정밀요약 대기 0건 달성 + 오수집 복구**:
- 10-20 v3 소급 후 잔여 152건을 에이전트 22개(압축형 8건·표준형 5건 배치, 30p+ 1건=1에이전트)로 전량 detailed. 한도 리셋(03:50/00:20)·04:00 PC 종료로 두 번 끊겨 SendMessage 재개·배치 축소로 완주. **auto_rough 0건, 노트 683건, integrity 이상 없음.**
- 2차 판단 삭제 5건(drop_note): JETRO 이란-EAEU 외교 단신, ITIF 치안 카메라 칼럼, 산업단지의 날 기념식(행사·포상), ITIF 오수집 2건(NBER 1996 논문·USMCA 제32장 협정문이 기사 제목으로 노트화).
- **오수집 복구 절차 확립**: drop_note → index.json urls 의 *기사 URL 항목 삭제*(PDF URL 은 skip 유지) → crawl_listing 의 항목 로직을 URL 지정으로 직접 호출해 같은 조직 가드 아래 기사 HTML 재수집 → process → 압축형 정밀요약. 같은 기사가 두 URL(09/09·09/19)로 있으면 두 번째는 dup_url 로 막고 _1.html 제거.
- **YAML 따옴표 사고 수정**: 메일 From 표시명 "kiep" 가 source: 에 들어가 22건 frontmatter 파싱 실패 → common.write_note 이스케이프(_yq) + ingest_email From 따옴표 제거 + 기존 22건 교정. 이제 683건 전부 yaml.safe_load 통과(기존 메모 '정규식으로 스캔' 우회는 더 이상 필수 아님).
- 미처리 후보(보고만): `2026-09-22_U.S.-Canada Trade Relations`(CRS→USMCA 제4장 PDF 오수집 선례), CRS IF11120 은 2020년 구판 PDF(노트에 판본 명기), 행사성 경계 건(지식재산처 로드쇼, 과기정통부 R&D 제도개선 설명회 — 정책 내용 있어 유지).

**2026-11-03/04 — 수집원 확장 v4·KIAT 메일 양식·개조식 포맷 (사용자 4개 지시)**:
- 배경: 사용자가 용역사 KIAT Policy Brief 산출물(선정목록 xlsx 17열 + 정책브리프/동향워치 hwpx)을 주며 "GPT/Claude Pro 만으로
  같은 자동화 가능?" → 가능 판단 후 "Pro 전환은 나중, 지금 체계의 수집 범위 확대·잡음 차단·md+xlsx 메일·개조식·샘플 2건" 지시.
- ①수집 확대: `ingest_web.http_get`(requests→curl_cffi TLS 지문 chrome→safari 폴백, `impersonate_hosts`), 핸들러
  listing/sitemap/jpaas 신설, 신규 12 소스(RAND·WEF·OECD·Brookings·MIIT·JRI·NRI·CRIEPI·JSIM·Kearney·JETRO 지역리포트·
  McKinsey RSS). 잡음 통제: 소스별 상한 1~3건·제목 include/exclude·날짜 게이트(page_date/url_date)·게이트②+분류기 비면제,
  taxonomy·signal 에 중국어·일본어 복합어. 첫 실행 20건. 보류 확정: CAICT(412 瑞数)·BCG·KPMG·EU 출판국·DOT.
  **지문 모드에선 User-Agent 를 빼야 함**(Chrome UA+Safari 지문=403, McKinsey 실측).
- ②**RSS 27일 전면 중단 버그**: 10-08 same_org 가드 패치 때 `ingest_rss` 에 import 누락 → NameError 로 RSS 12종 10-08~11-03
  미수집(daily_run.log 27회, step 래퍼가 삼킴). 수정 완료. 교훈: 소스군 신규 0건이 이틀 이상이면 `[오류]` 로그부터 볼 것.
- ③메일: 데일리브리핑 = md + KIAT 선정목록 xlsx(`build_watch_xlsx.py`, `kiat_fields` 매핑) + `40_Reports/데일리브리핑/첨부/{stem}/`
  폴더 파일. refresh_wiki·publish_site 는 첨부 폴더 제외. 발송은 여전히 send_brief_mail 전용.
- ④정밀요약 본문 = 개조식 4단(□/ㅇ/-/*) — SKILL.md·CLAUDE.md §4 반영, 사이트는 `publish_site.gaejo_lines` 로 줄 보존.
  이전 노트는 재작성 안 함. [[policywiki-output-rules]]
- ⑤샘플: `40_Reports/KIAT브리프/2026-11-03_정책브리프(샘플)_양자…`(후버 59p 정독, 요약문+01~06+표 2+참고문헌)·
  `…동향워치(샘플)_중국 산업정책 보조금…`(PIIE 12p) → 26_11_03 첨부 폴더 사본 → 11-04 03:50 메일 동봉. 검토자 메모 규칙
  미적용(사용자 지시). HWPX 변환은 11-04 구현(아래).
- 다음 과제 후보: 2주 단위 선정목록 집계(xlsx 누적본), 월초 최종 주제 선정 후 원문 정독 브리프 자동화.

**2026-11-04 — KIAT 한글(HWPX) 생성기 (사용자 지시 "정책브리프랑 동향워치는 이 한글양식에 그대로 넣어서 한글파일로 하나의 파일로 보내")**:
- `scripts/build_kiat_hwpx.py` 신설: 양식 `config/KIAT_PolicyBrief_template.hwpx`(사용자 제공 2026-12호 원본)의 OWPML XML 을 직접 조작해
  정책브리프 md + 동향워치 md → hwpx 1개(표지·제목 바·요약문/원문 상자·번호 바·4단 본문·표·동향워치 목차·참고문헌·판권면). 원고
  `40_Reports/KIAT브리프/2026-11-04_정책브리프_중국 산업기반능력 제고 15차5개년 규획.md`(MIIT 등 8부처 규획 10p 정독, 요약문+01~06+표 2)·
  `…동향워치_OECD 과잉설비와 철강 저탄소 전환.md`(OECD 46p) → 산출 `40_Reports/데일리브리핑/첨부/26_11_04 데일리브리핑/KIAT Policy Brief
  샘플 2026-11-05 ….hwpx`(2.3MB, 12쪽+뒷표지) → 11-05 03:50 메일 자동 첨부(extra_attachments). md 규약·CLI·한글 규칙은 CLAUDE.md §6
  'KIAT HWPX 생성기'. 검증 스크립트는 `scripts/hwpx_verify/probe.ps1`(손상 대화상자 감지)·`capture.ps1`(쪽 캡처).
- **한글 실측 교훈(한글 2020, Hwp.exe GUI 프로브 — COM/보안모듈 등록 안 씀)**: ①글만 바꾸고 양식의 2줄 linesegarray 를 남기면(textpos ≥
  글자수) "문서가 손상되었거나 변조" 로 안 열림 — zip→section1→P0→원문 상자 이분 탐색으로 찾음, LSA 재설정+validate 규칙 ②글자처럼
  취급 표는 쪽 경계에서 통째로 넘어가 반 쪽이 빔 → treatAsChar=0+header=1 로 셀 단위 분할·머리글 반복 ③셀 양쪽정렬은 긴 토큰 앞 공백
  늘어짐 → 왼쪽정렬 ④복제 개체 id/zOrder 재부여. PowerShell 5.1: `-File` 배열 인자는 첫 요소만 → ";" 구분 문자열, .ps1 한글 리터럴은
  BOM 없으면 깨짐 → `[char]0x…` 또는 BOM, SendKeys 는 사용자가 PC 작업 중이라 금지(UIA Invoke+PostMessage 로 대체).
- 미구현·한계: 하이퍼링크 필드·그림 없음(붙임은 11-05 구현), memoExtended 의 양식 잔여 id 유지, 미리보기 썸네일은 양식 것, 한글 2020 '상위 버전 작성'
  안내(무해). 매일 새벽 브리프 원고 자동 작성은 사용자 결정 사항(03:17 작업 범위 밖 — 11-04 밤은 대화 세션에서 수동 제작).

**2026-11-05 — 분량 규칙·붙임 + JRI 오수집 가드 (사용자 지시 "동향워치는 2개를 한페이지에 넣을 수 있도록 a4 절반정도로 요약해.
브리프는 최대 6p를 넘기지말고 만약에 꼭 넣어야하는 표 등이 있다면 붙임으로 넣자. 이 규칙도 추가해")**:
- 규칙(CLAUDE.md §1 KIAT 행·§6 'KIAT HWPX 생성기' 에 기록): ①정책브리프 = 표지 포함 **최대 6쪽**(제목·요약문 쪽 + 본문 01~NN), 본문에
  표 금지 → 마지막 절 뒤 `## 붙임 제목` 절(쪽나눔, 6쪽 밖)에 `<표 N> 캡션` + 파이프 표 + `출처:` ②동향워치 항목 = **A4 절반**: 12pt
  160% 본문 ≤13줄(≈450~600자), 한 쪽에 그룹 라벨 + 2건 ③**제목은 번호 바 한 줄**(`title_units` ≤29.8 ≈ 한글 25자 + 출처 괄호) —
  넘치면 줄바꿈 없이 잘린다.
- 생성기 구현: 붙임 = 양식의 '붙임' 번호 바(pp122, 쪽나눔) + 표마다 1x3 표제목 바(번호 / 제목 12pt / 끝 괄호 10pt) + 8.5pt 표
  (cp191~194). `length_report` 가 쪽수(1,450자/쪽)·항목 줄 수(폭 단위: 전각 1·영숫자 0.55·공백 0.35·’ 0.3, 한 줄 □48/ㅇ46/하위 50)·
  제목 폭을 추정해 ⚠. **실측 교정**: 790자(16줄) 2건은 한 쪽에서 4줄 넘침(한 쪽 = 라벨 + 번호 바 2개 + 본문 28줄), 43단위 제목은
  '(日' 에서 잘림, 8.5pt 표 행 높이 추정 850→650HU/자(과대추정으로 표 2 의 출처 줄이 다음 쪽으로 밀렸음).
- 산출: `40_Reports/데일리브리핑/첨부/26_11_04 데일리브리핑/KIAT Policy Brief 샘플 2026-11-05 ….hwpx` 덮어씀 → 12쪽(표지 1·브리프
  2~6·붙임 7·동향워치 표지 8·본문 9(2건 한 쪽)·참고문헌 10·판권 11·뒷표지). 동향워치 02 = JRI 王婷 '중국 EV 경쟁력과 동적 산업육성
  메커니즘'(Research Focus 2026-062, 12p) 신규, 원고 md 두 건은 `40_Reports/KIAT브리프/2026-11-04_*.md` 를 제자리 수정.
  한글 캡처로 전 쪽 확인(probe [OK], 손상 대화상자 없음).
- **JRI 오수집**: listing 핸들러가 기사 페이지의 유일한 `<a href>` PDF = 회사안내(202506.pdf 36p)를 보고서로 저장해 11-04 노트가
  브로슈어 요약이 됐음 → `ingest_web._PDF_NOISE`(companyprofile|brochure|会社案内|/company/|/catalog) 전역 제외 + 소스별
  `exclude_pdf_patterns`(sources.yaml JRI `/file/pdf/company/`). 복구 = drop_note → index.json urls 의 기사 URL 항목 삭제 →
  `_listing_item(site, url)` 재수집(본문 속 17086.pdf 발견) → process → `2026-11-05_중국의 EV산업은…` 노트(자동차, auto_rough).
- 도구 교훈: ①`capture.ps1` 은 OutDir 이 없으면 `$bmp.Save` 가 "GDI+ 일반 오류" → 스크립트가 폴더를 만들도록 수정 ②빌더 보고문에
  '—' 가 들어가면 cp949 콘솔에서 UnicodeEncodeError(파일은 안 써짐) → `python -X utf8 scripts/build_kiat_hwpx.py …` 로 실행
  ③Bash 도구에서 `cat > "<한글 경로>" <<'EOF'` 는 따옴표 파싱 실패 → Write 도구 또는 ASCII 경로의 python 패치 스크립트.
- 다음: 11-05 03:50 메일이 26_11_04 브리핑 첫 발송이라 새 hwpx 가 그대로 동봉됨. 매일 새벽 브리프 원고 자동 작성 여부는 여전히
  사용자 결정 사항.

**2026-11-07/08 — 새벽 작업 3일 사망 진단·복구**: 상세는 [[policywiki-night-job-failures]]. 11-05 `~` 경로 Write 승인 대기, 11-06·07 앱 로그인
만료(앱은 실행한 것으로 기록). 11-08 새벽 대화 세션에서 44건 drop·37건 정밀요약·종합 3일치·주간브리핑 11-06 복구, 재발 방지 코드/필터 적용,
CLAUDE.md §4·§6 갱신. 수집 잡음 교훈: KDI 정책자료는 series_allow 부처라도 행사·홍보 보도자료가 많다 → 제목 상투구(서밋·페스티벌·현판·
한자리에·해법 찾는다·미래를 연다…)로 막는다; 한국은행 메일의 직접 PDF 는 앵커 텍스트를 제목으로 써야 한다; listing 날짜 정규식은 URL 변형
(토큰 접미사)까지 검증해야 백필이 안 난다.

**2026-11-08 — 채팅 운영 마스터 프롬프트**: 사용자 요청("수집·필터·정제·엑셀표·한글보고서까지 채팅으로 설정할 수 있는 세부 프롬프트를 md 로")으로
`D:\Claude\LLM 위키\산업정책\PolicyWiki_채팅운영_마스터프롬프트.md` 작성(볼트 밖, CLAUDE.md 옆). §1 이 복사용 시스템 프롬프트(출처 카탈로그·
전역 제외/게이트② 패턴 전문·17개 산업 키워드·노트 4단 형식·KIAT 17열 md 표 규칙·브리핑·hwpx 원고 규약), §2 명령 템플릿, §3 변경 이력.
**설정(settings/sources/taxonomy)·규칙을 바꾸면 이 문서도 같이 갱신해야 한다** — 문서가 채팅판의 설정 파일 역할.

**2026-11-12 — KIAT 한글 매일 발송**: 사용자 지시 "한글과 엑셀도 앞으로 매일 보내". 새 예약작업 `policywiki-kiat-brief`(cron `0 3` + 고정 지연 545초 → 03:09, SKILL.md `model: claude-opus-5-5`)가 R-2 데일리브리핑 수록 노트에서 정책브리프 1+동향워치 2 를 골라 서브에이전트 2개로 원고 md 를 쓰고 `build_kiat_hwpx.py` 로 `40_Reports/데일리브리핑/첨부/{R-1 stem}/KIAT Policy Brief {R} 산업기술 정책브리프·동향워치.hwpx` 생성(03:46 한도, 늦으면 `99_Logs/kiat_brief_log.json` 에 `late`). 03:50 메일이 자동 첨부. 엑셀은 11-03 부터 이미 매일. `send_brief_mail.py file <md> --force --test` = 제목 [테스트]·이력 미기록. 교훈: 예약작업 jitter 는 작업별 고정이라 cron 을 당기면 그만큼 앞당겨진다; 두 새벽 Claude 작업(03:09·03:21)이 겹쳐 사용량 한도에 주의.

**2026-11-16~17 — KIAT 작성 규칙 전면 개정(사용자 실물 분석)**: 사용자가 직접 쓴 2026-12호와 원문 18건을 대조해 `PolicyWiki/config/KIAT_브리프_작성규칙.md` 를 만들었다(소재 필터·원문 분석 절차·동향워치/정책브리프 작성법). 구성은 정책브리프 1 + 동향워치 2(분류 무관). 원문 PDF 직접 분석이 의무이고 `scripts/kiat_source_tool.py`(candidates·extract·png·check)와 근거표 `99_Logs/kiat_evidence/` 로 뒷받침한다. 예약작업 SKILL.md 전면 교체(06시 이후 수동 실행은 R=내일, 이미 있으면 건너뜀). 생성기는 3·4단 굵은 라벨, 긴 제목 자간 축소, 동향워치 2건 합계를 '쪽 점유(줄 수 + 문단 수×0.18 ≤ 29.5, 대략 26줄)'로 판정하게 바뀜. 자세한 이력은 CLAUDE.md §6 마지막 항목. 관련: [[policywiki-output-rules]], [[subagent-results-to-file-first]].

**2026-11-18 — 선정목록 md 전환·'선정'·'원문 열람' 열·읽기 도구**: 사용자 지시(엑셀의 `<br>` 제거, 원문을 진짜 읽었는지 열 추가, 선정 사유 열, 엑셀 대신 md, 테스트 메일 말고 03시 정규 실행에 바로 반영). `scripts/build_watch_md.py` 가 발송 직전 `첨부/{stem}/{stem} 선정목록.md` 를 만든다(1. 한글 파일 선정 자료·사유 / 2. 수집 문서 표 11열 / 3. 문서별 내용). `scripts/read_source.py` = 원문 읽기 도구: 출력한 구간만 `99_Logs/source_read_log.jsonl` 에 남고 그 기록으로만 '원문 열람' 칸(✔ 전체 / △ 일부 / ✖)이 채워진다. 정밀요약·KIAT 두 새벽 SKILL 과 규칙 문서 §3 이 "원문은 이 도구로만"으로 바뀜. xlsx 생성기는 수동용으로만 남김. 진단: 11-17 새벽 정밀요약은 보도자료류 원문을 `head -c 5000` 으로 앞부분만 읽었다. 자세한 이력은 CLAUDE.md §6 마지막 항목. 관련: [[policywiki-output-rules]], [[shell-output-30kb-limit]].

**2026-11-22 — 오늘의 종합 3~4줄·'오늘의 브리프' 메일**: 사용자 지시로 (1) 오늘의 종합을 3~4줄(한 줄 한 문장 + 줄 끝 발행기관, 문서에 적힌 사실만 — "AI 해석은 쓰지마")로 개정(새벽 SKILL 4단계), (2) 데일리브리핑 메일을 '오늘의 브리프' 형식으로 개정 — 제목 `{yy_mm_dd} 오늘의 브리프`, 첨부 hwpx + PDF(`scripts/build_kiat_pdf.py`, PyMuPDF Story·맑은 고딕·`subset_fonts` 필수) + 선정목록 md(오늘의 종합·수집 현황·문장별 근거·주간브리핑 포함), 수집 현황 문장은 `scripts/collect_status.py` 가 daily_run.log 에서 판정, KIAT 로그에 `mail_note` 추가. 볼트의 브리핑 파일명은 그대로. 웹사이트 개편은 [[policywiki-site-redesign]].

**2026-11-22 저녁 — PDF 는 한글 파일 직접 변환, 근거표는 문장별 검증표:** 사용자가 GPT 에이전트가 쓰는 `hwpx2pdf.py` 를 붙이며 "검증과 pdf는 너가 저런식으로 바꿔"라고 지시. ①`scripts/hwpx2pdf.py`(받은 그대로, 고치지 않음) 를 `build_kiat_pdf.py` 가 감싸 메일 PDF 를 만든다(KIAT 양식 모양 유지, reportlab·fonttools 설치, 실패 시 종전 조판으로 대신). ②`kiat_source_tool.py verify-prep`·`pages`·`verify` 로 문장별 검증표(검증 ID·실제 원고 문장·원문 위치·판정 6종·대조 내용)를 만들고 기계 점검한다 — 원고를 쓰지 않은 검증 에이전트가 채우고, 원문과 다르면 원고를 고친다. 예약작업 `policywiki-kiat-brief` 에 5단계로 넣었고 첫 무인 실행은 11-24 03:02. 11-23 발송분 시험에서 새벽 작업이 쓴 원고 97문장 중 21곳이 원문과 달랐다(수치 대조 `check` 는 100% 였음 — 수치 존재만 보는 대조로는 단위·주체·시제·범위 어긋남을 못 잡는다). 한글 열림 확인의 `[DIALOG] dialog=[한글]` 은 "상위 버전에서 작성한 문서" 안내라 정상. 자세한 것은 CLAUDE.md §1 '문장별 검증표' 행과 §6 끝 항목.

**주간 국내 산업기술정책 동향(2026-11-22 신설):** 일간 KIAT 브리프(해외 자료)와 별개로 주 1회 국내 동향워치 최대 10건을 부처별로 싣는 한글 파일 `40_Reports/KIAT브리프/국내/KIAT_산업기술동향워치_국내_{YYYYMMDD-MMDD}.hwpx`(+PDF)을 만든다. 도구 `scripts/kiat_domestic.py`(period·candidates·fetch·merge·fit·build), 예약작업 `policywiki-weekly-domestic`(cron `0 3 * * 0,1`, Opus 5.5 — 일요일 제작·월요일 예비), 기록 `99_Logs/kiat_domestic_log.json`, 원문 카드 `99_Logs/kiat_fulltext/src-*`, 작업 폴더 `99_Logs/kiat_domestic/{기간}/`. 생성기는 `build_kiat_hwpx.py --watch-only`(머리말 `group_by: 부처`, 한 쪽 2건 고정). 월요일 03:50 메일의 셋째 묶음과 사이트 홈의 셋째 묶음으로 나간다. 첫 호 20261116-1122(9건) 완성, 첫 실제 메일은 11-23 03:50. 남은 확인: 사용자가 기간(월~일)·제작 요일(일요일 새벽, 금요일 아님)을 받아들이는지, 11-29(일) 첫 무인 실행.
