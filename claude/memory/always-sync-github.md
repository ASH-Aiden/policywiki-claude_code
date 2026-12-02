---
name: always-sync-github
description: 사용자 지시로 PolicyWiki 의 규칙·스크립트·설정·예약작업 지시문·메모리를 바꾸면 같은 턴에 GitHub 저장소에도 올린다(2026-12-03 지시)
metadata:
  node_type: memory
  type: feedback
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-12-02T15:23:11.443Z
---

사용자 지시로 PolicyWiki 의 규칙·스크립트·설정·예약작업 지시문·메모리·안내문을 바꾼 턴에서는, 따로 묻지 않고 그 턴 안에 GitHub 비공개 저장소 `ASH-Aiden/policywiki-claude_code` 에도 같은 변경을 올린다.

**Why:** 2026-12-03 사용자가 "이제 내가 뭔갈 바꾸면 항상 github도 동일하게 변경해"라고 지시했다(전날 밤의 변경을 내가 "올리기는 사용자가 말할 때"로 미뤄 둔 직후였다). 저장소는 다른 컴퓨터에서 받아 그대로 가동하려는 것이라 운영본과 어긋나면 쓸모가 없다. 범위(= 저장소에 들어 있는 것: 규칙·스크립트·설정·지시문·메모리·안내문)는 내 해석이다 — 사용자는 "뭔갈 바꾸면"이라고만 했다.

**How to apply:** 문서(CLAUDE.md·마스터 프롬프트·메모리)까지 다 고친 뒤에 `cd "D:/Claude/LLM 위키/산업정책/이식키트/만들기" && python -X utf8 sync_repo.py <오늘 날짜>` → `이식키트/repo` 에서 `git add -A` → `git commit`(무엇을 왜 바꿨는지 한글로) → `git push -q origin main` → `git rev-parse HEAD` 와 `git ls-remote origin refs/heads/main` 이 같은지 확인하고 보고에 커밋 번호를 적는다. 비밀값 검사에 걸리면 올리지 않고 알린다. 새벽 03~04시에는 하지 않는다(그 뒤에). 노트·보고서·기록 같은 자료는 저장소에 없으므로 매일의 수집·요약·보고서 작성은 대상이 아니다. 저장소를 공개로 바꾸지 않는다. 새 스크립트 폴더·예약작업을 더했으면 `make_kit.py` 목록도 같이 고친다. 올리지 못했으면 까닭과 함께 보고한다. 사용자가 GitHub 화면에서 직접 고치기도 한다(2026-12-02 밤 README 맨 위에 홈페이지 주소를 넣고 제목을 'PolicyWiki'로 바꿨다 — 다음 날 내 푸시가 거절돼 알았다): `sync_repo.py` 가 원격에만 있는 커밋을 보면 멈추니, 그 수정을 원본(README 는 `만들기/src/README_github.md`)에 옮기고 `git rebase origin/main` 뒤 다시 맞춘다. 강제 푸시(`--force`)를 하지 않는다. [[policywiki-portable-kit]] [[policywiki-project]]
