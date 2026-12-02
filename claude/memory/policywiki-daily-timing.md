---
name: policywiki-daily-timing
description: 새벽 daily.py 는 03:32경 끝나 03:17 예약 Claude 보다 늦다. 로그는 블록버퍼링이라 진행 확인은 index.json mtime 으로.
metadata: 
  node_type: memory
  type: project
  originSessionId: 7b123cae-b6b9-4c1c-ba23-43d89866c8c6
  modified: 2026-09-18T18:46:21.040Z
---

`PolicyWiki_Daily`(03:05 시작)는 2026-09-19 실측으로 **03:32경**에야 `[완료]`를 찍는다. 예약작업 `policywiki-daily-detailed`가 03:17에 시작하므로 **시작 시점엔 아직 수집·처리 중**이고, 그대로 `build_daily_brief.py`를 돌리면 그날 문서가 누락된다.

**Why:** `99_Logs/daily_run.log`는 파이썬 stdout 블록버퍼링 때문에 실시간으로 갱신되지 않는다 — 로그 tail 만 보면 "멈춘 것처럼" 보이고, 마지막 줄이 전날 내용이라 완료 여부 판단이 틀린다.

**How to apply:** 진행 여부는 로그가 아니라 ①`99_Logs/index.json` mtime(수집 중이면 계속 갱신) ②`find 20_Notes -newermt "-3 minutes"` 건수(처리 중이면 증가)로 본다. 완료 판정은 `tail 99_Logs/daily_run.log | grep "^\[완료\]"`. 기다리는 동안 **백로그(30p+ 대형 보고서) 정밀요약을 서브에이전트로 먼저 돌리면** 대기 시간이 낭비되지 않는다 — 그날 신규 노트와 파일이 겹치지 않아 안전하다. 순서: 대기 중 백로그 정밀요약 → 완료 후 브리핑('오늘의 종합') → MOC overview → 대시보드 trend → refresh_wiki+check_integrity. [[policywiki-project]] [[policywiki-output-rules]]
