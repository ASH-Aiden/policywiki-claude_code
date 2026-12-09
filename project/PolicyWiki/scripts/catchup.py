"""수집 보충 — 컴퓨터가 며칠 꺼져 있다 켜졌을 때 수집이 스스로 깊이 훑게 한다(토큰 0, daily.py 가 부른다).

2026-12-08 사용자 지시 "며칠 꺼졌다 켜졌을 때 수집이 스스로 깊이 훑어".

까닭: 수집처마다 '1회 실행 상한'이 있고 KDI 경제정책정보는 목록 2쪽만 훑는다. 그래서 며칠 만에 돌아도 하루치만
들어오고, KDI '정책자료'는 하루 수십 건이 올라와 그 사이 항목이 2쪽 밖으로 밀려 영영 수집되지 않는다
(2026-12-04~07 나흘 중단 때 172건이 3~11쪽에 있었고, 손으로 추가 수집과 kdi_backfill.py 를 돌려 받았다).

daily.py 의 세 단계:
  begin()  0.5단계 — 마지막 수집에서 얼마나 지났는지 보고 '쉰 밤 수'를 센다(36시간 미만 0, 그 뒤 24시간마다 1).
           쉰 밤이 있으면(또는 지난 보충이 덜 끝났으면) 이번 실행을 보충 수집으로 돌린다:
           ① 메일 조회 기간을 '마지막 수집 전날부터 오늘까지' + 2일로 넓히고(평소 설정보다 길 때만, 최대 45일)
           ② RSS·웹 수집처의 1회 상한을 늘린다.
           이 프로세스 안의 설정값만 바꾼다 — 설정 파일(sources.yaml)은 그대로다.
  deep()   3.8단계 — KDI 경제정책정보 세 목록을 1쪽부터 뒤로 넘기며 '마지막 수집 전날' 발행분이 나올 때까지 훑는다
           (kdi_backfill.scan → ingest_kdi_policy.collect_item: 선별·중복 차단은 평소와 같다).
  finish() 3.9단계 — 이번 실행을 '수집함'으로 적는다. 통신이 아예 안 된 실행은 적지 않는다(다음 실행이 그만큼 더 훑는다).

시간대에 따라 다르게 돈다:
  · 새벽(02:45~04:35) — 03:50 메일 앞이라 조심스럽게: 상한은 dawn_factor(2)배까지, KDI 깊이 훑기는
    dawn_kdi_seconds(150초)·dawn_kdi_until(03:30) 전까지만·신규 kdi_cap_dawn(25)건까지. 덜 훑은 목록은 상태 파일에
    '남은 일'로 적어 두고 다음 실행들이 이어서 한다(6회 돌아도 안 끝나면 그만두고 health.log 에 적는다).
  · 그 밖(사용자가 낮·저녁에 켠 경우) — 상한을 '쉰 밤 수 + 1'배(최대 max_factor 4배)로 늘리고 KDI 를 끝까지
    (day_kdi_seconds 1,500초·목록마다 신규 kdi_cap_day 80건) 훑는다.
상한 늘리기와 메일 기간 넓히기는 공백을 알아챈 첫 실행에서만 한다(이어서 하는 실행은 KDI 남은 목록만).

상태 파일 99_Logs/collect_state.json 은 이 도구만 쓴다(손으로 고치지 않는다):
  last_ok(마지막으로 수집 단계를 끝낸 실행의 시작 시각) · pending(덜 끝난 보충) · history(보충 수집 기록 최근 20건) ·
  reserve(받아 둔 자료 — 아래 '받아 두기')
설정: config/settings.yaml 의 catchup(없으면 아래 DEF). enabled: false 면 판정도 보충도 하지 않고 시각만 적는다.

받아 두기(2026-12-09 사용자 지시 "2는 진행하고 … 2는 이번주 내에 수집량이 적은날 주제 선정에 이용하는걸로해"):
  밀린 발행분을 한꺼번에 넣으면 그날 수집분이 불어나 새벽 정밀요약의 하룻밤 상한을 넘긴다. 그래서 reserve 는 그 기간
  발행분의 원본만 받아 두고(색인에는 '본 것'으로 적힌다) 문서 처리(process.py — 노트화)는 미룬다. process.py 는
  held() 가 돌려주는 원본을 건너뛴다(상태를 읽지 못하면 전부 처리한다).
  풀리는 때: ① 수집 실행의 3.8단계(reserve_check)에서 문서 처리를 기다리는 원본(waiting_raw — 최근 3일 안에 받은 것 중
  처리 기록이 없는 것, 받아 둔 것 제외)이 reserve_quiet(20)건 이하일 때. 마지막 수집과 같은 날이거나 12시간이 안 된 실행 ·
  쉰 밤 뒤의 보충 실행 · 통신이 안 된 실행은 수집량으로 정하지 않는다 ② 늦어도 by 날짜(기본 그 주 일요일)의 실행 —
  날짜가 되면 held() 가 빈 집합을 돌려주므로 3.8단계가 돌지 않아도 처리된다 ③ release 로 손수.
  풀린 실행의 문서 처리에서 노트가 되어 그날 데일리브리핑과 그 뒤의 주제 선정 후보에 들어간다.

  python scripts/catchup.py status                              # 상태와, 지금 수집이 돌면 어떻게 될지(읽기만)
  python scripts/catchup.py plan <마지막 수집 ISO> <지금 ISO>     # 계산만(시험용 — 아무것도 쓰지 않는다)
  python scripts/catchup.py mark [ISO]                          # 그 시각(기본 지금)에 수집을 마친 것으로 적는다 — 처음 한 번
  python scripts/catchup.py sweep <YYYY-MM-DD> [초=1500] [상한=80]   # 손으로: 그 날짜 이후 KDI 발행분을 지금 깊이 훑는다
        (뒤에 process.py → build_daily_brief.py → refresh_wiki.py → check_integrity.py. 다른 수집·정밀요약이 도는 동안에는 금지)
  python scripts/catchup.py reserve <시작일> <끝일> [--by YYYY-MM-DD] [--quiet N] [--seconds N] [--cap N]
        # 받아 두기: 그 기간(끝일 포함) KDI 발행분을 지금 깊이 훑어 원본만 받아 둔다(끝일 뒤 발행분은 건드리지 않는다).
        # 덜 훑었거나 중간에 끊겼으면 같은 명령을 다시 돌린다 — 이어서 받고, 앞선 실행이 받아 놓고 적지 못한 원본도 색인에서
        # 다시 찾아 함께 적는다(적히기 전에 수집이 돌면 그 원본은 그날 그대로 처리된다). 다른 수집·정밀요약이 도는 동안에는 금지
  python scripts/catchup.py release                             # 받아 둔 것을 지금 푼다 — 다음 문서 처리에서 노트가 된다
시험용 환경변수: PW_COLLECT_STATE(다른 상태 파일) · PW_CATCHUP_NOW(지금 시각 ISO) · PW_CATCHUP_DRY=1(KDI 를 수집하지 않고
세기만) · PW_CATCHUP_OFFLINE=1(통신 안 됨으로 본다).
"""
import datetime
import json
import os
import pathlib
import socket
import sys
import time

