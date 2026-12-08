---
name: backfill-missed-issues
description: 컴퓨터가 꺼져 빠진 날의 KIAT 한글 브리프는 건너뛰지 말고 뒤늦게라도 만든다(2026-12-08 사용자 "필요해 만들어")
metadata:
  type: feedback
---

컴퓨터가 꺼져 있어 만들지 못한 날짜의 KIAT Policy Brief(한글 브리프)는 "그날 새로 수집된 자료가 없다"는 이유로 건너뛰지 않는다. 복구할 때 빠진 호를 모두 만든다.

**Why:** 2026-12-07 복구 때 12-04~07 네 호를 "같은 후보로 네 편을 쓰게 된다"며 만들지 않았고, 12-08 아침 사용자가 그 문장을 그대로 인용해 "필요해 만들어"라고 지시했다. 호가 빠지는 것 자체를 문제로 본다는 것은 내 해석이다(사용자는 까닭을 말하지 않았다).

**How to apply:** 며칠 꺼져 있다 복구할 때 빠진 호 작성을 복구 작업에 넣는다(묻지 않고). 방법 — 임시 예약작업을 만들어(지시문: `policywiki-kiat-brief` SKILL 의 0~8단계를 그대로 따르되 R 은 기록에 ok 가 없는 가장 이른 날짜, 한 번에 한 호, 후보는 `kiat_source_tool.py candidates --date {R} --backfill`, 기록에 `mode: manual`·`backfill`) `run_scheduled_task` 로 한 호씩 차례로 돌린다. 겹쳐 돌리지 않는다(앞 호가 쓴 노트를 다음 호가 피해야 한다). 머리말에 `model: claude-opus-5-5`. 끝나면 refresh·integrity·사이트 배포를 하고 임시 작업을 지운다. 그 날짜의 데일리브리핑 md 가 없어 자동 메일에는 실리지 않는다 — 메일로 보낼지는 사용자에게 묻는다(손으로 보내지 않는다). 2026-12-08 실측: 한 호 16~19분·5시간 한도 13~19%p(창 하나에 네 호가 상한), 네 호를 만든 아침에 주간 한도 36% → 47%(대화 세션 몫 포함). 여러 호를 이어 만들면 같은 소재로 쏠린다(12-04~06 호 정책브리프가 모두 AI 정책) — 처음부터 지시문에 앞 호들의 소재를 적고 겹치지 않게 고르라고 넣는다. 지시문은 `~/.claude/scheduled-tasks/policywiki-kiat-brief-backfill/SKILL.md` 에 남아 있다(날짜만 바꿔 다시 쓴다). 자세한 절차는 CLAUDE.md §6 의 2026-12-08 항목. 관련: [[policywiki-night-job-failures]] · [[usage-limit-pacing]]
