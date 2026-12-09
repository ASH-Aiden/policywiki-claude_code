"""KDI 경제정책정보 깊이 훑기 — 컴퓨터가 며칠 꺼져 있던 뒤의 보충 수집(토큰 0).

평소 수집(ingest_kdi_policy.run)은 2026-12-09 부터 날짜 기준이다 — 목록마다 최근 3일(kdi_policy.lookback_days)
발행분이 있는 쪽까지 뒤로 넘기며 본다. (그 전에는 맨 위 2쪽만 봐서, 하루 60~90건이 올라오는 '정책자료'는 평소에도
하루 20~50건을 보지 못했고, 며칠 쉬면 그 사이 항목이 통째로 밀려났다 — 2026-12-07 실측: 12-03~12-07 의 172건이
3~11쪽에 있었다.) 평소 수집이 보는 3일보다 오래 쉬었을 때의 공백은 이 도구가 메운다.

이 도구는 목록을 뒤로 넘기며 '이 날짜 이후' 항목을 수집 스크립트의 collect_item 에 넘긴다 —
선별(제외 제목·발행기관 게이트)·중복 차단·저장 규칙은 평소 수집과 같다. 훑는 일 자체도 평소 수집과 같은
ingest_kdi_policy.scan_since 가 한다(여기의 scan 은 그것을 부르는 얇은 껍데기다).

2026-12-08 부터 daily.py 가 스스로 부른다(사용자 지시 "며칠 꺼졌다 켜졌을 때 수집이 스스로 깊이 훑어"):
마지막 수집에서 36시간 넘게 지났으면 catchup.py 가 scan() 으로 세 목록을 1쪽부터 훑는다. 손으로 돌릴 일은 드물다.

  python scripts/kdi_backfill.py probe [YYYY-MM-DD] [끝 쪽=12]
      읽기만 한다(색인·원본을 건드리지 않는다): 목록마다 쪽별 발행일 범위와 '아직 안 본 것' 수
  python scripts/kdi_backfill.py run <kind> <첫 쪽> <끝 쪽> <YYYY-MM-DD> [신규 상한=40]
      kind: domestic(국내연구자료) | international(해외연구자료) | material(정책자료)

손으로 돌린 뒤에는 process.py → build_daily_brief.py(인자 없이 — 날짜를 주면 이미 있는 브리핑의 수록 목록을 그대로 둬
같은 날 나중에 생긴 노트가 실리지 않는다) → refresh_wiki.py → check_integrity.py 순서로 잇는다.
노트를 지우는 작업(새벽 정밀요약의 drop_note)이나 다른 수집·처리 작업이 도는 동안에는 돌리지 않는다
(색인 파일을 서로 덮어쓴다).
"""
import collections
import sys
import time

import ingest_kdi_policy as K
from common import load_index

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KINDS = ("domestic", "international", "material")


def page_rows(kind: str, pg: int):
    """목록 한 쪽의 (id, 제목, 기관, 발행일) — 수집 스크립트의 것을 그대로 쓴다."""
    return K.page_rows(kind, pg)


def scan(kind: str, since: str, first: int = 1, last: int = 40, cap: int = 40,
         deadline: float = None, dry: bool = False, until: str = "") -> dict:
    """kind 목록을 first 쪽부터 뒤로 넘기며 since(YYYY-MM-DD) 이후 발행분을 collect_item 에 넘긴다.
    평소 수집과 같은 ingest_kdi_policy.scan_since 를 부른다(바닥 쪽 없이 — 날짜만으로 끊는다).
    until 을 주면 그 날짜 뒤 발행분은 건드리지 않는다(받아 두기 — catchup.py reserve).
    반환: {new, skip, done, fail, old, old_unseen, unseen, pages(읽은 쪽 수), complete(끝까지 훑었는가), why(멈춘 까닭)}
    """
    if until:
        return K.scan_since(kind, since, first, last, cap, deadline, dry=dry, until=until)
    return K.scan_since(kind, since, first, last, cap, deadline, dry=dry)


def probe(since: str, last: int):
    urls = load_index().get("urls", {})
    for kind in KINDS:
        per = collections.OrderedDict()
        need = 0
        for pg in range(1, last + 1):
            try:
                rows = page_rows(kind, pg)
            except Exception as e:
                print(f"  ! 목록 접근 실패({kind} p{pg}): {e}")
                break
            dates = [d for _, _, _, d in rows if d]
            unseen = sum(1 for i, _, _, _ in rows if K.canon(kind, i) not in urls)
            per[pg] = (len(rows), min(dates) if dates else "?", max(dates) if dates else "?", unseen)
            if dates and max(dates) < since:
                break
            need = pg
            time.sleep(0.8)
        print(f"[{K.LISTS.get(kind, kind)}] {since} 이후 항목이 있는 마지막 쪽: {need}")
        for pg, (n, lo, hi, unseen) in per.items():
            print(f"   {pg}쪽: {n}건, 발행일 {lo}~{hi}, 아직 안 본 것 {unseen}건")


def run(kind: str, first: int, last: int, since: str, cap: int):
    print(f"[KDI정책정보 보충] {K.LISTS.get(kind, kind)} {first}~{last}쪽, {since} 이후, 신규 상한 {cap}")
    r = scan(kind, since, first, last, cap)
    print(f"  → 신규 {r['new']}건 · 제외/중복 {r['skip']}건 · 이미 본 것 {r['done']}건"
          f" · 실패 {r['fail']}건 · 기간 밖 {r['old']}건 · {r['pages']}쪽 읽음"
          f" — {'끝까지 훑음' if r['complete'] else '덜 훑음'}({r['why']})")


def main():
    a = sys.argv[1:]
    if a and a[0] == "probe":
        probe(a[1] if len(a) > 1 else "0000-00-00", int(a[2]) if len(a) > 2 else 12)
    elif len(a) >= 5 and a[0] == "run" and a[1] in KINDS:
        run(a[1], int(a[2]), int(a[3]), a[4], int(a[5]) if len(a) > 5 else 40)
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
