---
name: policywiki-daily-timing
description: 새벽 daily.py 는 03:32~03:50 에 끝난다(점점 늦어짐). 03:50 을 넘기면 메일 작업이 흔적 없이 건너뛰어졌다(2026-12-02) → run_mail.py 가 기다렸다 실행. 로그는 블록버퍼링이라 진행 확인은 index.json mtime 으로.
metadata: 
  node_type: memory
  type: project
  originSessionId: 7b123cae-b6b9-4c1c-ba23-43d89866c8c6
  modified: 2026-12-02T14:59:02.133Z
---

`PolicyWiki_Daily`(03:05 시작)는 2026-09-19 실측으로 **03:32경**에야 `[완료]`를 찍는다. 예약작업 `policywiki-daily-detailed`가 03:17에 시작하므로 **시작 시점엔 아직 수집·처리 중**이고, 그대로 `build_daily_brief.py`를 돌리면 그날 문서가 누락된다.

**03:50 메일 작업과의 충돌(2026-12-02 실측):** 수집이 03:50 까지 이어진 날 `PolicyWiki_Mail` 이 결과 코드 1 로 끝나고 기록에 아무것도 남기지 않았다 — 메일 미발송, 발송 직전에 만드는 한글 보고서 PDF 없음(사용자 지적 "홈페이지에 왜 pdf는 안올리는거야"), 03:50 재배포 없음. 원인은 두 배치 파일이 같은 `daily_run.log` 에 `>>` 로 쓴 것: cmd 는 `>>` 로 연 파일을 쓰기 공유 없이 잡아서, 뒤에 온 `>>` 는 "being used by another process"로 실패하고 **그 명령을 실행하지 않는다**. 대책: `run_mail.bat` 은 `>>` 없이 `scripts/run_mail.py` 만 부르고, 그 스크립트가 기록 파일이 풀릴 때까지(최대 6분) 기다린 뒤 발송 → 재배포하며 기록을 직접 잇는다(`--dry` 로 시험). PDF 는 사이트를 지을 때도 만든다(`publish_site.ensure_brief_pdfs`). 아침에 메일이 안 왔으면 `Get-ScheduledTaskInfo PolicyWiki_Mail` 의 `LastTaskResult` 부터 본다(0 이 아니면 실패). 새 배치 파일에서 `daily_run.log` 에 `>>` 를 쓰지 않는다. 수집 종료가 03:56 을 넘기기 시작하면 수집을 줄이거나 시각을 다시 잡는다(사용자와 상의).

**2026-12-16 발송 안정화:** 새벽 메일은 시각이 아니라 `scripts/stage.py ready`(산출물 판정)를 보고 나간다 — 준비되면 바로, 늦어도 04:10. 위의 '최대 6분'은 이제 새벽 04:10 까지·그 밖에는 40분. 빠진 한글 브리프는 새벽 작업이 하룻밤 한 편씩 채운다(`stage.py missing`). 상태는 `stage.py status [날짜]`.

**Why:** `99_Logs/daily_run.log`는 파이썬 stdout 블록버퍼링 때문에 실시간으로 갱신되지 않는다 — 로그 tail 만 보면 "멈춘 것처럼" 보이고, 마지막 줄이 전날 내용이라 완료 여부 판단이 틀린다.

**How to apply:** 진행 여부는 로그가 아니라 ①`99_Logs/index.json` mtime(수집 중이면 계속 갱신) ②`find 20_Notes -newermt "-3 minutes"` 건수(처리 중이면 증가)로 본다. 완료 판정은 `tail 99_Logs/daily_run.log | grep "^\[완료\]"`. 기다리는 동안 **백로그(30p+ 대형 보고서) 정밀요약을 서브에이전트로 먼저 돌리면** 대기 시간이 낭비되지 않는다 — 그날 신규 노트와 파일이 겹치지 않아 안전하다. 순서: 대기 중 백로그 정밀요약 → 완료 후 브리핑('오늘의 종합') → MOC overview → 대시보드 trend → refresh_wiki+check_integrity. [[policywiki-project]] [[policywiki-output-rules]]
