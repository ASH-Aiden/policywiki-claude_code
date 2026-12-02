---
name: shell-output-30kb-limit
description: Claude 셸 도구(Bash)는 출력이 약 30KB(바이트)를 넘으면 본문 대신 2KB 미리보기만 넘긴다 — 한글은 약 1만 자가 한계
metadata:
  node_type: memory
  type: reference
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-11-22T03:42:31.460Z
---

이 PC 의 Claude 셸 도구(Bash)는 한 번의 출력이 약 30KB 를 넘으면 전체를 `tool-results/*.txt` 로 저장하고 `<persisted-output>` 2KB 미리보기만 돌려준다. 한도는 글자 수가 아니라 UTF-8 바이트다.

- 2026-11-18 실측: 한글 12,000자(35.2KB)는 잘렸고, 22.5KB 는 그대로 전달됐다.
- 한글·한자 본문은 약 6천 자(18KB), 영문은 약 1.8만 자씩 끊어 출력해야 전부 읽힌다.
- 셸 도구(Bash·PowerShell 모두)는 명령의 표준출력을 파이프가 아니라 임시 파일(`…/tasks/<id>.output`)로 받는다. 그래서 스크립트 안에서 `S_ISREG(stdout)` 로 "파일로 돌린 출력"을 가려내면 직접 호출이 전부 걸린다(2026-11-18 새벽 실사고: `read_source.py` 가 직접 호출을 기록하지 않아 무인 작업이 `| cat` 을 붙여 26구간을 다시 읽었다). 대신 이 파일의 크기(`os.fstat(1).st_size`)로 한 명령의 누적 출력이 한도를 넘었는지 알 수 있다.
- 무인 작업이 쓸 도구는 지시문에 적힌 명령 형태 그대로(파이프 없이) 시험한다. 나는 `| cut`·`| tail` 을 붙여 시험해서 위 결함을 놓쳤다.
- PolicyWiki 의 `scripts/read_source.py` 가 구간을 18KB 로 끊는 이유다. 새벽 예약 세션도 같은 도구를 쓰므로 "원문 전체를 print" 하는 방식은 긴 문서에서 앞 2KB 만 읽게 된다.

관련: [[policywiki-project]], [[bash-tool-long-heredoc]]
