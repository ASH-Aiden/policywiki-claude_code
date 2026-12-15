"""
run_mail.py - 03:50 메일 작업의 순서를 지킨다 (LLM 토큰 0)

run_mail.bat(Windows 예약 작업 PolicyWiki_Mail)이 부른다. 하는 일:
  1) 03:05 수집 작업(run_daily.bat → daily.py)이 아직 돌고 있으면 끝나기를 기다린다(새벽 04:10 까지, 그 밖의 시간 최대 40분).
  1-2) 새벽 실행이면 앞 단계(정밀요약·한글 브리프·금요일 주간브리핑)가 끝났는지 stage.ready 로 30초마다 확인하고, 준비되면 바로,
     늦어도 04:10 에는 있는 것으로 보낸다(2026-12-16 발송 안정화). 사용량 한도·로그인 만료로 멈춘 날은 기다리지 않는다.
  2) send_brief_mail.py all  — 미발송 브리핑 발송(선정목록 md·한글 보고서 PDF 는 이때 만들어진다)
  3) publish_site.py         — 새벽 Claude 의 종합·정밀요약과 PDF 를 반영해 웹사이트 재배포
출력은 이 스크립트가 99_Logs/daily_run.log 를 직접 열어 덧붙인다.

왜 필요한가(2026-12-02): run_daily.bat 은 `daily.py >> 99_Logs\\daily_run.log` 로 도는 동안 그 기록 파일을 잡고 있다.
종전 run_mail.bat 도 같은 파일에 `>>` 로 썼는데, 수집 작업이 03:50 을 넘겨 돌고 있으면 cmd 가 기록 파일을 열지 못하고
"The process cannot access the file because it is being used by another process." 와 함께 **그 명령을 아예 실행하지
않았다**(작업 결과 코드 1, 기록에는 아무것도 남지 않는다). 12-02 새벽이 그 경우였다 — 수집이 03:50 에 끝났고, 메일이
나가지 않았고, 발송 직전에 만들어지는 한글 보고서 PDF 도 없어서 홈페이지 '받기'에 한글 파일만 남았다.
그래서 (1) 배치 파일에서는 `>>` 를 쓰지 않고 (2) 수집 작업이 기록 파일을 놓을 때까지 기다린 뒤 차례로 실행한다.
수집이 끝나야 그날 데일리브리핑이 있고, 사이트 빌드 두 개가 겹치지 않으므로 기다리는 쪽이 순서로도 맞다.

한도까지 기다려도 수집 작업이 끝나지 않으면: 메일만 보내고(기록은 99_Logs/mail_run.log) 사이트 재배포는 건너뛴다
(수집 작업이 9단계에서 사이트를 올린다 — 빌드 두 개가 .site/src 를 함께 쓰면 섞인다). 이 일은 99_Logs/health.log 에 남는다.

새벽 실행 = 02:30~04:30 에 시작한 실행. 전날 03:50 을 놓친 메일 작업은 PC 가 켜진 뒤 03:08 쯤 따라잡기로 시작하는데(12-14 실제),
그것도 새벽으로 다뤄야 종합이 없는 메일을 먼저 보내지 않는다(그 실행이 03:50 을 넘겨 돌면 03:50 분은 겹치지 않게 건너뛰고, 이 실행이 보낸다).
완료 확인에서 무슨 예외가 나도 종전처럼 바로 보낸다.

사용법:
  python scripts/run_mail.py            정규 실행(03:50 작업)
  python scripts/run_mail.py --dry      시험: 메일은 미리보기만(send_brief_mail.py all --dry), 사이트 배포는 건너뜀
  python scripts/run_mail.py --wait 60  수집 작업을 기다리는 한도(초)를 바꾼다
  python scripts/run_mail.py --dry --dawn 20 [--every 2]   시험: 지금을 새벽으로 보고 마감을 20초 뒤로(확인 간격 2초)
환경변수 PW_MAIL_LOGDIR: 기록 폴더(99_Logs)를 다른 곳으로 — 시험할 때 운영 기록을 건드리지 않게.
"""
import datetime
import os
import pathlib
import subprocess
import sys
import time

from common import vault

WAIT_MAX = 2400     # 새벽이 아닌 실행에서 수집 작업을 기다리는 한도(40분). 예약 작업의 실행 시간 제한은 72시간이라 걸리지 않는다
STEP = 5
DAWN = (datetime.time(2, 30), datetime.time(4, 30))      # 이 사이에 시작한 실행 = 새벽
DEADLINE = datetime.time(4, 10)                          # 새벽 마감 — PC 가 04:30 에 꺼지고 그 전에 사이트 배포(약 7분)까지 끝나야 한다
EVERY = 30                                               # 완료 확인 간격(초)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def state(p: pathlib.Path) -> str:
    """free = 덧붙일 수 있음 / busy = 다른 프로세스가 쓰기 공유 없이 잡고 있음(cmd 의 >>) / bad = 그 밖의 이유로 못 엶"""
    try:
        with open(p, "ab"):
            return "free"
    except PermissionError:
        return "busy"
    except OSError:
        return "bad"


