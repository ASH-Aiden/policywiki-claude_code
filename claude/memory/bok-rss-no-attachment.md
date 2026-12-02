---
name: bok-rss-no-attachment
description: (해결됨 2026-09-13) BOK 국회 업무보고 RSS의 10년치 백필·껍데기 노트 문제
metadata: 
  node_type: memory
  type: project
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-09-13T14:38:17.974Z
---

**해결됨(2026-09-13)**: BOK 국회 업무보고 RSS 에 10년치 과거 게시물(71건)이 실려 있어
매일 3건씩 역주행 백필하며 첨부 없는 옛 게시글(HWP만 있음)을 255자 '목록 껍데기' 노트로
양산하던 문제. → rss_sources 에 `skip_older_days: 400` 필터 추가(두 BOK 피드), 껍데기·옛
자료 노트 32건 삭제. **정밀요약된 최근 3건(2025.8월·2025국감·2026.2월 업무현황)만 유지.**

새벽 예약작업 지침: BOK 국회 업무보고 auto_rough 노트가 다시 보이면 최근(400일 이내)
자료만 정밀요약하면 된다 — 옛 자료 백필은 필터가 차단하므로 더 이상 없음.

관련: [[policywiki-project]]
