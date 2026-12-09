---
name: policywiki-night-job-failures
description: 새벽 Claude 예약작업(policywiki-daily-detailed)이 죽는 두 가지 실측 원인 — 파일명의 '~' 가 Write 승인 대기를 만들고, 앱 로그인이 약 30일마다 만료돼 세션 시작 자체가 실패(앱은 실행한 것으로 기록)
metadata:
  type: project
---

2026-11-07 진단(사용자 "최근 몇일치 이상하던데 왜그래"). 증거는 `C:\Users\coxc2\AppData\Local\Claude\logs\main.log`(+main1.log)와
`~/.claude/projects/D--Claude-LLM--------/<세션>.jsonl`(서브에이전트는 `<세션>/subagents/agent-*.jsonl`).

**원인 1 — 파일 경로에 `~` 가 있으면 Write 가 승인 대기로 빠져 세션이 멈춘다.**
- 10-03·10-06·10-07(`2026-10-01_2027년 NABO 경제전망 2026~2030.md`), 10-31(`…2026~2030년 NABO 중기재정전망…`), 11-04·11-05
  (`2026-10-21_산업정보기술부 '…시행계획(2026~2030)' 고시…`) 여섯 밤의 결과 없는 Write 전부가 `~` 경로. `'`·`《`·일본어 경로는 성공 사례 있음.
- 흐름: 첫 Write 는 "File has not been read yet" 오류 → Read 후 재시도하면 권한 검사에서 acceptEdits·bare `Write` 허용 규칙이 안 먹고
  앱에 승인 요청("Not auto-approving Write … no suggestions on request") → 새벽엔 아무도 못 눌러 세션(또는 서브에이전트) 정지.
  같은 턴에 묶인 다른 호출(Read·다른 Write)도 결과 없이 대기. 11-05 는 메인 세션이 걸려 '오늘의 종합'까지 전멸, 10-31·11-04 는
  서브에이전트만 걸려 종합은 살았음(그 노트들만 auto_rough 로 남아 다음 날 또 같은 파일에서 걸림).
- 대책 후보(사용자 승인 전): SKILL.md 에 "`~` 경로는 Write 대신 Bash(python) 로 쓴다" + `common.slugify` 가 새 파일명의 `~` 를 치환
  (기존 노트 파일명은 변경 금지 규칙 유지).

**원인 2 — 앱 로그인 만료(session_stale_relogin)로 세션 시작 실패.**
- 11-05 23:08 "sign-in is too old" 래치 → 11-06 03:22 daily, 11-06 03:33 weekly, 11-07 03:22 daily 모두 `Cannot start session … OAuthError`.
  앱은 "Cleared stale pending dispatch" 후 `lastRunAt` 을 갱신해 **실행한 것으로 기록**(list_task_runs 에 run 없음, 따라잡기 없음).
- 주기 약 30일: 09-07(03:17 daily 사망), 10-06, 11-05. 11-07 20:01 사용자 재로그인으로 해소. 다음 만료 예상 12월 초.
- 아침 메일 ⚠'종합 없음' 이 이틀 연속이면 로그인 만료를 먼저 의심. 대책 후보: send_brief_mail 경고문에 main.log 의 OAuthError 감지
  추가, 만료 전 재로그인.

**결과(2026-11-07 기준)**: health.log 종합 없음 26_11_04·05·06, auto_rough 81건, 2026-11-06 주간브리핑 미생성. daily.py·메일·xlsx·hwpx 첨부는 정상.
관련: [[policywiki-project]] [[policywiki-daily-timing]]

**2026-11-08 조치(사용자 "전부 진행해")**: 위 대책 후보를 전부 적용 — `common.slugify` `~`→`-`, `scripts/safe_write_note.py`, 새벽 SKILL `~`·승인 대기
금지 규칙, `send_brief_mail.night_failure_hint()`(main.log 30시간 스캔 → ⚠ 원인·health.log), 잡음 필터(전역 3패턴·JSIM 날짜 정규식·JETRO·KDI·
BOK `mail_link_exclude`+`download(title_hint)`·미래 날짜 가드·에너지 negatives). 백로그는 44건 drop + 37건 정밀요약(에이전트 12개)로 0건 복귀.
남은 숙제: 12월 초 앱 재로그인(만료 30일 주기) — 자동화 불가, 사용자 행동 필요.

