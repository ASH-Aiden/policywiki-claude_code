# -*- coding: utf-8 -*-
"""
stage.py - 새벽 단계가 끝났는지 산출물로 판정한다 (읽기 전용, LLM 토큰 0) — 2026-12-16 발송 안정화

작업이 스스로 "끝났다"고 적은 말이 아니라 남아 있는 파일을 본다.
  R = 메일이 나가는 날. 그날 메일의 브리핑은 R-1 날짜의 데일리브리핑이다.
  수집       브리핑 파일이 있음(없으면 99_Logs/collect_state.json 의 마지막 수집 시각)
  정밀요약   그 브리핑의 '오늘의 종합'이 채워짐(실린 문서가 0건이면 해당 없음)
  한글 브리프 99_Logs/kiat_brief_log.json 의 R 항목이 ok 이고 그 hwpx 파일이 실제로 있음
  주간브리핑 R 이 금요일이면 40_Reports/주간브리핑/{R}_주간브리핑.md
  메일       99_Logs/mail_log.json 에 그 브리핑의 발송 기록

  python scripts/stage.py status [YYYY-MM-DD]     단계별 완료·미완료
  python scripts/stage.py ready [YYYY-MM-DD]      종료코드 0 = 보낼 준비됨 / 2 = 아직 / 3 = 기다려도 소용없음
  python scripts/stage.py missing [--days 14]     한글 브리프가 빠진 날짜(이른 것부터, 한 줄에 하나)

부르는 곳: run_mail.py(03:50 메일 — ready), 예약작업 policywiki-kiat-brief(missing), send_brief_mail.py(miss_cause).
시험: 환경변수 PW_STAGE_ROOT(볼트 자리)·PW_CLAUDE_LOGS(앱 로그 폴더)로 가짜 자료를 본다.
"""
import datetime
import json
import os
import pathlib
import re
import sys

from common import SETTINGS, vault

READY, NOT_YET, HOPELESS = 0, 2, 3
DONE, TODO, NA = "완료", "미완료", "해당 없음"


def root() -> pathlib.Path:
    return pathlib.Path(os.environ.get("PW_STAGE_ROOT") or vault())


def _day(s=None) -> datetime.date:
    if isinstance(s, datetime.date):
        return s
    return datetime.date.fromisoformat(s) if s else datetime.date.today()


def brief_file(r: datetime.date) -> pathlib.Path:
    d = r - datetime.timedelta(days=1)
    return root() / "40_Reports" / "데일리브리핑" / f"{d:%y_%m_%d} 데일리브리핑.md"


def _json(name: str, default):
    """파일이 없으면 default. 깨진 파일은 예외로 알린다(부르는 쪽이 종전 방식으로 돌아간다)."""
    p = root() / "99_Logs" / name
    if not p.exists():
        return default
    d = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(d, type(default)):
        raise ValueError(f"{name} 의 형식이 다름: {type(d).__name__}")
    return d


def kiat_entries(r: datetime.date) -> list:
    return [e for e in _json("kiat_brief_log.json", []) if isinstance(e, dict) and e.get("date") == r.isoformat()]


def issue_ok(r: datetime.date) -> bool:
    """그날 호의 한글 파일이 실제로 있는가"""
    return any(e.get("status") == "ok" and e.get("out") and (root() / str(e["out"])).is_file() for e in kiat_entries(r))


def stages(day=None) -> dict:
    r = _day(day)
    bf = brief_file(r)
    out = {}
    if bf.exists():
        text = bf.read_text(encoding="utf-8")
        out["수집"] = (DONE, bf.name)
        m = re.search(r"## 오늘의 종합\n+(.*?)\n*\*\*수집 (\d+)건", text, re.S)
        filled = bool(m and m.group(1).strip())
        docs = re.search(r"^## 수집 문서\s*$(.*)", text, re.S | re.M)
        empty = (int(m.group(2)) == 0) if m else not (docs and "[[" in docs.group(1))
        out["정밀요약"] = (DONE, "오늘의 종합 있음") if filled else (NA, "실린 문서 0건") if empty else (TODO, "오늘의 종합이 비어 있음")
    else:
        last = str(_json("collect_state.json", {}).get("last_ok") or "")
        ran = last[:10] >= r.isoformat()
        out["수집"] = (DONE, "그날 실을 문서가 없음") if ran else (TODO, "브리핑 파일 없음")
        out["정밀요약"] = (NA, "브리핑 파일 없음")
    if issue_ok(r):
        out["한글 브리프"] = (DONE, "hwpx 있음")
    else:
        es = kiat_entries(r)
        st = str(es[-1].get("status")) if es else ""
        out["한글 브리프"] = (TODO, "기록은 ok 인데 hwpx 파일이 없음" if st == "ok" else f"기록 {st}" if st else "기록 없음")
    if r.weekday() == 4:
        w = root() / "40_Reports" / "주간브리핑" / f"{r.isoformat()}_주간브리핑.md"
        out["주간브리핑"] = (DONE, w.name) if w.exists() else (TODO, "파일 없음")
    sent = _json("mail_log.json", {}).get(f"40_Reports/데일리브리핑/{bf.name}")
    out["메일"] = (DONE, str((sent or {}).get("at") or "")) if sent else (TODO, "발송 기록 없음") if bf.exists() else (NA, "브리핑 파일 없음")
    return out


