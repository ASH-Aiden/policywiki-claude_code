---
name: bash-tool-long-heredoc
description: 이 PC 의 Bash 도구는 긴(약 8KB 이상) heredoc·백슬래시 든 파이썬 heredoc 이 깨진다 — 긴 스크립트는 Write 로 파일을 만들어 실행
metadata:
  node_type: memory
  type: reference
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-11-22T07:44:17.789Z
---

이 PC(Windows, Git Bash)의 Bash 도구에서 `cat > x.py <<'EOF'` 로 120줄 안팎(약 8~9KB)의 파이썬 코드를 쓰면 `unexpected EOF while looking for matching quote` 로 실패했다(2026-11-16, 두 번). 3KB 안팎의 heredoc 은 정상. heredoc 안의 `\(` 같은 이중 백슬래시가 하나로 줄어드는 일도 있었다. 2026-11-22 에는 짧은 heredoc(1KB)으로 파이썬 파일을 고치다가 정규식 치환문의 역참조(`r"\\1"`)가 제어 문자(\x01)로 박혔다 — 오류 없이 조용히 틀린 코드가 들어가므로 **길이와 상관없이 역슬래시가 하나라도 들면 heredoc 을 쓰지 않는다**.

대처: 긴 스크립트·정규식이 많은 코드는 Write 도구로 스크래치패드에 파일을 만들고 `python <파일>` 로 실행한다. `python -I` 는 `PYTHONUTF8` 을 무시하므로 `-X utf8` 을 직접 준다.