**사용량 한도는 대화 세션과 예약작업이 함께 쓴다(2026-11-23 20:06 실측):** 저녁에 긴 대화 작업을 하면서 `policywiki-kiat-brief` 를 '지금 실행'으로 돌렸더니 보완 단계에서 한도에 걸려 작업이 `late` 로 멈췄다(30분 뒤 다시 돌려 7분 만에 끝남). **How to apply:** 저녁에 예약작업을 손으로 돌릴 때는 대화 세션의 큰 작업(서브에이전트 여러 개)과 겹치지 않게 하고, 끊겼으면 기록의 `late` 항목과 `note` 를 본 뒤 같은 작업을 다시 돌린다(0단계 2번이 이어서 한다). 새벽 03시 작업은 보통 새 한도 구간에서 시작하지만, 자정 넘어까지 큰 작업을 하면 영향을 줄 수 있다.

**2026-12-07 — 컴퓨터가 새벽에 켜지지 않아 나흘 전면 중단(12-04~07) + 같은 날 로그인 만료.** 새벽 3시 기동은 Windows 가 아니라 메인보드(ASRock) 예약 전원 켜기라 Windows 기록에 원인이 남지 않는다(부팅 유형 0·03:00:21, 6주 중 11-20·11-22 도 빠짐 — 끈 방식과 무관: `shutdown.exe` 로 꺼진 뒤 03:00 에 켜진 것이 11회). 로그인은 로그인한 때부터 30일 뒤 만료(11-07 20:01 → 12-07 20:01), 12-07 21:12 재로그인 → **다음 만료 예상 2027-01-06 저녁(01-07 새벽 작업 전 재로그인 필요)**. 로그인 만료로 시작 못 한 예약 실행은 재로그인 뒤에도 스스로 다시 돌지 않는다.
**How to apply:** 사용자가 "왜 안 돌았냐"고 하면 ①전원 기록(`Get-WinEvent` System: Kernel-Boot 27·User32 1074) ②앱 기록의 `session_stale_relogin` ③`list_task_runs` 의 `skipped`(`not_recorded` = 꺼져 있었음, `start_failed` = 시작 실패) 순으로 보고, 시작 못 한 작업은 `run_scheduled_task` 로 돌린다(정밀요약은 수집 작업이 끝난 뒤 — 색인을 쓰는 작업을 겹치지 않는다). 며칠치가 밀렸으면 수집이 스스로 보충한다(아래 12-08 보완 — 손으로 할 때는 `catchup.py sweep <날짜>`). 문맥이 큰 대화에서 복구하면 요청 1회에 5시간 한도 약 2%p 가 든다 — 도구 호출을 묶고 뒤처리는 스크립트 한 줄기로. 절차 전문은 CLAUDE.md §6 의 12-07 항목.

**2026-12-08 보완**: 수집 보충은 이제 자동이다 — `scripts/catchup.py` 가 `daily.py` 안에서 마지막 수집 뒤 36시간 넘게 지났는지 보고, 쉰 밤이 있으면 메일 조회 기간·수집처 상한을 늘리고 KDI 목록을 깊이 훑는다(새벽에는 150초만, 남으면 다음 실행이 이어서. 상태 `99_Logs/collect_state.json` — 손으로 고치지 않는다). 손으로 깊이 훑을 일이 있으면 `catchup.py sweep <날짜>`. 꺼져 있던 날의 KIAT 호는 건너뛰지 않고 뒤늦게 만든다([[backfill-missed-issues]]). 평소 KDI 수집은 2026-12-09 부터 날짜 기준이다(사용자 지시 — 목록마다 최근 3일 발행분이 있는 쪽까지, `sources.yaml` `kdi_policy.lookback_days: 3`. 그 전에는 맨 위 2쪽만 봐서 '정책자료'(평일 하루 57~90건, 한 쪽 20건)를 하루 30건 넘게 못 봤다). 받지 않고 세어만 보려면 `python scripts/ingest_kdi_policy.py --dry`. 11-27~12-01 발행분 중 못 본 것(159건)은 12-09 에 훑어 원본 39개만 받아 두었다(`catchup.py reserve` — 사용자 지시 "이번주 내에 수집량이 적은날 주제 선정에 이용"). 문서 처리를 기다리는 원본이 20건 이하인 수집 실행에서, 늦어도 12-13 실행에서 노트가 된다(손으로 풀기 `catchup.py release`, 상태 `catchup.py status`). 밀린 것을 한꺼번에 넣지 않는다 — 평일 밤은 정밀요약 상한(40건)에 가깝다.
