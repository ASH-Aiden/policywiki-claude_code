# PolicyWiki 데이터 백업 zip 만들기 (토큰 0)
#   python make_data_zip.py [YYYY-MM-DD]
# 모아 둔 자료(원본·노트·MOC·보고서·기록)와 사이트 배포 도구(Node·wrangler), Obsidian 설정을
# <루트>/이식키트/PolicyWiki_데이터백업_날짜.zip 으로 묶는다(약 2.4GB, 1분쯤).
# 경로는 볼트(PolicyWiki 폴더) 기준 — 이식 키트의 `python install.py --data <이 파일>` 이 그 폴더에 그대로 푼다.
# 비밀값(.env)·빌드 산출물(.site/src·out)은 넣지 않는다. 수집·새벽 작업이 도는 시간(03:00~04:00)에는 돌리지 않는다.
import datetime
import os
import pathlib
import sys
import time
import zipfile

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8", errors="replace")

HERE = pathlib.Path(__file__).resolve().parent
VAULT = HERE.parent.parent / "PolicyWiki"
DAY = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
OUT = VAULT.parent / "이식키트" / f"PolicyWiki_데이터백업_{DAY}.zip"
PARTS = ["00_Dashboard.md", "10_Raw", "20_Notes", "30_Industries", "40_Reports", "99_Logs", ".obsidian",
         ".site/ai_index_cache.json", ".site/node", ".site/node_modules"]
STORED = {".pdf", ".hwpx", ".hwp", ".zip", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".exe", ".node", ".gz", ".br", ".xlsx", ".docx", ".pptx", ".woff", ".woff2"}
SKIP_NAMES = {".env", "workspace.json", "Thumbs.db", "_register_tasks.ps1"}


def walk(p: pathlib.Path):
    if p.is_file():
        yield p
        return
    for d, _dirs, fs in os.walk(p):
        for f in fs:
            yield pathlib.Path(d) / f


t0 = time.time()
OUT.parent.mkdir(parents=True, exist_ok=True)
tmp = OUT.with_suffix(".zip.part")
n = b = 0
per = {}
with zipfile.ZipFile(tmp, "w", allowZip64=True) as z:
    for part in PARTS:
        src = VAULT / part
        if not src.exists():
            print("없음:", part)
            continue
        pn = pb = 0
        for f in walk(src):
            if f.name in SKIP_NAMES or "__pycache__" in f.parts:
                continue
            rel = f.relative_to(VAULT).as_posix()
            try:
                size = f.stat().st_size
                if f.suffix.lower() in STORED:
                    z.write(f, rel, compress_type=zipfile.ZIP_STORED)
                else:
                    z.write(f, rel, compress_type=zipfile.ZIP_DEFLATED, compresslevel=1)
            except OSError as ex:
                print("  ! 건너뜀:", rel, ex)
                continue
            pn += 1
            pb += size
        per[part] = (pn, pb)
        n += pn
        b += pb
        print(f"  {part}: {pn}개 · {pb / 1048576:.1f} MB  ({time.time() - t0:.0f}초)", flush=True)
    note = [f"PolicyWiki 데이터 백업 — {DAY} {datetime.datetime.now():%H:%M} 기준", "",
            "PolicyWiki 폴더에 그대로 풀면 됩니다(이식 키트의 `python install.py --data <이 파일>` 이 해 준다).", ""]
    note += [f"- {k}: {v[0]}개 · {v[1] / 1048576:.1f} MB" for k, v in per.items()]
    note += ["", "들어 있지 않은 것: 비밀값(.env), 사이트 빌드 산출물(.site/src·out — 다시 만들어진다), Obsidian 창 배치(workspace.json).",
             "받는 사람 주소·메일 기록 등 개인 정보가 들어 있으니 남에게 주지 않는다."]
    z.writestr("백업_내용.txt", "\n".join(note) + "\n")
if OUT.exists():
    OUT.unlink()
tmp.rename(OUT)
print(f"끝: {n}개 · 원래 {b / 1073741824:.2f} GB → zip {OUT.stat().st_size / 1073741824:.2f} GB · {time.time() - t0:.0f}초")
print("zip:", OUT)