def logdir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("PW_MAIL_LOGDIR") or (vault() / "99_Logs"))


def health(msg: str):
    try:
        with open(logdir() / "health.log", "a", encoding="utf-8") as fh:
            fh.write(f"{_now()}\t메일 작업: {msg}\n")
    except OSError:
        pass


def say(fh, text: str):
    fh.write((text + os.linesep).encode("utf-8"))
    fh.flush()


def step(fh, args: list) -> int:
    """스크립트 하나를 실행하고 출력을 기록 파일에 잇는다. 자식은 이 핸들의 현재 위치에 쓰므로 먼저 끝으로 옮긴다."""
    fh.flush()
    os.lseek(fh.fileno(), 0, os.SEEK_END)
    try:
        return subprocess.run([sys.executable, *args], cwd=str(vault()), stdout=fh, stderr=subprocess.STDOUT).returncode
    except OSError as ex:
        say(fh, f"  ! 실행 실패: {' '.join(args)}: {ex}")
        return 1


def number(argv: list, name: str, default):
    try:
        return max(0, int(argv[argv.index(name) + 1])) if name in argv else default
    except (IndexError, ValueError):
        return default


def wait_stages(deadline: datetime.datetime, every: int) -> tuple:
    """앞 단계가 끝나기를 마감까지 기다린다 → (기록에 남길 문장, health.log 에도 적을지). 어떤 예외가 나도 바로 발송으로 넘어간다."""
    t0 = time.monotonic()
    try:
        import stage
        while True:
            code, why = stage.ready()
            took = round(time.monotonic() - t0)
            if code == stage.READY:
                return f"단계 확인 {took}초: 준비됨({why})", False
            if code == stage.HOPELESS:
                return f"단계 확인 {took}초: 기다려도 소용없음({why})", True
            left = (deadline - datetime.datetime.now()).total_seconds()
            if left <= 0:
                return f"단계 확인 {took}초: 마감까지 끝나지 않아 있는 것으로 보냄({why})", True
            time.sleep(min(every, left + 0.1))
    except (Exception, SystemExit) as ex:          # noqa: BLE001
        return f"단계 확인 실패 — 종전 방식으로 바로 보냄({type(ex).__name__}: {ex})", True


def main() -> int:
    argv = sys.argv[1:]
    dry = "--dry" in argv
    now = datetime.datetime.now()
    fake = number(argv, "--dawn", None)
    dawn = fake is not None or DAWN[0] <= now.time() <= DAWN[1]
    deadline = now + datetime.timedelta(seconds=fake) if fake is not None else datetime.datetime.combine(now.date(), DEADLINE)
    wait_max = max(0, (deadline - now).total_seconds()) if dawn else WAIT_MAX
    wait_max = number(argv, "--wait", wait_max)
    logs = logdir()
    log = logs / "daily_run.log"
    waited = 0
    st = state(log)
    while st == "busy" and waited < wait_max:
        time.sleep(STEP)
        waited += STEP
        st = state(log)
    stage_note, stage_bad = ("", False)
    if dawn:                          # 기록 파일을 열기 전에 기다린다(기다리는 동안 다른 작업이 기록할 수 있게)
        stage_note, stage_bad = wait_stages(deadline, max(1, number(argv, "--every", EVERY)))
        st = state(log)
    target = log if st == "free" else logs / "mail_run.log"
    with open(target, "ab") as fh:
        note = f"수집 작업이 끝나기를 {waited}초 기다림" if waited else "기다림 없음"
        if st == "busy":
            note = f"{waited}초를 기다려도 수집 작업이 끝나지 않음 — 메일만 보내고 사이트 재배포는 건너뜀"
        elif st == "bad":
            note = f"기록 파일을 열 수 없어 {target.name} 에 적음"
        if stage_note:
            note += f" · {stage_note}"
        say(fh, "")
        say(fh, f"===== 메일 작업 시작 {_now()} ({note}){' [시험 — 발송·배포 없음]' if dry else ''} =====")
        if st != "free" or stage_bad:
            health(note)
        rc_mail = step(fh, ["scripts/send_brief_mail.py", "all"] + (["--dry"] if dry else []))
        rc_site = 0
        if dry:
            say(fh, "[시험] 사이트 재배포는 건너뜀")
        elif st == "busy":
            say(fh, "[사이트] 수집 작업이 아직 돌고 있어 재배포를 건너뜀(수집 작업의 9단계가 올린다)")
        else:
            rc_site = step(fh, ["scripts/publish_site.py"])
        say(fh, f"===== 메일 작업 끝 {_now()} (메일 종료코드 {rc_mail} · 사이트 종료코드 {rc_site}) =====")
    if rc_mail:
        health(f"send_brief_mail.py 가 종료코드 {rc_mail} 로 끝남 — {target.name} 끝부분 확인")
    return 1 if (rc_mail or rc_site) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as ex:          # noqa: BLE001 — 배치 파일에는 출력이 남지 않으므로 여기서 기록한다
        health(f"run_mail.py 가 예외로 멈춤: {type(ex).__name__}: {ex}")
        sys.exit(1)
