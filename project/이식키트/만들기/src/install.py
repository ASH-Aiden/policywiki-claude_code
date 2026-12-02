# -*- coding: utf-8 -*-
"""PolicyWiki 이식 키트 설치 도구 (Windows 10/11 · Python 3.12 이상 — 3.14 에서 시험)

  python install.py                     기본 위치에 설치한다(아래 '위치'). 이미 설치돼 있으면 멈춘다.
  python install.py --root "E:\\일\\산업정책"     설치 위치를 정한다(이 폴더 아래에 PolicyWiki 폴더가 생긴다)
  python install.py --data "<PolicyWiki_데이터백업_….zip>"    모아 둔 자료(노트·원본·보고서·기록)와 사이트 배포 도구까지 되살린다
  python install.py --tasks             Windows 예약 작업 2개(03:05 수집, 03:50 메일)를 지금 사용자 이름으로 등록한다
  python install.py --fonts             한글 양식 글꼴 5개를 사용자 글꼴로 설치한다
  python install.py --claude            Claude 쪽: 예약작업 지시문(SKILL.md)을 키트 것으로 바꾸고 메모리 파일을 복사한다
                                        (예약작업 4개를 Claude 앱에 먼저 만든 뒤에 — '00_먼저_읽기.md' 6번)
  python install.py --site-tools        사이트 배포 도구(wrangler)를 npm 으로 설치한다(데이터 백업을 쓰지 않을 때)
  python install.py --check             설치 상태만 점검한다(아무것도 바꾸지 않는다)

  그 밖: --no-pip 패키지 설치 생략 · --force 이미 있는 설치 위에 다시 깐다(.env 와 모아 둔 자료는 건드리지 않고,
        내용이 다른 파일은 '_키트설치_백업_날짜' 폴더에 먼저 옮겨 둔다) · --dry 할 일만 보여 준다

위치: --root 를 주지 않으면 원래 쓰던 자리(manifest 의 old_root)에, 그 드라이브가 없으면 <사용자 폴더>\\PolicyWiki_산업정책 에 깐다.
경로가 원래와 다르면 문서·지시문·실행 파일 안의 경로를 새 위치로 바꿔 쓴다. 비밀값(.env)은 키트에 없다 — 직접 채운다.
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

KIT = pathlib.Path(__file__).resolve().parent
SETUP = KIT / "설치"
META = json.loads((SETUP / "kit_manifest.json").read_text(encoding="utf-8"))
TASKS = json.loads((SETUP / "예약작업.json").read_text(encoding="utf-8"))
OLD_ROOT = META["old_root"]
OLD_HOME = META["old_home"]
TEXT_EXT = {".md", ".py", ".json", ".jsonl", ".yaml", ".yml", ".bat", ".ps1", ".toml", ".txt", ".js", ".css", ".html", ".tsv"}
SKELETON = ["10_Raw", "20_Notes", "30_Industries", "40_Reports/데일리브리핑/첨부", "40_Reports/주간브리핑",
            "40_Reports/KIAT브리프/국내", "40_Reports/GPT브리프", "99_Logs"]
ENV_KEYS = ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"]
MODULES = [("fitz", "pymupdf"), ("yaml", "PyYAML"), ("requests", "requests"), ("bs4", "beautifulsoup4"),
           ("feedparser", "feedparser"), ("dotenv", "python-dotenv"), ("deep_translator", "deep-translator"),
           ("curl_cffi", "curl_cffi"), ("charset_normalizer", "charset-normalizer"), ("reportlab", "reportlab"),
           ("fontTools", "fonttools"), ("PIL", "pillow"), ("openpyxl", "openpyxl"), ("mkdocs", "mkdocs"),
           ("material", "mkdocs-material")]
STAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def say(*a):
    print(*a, flush=True)


# ---------- 경로 바꿔 쓰기 ----------
def variants(p: str):
    """한 경로의 네 가지 표기: D:/a/b · D:\\a\\b · D:\\\\a\\\\b(문자열 안) · /d/a/b(Git Bash)"""
    fwd = str(p).replace("\\", "/").rstrip("/")
    back = fwd.replace("/", "\\")
    dbl = back.replace("\\", "\\\\")
    m = re.match(r"^([A-Za-z]):/(.*)$", fwd)
    gb = f"/{m.group(1).lower()}/{m.group(2)}" if m else fwd
    return fwd, back, dbl, gb


def slug(p: str) -> str:
    """Claude Code 가 프로젝트별 폴더 이름을 만드는 방식(영문·숫자가 아닌 글자는 모두 '-')"""
    return re.sub(r"[^A-Za-z0-9]", "-", variants(p)[1])


def make_fix(new_root: pathlib.Path, new_home: pathlib.Path):
    pairs = []
    for old, new in ((OLD_ROOT, str(new_root)), (OLD_HOME, str(new_home))):
        for o, n in zip(variants(old), variants(new)):
            if o != n and (o, n) not in pairs:
                pairs.append((o, n))
    if slug(OLD_ROOT) != slug(str(new_root)):
        pairs.append((slug(OLD_ROOT), slug(str(new_root))))
    pairs.sort(key=lambda x: -len(x[0]))

    def fix(text: str) -> str:
        for o, n in pairs:
            text = text.replace(o, n)
        return text

    return fix, pairs


def read_text(p: pathlib.Path):
    """UTF-8 글이면 (글, True), 아니면 (None, False) — 줄바꿈은 그대로 둔다."""
    try:
        with open(p, "r", encoding="utf-8", newline="") as fh:
            return fh.read(), True
    except (UnicodeDecodeError, OSError):
        return None, False


def write_text(p: pathlib.Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def copy_tree(src: pathlib.Path, dst: pathlib.Path, fix, dry: bool, backup: pathlib.Path | None):
    """src 아래를 dst 아래로. 글 파일은 경로를 바꿔 쓰고, .env 는 절대 건드리지 않는다. → (새로 씀, 같아서 둠, 백업 후 바꿈)"""
    new = same = changed = 0
    for f in sorted(src.rglob("*")):
        if f.is_dir():
            continue
        rel = f.relative_to(src)
        if rel.name == ".env":
            continue
        t = dst / rel
        text, is_text = (read_text(f) if f.suffix.lower() in TEXT_EXT else (None, False))
        data = fix(text).encode("utf-8") if is_text else f.read_bytes()
        if t.exists():
            if t.read_bytes() == data:
                same += 1
                continue
            changed += 1
            if not dry and backup is not None:
                b = backup / rel
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(t, b)
        else:
            new += 1
        if not dry:
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(data)
    return new, same, changed


# ---------- 실행 파일(.bat) ----------
BAT_DAILY = """@echo off
REM PolicyWiki daily collection - called by Windows Task Scheduler at 03:05 (written by install.py for this PC)
cd /d "%~dp0"
if exist ".venv\\Scripts\\activate.bat" call ".venv\\Scripts\\activate.bat"
set "APPDATA={appdata}"
set "PYEXE={pyexe}"
if not exist "%PYEXE%" set "PYEXE=python"
"%PYEXE%" scripts\\daily.py >> "99_Logs\\daily_run.log" 2>&1
"""
BAT_MAIL = """@echo off
REM PolicyWiki briefing mail + site deploy - called by Windows Task Scheduler at 03:50 (written by install.py for this PC)
REM scripts\\run_mail.py waits for the 03:05 collection run to finish, then sends the mail and redeploys the site.
REM It appends to 99_Logs\\daily_run.log by itself. Do not redirect output in this file: while the collection run
REM holds that log, cmd cannot open it and skips the whole command without a trace (2026-12-02).
cd /d "%~dp0"
if exist ".venv\\Scripts\\activate.bat" call ".venv\\Scripts\\activate.bat"
set "APPDATA={appdata}"
set "PYEXE={pyexe}"
if not exist "%PYEXE%" set "PYEXE=python"
"%PYEXE%" scripts\\run_mail.py %*
"""


def write_bats(vault: pathlib.Path, dry: bool):
    pyexe = sys.executable
    appdata = os.environ.get("APPDATA", str(pathlib.Path.home() / "AppData" / "Roaming"))
    for name, tpl in (("run_daily.bat", BAT_DAILY), ("run_mail.bat", BAT_MAIL)):
        body = tpl.format(appdata=appdata, pyexe=pyexe).replace("\n", "\r\n")
        try:
            raw = body.encode("mbcs")          # cmd 는 시스템 기본 코드페이지로 읽는다(한글 사용자 이름 대비)
        except (UnicodeEncodeError, LookupError):
            raw = tpl.format(appdata="%APPDATA%", pyexe="python").replace("\n", "\r\n").encode("ascii", "replace")
        if not dry:
            (vault / name).write_bytes(raw)
    say(f"  실행 파일 2개: 파이썬 = {pyexe}")


# ---------- 데이터 되살리기 ----------
def restore_data(zpath: pathlib.Path, vault: pathlib.Path, dry: bool, force: bool) -> bool:
    if not zpath.exists():
        say(f"  ✖ 데이터 백업 파일이 없습니다: {zpath}")
        return False
    have = list((vault / "20_Notes").glob("*.md")) if (vault / "20_Notes").exists() else []
    if have and not force:
        say(f"  ✖ 이미 노트 {len(have)}건이 있는 자리입니다 — 덮어쓰지 않습니다(정말 덮어쓰려면 --force).")
        return False
    base = vault.resolve()
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        for n in names:
            t = (vault / n).resolve()
            if base != t and base not in t.parents:
                say(f"  ✖ 백업 파일 안에 설치 폴더 밖을 가리키는 경로가 있습니다: {n} — 풀지 않습니다.")
                return False
        say(f"  데이터 백업 {len(names)}개 항목을 푸는 중 … (몇 분 걸립니다)")
        if not dry:
            z.extractall(vault)
    say("  데이터 되살리기 끝")
    return True


# ---------- Windows 예약 작업 ----------
def register_tasks(vault: pathlib.Path, dry: bool, force: bool):
    q = str(vault).replace("'", "''")
    ps = f"""$ErrorActionPreference = 'Stop'
