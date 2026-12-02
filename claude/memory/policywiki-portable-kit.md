---
name: policywiki-portable-kit
description: PolicyWiki 이식 키트(다른 컴퓨터에 세우는 zip 2개)는 이식키트/만들기/make_kit.py·make_data_zip.py 로 다시 만든다
metadata:
  node_type: memory
  type: reference
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-12-02T13:15:32.444Z
---

PolicyWiki 를 다른 컴퓨터로 옮기는 묶음은 `D:/Claude/LLM 위키/산업정책/이식키트/` 에 있다(2026-12-01 사용자 지시 "전부를 zip 로 … 언제, 어느 컴퓨터에서도 가동이 되게끔"으로 만듦): `PolicyWiki_이식키트_날짜.zip`(규칙·지시문·스크립트·설정·글꼴·설치 도구 `install.py`, 약 13MB)과 `PolicyWiki_데이터백업_날짜.zip`(원본·노트·보고서·기록·사이트 도구, 약 2.4GB).

- 다시 만들기: `이식키트/만들기` 에서 `python make_kit.py`, `python make_data_zip.py`(새벽 03~04시 제외). 설치 도구·안내문 원본은 `만들기/src/`.
- 새 스크립트·예약작업·설정 폴더를 더하면 `make_kit.py` 의 목록(`TASK_IDS`·`SITE_FILES`·`SITE_DIRS`)과 `src/예약작업.json`·`src/requirements.txt` 를 같이 고친다.
- zip 을 볼트(PolicyWiki 폴더) 안에 두지 않는다(사이트에 올라간다). `.env` 는 넣지 않는다. Claude 권한 설정은 설치 도구가 쓰지 않는다(사용자가 직접).
- 시험은 임시 폴더에 풀어 다른 경로로 설치한다(`install.py --root … --no-pip`, Claude 쪽은 `--claude-home <가짜 폴더>` — 실제 `~/.claude` 를 덮어쓰지 않게). 데이터 복원 시험은 짧은 경로에서(260자 한도).
- 메일로는 그대로 못 보낸다(2026-12-01 실측): Gmail 커넥터의 첨부 한도가 10MB 인데 키트는 13.2MB 다. 또 Gmail 은 `.js`·`.ps1` 이 든 압축 파일을 막는다(키트에 사이트 소스 .js 4개, 한글 확인 도구 .ps1 2개). 한도나 걸러내기를 다른 길로 돌아가지 않는다 — 사용자에게 알리고 고르게 한다.
- GitHub 비공개 저장소 `ASH-Aiden/policywiki-claude_code`(2026-12-02 사용자 지시)에 키트 내용을 그대로 올려 둔다. **2026-12-03부터 무엇을 바꾸면 그 턴에 같이 올린다**([[always-sync-github]]). 고칠 때: `python 이식키트/만들기/sync_repo.py` → `이식키트/repo` 에서 `git add -A && git commit && git push`(푸시 인증은 Git Credential Manager — 첫 푸시 때 사용자가 직접 승인했다). `.env`·데이터(2.4GB)는 올리지 않고, 공개로 바꾸지 않는다. GitHub 화면을 다뤄야 하면 사용자의 Edge(Claude 브라우저 확장 연결 — 앱 안 브라우저에는 GitHub 로그인이 없다)를 사용자가 고른 경우에 쓴다.
- GitHub 첫 화면 글(README)의 원본은 `이식키트/만들기/src/README_github.md` 다 — `repo/README.md` 를 직접 고치면 다음 `sync_repo.py` 때 덮어써진다. 사용자가 GitHub 화면에서 고친 것(2026-12-02: 맨 위 `https://policywiki-d95ba8.pages.dev/` 한 줄, 제목 `# PolicyWiki`)은 원본에 옮겨 두었다 — 그 두 줄을 내가 되돌리지 않는다. 받는 사람이 읽는 글이라 존댓말·조사 붙여 쓰기로, 받기 → 설치 → 직접 할 일 → 점검 순서로 쓴다(2026-12-02 사용자 지시 "다운받는 사람 입장에서 보기 좋게끔"). 명령은 한 블록에 하나씩(블록 안에 설명을 섞지 않는다 — 통째로 복사해 실행한다).
- Claude 앱의 예약 등록은 파일로 옮겨지지 않는다 — 새 컴퓨터에서 `create_scheduled_task` 로 만든 뒤 `install.py --claude` 가 지시문을 덮어쓴다. 관련: [[policywiki-project]], [[work-env-vdi]]
