---
name: policywiki-frontmatter-scan
description: PolicyWiki 노트 frontmatter 는 YAML 파서로 읽으면 일부(메일 출처 노트)가 누락된다 — 정밀요약 대상 스캔은 정규식으로.
metadata:
  node_type: memory
  type: project
  originSessionId: 90e23925-e063-403b-b3ab-d1e318d4952e
  modified: 2026-10-01T18:35:34.567Z
---

`20_Notes` 중 메일 출처 노트는 `source: "email:"kdi" <newsletter@kdi.re.kr>"` 처럼 따옴표가 중첩돼 `yaml.safe_load` 가 실패한다(2026-10-02 기준 34건). 정밀요약 대상(auto_rough + 우선순위/30p+)을 YAML 로 스캔하면 이 노트들이 조용히 빠진다 — 실제로 96쪽 KDI 정책연구시리즈가 대형 보고서 목록에서 누락될 뻔했다.

**Why:** 스크립트(process/build_daily_brief/refresh_wiki)는 전부 정규식으로 frontmatter 를 읽으므로 이 형태가 파이프라인에서는 정상이다. 고치려 들면 안 되고(기존 값 유지 규칙), 읽는 쪽이 맞춰야 한다.

**How to apply:** 대상 스캔은 `^status:`, `^pages:`, `^source:`, `industries:\n\s+- ` 정규식으로 한다. 이런 노트를 덮어쓸 때 `source:` 줄은 한 글자도 바꾸지 않는다. 관련: [[policywiki-daily-timing]] [[policywiki-output-rules]]
