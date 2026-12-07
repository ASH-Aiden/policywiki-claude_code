"""KDI 경제정책정보 보충 수집 — 컴퓨터가 며칠 꺼져 있던 뒤에 손으로 돌린다(토큰 0).

평소 수집(ingest_kdi_policy.run)은 목록 2쪽만 훑는다. '정책자료'(부처 보도자료)는 하루 수십 건이 올라와
며칠만 쉬어도 그 사이 항목이 2쪽 밖으로 밀리고, 다음 수집은 다시 1~2쪽만 보므로 영영 들어오지 않는다
(2026-12-07 실측: 12-03~12-07 의 172건이 3~11쪽에 있었다. 국내연구·해외연구 목록은 2쪽이 일주일치라 밀리지 않았다).

이 도구는 지정한 쪽 범위를 훑어 '이 날짜 이후' 항목을 수집 스크립트의 collect_item 에 넘긴다 —
선별(제외 제목·발행기관 게이트)·중복 차단·저장 규칙은 평소 수집과 같다. daily.py 는 이 파일을 부르지 않는다.

  python scripts/kdi_backfill.py probe [YYYY-MM-DD] [끝 쪽=12]
      읽기만 한다(색인·원본을 건드리지 않는다): 목록마다 쪽별 발행일 범위와 '아직 안 본 것' 수
  python scripts/kdi_backfill.py run <kind> <첫 쪽> <끝 쪽> <YYYY-MM-DD> [신규 상한=40]
      kind: domestic(국내연구자료) | international(해외연구자료) | material(정책자료)

돌린 뒤에는 process.py → build_daily_brief.py(인자 없이 — 날짜를 주면 이미 있는 브리핑의 수록 목록을 그대로 둬
같은 날 나중에 생긴 노트가 실리지 않는다) → refresh_wiki.py → check_integrity.py 순서로 잇는다.
노트를 지우는 작업(새벽 정밀요약의 drop_note)이나 다른 수집·처리 작업이 도는 동안에는 돌리지 않는다
(색인 파일을 서로 덮어쓴다).
"""
import collections
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

import ingest_kdi_policy as K
from common import load_index

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KINDS = ("domestic", "international", "material")


def page_rows(kind: str, pg: int):
    """목록 한 쪽의 (id, 제목, 기관, 발행일) — ingest_kdi_policy.list_items 와 같은 규칙으로 읽는다."""
    url = f"{K.BASE}/policy/{kind}List.do" + (f"?pg={pg}" if pg > 1 else "")
    r = requests.get(url, headers=K.HEADERS, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    rows, seen = [], set()
    for a in soup.select(f'a[href*="{kind}View.do?"]'):
        m = re.search(r"[?&](?:ac|num)=(\d+)", a.get("href", ""))
        if not m or m.group(1) in seen:
            continue
        st = a.find("strong")
        raw = re.sub(r"\s+", " ", (st.get_text(" ", strip=True) if st else a.get_text(" ", strip=True))).strip()
        if len(raw) < 6:
            continue
        seen.add(m.group(1))
        rows.append((m.group(1), *K.split_title(raw)))
    return rows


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
    count = collections.Counter()
    print(f"[KDI정책정보 보충] {K.LISTS.get(kind, kind)} {first}~{last}쪽, {since} 이후, 신규 상한 {cap}")
    stop = False
    for pg in range(first, last + 1):
        if stop:
            break
        try:
            rows = page_rows(kind, pg)
        except Exception as e:
            print(f"  ! 목록 접근 실패({kind} p{pg}): {e}")
            break
        for item_id, title, series, pub in rows:
            if K.eiec_tripped():
                print("  ⚠ eiec 연속 실패 — 중단(잠시 뒤 다시 돌린다)")
                stop = True
                break
            if count["new"] >= cap:
                print(f"  상한 {cap}건 도달 — 중단({pg}쪽)")
                stop = True
                break
            if pub and pub < since:
                count["old"] += 1
                continue
            res = K.collect_item(kind, item_id, title, series, pub)
            count[res] += 1
            if res != "done":
                time.sleep(0.8)
        time.sleep(0.8)
    print(f"  → 신규 {count['new']}건 · 제외/중복 {count['skip']}건 · 이미 본 것 {count['done']}건"
          f" · 실패 {count['fail']}건 · 기간 밖 {count['old']}건")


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