def _kiat_gave_up(r: datetime.date) -> bool:
    """오늘 새벽 작업이 한글 브리프를 late·fail 로 끝냈는가. 전날 저녁에 적힌 late 는 새벽 작업이 이어서 하는 중일 수
    있으므로(2026-11-23 실제) 기록 파일이 R 03:00 뒤에 쓰였을 때만 끝난 것으로 본다."""
    es = kiat_entries(r)
    if not es or es[-1].get("status") not in ("late", "fail"):
        return False
    t = (root() / "99_Logs" / "kiat_brief_log.json").stat().st_mtime
    return datetime.datetime.fromtimestamp(t) >= datetime.datetime.combine(r, datetime.time(3, 0))


def dawn_failure(r: datetime.date) -> str:
    """그날 새벽의 사용량 한도 초과·로그인 만료(기다려도 풀리지 않는 것). 없으면 빈 문자열."""
    import send_brief_mail as SM
    hint = SM.night_failure_hint(r)
    return hint if ("한도 초과" in hint or "로그인 만료" in hint) else ""


def ready(day=None) -> tuple:
    """(코드, 까닭). 0 = 보낼 준비됨 / 2 = 아직 / 3 = 기다려도 소용없음"""
    r = _day(day)
    if not brief_file(r).exists():
        return READY, "그날 실을 브리핑이 없음"
    todo = [k for k, (s, _n) in stages(r).items() if s == TODO and k != "메일"]
    if not todo:
        return READY, "모든 단계 완료"
    why = dawn_failure(r)
    if why:
        return HOPELESS, f"{'·'.join(todo)} 미완료 — {why}"
    # 한글 브리프만 남았고 그 작업이 이미 포기했으면 더 기다리지 않는다(정밀요약이 남아 있으면 그것은 기다린다)
    if todo == ["한글 브리프"] and _kiat_gave_up(r):
        return HOPELESS, "한글 브리프가 late·fail 로 끝남"
    return NOT_YET, f"{'·'.join(todo)} 미완료"


def missing(days: int = 14) -> list:
    """한글 브리프가 빠진 날짜(이른 것부터). settings 의 kiat.backfill_from 보다 앞은 넣지 않는다.
    오늘 호는 새벽에는 만드는 중이므로 06시가 지난 뒤에만 센다."""
    now = datetime.datetime.now()
    start = now.date() - datetime.timedelta(days=days)
    frm = (SETTINGS.get("kiat") or {}).get("backfill_from")
    if frm:
        start = max(start, _day(str(frm)) if not isinstance(frm, datetime.date) else frm)
    end = now.date() if now.hour >= 6 else now.date() - datetime.timedelta(days=1)
    n = (end - start).days + 1
    return [d for d in (start + datetime.timedelta(days=i) for i in range(max(0, n))) if not issue_ok(d)]


def miss_cause(r: datetime.date) -> str:
    """그날 호가 빠진 까닭을 메일에 쓸 짧은 말로. 앱 로그로 알 수 없으면 '알 수 없음'."""
    try:
        import send_brief_mail as SM
        why = dawn_failure(r)
        if "한도 초과" in why:
            return "Claude 사용량 한도 초과"
        if "로그인 만료" in why:
            return "Claude 앱 로그인 만료"
        lines = SM.app_log_lines()
        if not lines or lines[0][:10] >= r.isoformat():        # 로그가 그날 앞까지 거슬러 가지 못하면 판단하지 않는다
            return "알 수 없음"
        # 새벽 작업은 03:02 에 시작한다 — 03:05 뒤로 앱 기록이 한 줄도 없으면 켜져 있지 않았던 것(12-13 은 03:01 에 꺼짐)
        if not any(l[:10] == r.isoformat() and "03:05:00" <= l[11:19] <= "04:30:00" for l in lines):
            return "새벽에 컴퓨터가 켜져 있지 않음"
    except Exception:
        pass
    return "알 수 없음"


def main(argv) -> int:
    cmd = argv[0] if argv else "status"
    arg = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d\d-\d\d", a)), None)
    if cmd == "status":
        r = _day(arg)
        print(f"{r} 메일(브리핑 {brief_file(r).name})")
        for k, (s, note) in stages(r).items():
            print(f"  {k}: {s}" + (f" — {note}" if note else ""))
        return 0
    if cmd == "ready":
        code, why = ready(arg)
        print(f"{ {0: '보낼 준비됨', 2: '아직', 3: '기다려도 소용없음'}[code] }: {why}")
        return code
    if cmd == "missing":
        days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 14
        ds = missing(days)
        print("\n".join(d.isoformat() for d in ds) if ds else "빠진 호 없음")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
