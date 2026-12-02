"""
koreanize_backlog.py - 영문(비한국어)으로 남은 auto_rough 요약을 기계번역으로 소화 (토큰 0)

수집 시 koreanize_rough 가 구글 무료 번역 실패(과부하)로 영문을 유지한 노트가
쌓인다(2026-09-13 실측: 9월분의 12%). 이 스크립트가 매일 daily.py 4.6단계에서
하루 최대 N건씩 재번역해 잔량을 소화한다.

- 대상: status=auto_rough & 본문 한글비율 < 0.35 & 본문 80자 이상
- frontmatter·제목·원본파일 링크는 불변, 본문만 koreanize_rough 재적용
- 오류 페이지 텍스트("Error 500")는 koreanize_rough 내부 가드가 차단

사용법: python scripts/koreanize_backlog.py [최대건수]   (기본 40)
"""
import re, sys, time, pathlib
from common import vault, koreanize_rough, _hangul_ratio


def run(cap: int = 40):
    fixed = fail = 0
    for p in sorted(vault().joinpath("20_Notes").glob("*.md"), reverse=True):
        if fixed >= cap:
            break
        t = p.read_text(encoding="utf-8")
        fm = re.search(r"^---\n.*?\n---\n", t, re.S)
        if not fm or "status: auto_rough" not in fm.group(0).replace('"', ""):
            continue
        body = t[fm.end():]
        core = re.sub(r">\s*원본 파일.*", "", body)
        core = re.sub(r"^#.*$", "", core, flags=re.M)
        if _hangul_ratio(core) >= 0.35 or len(re.sub(r"\s", "", core)) < 80:
            continue
        new_body = koreanize_rough(body)
        head = t[:fm.end()]
        # 제목도 비한국어면 번역해 frontmatter title·본문 # 제목에 '한글 (원제)' 병기
        # (파일명·위키링크는 불변 — 2026-09-14, 일본어 제목 노트 가독성)
        tm = re.search(r'^title:\s*"([^"\n]*)"', head, re.M)
        if tm and _hangul_ratio(tm.group(1)) < 0.3 and len(tm.group(1)) >= 8:
            kt = koreanize_rough(tm.group(1)).strip().replace('"', "'")
            if kt and kt != tm.group(1) and _hangul_ratio(kt) >= 0.3:
                new_title = f"{kt} ({tm.group(1)[:60]})".replace('"', "'")
                head = head[:tm.start(1)] + new_title + head[tm.end(1):]
                new_body = re.sub(r"^# .*$", f"# {new_title}", new_body,
                                  count=1, flags=re.M)
        if (head + new_body) != t and _hangul_ratio(new_body) >= _hangul_ratio(body):
            p.write_text(head + new_body, encoding="utf-8")
            fixed += 1
            time.sleep(0.4)                     # 구글 과부하 재발 방지
        else:
            fail += 1
            time.sleep(1.0)
    # 본문은 한국어인데 제목만 비한국어인 노트 — 하루 60건씩 '한글 (원제)' 병기
    # (2026-10-07 사용자 지시 '제목부터 꼭 한글로' — 잔여 199건 소화 가속; 신규는 수집 시점 변환)
    tfixed = 0
    for p in sorted(vault().joinpath("20_Notes").glob("*.md"), reverse=True):
        if tfixed >= 60:
            break
        t = p.read_text(encoding="utf-8")
        tm = re.search(r'^title:\s*"([^"\n]*)"', t[:900], re.M)
        if not tm:
            continue
        title = tm.group(1)
        if (_hangul_ratio(title) >= 0.3 or len(title) < 8
                or "(" in title[-14:]):          # 영문 제목도 대상(2026-10-07 — CJK 한정 제거)
            continue
        kt = koreanize_rough(title).strip().replace('"', "'")
        if not kt or kt == title or _hangul_ratio(kt) < 0.3:
            continue
        new_title = f"{kt} ({title[:55]})".replace('"', "'")
        t = t[:tm.start(1)] + new_title + t[tm.end(1):]
        t = re.sub(r"^# .*$", f"# {new_title}", t, count=1, flags=re.M)
        p.write_text(t, encoding="utf-8")
        tfixed += 1
        time.sleep(0.4)
    print(f"[한글화 잔량 소화] 본문 {fixed}건(실패 {fail}), 제목 병기 {tfixed}건")


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
