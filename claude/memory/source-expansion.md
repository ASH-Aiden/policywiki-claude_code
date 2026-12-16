---
name: source-expansion
description: 사용자 엑셀의 출처를 모두 수집원으로 늘리는 일의 상태 — 무엇을 더했고 무엇이 막혀 있고 무엇이 남았나
metadata:
  type: project
---

2026-12-15 사용자 요청: 엑셀('12월호 목록', '2018~2026 통합본')에 나온 출처를 모두 수집원으로 늘린다. 12-16 밤 35곳(엑셀 출처 29 + 세미나 자료 추천 6)을 더해 엑셀 후보 674건 기준 포괄 비율이 44% → 64%(실제 게재분 50% → 73%)가 됐다. 첫 실제 수집은 2026-12-17 03:05.

**Why:** 사용자의 실제 선정은 일본·중국 연구소와 정부 원문이 많은데 우리 수집은 미국에 치우쳐 있었다.

**How to apply:** 더할 때는 먼저 robots.txt 와 응답을 본다. 막아 둔 곳(CAICT·PwC·McKinsey·미즈호·BCG·독일 경제에너지부·독일 연구기술우주부·중국 상무부)은 돌아서 들어가지 않고, 사용자가 PDF 를 `10_Raw` 에 넣는 길을 안내한다. 한꺼번에 유입이 늘지 않게 `group` 상한(목록 4 + RSS 3건/일) 안에 넣는다. 남은 93곳(62곳은 한 번만 나옴)은 나라별 조사 에이전트 단계에서 본다. 광둥성 정부 쪽은 시험 중 연결이 끊기기 시작했다 — 12-17 뒤에도 끊기면 뺀다. 관련: [[kiat-selection-principle]], [[report-deferred-work]], [[policywiki-project]].

**2026-12-17:** 미국 ETO Scout(RSS) 추가. 독일 foerderinfo.bund.de 는 robots.txt 가 `/foerderinfo/de/services/`(RSS 자리)를 막아 제외 — 누리집 첫 쪽만 보고 '허용'으로 적지 말고 RSS 경로까지 robots 를 본다.