$dir = '{q}'
$force = ${'true' if force else 'false'}
function Reg($name, $bat, $time, $hours) {{
  $old = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
  if ($old -and -not $force) {{
    "  이미 있음 - 건너뜀: $name -> " + ($old.Actions | ForEach-Object {{ $_.Execute }})
    return
  }}
  $a = New-ScheduledTaskAction -Execute (Join-Path $dir $bat) -WorkingDirectory $dir
  $t = New-ScheduledTaskTrigger -Daily -At $time
  $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours $hours)
  Register-ScheduledTask -TaskName $name -Action $a -Trigger $t -Settings $s -Description 'PolicyWiki' -Force | Out-Null
  "  등록: $name ($time) -> " + (Join-Path $dir $bat)
}}
Reg 'PolicyWiki_Daily' 'run_daily.bat' '03:05' 2
Reg 'PolicyWiki_Mail' 'run_mail.bat' '03:50' 4
"""
    f = vault / "99_Logs" / "_register_tasks.ps1"
    if dry:
        say("  (dry) Windows 예약 작업 등록 스크립트:\n" + ps)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(ps, encoding="utf-8-sig")          # BOM 이 있어야 Windows PowerShell 5.1 이 한글 경로를 바로 읽는다
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    say((r.stdout or "").rstrip() or "  (출력 없음)")
    if r.returncode != 0:
        say("  ✖ 등록 실패:", (r.stderr or "").strip()[:600])
        say("    직접 하려면: 작업 스케줄러에서 매일 03:05 run_daily.bat, 03:50 run_mail.bat (시작 위치 = PolicyWiki 폴더)")


# ---------- 글꼴 ----------
def install_fonts(dry: bool):
    src = KIT / "fonts"
    names = json.loads((src / "fonts.json").read_text(encoding="utf-8"))
    dst = pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home() / "AppData" / "Local"))) / "Microsoft" / "Windows" / "Fonts"
    try:
        import winreg
    except ImportError:
        say("  ✖ Windows 가 아니라 글꼴을 설치하지 않습니다(fonts 폴더의 파일을 직접 설치하세요).")
        return
    for fname, regname in names.items():
        t = dst / fname
        if t.exists() or (pathlib.Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / fname).exists():
            say(f"  이미 있음: {fname}")
            continue
        say(f"  설치: {fname}")
        if dry:
            continue
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / fname, t)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
            winreg.SetValueEx(k, regname, 0, winreg.REG_SZ, str(t))
    say("  (한글·워드에는 다시 로그인한 뒤에 보입니다. PDF 변환은 바로 됩니다.)")


# ---------- Claude 쪽(예약작업 지시문·메모리) ----------
def claude_side(root: pathlib.Path, fix, dry: bool, claude_home: pathlib.Path):
    st = claude_home / "scheduled-tasks"
    for t in TASKS:
        src = KIT / "claude" / "scheduled-tasks" / t["taskId"] / "SKILL.md"
        dst = st / t["taskId"] / "SKILL.md"
        if not dst.exists():
            say(f"  △ {t['taskId']}: Claude 앱에 아직 없는 예약작업 — 먼저 만든 뒤 다시 실행하세요(cron `{t['cron']}`)")
            continue
        new = fix(src.read_text(encoding="utf-8"))
        old = dst.read_text(encoding="utf-8", errors="replace")
        if old == new:
            say(f"  같음: {t['taskId']}")
            continue
        say(f"  지시문 바꿈: {t['taskId']} (전 것은 SKILL.md.bak_{STAMP})")
        if not dry:
            shutil.copy2(dst, dst.with_name(f"SKILL.md.bak_{STAMP}"))
            write_text(dst, new)
    mem = claude_home / "projects" / slug(str(root)) / "memory"
    put = skip = 0
    for f in sorted((KIT / "claude" / "memory").glob("*.md")):
        t = mem / f.name
        new = fix(f.read_text(encoding="utf-8"))
        if t.exists():
            if t.read_text(encoding="utf-8", errors="replace") != new:
                skip += 1
            continue
        if not dry:
            try:
                write_text(t, new)
            except OSError as ex:
                say(f"  ✖ 메모리 파일을 쓰지 못했습니다({f.name}): {str(ex)[:120]} — claude/memory 의 파일을 직접 옮기세요.")
                break
        put += 1
    say(f"  메모리 파일: 새로 {put}개, 이미 다른 내용이 있어 그대로 둔 것 {skip}개 → {mem}")
    say("  (Claude 가 실제로 쓰는 메모리 폴더가 이와 다르면 claude/memory 의 파일을 그 폴더로 옮기세요.)")


# ---------- 사이트 배포 도구 ----------
def site_tools(vault: pathlib.Path, dry: bool):
    site = vault / ".site"
    if (site / "node_modules" / ".bin" / "wrangler.cmd").exists():
        say("  이미 있음: .site/node_modules (wrangler)")
        return
    npm = site / "node" / "npm.cmd"
    cmd = str(npm) if npm.exists() else shutil.which("npm")
    if not cmd:
        say("  ✖ Node.js 가 없습니다. https://nodejs.org 에서 LTS 판을 설치한 뒤 `python install.py --site-tools` 를 다시 실행하세요.")
        say("    (데이터 백업 zip 을 --data 로 되살리면 Node 와 wrangler 가 함께 들어옵니다.)")
        return
    say(f"  npm ci 실행: {cmd}")
    if dry:
        return
    env = dict(os.environ, PATH=str(site / "node") + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run([cmd, "ci"], cwd=str(site), env=env)
    say("  끝" if r.returncode == 0 else "  ✖ npm ci 실패 — .site 폴더에서 직접 `npm ci` 를 실행해 오류를 확인하세요.")


# ---------- 점검 ----------
def env_state(vault: pathlib.Path) -> dict:
    """비밀값이 채워졌는지만 본다 — 값은 읽어서 버리고 어디에도 찍지 않는다."""
    st = {k: False for k in ENV_KEYS}
    f = vault / ".env"
    if f.exists():
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*([A-Z_0-9]+)\s*=\s*(.*)$", ln)
            if m and m.group(1) in st:
                st[m.group(1)] = bool(m.group(2).strip().strip("\"'"))
    return st


def check(root: pathlib.Path, claude_home: pathlib.Path) -> int:
    vault = root / "PolicyWiki"
    bad = 0
    todo = []

    def row(ok, text, how="", need=True):
        nonlocal bad
        mark = "✔" if ok else ("✖" if need else "△")
        say(f" {mark} {text}")
        if not ok:
            if need:
                bad += 1
            if how:
                todo.append(how)

    say(f"\n== 점검: {root}")
    row(sys.version_info >= (3, 12), f"파이썬 {sys.version.split()[0]}", "파이썬 3.12 이상을 설치한다(3.14 에서 시험)")
    miss = [d for m, d in MODULES if importlib.util.find_spec(m) is None]
    row(not miss, "파이썬 패키지" + (f" — 없는 것: {', '.join(miss)}" if miss else f" {len(MODULES)}개"),
        f'python -m pip install -r "{SETUP / "requirements.txt"}"')
    need_files = ["CLAUDE.md", "PolicyWiki/scripts/daily.py", "PolicyWiki/scripts/send_brief_mail.py",
                  "PolicyWiki/config/settings.yaml", "PolicyWiki/config/sources.yaml",
                  "PolicyWiki/config/KIAT_PolicyBrief_template.hwpx", "PolicyWiki/run_daily.bat", "PolicyWiki/run_mail.bat"]
    lost = [f for f in need_files if not (root / f).exists()]
    row(not lost, "스크립트·설정·양식" + (f" — 없는 것: {', '.join(lost)}" if lost else ""), "python install.py 로 설치한다")
    errs = []
    if (vault / "scripts").exists():
        for f in sorted((vault / "scripts").glob("*.py")):
            try:
                compile(f.read_text(encoding="utf-8-sig"), str(f), "exec")      # 문법만 본다(파일을 만들지 않는다)
            except Exception as ex:          # noqa: BLE001
                errs.append(f"{f.name}: {str(ex)[:80]}")
        row(not errs, f"스크립트 문법 {len(list((vault / 'scripts').glob('*.py')))}개" + (f" — 오류: {errs[:3]}" if errs else ""))
    es = env_state(vault)
    empty = [k for k, v in es.items() if not v]
    row(not empty, "비밀값(.env)" + (f" — 비어 있는 것: {', '.join(empty)}" if empty else " 4개 채워짐"),
        f'"{vault / ".env"}" 를 메모장으로 열어 값을 직접 채운다(Gmail 앱 비밀번호, Cloudflare 토큰·계정 ID)')
    notes = len(list((vault / "20_Notes").glob("*.md"))) if (vault / "20_Notes").exists() else 0
    raws = sum(1 for p in (vault / "10_Raw").rglob("*") if p.is_file()) if (vault / "10_Raw").exists() else 0
    row(notes > 0, f"모아 둔 자료: 노트 {notes}건 · 원본 {raws}개" + ("" if notes else " (빈 볼트 — 새로 모으기 시작합니다)"),
        "이어서 쓰려면: python install.py --data <PolicyWiki_데이터백업_….zip>", need=False)
    fd = [pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home() / "AppData" / "Local"))) / "Microsoft" / "Windows" / "Fonts",
          pathlib.Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"]
    fonts = json.loads((KIT / "fonts" / "fonts.json").read_text(encoding="utf-8"))
    nof = [n for n in fonts if not any((d / n).exists() for d in fd)]
    row(not nof, "양식 글꼴 5개" + (f" — 없는 것: {', '.join(nof)}" if nof else ""), "python install.py --fonts", need=False)
    site = vault / ".site"
    row((site / "node_modules" / ".bin" / "wrangler.cmd").exists(), "사이트 배포 도구(wrangler)",
        "python install.py --site-tools (또는 --data 로 백업을 되살린다)", need=False)
    for name, bat in (("PolicyWiki_Daily", "run_daily.bat"), ("PolicyWiki_Mail", "run_mail.bat")):
        try:
            r = subprocess.run(["schtasks", "/query", "/tn", name, "/xml"], capture_output=True)
            xml = r.stdout.decode("utf-16", "ignore") + r.stdout.decode("mbcs", "ignore") if r.returncode == 0 else ""
        except (OSError, LookupError):
            xml = ""
        here = str(vault / bat)
        row(here.lower() in xml.lower(), f"Windows 예약 작업 {name}" + ("" if here.lower() in xml.lower() else (" — 다른 폴더를 가리킴" if xml else " — 없음")),
            "python install.py --tasks", need=False)
    for t in TASKS:
        f = claude_home / "scheduled-tasks" / t["taskId"] / "SKILL.md"
        txt = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
        ok = bool(txt) and f"model: {t['model']}" in txt and variants(str(vault))[0] in txt
        row(ok, f"Claude 예약작업 지시문 {t['taskId']}" + ("" if ok else (" — 이 설치 폴더를 가리키지 않음" if txt else " — 없음")),
            "Claude 앱에 예약작업 4개를 만들고(00_먼저_읽기.md 6번) python install.py --claude", need=False)
    perm = False
    try:
        d = json.loads((claude_home / "settings.json").read_text(encoding="utf-8"))
        p = d.get("permissions") or {}
        perm = p.get("defaultMode") == "acceptEdits" and {"Bash", "Write", "Edit"} <= set(p.get("allow") or [])
    except (OSError, ValueError):
        perm = False
    row(perm, "Claude 권한 설정(무인 새벽 작업용)" + ("" if perm else " — 직접 설정해야 합니다"),
        "00_먼저_읽기.md 5번 '직접 해야 하는 것'의 Claude 권한 설정(사용자가 직접)", need=False)
    if todo:
        say("\n남은 일:")
        for i, h in enumerate(dict.fromkeys(todo), 1):
            say(f"  {i}. {h}")
    say(f"\n점검 끝 — 꼭 필요한 항목 중 문제 {bad}건" + (" (△ 는 그 기능을 쓸 때 필요)" if todo else ""))
    return bad


# ---------- 본 설치 ----------
def default_root() -> pathlib.Path:
    old = pathlib.Path(variants(OLD_ROOT)[1])
    return old if pathlib.Path(old.anchor).exists() else pathlib.Path.home() / "PolicyWiki_산업정책"


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:          # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="PolicyWiki 이식 키트 설치", add_help=True)
    ap.add_argument("--root")
    ap.add_argument("--data")
    ap.add_argument("--claude-home", help="Claude 설정 폴더(기본 ~/.claude) — 시험용")
    for f in ("tasks", "fonts", "claude", "site-tools", "check", "no-pip", "force", "dry"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve() if a.root else default_root()
    vault = root / "PolicyWiki"
    claude_home = pathlib.Path(a.claude_home).resolve() if a.claude_home else pathlib.Path.home() / ".claude"
    fix, pairs = make_fix(root, pathlib.Path.home())
    if a.check:
        return 1 if check(root, claude_home) else 0

    say(f"PolicyWiki 이식 키트({META.get('made', '?')} 판) → {root}")
    say("경로 바꿔 쓰기: " + ("없음(원래 쓰던 자리와 같음)" if not pairs else f"{len(pairs)}가지 표기를 새 위치로"))
    if len(str(vault)) > 110:
        say(f"△ 설치 경로가 깁니다({len(str(vault))}자). 파일 경로가 260자를 넘으면 Windows 에서 열리지 않으니 더 짧은 자리를 권합니다.")
    installed = (vault / "scripts" / "daily.py").exists()
    extra = a.tasks or a.fonts or a.claude or a.site_tools or bool(a.data)
    if installed and not a.force and not extra:
        say(f"✖ 이미 설치돼 있습니다: {vault}\n  점검은 --check, 덧붙이는 일은 --tasks·--fonts·--claude·--site-tools·--data, 다시 깔려면 --force")
        return 1
    if not installed or a.force:
        backup = (root / f"_키트설치_백업_{STAMP}") if installed else None
        n, s, c = copy_tree(KIT / "project", root, fix, a.dry, backup)
        say(f"1) 파일 복사: 새로 {n}개 · 같아서 둔 것 {s}개 · 바꾼 것 {c}개" + (f" (전 것은 {backup})" if c and backup else ""))
        if not a.dry:
            for d in SKELETON:
                (vault / d).mkdir(parents=True, exist_ok=True)
            idx = vault / "99_Logs" / "index.json"
            if not idx.exists():
                idx.write_text("{}\n", encoding="utf-8")          # 빈 색인(중복 방지 기록) — 데이터 백업을 되살리면 그 색인으로 바뀐다
            shutil.copy2(SETUP / "requirements.txt", vault / "requirements.txt")
            shutil.copy2(SETUP / "env.example", vault / ".env.example")
            if not (vault / ".env").exists():
                shutil.copy2(SETUP / "env.example", vault / ".env")
                say("   .env 를 빈 값으로 만들었습니다 — 비밀값을 직접 채우세요.")
        say("2) 폴더 뼈대와 실행 파일")
        write_bats(vault, a.dry)
        if a.no_pip:
            say("3) 패키지 설치 생략(--no-pip)")
        else:
            say("3) 파이썬 패키지 설치(pip) …")
            if not a.dry:
                r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(SETUP / "requirements.txt")])
                if r.returncode != 0:
                    say("   ✖ pip 설치 실패 — 인터넷 연결을 확인하고 위 명령을 직접 실행해 보세요.")
    data = pathlib.Path(a.data) if a.data else None
    if data:
        say("4) 모아 둔 자료 되살리기")
        restore_data(data, vault, a.dry, a.force)
    if a.site_tools:
        say("· 사이트 배포 도구")
        site_tools(vault, a.dry)
    if a.fonts:
        say("· 양식 글꼴")
        install_fonts(a.dry)
    if a.tasks:
        say("· Windows 예약 작업")
        register_tasks(vault, a.dry, a.force)
    if a.claude:
        say("· Claude 예약작업 지시문·메모리")
        claude_side(root, fix, a.dry, claude_home)
    if not a.dry:
        check(root, claude_home)
    say("\n다음 순서는 '00_먼저_읽기.md' 를 보세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
