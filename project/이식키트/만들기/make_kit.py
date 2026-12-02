# PolicyWiki 이식 키트 만들기 (토큰 0)
#   python make_kit.py [YYYY-MM-DD]
# 운영 중인 폴더에서 '시스템' 파일(규칙·프롬프트·스크립트·설정·사이트 소스·예약작업 지시문·메모리·글꼴)만 모아
# 설치 도구(src/install.py)·안내문과 함께 <루트>/이식키트/PolicyWiki_이식키트_날짜.zip 으로 묶는다.
# 비밀값(.env)·모아 둔 자료·빌드 산출물은 넣지 않는다(자료는 make_data_zip.py). 운영 폴더는 읽기만 한다.
# 이 파일의 자리(<루트>/이식키트/만들기)에서 루트를 알아내므로 다른 컴퓨터로 옮긴 뒤에도 그대로 쓴다.
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import sys
import tempfile
import zipfile

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8", errors="replace")

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VAULT = ROOT / "PolicyWiki"
HOME = pathlib.Path.home()
SRC = HERE / "src"
NAME = "PolicyWiki_이식키트"
DAY = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
OUT = ROOT / "이식키트" / f"{NAME}_{DAY}.zip"
TMP = pathlib.Path(tempfile.mkdtemp(prefix="pwkit_"))
STAGE = TMP / NAME
SLUG = re.sub(r"[^A-Za-z0-9]", "-", str(ROOT).replace("/", "\\"))       # Claude Code 의 프로젝트별 폴더 이름
TASK_IDS = ["policywiki-kiat-brief", "policywiki-daily-detailed", "policywiki-weekly-briefing", "policywiki-weekly-domestic"]
FONTS = {"KoPub Dotum Light.ttf": "KoPub돋움체 Light (TrueType)", "KoPub Dotum Medium.ttf": "KoPub돋움체 Medium (TrueType)",
         "KoPub Dotum Bold.ttf": "KoPub돋움체 Bold (TrueType)", "Paperlogy-7Bold.ttf": "Paperlogy 7 Bold (TrueType)",
         "Paperlogy-8ExtraBold.ttf": "Paperlogy 8 ExtraBold (TrueType)"}
SITE_FILES = ["mkdocs.yml", "mkdocs_preview.yml", "pw.js", "pw_extra.css", "pw_search.js", "ai_search.js", "wrangler.toml",
              "package.json", "package-lock.json", "project.txt"]
SITE_DIRS = ["functions", "design_v2", "mockup"]
missing = []


def skip(p: pathlib.Path) -> bool:
    n = p.name
    return ("__pycache__" in p.parts or ".bak_" in n or n.endswith((".pyc", ".tmp")) or n == ".env"
            or n.startswith("~$") or n == "Thumbs.db")


def cp(src: pathlib.Path, rel: str) -> bool:
    if not src.exists():
        missing.append(str(src))
        return False
    t = STAGE / rel
    t.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, t)                  # 읽기 전용 속성은 옮기지 않는다
    return True


def cptree(src: pathlib.Path, rel: str) -> int:
    if not src.exists():
        missing.append(str(src))
        return 0
    n = 0
    for f in sorted(src.rglob("*")):
        if f.is_file() and not skip(f.relative_to(src)):
            n += cp(f, f"{rel}/{f.relative_to(src).as_posix()}")
    return n


STAGE.mkdir(parents=True)

# 1) 설치 도구·안내문
cp(SRC / "install.py", "install.py")
for f in ("requirements.txt", "env.example", "예약작업.json"):
    cp(SRC / f, f"설치/{f}")
for f in ("settings.json", "settings.local.json"):
    cp(ROOT / ".claude" / f, f"설치/Claude_설정_참고/{f}")
notes = len(list((VAULT / "20_Notes").glob("*.md")))
raws = sum(1 for p in (VAULT / "10_Raw").rglob("*") if p.is_file())
tests = (SRC / "시험결과.md").read_text(encoding="utf-8").strip() if (SRC / "시험결과.md").exists() else "(기록 없음)"
readme = (SRC / "00_먼저_읽기.md").read_text(encoding="utf-8")
for k, v in (("@@DAY@@", DAY), ("@@ROOT@@", str(ROOT)), ("@@RAW@@", f"{raws:,}"), ("@@NOTES@@", f"{notes:,}"), ("@@TESTS@@", tests)):
    readme = readme.replace(k, v)
(STAGE / "00_먼저_읽기.md").write_text(readme, encoding="utf-8", newline="\n")

# 2) 프로젝트(규칙·프롬프트·스크립트·설정·사이트 소스·키트 만드는 도구)
for f in ("CLAUDE.md", "PolicyWiki_채팅운영_마스터프롬프트.md", "GPT에이전트_KIAT브리프_프롬프트.md"):
    cp(ROOT / f, f"project/{f}")