from common import SETTINGS, SOURCES, folder, vault

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEF = {"enabled": True, "dawn_factor": 2, "max_factor": 4, "dawn_kdi_seconds": 150, "dawn_kdi_until": "03:30",
       "day_kdi_seconds": 1500, "kdi_cap_dawn": 25, "kdi_cap_day": 80, "kdi_max_pages": 40, "give_up_runs": 6,
       "reserve_quiet": 20, "reserve_max_pages": 60}
KINDS = ("material", "domestic", "international")           # 빨리 밀리는 정책자료부터
KNAME = {"material": "정책자료", "domestic": "국내연구자료", "international": "해외연구자료"}
_RUN = {"begun": False, "plan": None, "start": None, "deep": None, "applied": []}


def cfg() -> dict:
    c = dict(DEF)
    c.update(SETTINGS.get("catchup") or {})
    return c


def state_path() -> pathlib.Path:
    p = os.environ.get("PW_COLLECT_STATE")
    return pathlib.Path(p) if p else vault() / "99_Logs" / "collect_state.json"


def load() -> dict:
    try:
        d = json.loads(state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save(st: dict):
    f = state_path()
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, f)


def now() -> datetime.datetime:
    s = os.environ.get("PW_CATCHUP_NOW")
    return datetime.datetime.fromisoformat(s) if s else datetime.datetime.now()


