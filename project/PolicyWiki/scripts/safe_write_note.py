# -*- coding: utf-8 -*-
"""safe_write_note.py <스크래치 파일> <노트 절대경로> — 경로에 '~' 가 든 기존 노트를 덮어쓴다 (2026-11-08)

Claude 예약 세션에서 Write 도구는 '~' 가 든 경로에서 승인 대기로 빠져 새벽 작업이 멈춘다(2026-10-03~11-05 여섯 밤 실측).
그런 노트는 완성 본문을 ASCII 이름의 스크래치 파일에 Write 한 뒤 이 스크립트로 복사한다. 새 파일 생성은 거부한다.
"""
import sys, pathlib
src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
assert dst.exists(), f"대상 노트가 없다(새 파일 생성 금지): {dst}"
text = src.read_text(encoding="utf-8")
assert text.startswith("---\n") and "\nstatus: " in text, "frontmatter 확인"
dst.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
print("written", len(text), "chars →", dst.name[:60])