cp(ROOT / ".claude" / "launch.json", "project/.claude/launch.json")
counts = {"scripts": cptree(VAULT / "scripts", "project/PolicyWiki/scripts"),
          "config": cptree(VAULT / "config", "project/PolicyWiki/config"),
          "templates": cptree(VAULT / "90_Templates", "project/PolicyWiki/90_Templates")}
cp(VAULT / "README_구축가이드.md", "project/PolicyWiki/README_구축가이드.md")
n = 0
for f in SITE_FILES:
    n += cp(VAULT / ".site" / f, f"project/PolicyWiki/.site/{f}")
for d in SITE_DIRS:
    n += cptree(VAULT / ".site" / d, f"project/PolicyWiki/.site/{d}")
counts["site"] = n
counts["kit_tools"] = cptree(HERE, "project/이식키트/만들기")

# 3) Claude 쪽: 예약작업 지시문·메모리
for t in TASK_IDS:
    cp(HOME / ".claude" / "scheduled-tasks" / t / "SKILL.md", f"claude/scheduled-tasks/{t}/SKILL.md")
counts["memory"] = cptree(HOME / ".claude" / "projects" / SLUG / "memory", "claude/memory")

# 4) 글꼴(사용자 글꼴 폴더 → 없으면 Windows 글꼴 폴더)
fds = [HOME / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts", pathlib.Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"]
for f in FONTS:
    src = next((d / f for d in fds if (d / f).exists()), fds[0] / f)
    cp(src, f"fonts/{f}")
(STAGE / "fonts").mkdir(exist_ok=True)
(STAGE / "fonts" / "fonts.json").write_text(json.dumps(FONTS, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
(STAGE / "fonts" / "글꼴_안내.txt").write_text(
    "KIAT Policy Brief 한글 양식이 쓰는 글꼴 5개입니다(KoPub돋움체 Light·Medium·Bold, 페이퍼로지 7 Bold·8 ExtraBold).\n"
    "KoPub 서체(한국출판인회의)와 페이퍼로지는 무료로 배포되는 글꼴입니다. 쓰던 PC 에 설치돼 있던 파일을 개인 PC 이전용으로 담았습니다.\n"
    "남에게 다시 배포할 때는 각 글꼴의 배포 조건을 확인하세요.\n"
    "설치: python install.py --fonts (사용자 글꼴 폴더에 복사하고 등록) 또는 파일을 더블클릭해 '설치'.\n",
    encoding="utf-8", newline="\n")

# 5) 비밀값처럼 보이는 줄 검사(값은 가려서 보여 준다)
pat = re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|nid_aut|nid_ses)\"?\s*[:=]\s*[\"']?([A-Za-z0-9_\-+/]{16,})")
hits = []
for f in sorted(STAGE.rglob("*")):
    if not f.is_file() or f.suffix.lower() in (".ttf", ".hwpx", ".png", ".jpg", ".pdf", ".woff", ".woff2"):
        continue
    try:
        text = f.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    for i, ln in enumerate(text.splitlines(), 1):
        m = pat.search(ln)
        if m:
            hits.append(f"{f.relative_to(STAGE).as_posix()}:{i}: {m.group(1)} = {m.group(2)[:3]}…({len(m.group(2))}자)")
if any(f.name == ".env" for f in STAGE.rglob("*")):
    hits.append(".env 파일이 들어감!")

# 6) 목록·해시
files = []
for f in sorted(STAGE.rglob("*")):
    if f.is_file():
        files.append({"path": f.relative_to(STAGE).as_posix(), "bytes": f.stat().st_size,
                      "sha256": hashlib.sha256(f.read_bytes()).hexdigest()[:16]})
node = ""
try:
    import subprocess
    node = subprocess.run([str(VAULT / ".site" / "node" / "node.exe"), "--version"], capture_output=True, text=True).stdout.strip()
except OSError:
    pass
meta = {"name": NAME, "made": DAY, "old_root": ROOT.as_posix(), "old_home": HOME.as_posix(),
        "python": sys.version.split()[0], "node": node, "notes": notes, "raws": raws, "counts": counts, "files": files}
(STAGE / "설치").mkdir(exist_ok=True)
(STAGE / "설치" / "kit_manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

# 7) zip
OUT.parent.mkdir(parents=True, exist_ok=True)
part = OUT.with_suffix(".zip.part")
with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for f in sorted(STAGE.rglob("*")):
        if f.is_file():
            z.write(f, f"{NAME}/{f.relative_to(STAGE).as_posix()}")
if OUT.exists():
    OUT.unlink()
part.rename(OUT)


def _rm(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


shutil.rmtree(TMP, onexc=_rm)
total = sum(x["bytes"] for x in files)
print(f"파일 {len(files) + 1}개 · 원래 크기 {total / 1048576:.1f} MB → zip {OUT.stat().st_size / 1048576:.1f} MB")
print("묶음별:", counts)
print("zip:", OUT)
print("없어서 못 넣은 것:", missing if missing else "없음")
print("비밀값처럼 보이는 줄:", len(hits))
for h in hits[:30]:
    print("  ", h)
sys.exit(1 if hits else 0)