def is_dawn(t: datetime.datetime) -> bool:
    m = t.hour * 60 + t.minute
    return 2 * 60 + 45 <= m < 4 * 60 + 35


def missed_nights(last: datetime.datetime, t: datetime.datetime) -> int:
    """마지막 수집(last)과 지금(t) 사이에 빠진 밤 수. 하루 한 번(03:05) 도는 것이 정상이라
    36시간 미만이면 0, 그 뒤로 24시간마다 1씩 는다(48시간 = 1, 60시간 = 2 …)."""
    h = (t - last).total_seconds() / 3600
    return max(0, int((h - 12) // 24))


def plan(st: dict, t: datetime.datetime, c: dict = None):
    """이번 실행의 보충 계획(없으면 None). 아무것도 쓰지 않는다."""
    c = c or cfg()
    if not c.get("enabled", True):
        return None
    pend = st.get("pending")
    if not (isinstance(pend, dict) and pend.get("since")):
        pend = None
    last = None
    try:
        last = datetime.datetime.fromisoformat(st["last_ok"])
    except Exception:
        pass
    missed = missed_nights(last, t) if last else 0
    if not missed and not pend:
        return None
    dawn = is_dawn(t)
    p = {"dawn": dawn, "new_gap": bool(missed)}
    if missed:
        since = (last.date() - datetime.timedelta(days=1)).isoformat()      # 마지막 수집 전날 발행분까지(하루 겹쳐 훑는다)
        if pend and pend.get("since"):                                      # 앞선 보충이 덜 끝난 채 또 쉬었다 — 더 이른 날짜부터
            since = min(since, pend["since"])
        p.update(missed=missed, since=since, found=t.isoformat(timespec="seconds"), runs=0,
                 kdi={k: False for k in KINDS})
    else:
        p.update(missed=int(pend.get("missed", 1)), since=pend["since"], found=pend.get("found", ""),
                 runs=int(pend.get("runs", 0)), kdi={k: bool((pend.get("kdi") or {}).get(k)) for k in KINDS})
    first = p["runs"] == 0
    days = (t.date() - datetime.date.fromisoformat(p["since"])).days + 2
    p["mail_days"] = min(days, 45) if first else 0
    fx = min(p["missed"] + 1, int(c["max_factor"]))
    if dawn:
        fx = min(fx, int(c["dawn_factor"]))
    p["factor"] = max(1, fx) if first else 1
    p["kdi_seconds"] = int(c["dawn_kdi_seconds"] if dawn else c["day_kdi_seconds"])
    p["kdi_cap"] = int(c["kdi_cap_dawn"] if dawn else c["kdi_cap_day"])
    p["kdi_until"] = str(c["dawn_kdi_until"]) if dawn else ""
    return p


def apply(p: dict, sources: dict = None) -> list:
    """보충 계획을 이번 실행의 수집 설정에 반영한다(이 프로세스 안에서만). 바꾼 것을 글로 돌려준다."""
    src = SOURCES if sources is None else sources
    out = []
    em = src.get("email")
    if p.get("mail_days") and isinstance(em, dict) and em.get("enabled"):
        cur = int(em.get("since_days", 2))
        if p["mail_days"] > cur:
            em["since_days"] = p["mail_days"]
            out.append(f"메일 조회 기간 {cur}일 → {p['mail_days']}일")
    fx = int(p.get("factor", 1))
    if fx > 1:
        n = 0
        for key in ("rss_sources", "web_sources"):
            for s in src.get(key) or []:
                if isinstance(s, dict) and s.get("enabled", True) is not False and isinstance(s.get("max_new_per_run"), int):
                    s["max_new_per_run"] *= fx
                    n += 1
        out.append(f"RSS·웹 수집처 {n}곳의 1회 상한 ×{fx}")
    return out


def online() -> bool:
    if os.environ.get("PW_CATCHUP_OFFLINE"):
        return False
    for host, port in (("eiec.kdi.re.kr", 443), ("imap.gmail.com", 993), ("www.motir.go.kr", 443)):
        try:
            socket.create_connection((host, port), timeout=8).close()
            return True
        except OSError:
            continue
    return False


# ───────── 받아 두기 — 밀린 발행분의 원본만 지금 받아 두고, 문서 처리(노트화)는 수집이 적은 날로 미룬다 ─────────
RAW_EXT = ("*.pdf", "*.html", "*.htm")                      # process.py 가 문서로 처리하는 원본


def rel(p) -> str:
    """볼트 상대경로('/' 구분) — 받아 둔 원본을 가리키는 이름."""
    p = pathlib.Path(p)
    try:
        return p.relative_to(vault()).as_posix()
    except ValueError:
        try:
            return p.resolve().relative_to(vault().resolve()).as_posix()
        except Exception:
            return p.as_posix()


def raw_since(ts: float) -> list:
    """ts(time.time() 값) 이후에 생긴 원본의 볼트 상대경로."""
    root, out = folder("raw"), set()
    for ext in RAW_EXT:
        for p in root.rglob(ext):
            try:
                if p.stat().st_mtime >= ts:
                    out.add(rel(p))
            except OSError:
                pass
    return sorted(out)


def kdi_unprocessed(since: str, until: str) -> list:
    """색인에 적힌 KDI 수집분 가운데 발행일이 그 기간(끝일 포함)이고, 원본이 있는데 문서 처리 기록이 없는 것(볼트 상대경로).
    받아 두기가 끊겨 상태 파일에 적지 못한 원본을 다음 실행이 다시 찾으려고 쓴다."""
    from common import load_index
    idx = load_index()
    done = {rel(v["file"]) for v in (idx.get("processed") or {}).values() if isinstance(v, dict) and v.get("file")}
    out = set()
    for v in (idx.get("urls") or {}).values():
        if not isinstance(v, dict) or not v.get("path") or not str(v.get("source") or "").startswith("KDI"):
            continue
        if not (since <= str(v.get("date") or "")[:10] <= until):
            continue
        r = rel(v["path"])
        if r not in done and (vault() / r).is_file():
            out.add(r)
    return sorted(out)


def _reserved(st: dict):
    """아직 풀리지 않은 '받아 둔 자료'(없으면 None)."""
    r = st.get("reserve")
    return r if isinstance(r, dict) and r.get("files") and not r.get("released") else None


def held() -> set:
    """process.py 가 이번에 건너뛸 원본(볼트 상대경로). 받아 둔 것이 없거나 풀렸거나 기한(by)이 됐으면 빈 집합."""
    r = _reserved(load())
    if not r or now().date().isoformat() >= str(r.get("by") or ""):
        return set()
    return set(r["files"])


def waiting_raw(days: int = 3) -> int:
    """문서 처리를 기다리는 원본 수 — 최근 days 일 안에 받은 원본 가운데 색인에 처리 기록이 없는 것(받아 둔 것 제외).
    '수집이 적은 실행'인지 보는 값이다. 그 실행이 새로 받은 것에, 낮에 따로 받아 아직 처리하지 않은 것이 더해진다."""
    from common import load_index
    done = {v.get("file") for v in (load_index().get("processed") or {}).values() if isinstance(v, dict)}
    r = _reserved(load())
    hold = set(r["files"]) if r else set()
    ts, n = time.time() - days * 86400, 0
    for ext in RAW_EXT:
        for p in folder("raw").rglob(ext):
            try:
                if p.stat().st_mtime >= ts and str(p) not in done and rel(p) not in hold:
                    n += 1
            except OSError:
                pass
    return n


def _free(st: dict, r: dict, why: str):
    r["released"] = now().isoformat(timespec="seconds")
    r["why"] = why
    hist = st.setdefault("history", [])
    hist.append({"at": r["released"], "reserve": "released", "files": len(r["files"]), "why": why})
    del hist[:-20]
    save(st)


def reserve_check():
    """3.8단계(문서 처리 앞): 받아 둔 자료를 이번 실행에서 처리하게 풀지 정한다 — 수집이 적은 실행이면 푼다."""
    st = load()
    r = _reserved(st)
    if not r:
        return
    t = now()
    by = str(r.get("by") or "")
    quiet = int(cfg()["reserve_quiet"] if r.get("quiet") is None else r["quiet"])
    head = f"  받아 둔 자료 {len(r['files'])}건({r.get('since', '')}~{r.get('until', '')} 발행분)"
    tail = f"(늦어도 {by} 실행에서 처리)"
    if t.date().isoformat() >= by:
        _free(st, r, f"기한({by})")
        print(f"{head} — 기한이 되어 이번 실행에서 처리한다")
        return
    start = _RUN.get("start") if _RUN.get("begun") else None
    if not start:
        print(f"{head} 대기 — 판정 단계가 돌지 않았다 {tail}")
        return
    try:
        last = datetime.datetime.fromisoformat(st["last_ok"])
    except Exception:
        last = None
    p = _RUN.get("plan")
    if last and (last.date() == start.date() or (start - last).total_seconds() < 12 * 3600):
        print(f"{head} 대기 — 마지막 수집({st['last_ok'][:16]}) 뒤 얼마 안 된 실행이라 수집량으로 정하지 않는다 {tail}")
    elif p and p.get("new_gap"):
        print(f"{head} 대기 — 쉰 밤 뒤의 보충 실행이라 수집량으로 정하지 않는다 {tail}")
    elif not online():
        print(f"{head} 대기 — 통신이 되지 않는다 {tail}")
    else:
        got = waiting_raw()
        if got <= quiet:
            _free(st, r, f"문서 처리를 기다리는 원본 {got}건(기준 {quiet}건 이하)")
            print(f"{head} — 문서 처리를 기다리는 원본이 {got}건(기준 {quiet}건 이하)이라 이번 실행에서 함께 처리한다")
        else:
            print(f"{head} 대기 — 문서 처리를 기다리는 원본 {got}건(기준 {quiet}건 이하일 때 처리) {tail}")


def _reserve_cmd(a: list):
    """reserve <시작일> <끝일> [--by YYYY-MM-DD] [--quiet N] [--seconds N] [--cap N] — 그 기간 발행분을 지금 받아만 둔다."""
    pos, opt, i = [], {}, 0
    while i < len(a):
        if a[i].startswith("--"):
            opt[a[i][2:]] = a[i + 1] if i + 1 < len(a) else ""
            i += 2
        else:
            pos.append(a[i])
            i += 1
    if len(pos) != 2:
        print(__doc__)
        sys.exit(2)
    since, until = pos
    if datetime.date.fromisoformat(since) > datetime.date.fromisoformat(until):
        sys.exit("시작일이 끝일보다 늦다")
    t = now()
    c = cfg()
    old = _reserved(load()) or {}
    by = opt.get("by") or old.get("by") or (t.date() + datetime.timedelta(days=6 - t.weekday())).isoformat()
    datetime.date.fromisoformat(by)
    quiet = int(opt.get("quiet") or (c["reserve_quiet"] if old.get("quiet") is None else old["quiet"]))
    import ingest_kdi_policy as K
    import kdi_backfill as KB
    lists = (SOURCES.get("kdi_policy") or {}).get("lists") or list(K.LISTS)
    dry = bool(os.environ.get("PW_CATCHUP_DRY"))
    cap = int(opt.get("cap") or c["kdi_cap_day"])
    last = max(int(c["kdi_max_pages"]), int(c["reserve_max_pages"]))
    t0 = time.time()
    deadline = t0 + int(opt.get("seconds") or c["day_kdi_seconds"])
    res = {}
    for kind in KINDS:
        if kind not in lists:
            continue
        print(f"[받아 두기] {KNAME[kind]} — {since}~{until} 발행분, 신규 상한 {cap}건" + (" (세기만)" if dry else ""), flush=True)
        r = KB.scan(kind, since, 1, last, cap, deadline, dry=dry, until=until)
        res[kind] = r
        print(f"  → 신규 {r['new']}건 · 제외/중복 {r['skip']}건 · 아직 안 본 것 {r['unseen']}건 · 이미 본 것 {r['done']}건 · 실패 {r['fail']}건"
              f" · 뒤 날짜라 지나친 것 {r.get('later', 0)}건 · {r['pages']}쪽 읽음 — "
              + ("끝까지 훑음" if r["complete"] else f"덜 훑음({r['why']})"), flush=True)
    if dry:
        print("세기만 했다 — 아무것도 적지 않는다")
        return
    got = set(raw_since(t0 - 2))                             # 이번 실행이 받은 원본
    found = set(kdi_unprocessed(since, until))               # 색인에서 다시 찾는다 — 앞선 실행이 끊겨 적지 못한 것까지
    files = sorted(set(old.get("files") or []) | got | found)
    if not files:
        print("받아 둘 원본이 없다 — 받아 둔 자료로 적지 않는다")
        return
    made = t.isoformat(timespec="seconds")
    st = load()
    st["reserve"] = {"since": min(since, old.get("since") or since), "until": max(until, old.get("until") or until),
                     "by": by, "quiet": quiet, "made": old.get("made") or made, "files": files,
                     "scan": {k: {x: v[x] for x in ("new", "skip", "fail", "pages", "complete", "why")} for k, v in res.items()},
                     "released": "", "why": ""}
    hist = st.setdefault("history", [])
    hist.append({"at": made, "reserve": "made", "files": len(files), "new": len(got), "since": since, "until": until, "by": by, "quiet": quiet})
    del hist[:-20]
    save(st)
    print(f"받아 둔 자료: 모두 {len(files)}건(이번 실행에서 새로 받은 것 {len(got)}건) — 문서 처리는 미룬다. 문서 처리를 기다리는 원본이 {quiet}건 이하인 "
          f"수집 실행에서, 늦어도 {by} 실행에서 노트가 된다.")
    left = [KNAME[k] for k, v in res.items() if not v["complete"]]
    if left:
        print(f"  ! 덜 훑은 목록: {'·'.join(left)} — 같은 명령을 다시 돌리면 이어서 받는다")
    if by <= t.date().isoformat():
        print("  ! 기한이 오늘 이전이라 다음 문서 처리에서 바로 처리된다")


def _release_cmd():
    st = load()
    r = _reserved(st)
    if not r:
        print("받아 둔 자료가 없다(또는 이미 풀렸다)")
        return
    _free(st, r, "손으로 풂")
    print(f"받아 둔 자료 {len(r['files'])}건을 풀었다 — 다음 문서 처리(process.py)에서 노트가 된다")


def _left(p: dict) -> list:
    return [k for k in KINDS if not p["kdi"].get(k)]


def describe(p: dict) -> list:
    mode = "새벽 방식(짧게, 남으면 다음 실행이 이어서)" if p["dawn"] else "낮·저녁 방식(끝까지)"
    if p["new_gap"]:
        head = f"쉰 밤 {p['missed']} — {p['since']} 이후 발행분까지 훑는다. {mode}"
    else:
        head = (f"지난 보충이 덜 끝남({p['found'][:16]} 에 알아챔, {p['runs'] + 1}회째) — 남은 KDI 목록: "
                + "·".join(KNAME[k] for k in _left(p)) + f". {mode}")
    kdi = f"KDI 깊이 훑기: 최대 {p['kdi_seconds']}초·목록마다 신규 {p['kdi_cap']}건" + (f"·{p['kdi_until']} 전까지만" if p["kdi_until"] else "")
    return [head, kdi]


# ───────────────────────── daily.py 가 부르는 세 단계 ─────────────────────────
def begin():
    _RUN.update(begun=False, plan=None, start=now(), deep=None, applied=[])
    c = cfg()
    st = load()
    t = _RUN["start"]
    _RUN["begun"] = True
    if not c.get("enabled", True):
        print("  보충 수집 꺼짐(settings.yaml catchup.enabled) — 시각만 적는다")
        return
    if not st.get("last_ok"):
        print("  수집 상태 기록이 아직 없다 — 이번 실행부터 적는다(쉰 날 판정은 다음 실행부터)")
        return
    p = plan(st, t, c)
    try:
        h = (t - datetime.datetime.fromisoformat(st["last_ok"])).total_seconds() / 3600
    except Exception:
        h = 0
    if not p:
        print(f"  쉰 밤 없음(마지막 수집 {st['last_ok'][:16]} — {h:.0f}시간 전)")
        return
    _RUN["plan"] = p
    print(f"  [보충] 마지막 수집 {st['last_ok'][:16]} — {h:.0f}시간 전")
    for ln in describe(p):
        print("  [보충] " + ln)
    _RUN["applied"] = apply(p)
    for ln in _RUN["applied"]:
        print("  [보충] " + ln)


def deep():
    try:
        reserve_check()                                                  # 받아 둔 자료를 이번 실행에서 처리할지(문서 처리 앞)
    except Exception as e:
        print(f"  받아 둔 자료: 판정하지 못했다({type(e).__name__}) — 기한이 되면 그대로 처리된다")
    p = _RUN.get("plan")
    if not p:
        print("  해당 없음")
        return
    c = cfg()
    kc = SOURCES.get("kdi_policy") or {}
    if not kc.get("enabled"):
        print("  [보충] KDI 정책정보 수집이 꺼져 있다 — 깊이 훑기 없음")
        for k in KINDS:
            p["kdi"][k] = True
        return
    import ingest_kdi_policy as K
    import kdi_backfill as KB
    lists = kc.get("lists") or list(K.LISTS)
    for k in KINDS:
        if k not in lists:
            p["kdi"][k] = True
    budget = p["kdi_seconds"]
    if p["kdi_until"]:                                                   # 새벽: 이 시각 뒤로는 하지 않는다
        t = now()
        hh, mm = (int(x) for x in p["kdi_until"].split(":"))
        budget = min(budget, int((t.replace(hour=hh, minute=mm, second=0, microsecond=0) - t).total_seconds()))
    if budget < 20:
        print(f"  [보충] 시간이 없어 KDI 깊이 훑기는 다음 실행으로 미룬다(새벽에는 {p['kdi_until']} 전까지만 한다)")
        return
    dry = bool(os.environ.get("PW_CATCHUP_DRY"))
    deadline = time.time() + budget
    res = {}
    for kind in _left(p):
        left = int(deadline - time.time())
        if left < 10:
            break
        print(f"  [보충] {KNAME[kind]} — {p['since']} 이후 발행분, 신규 상한 {p['kdi_cap']}건, 남은 시간 {left}초" + (" (세기만)" if dry else ""))
        r = KB.scan(kind, p["since"], 1, int(c["kdi_max_pages"]), p["kdi_cap"], deadline, dry=dry)
        res[kind] = r
        if r["complete"]:
            p["kdi"][kind] = True
        seen = f"아직 안 본 것 {r['unseen']}건 · " if dry else f"신규 {r['new']}건 · 제외/중복 {r['skip']}건 · 실패 {r['fail']}건 · "
        print(f"    → {seen}이미 본 것 {r['done']}건 · {r['pages']}쪽 읽음 — "
              + ("끝까지 훑음" if r["complete"] else f"덜 훑음({r['why']})"))
    _RUN["deep"] = res


def finish():
    if not _RUN.get("begun"):
        print("  판정 단계가 돌지 않았다 — 상태를 그대로 둔다")
        return
    if not online():
        print("  ! 통신이 되지 않는다 — 이번 실행은 '수집함'으로 적지 않는다(다음 실행이 그만큼 더 훑는다)")
        return
    c = cfg()
    st = load()
    p = _RUN.get("plan")
    st["last_ok"] = _RUN["start"].isoformat(timespec="seconds")
    if p:
        p["runs"] = int(p.get("runs", 0)) + 1
        left = _left(p)
        ev = {"at": st["last_ok"], "missed": p["missed"], "since": p["since"], "mode": "dawn" if p["dawn"] else "day",
              "run": p["runs"], "applied": _RUN.get("applied") or [], "kdi": _RUN.get("deep") or {}, "left": left}
        if left and p["runs"] >= int(c["give_up_runs"]):
            st.pop("pending", None)
            msg = f"보충 수집을 {p['runs']}회 돌았는데 KDI 목록({'·'.join(KNAME[k] for k in left)})을 끝까지 훑지 못해 그만둔다(since {p['since']})"
            print("  [보충] " + msg)
            ev["gave_up"] = True
            try:
                with open(vault() / "99_Logs" / "health.log", "a", encoding="utf-8") as fh:
                    fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M} [수집 보충] {msg}\n")
            except Exception:
                pass
        elif left:
            st["pending"] = {"since": p["since"], "found": p["found"], "missed": p["missed"], "runs": p["runs"], "kdi": p["kdi"]}
            print(f"  [보충] 덜 끝남 — 남은 KDI 목록: {'·'.join(KNAME[k] for k in left)}. 다음 실행이 이어서 한다")
        else:
            st.pop("pending", None)
            print("  [보충] 끝 — 쉰 기간의 보충 수집을 마쳤다")
        hist = st.setdefault("history", [])
        hist.append(ev)
        del hist[:-20]
    elif "pending" in st and not (isinstance(st["pending"], dict) and st["pending"].get("since")):
        st.pop("pending", None)                                          # 읽을 수 없는 '남은 일'은 버린다
    save(st)
    print(f"  수집 상태 기록: {st['last_ok']}")


# ───────────────────────── 손으로 ─────────────────────────
def _status():
    st = load()
    t = now()
    print(f"상태 파일: {state_path()}")
    print(f"마지막 수집: {st.get('last_ok', '(기록 없음)')}")
    if st.get("pending"):
        print(f"덜 끝난 보충: {json.dumps(st['pending'], ensure_ascii=False)}")
    r = st.get("reserve")
    if isinstance(r, dict) and r.get("files"):
        if r.get("released"):
            print(f"받아 둔 자료: {len(r['files'])}건 — {r['released'][:16]} 에 풀림({r.get('why', '')})")
        else:
            print(f"받아 둔 자료: {len(r['files'])}건({r.get('since', '')}~{r.get('until', '')} 발행분, {str(r.get('made', ''))[:16]} 에 받음) — "
                  f"문서 처리를 기다리는 원본이 {r.get('quiet')}건 이하인 수집 실행에서, 늦어도 {r.get('by')} 실행에서 처리"
                  + ("" if held() else " [기한이 됨 — 다음 문서 처리에서 처리]"))
    for ev in (st.get("history") or [])[-3:]:
        print(f"기록: {json.dumps(ev, ensure_ascii=False)[:400]}")
    p = plan(st, t)
    print(f"지금({t:%Y-%m-%d %H:%M}) 수집이 돌면: " + ("평소대로(보충 없음)" if not p else ""))
    if p:
        for ln in describe(p):
            print("  " + ln)
        if p["mail_days"]:
            print(f"  메일 조회 기간 {p['mail_days']}일(평소 설정보다 길 때만 적용)")
        print(f"  RSS·웹 1회 상한 ×{p['factor']}")


def main():
    a = sys.argv[1:]
    if a[:1] == ["status"]:
        _status()
    elif a[:1] == ["plan"] and len(a) == 3:
        p = plan({"last_ok": a[1]}, datetime.datetime.fromisoformat(a[2]))
        print(json.dumps(p, ensure_ascii=False, indent=1) if p else "보충 없음")
    elif a[:1] == ["mark"]:
        st = load()
        st["last_ok"] = (datetime.datetime.fromisoformat(a[1]) if len(a) > 1 else datetime.datetime.now()).isoformat(timespec="seconds")
        save(st)
        print(f"수집 상태 기록: {st['last_ok']}")
    elif a[:1] == ["sweep"] and len(a) >= 2:
        import kdi_backfill as KB
        datetime.date.fromisoformat(a[1])
        deadline = time.time() + (int(a[2]) if len(a) > 2 else 1500)
        cap = int(a[3]) if len(a) > 3 else 80
        for kind in KINDS:
            print(f"[보충] {KNAME[kind]} — {a[1]} 이후 발행분, 신규 상한 {cap}건")
            r = KB.scan(kind, a[1], 1, int(cfg()["kdi_max_pages"]), cap, deadline, dry=bool(os.environ.get("PW_CATCHUP_DRY")))
            print(f"  → 신규 {r['new']}건 · 제외/중복 {r['skip']}건 · 아직 안 본 것 {r['unseen']}건 · 이미 본 것 {r['done']}건 · 실패 {r['fail']}건"
                  f" · {r['pages']}쪽 읽음 — " + ("끝까지 훑음" if r["complete"] else f"덜 훑음({r['why']})"))
    elif a[:1] == ["reserve"]:
        _reserve_cmd(a[1:])
    elif a[:1] == ["release"]:
        _release_cmd()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
