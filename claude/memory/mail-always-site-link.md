---
name: mail-always-site-link
description: "PolicyWiki 메일은 본문 맨 끝에 홈페이지 안내 문장과 사이트 주소를 항상 붙인다(2026-11-23 사용자 지시) — 문구는 settings.yaml briefing_mail.site_note"
metadata:
  type: feedback
---

PolicyWiki 가 보내는 메일(데일리 = '오늘의 글로벌 산업기술정책 동향', 주간브리핑 모두)의 본문 맨 끝에는 홈페이지 안내 문장과 사이트 주소(https://policywiki-d95ba8.pages.dev)를 항상 붙인다.

**Why:** 사용자가 2026-11-23 새벽 "메일 마지막에 내가 만든 홈페이지 링크도 멘트 적절하게 넣어서 같이 보내 항상"이라고 지시했다. 사이트는 사용자가 만든 것이고(바닥글 'Made by Seunghwan Ahn'), 수신자가 메일에서 바로 넘어가 전문·검증표·수집 문서를 보게 하려는 것으로 읽었다(이 해석은 내 것).

**How to apply:** 메일 형식을 고치거나 새 메일 종류를 만들 때 이 문단을 빼지 않는다. 구현은 `scripts/send_brief_mail.py` 의 `site_note()`(본문 끝에 붙임), 문구는 `config/settings.yaml` 의 `briefing_mail.site_note`(`{url}` 자리에 운영 주소) — 문구 변경은 그 한 줄만. 지금 문구는 내가 지은 중립적인 한 문장이다("보내드린 자료의 전문과 문장별 검증표, 수집 문서 요약·원문, 이슈별 정리와 검색은 PolicyWiki 산업정책 홈페이지에서 보실 수 있습니다.") — '제가 만든'이라는 표현을 넣을지는 사용자에게 물어 둔 상태다. 사이트 주소는 검색에 잡히지 않게 해 둔 주소라 메일 수신자 밖으로 퍼뜨리지 않는다. 관련: [[policywiki-site-redesign]], [[policywiki-project]]
