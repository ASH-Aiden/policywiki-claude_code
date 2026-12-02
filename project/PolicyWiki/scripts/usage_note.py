# -*- coding: utf-8 -*-
"""Claude 사용량 기록과 조기 경고 문장 (토큰 0).

2026-11-30 사용자 승인: 주간 사용량 한도가 기준(기본 80%)을 넘으면 아침 메일 맨 위에 한 줄로 알린다.
(11-27~30 나흘간 새벽 작업이 주간 한도 소진으로 멈췄는데 미리 알 길이 없었다.)

 - 새벽 예약작업(policywiki-kiat-brief·policywiki-daily-detailed 의 마지막 단계)이 사용량 조회 도구
   (mcp__ccd_session_mgmt__get_usage)로 본 값을 `record` 로 남긴다.
 - send_brief_mail.py 가 `warning_line()` 을 불러, 가장 최근 기록의 주간 사용률이 기준 이상이면 데일리 메일 맨 위에 넣는다.

  python scripts/usage_note.py record --five 12 --weekly 83 --fable 20 --five-reset "2026-11-30T19:20:00Z" --weekly-reset "2026-12-06T19:00:00Z" --by daily
  python scripts/usage_note.py record --by daily --note "unavailable"      # 도구가 없거나 값을 못 읽었을 때
  python scripts/usage_note.py show                                        # 최근 기록과 지금 메일에 들어갈 문장

기록: 99_Logs/usage_log.jsonl (한 줄 = 한 번 확인). 값은 도구가 준 숫자 그대로 적는다 — 손으로 쓰거나 고치지 않는다.
설정(config/settings.yaml 의 briefing_mail): usage_warn_weekly(경고 기준 %, 0 이면 끔), usage_night_pct(새벽 작업 하루치 %).
"""
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOG = ROOT / "99_Logs" / "usage_log.jsonl"
WARN_WEEKLY = 80        # 주간 한도 경고 기준(%)
NIGHT_PCT = 3.5         # 새벽 작업 하루치가 주간 한도에서 차지하는 몫(% — 2026-11-30 실측으로 추정한 주 20~25%)
MAX_AGE_H = 30          # 이보다 오래된 기록으로는 경고하지 않는다
SOON_H = 12             # 초기화가 이 시간 안이면 알릴 것이 없다
WD = "월화수목금토일"


def _settings() -> dict:
    try:
        import yaml
        d = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")) or {}
        return d.get("briefing_mail") or {}
    except Exception:
        return {}


def _num(v):
    try:
        f = float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None
    return f if 0 <= f <= 1000 else None


def _when(s):
    """도구가 준 초기화 시각(ISO, 끝의 'Z' 가능) → 이 PC 시간대의 datetime. 못 읽으면 None."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    d = d if d.tzinfo is None else d.astimezone().replace(tzinfo=None)
    return (d + datetime.timedelta(seconds=30)).replace(second=0, microsecond=0)      # 18:59:59.9 → 19:00 (분 단위 반올림)


def entries() -> list:
    if not LOG.exists():
        return []
    out = []
    for ln in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("at"):
            out.append(e)
    return out


def latest(now=None):
    """경고 판단에 쓸 기록: 주간 사용률이 적힌 가장 최근 것. MAX_AGE_H 시간보다 오래됐으면 None."""
    now = now or datetime.datetime.now()
    for e in reversed(entries()):
        if not isinstance(e.get("weekly"), (int, float)):
            continue
        try:
            at = datetime.datetime.fromisoformat(e["at"])
        except (TypeError, ValueError):
            continue
        if at > now + datetime.timedelta(minutes=5):
            continue
        return e if now - at <= datetime.timedelta(hours=MAX_AGE_H) else None
    return None


def nights_left(now, reset) -> int:
    """지금부터 초기화 전까지 남은 새벽 작업(매일 03:00) 횟수"""
    n, d = 0, now.date()
    for _ in range(15):
        t = datetime.datetime.combine(d, datetime.time(3, 0))
        if t >= reset:
            break
        if t > now:
            n += 1
        d += datetime.timedelta(days=1)
    return n


def warning_line(now=None) -> str:
    """데일리 메일 맨 위에 넣을 한 줄. 기준 미만·기록 없음·곧 초기화면 빈 문자열."""
    now = now or datetime.datetime.now()
    s = _settings()
    lim = _num(s.get("usage_warn_weekly", WARN_WEEKLY))
    if not lim:
        return ""
    e = latest(now)
    if not e or e["weekly"] < lim:
        return ""
    at = datetime.datetime.fromisoformat(e["at"])
    try:
        reset = datetime.datetime.fromisoformat(str(e.get("weekly_reset") or ""))
    except ValueError:
        reset = None
    if reset and reset <= now + datetime.timedelta(hours=SOON_H):
        return ""
    line = f"⚠️ Claude 사용량 주의: 주간 한도의 {e['weekly']:.0f}%를 썼습니다({at.month}월 {at.day}일 {at:%H:%M} 확인"
    if reset:
        line += f", 초기화 {reset.month}월 {reset.day}일({WD[reset.weekday()]}) {reset:%H:%M}"
    line += "). 한도가 차면 새벽 작업(정밀요약·오늘의 종합·한글 브리프)이 멈춥니다."
    if reset:
        n = nights_left(now, reset)
        per = _num(s.get("usage_night_pct", NIGHT_PCT)) or NIGHT_PCT
        if n:
            line += f" 초기화 전까지 남은 새벽 작업 {n}회에 약 {n * per:.0f}%가 필요하니, 그만큼은 남도록 대화 사용을 조절해 주세요."
    return line


def record(argv) -> int:
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else ""

    e = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "by": opt("--by") or "?"}
    for key, name in (("five", "--five"), ("weekly", "--weekly"), ("fable", "--fable")):
        raw = opt(name)
        if raw:
            v = _num(raw)
            if v is None:
                print(f"✖ {name} 값을 숫자로 읽지 못함: {raw!r} — 도구가 준 percentUsed 숫자만 적는다")
                return 1
            e[key] = v
    for key, name in (("five_reset", "--five-reset"), ("weekly_reset", "--weekly-reset")):
        raw = opt(name)
        if raw:
            d = _when(raw)
            e[key] = d.isoformat(timespec="minutes") if d else raw[:40]
    note = opt("--note")
    if note:
        e["note"] = note[:200]
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("기록:", json.dumps(e, ensure_ascii=False))
    w = warning_line()
    print("메일 경고:", w if w else "없음(기준 미만이거나 주간 값 없음)")
    return 0


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "record":
        sys.exit(record(sys.argv[2:]))
    es = entries()
    for e in es[-8:]:
        print(json.dumps(e, ensure_ascii=False))
    print(f"기록 {len(es)}건 · 메일 경고: {warning_line() or '없음'}")


if __name__ == "__main__":
    main()
