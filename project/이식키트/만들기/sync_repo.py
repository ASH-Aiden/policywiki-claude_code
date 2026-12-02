# 이식 키트를 깃 저장소 작업 폴더에 맞춰 놓는다 (토큰 0)
#   python sync_repo.py [YYYY-MM-DD]
# make_kit.py 로 그날의 키트 zip 을 만들고, 그 내용을 <루트>/이식키트/repo 에 그대로 풀어 놓는다
# (.git 은 건드리지 않고, 키트에 없는 파일은 지운다 — 저장소 내용 = 키트 zip 내용).
# GitHub 화면용 README.md 와 .gitattributes(줄바꿈을 바꾸지 않게)·.gitignore(.env 차단)를 함께 쓴다.
# 올리기는 따로 한다: repo 폴더에서 git add -A → git commit → git push
# 비밀값(.env)과 모아 둔 자료(원본 PDF·노트)는 키트에 없으므로 저장소에도 올라가지 않는다.
# 맞추기 전에 원격 저장소를 본다(2026-12-03): GitHub 화면에서 직접 고친 커밋이 원격에만 있으면 멈춘다 — 그대로 맞추면 그 수정을
# 덮어쓰게 되고 올리기도 거절된다. 그 내용을 원본(README 는 src/README_github.md, 그 밖은 운영 파일)에 옮기고
# repo 폴더에서 `git rebase origin/main` 을 한 뒤 다시 실행한다. 강제로 올리지(push --force) 않는다.
import datetime
import os
import pathlib
import stat
import subprocess
import sys
import zipfile

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8", errors="replace")

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NAME = "PolicyWiki_이식키트"
DAY = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
REPO = ROOT / "이식키트" / "repo"
OWN = {"README.md", ".gitattributes", ".gitignore"}


def _git(*a):
    return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, encoding="utf-8", errors="replace")


def remote_only() -> list:
    """원격에만 있는 커밋(GitHub 화면에서 직접 고친 것) 목록. 저장소가 아직 없거나 원격을 못 보면 빈 목록."""
    if not (REPO / ".git").is_dir():
        return []
    try:
        if _git("fetch", "-q", "origin").returncode != 0:
            print("참고: 원격 저장소를 확인하지 못했다(연결·인증) — 올릴 때 거절되면 원격에만 있는 커밋부터 본다")
            return []
        out = _git("log", "--format=%h | %ad | %s", "--date=format:%m-%d %H:%M", "HEAD..origin/main").stdout
    except OSError:
        return []
    return [ln for ln in out.splitlines() if ln.strip()]


ahead = remote_only()
if ahead:
    print(f"✖ 원격 저장소에만 있는 커밋 {len(ahead)}개 — GitHub 에서 직접 고친 것이다. 저장소 폴더는 그대로 둔다.")
    for ln in ahead:
        print("   ", ln)
    print("   바뀐 파일:", ", ".join(_git("diff", "--name-only", "HEAD...origin/main").stdout.split()) or "(없음)")
    print("   → 그 내용을 원본(README 는 만들기/src/README_github.md, 그 밖은 운영 파일)에 옮기고, repo 폴더에서 `git rebase origin/main` 을 한 뒤 다시 실행한다.")
    sys.exit(2)

r = subprocess.run([sys.executable, str(HERE / "make_kit.py"), DAY])
if r.returncode != 0:
    sys.exit("✖ 키트를 묶지 못했다(비밀값처럼 보이는 줄이 있거나 오류) — 저장소 폴더는 그대로 둔다")
kit = ROOT / "이식키트" / f"{NAME}_{DAY}.zip"
REPO.mkdir(parents=True, exist_ok=True)
removed = changed = 0
with zipfile.ZipFile(kit) as z:
    want = {n.split("/", 1)[1]: n for n in z.namelist() if not n.endswith("/") and "/" in n}
    if any(pathlib.PurePosixPath(k).name == ".env" for k in want):
        sys.exit("✖ 키트에 .env 가 들어 있다 — 올리지 않는다")
    for f in sorted(REPO.rglob("*"), reverse=True):
        rel = f.relative_to(REPO)
        if rel.parts[0] == ".git":
            continue
        if f.is_file():
            if rel.as_posix() not in want and rel.as_posix() not in OWN:
                os.chmod(f, stat.S_IWRITE)
                f.unlink()
                removed += 1
        elif f.is_dir() and not any(f.iterdir()):
            f.rmdir()
    for rel, name in want.items():
        data = z.read(name)
        t = REPO / rel
        if not t.exists() or t.read_bytes() != data:
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(data)
            changed += 1
tpl = HERE / "src" / "README_github.md"
readme = tpl.read_text(encoding="utf-8").replace("@@DAY@@", DAY) if tpl.exists() else f"# {NAME}\n\n00_먼저_읽기.md 를 먼저 읽는다.\n"
(REPO / "README.md").write_text(readme, encoding="utf-8", newline="\n")
(REPO / ".gitattributes").write_text("# 파일을 바이트 그대로 보관한다(줄바꿈을 바꾸지 않는다 — 실행 파일과 목록의 해시가 그대로 유지된다)\n* -text\n",
                                     encoding="utf-8", newline="\n")
(REPO / ".gitignore").write_text(".env\n__pycache__/\n*.pyc\n", encoding="utf-8", newline="\n")
n = sum(1 for f in REPO.rglob("*") if f.is_file() and f.relative_to(REPO).parts[0] != ".git")
b = sum(f.stat().st_size for f in REPO.rglob("*") if f.is_file() and f.relative_to(REPO).parts[0] != ".git")
print(f"저장소 폴더: 파일 {n}개 · {b / 1048576:.1f} MB · 바뀐 것 {changed}개 · 지운 것 {removed}개 → {REPO}")
