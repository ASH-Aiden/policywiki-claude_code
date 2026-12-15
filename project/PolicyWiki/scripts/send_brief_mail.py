"""
send_brief_mail.py - 데일리/주간 브리핑을 이메일로 발송 (SMTP, LLM 토큰 0)

- **데일리브리핑 = '오늘의 브리프' 메일(2026-11-22 사용자 지시한 형식)**
  · 제목: `{yy_mm_dd} 오늘의 글로벌 산업기술정책 동향` (2026-11-22 밤 사용자 지시로 '오늘의 브리프'에서 바꿈 — 볼트 파일명
          `… 데일리브리핑.md` 는 그대로)
  · 월요일: 본문 끝에 `3. 주간 국내 산업기술정책 동향(Claude 모델명: …)` 묶음(부처별 제목 나열)과 첨부
          `KIAT_산업기술동향워치_국내_{기간}.hwpx`·`.pdf` 가 더 붙는다(kiat_domestic.issue_for_mail 이 어느 메일에 실을지 정한다)
  · 본문: 첫 문장 → `오늘의 종합:` 3~4줄 → `정책브리프: 제목. 한 문장(kiat_brief_log 의 mail_note)` → `동향워치: ① … ② …`
          → 첨부 설명(PDF 몇 쪽에 무엇이 있는지) → 수집 현황 한 문장(collect_status.py) + 검증 안내. 근거 자료가 없는 문장은 뺀다.
  · 첨부: 한글 보고서(hwpx) + 그 한글 파일을 그대로 변환한 PDF(build_kiat_pdf.py → hwpx2pdf.py, 발송 직전 생성 — KIAT 양식
          모양 유지; 변환이 실패하면 원고를 따로 조판한 PDF 로 대신한다) + 선정목록 md(build_watch_md.py —
          오늘의 종합·수집 현황·선정 자료·수집 문서·문장별 근거·주간브리핑 포함) + 첨부 폴더의 그 밖 파일. 브리핑 md 는 붙이지 않는다.
- 그 밖(주간브리핑 등): 제목 = 파일 이름, md 파일 한 개 첨부(종전대로)
- 모든 메일의 본문 맨 끝: 홈페이지 안내 한 문단 + 사이트 주소(2026-11-23 사용자 지시 "메일 마지막에 내가 만든 홈페이지 링크도
  멘트 적절하게 넣어서 같이 보내 항상" — 문구는 settings.yaml 의 briefing_mail.site_note, 주소는 .site/project.txt)
- 수신자: config/settings.yaml 의 briefing_mail.to
- 발신 계정: .env 의 GMAIL_ADDRESS / GMAIL_APP_PASSWORD (이메일 수집과 동일 계정)
- **재발송 방지**: 한 번 보낸 파일은 99_Logs/mail_log.json 에 기록되어 다시 보내지 않는다.
- GPT 발행분은 날짜로 짝을 맞춘다(2026-12-03): 발행분의 자료 기준일이 브리핑 날짜보다 뒤면 그 메일에는 싣지 않는다 — 밀린 메일이
  그날 새로 온 발행분을 가져가지 않게(gpt_brief.issue_for_mail). 그런 발행분이 있으면 그 사실을 한 줄로 적는다.

사용법:
  python scripts/send_brief_mail.py all              # 미발송 전부(오늘자 포함) — PC 끄기 전 발송용
  python scripts/send_brief_mail.py catchup          # 미발송 중 '오늘자 데일리 제외' — 아침 안전망용
  python scripts/send_brief_mail.py daily            # 오늘자 데일리브리핑만
  python scripts/send_brief_mail.py weekly           # 오늘 작성된 주간브리핑만
  python scripts/send_brief_mail.py file <md> --force --test   # 테스트 발송: 제목 [테스트] + 이력 미기록(2026-11-12)
  python scripts/send_brief_mail.py file <md경로>    # 특정 파일 발송
  python scripts/send_brief_mail.py file <md> --force --gpt=<run_id>   # 다시 보낼 때 그 메일에 실을 GPT 발행분을 지정(2026-12-03)
  옵션 --dry : 실제 발송 없이 대상만 출력
  옵션 --force : 이미 보낸 파일이어도 다시 발송

호출 시점(자동화):
  - 03:05 daily.py 마지막 단계: catchup (전날 놓친 것 처리. 오늘자는 아직 종합 전이므로 제외)
  - 03:50 Windows 작업 PolicyWiki_Mail(run_mail.py): all — 새벽 단계가 끝났는지 stage.py 로 확인한 뒤, 늦어도 04:10 (PC 종료는 04:30)
"""
import os, sys, json, ssl, smtplib, datetime, pathlib, hashlib, re, unicodedata
from email.message import EmailMessage
from common import vault, SETTINGS
from build_daily_brief import brief_path, target_day


def app_log_lines() -> list:
    """데스크톱 앱 로그(main1.log → main.log)의 줄 전부, 오래된 것부터. 못 찾으면 빈 목록.
    로그 자리: 사용자 계정이면 LOCALAPPDATA, SYSTEM 계정이면 run_daily.bat 이 맞춰 둔 APPDATA 의 옆 폴더. PW_CLAUDE_LOGS 는 시험용."""
    if os.environ.get("PW_CLAUDE_LOGS"):
        cands = [pathlib.Path(os.environ["PW_CLAUDE_LOGS"])]
    else:
        cands = [pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Claude" / "logs"]
        if os.environ.get("APPDATA"):
            cands.append(pathlib.Path(os.environ["APPDATA"]).parent / "Local" / "Claude" / "logs")
    d = next((c for c in cands if (c / "main.log").exists()), None)
    if d is None:
        return []
    out = []
    for n in ("main1.log", "main.log"):
        if (d / n).exists():
            out += (d / n).read_bytes().decode("utf-8", "ignore").splitlines()
    return [l for l in out if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", l)]


def night_failure_hint(day=None) -> str:
    """새벽 Claude 단계가 죽은 원인을 데스크톱 앱 로그(main.log, 최근 30시간)에서 찾아 한 줄로(2026-11-07 진단).
    day(date)를 주면 **그날 새벽(02:55~04:30)의 줄만** 본다 — 30시간 창에는 어제 새벽도 들어와 어제 실패를 오늘 것으로 읽는다(2026-12-16):
    ①로그인 만료 session_stale_relogin → 예약 세션 시작 실패(앱은 실행한 것으로 기록, 따라잡기 없음, 약 30일 주기)
    ②도구 승인 대기 Not auto-approving(파일명 '~' 등) → 세션 정지. 로그가 없거나 못 읽으면 빈 문자열."""
    try:
        lines = app_log_lines()
        if not lines:
            return ""
        if day is not None:
            recent = [l for l in lines if l[:10] == day.isoformat() and "02:55:00" <= l[11:19] <= "04:30:00"]
            dawn = recent
        else:
            since = (datetime.datetime.now() - datetime.timedelta(hours=30)).strftime("%Y-%m-%d %H:%M:%S")
            recent = [l for l in lines if l[:19] >= since]
            dawn = [l for l in recent if "02:55:00" <= l[11:19] <= "04:10:00"]      # 새벽 작업 시간대의 줄만(낮의 대화 세션 줄과 섞이지 않게)
        hints = []
        # ③사용량 한도(2026-11-27~30 나흘 연속 — 주간 한도가 바닥나 새벽 세션이 시작하자마자 거절됐는데, 낮 세션의 'Not auto-approving' 줄 때문에
        #   '승인 대기'로 잘못 안내됐다). 앱 로그의 "You've hit your weekly limit · resets Nov 30, 4am (Asia/Seoul)" 줄로 판정한다.
        lim = [re.search(r"hit your (weekly|5-hour) limit . resets ([^\r\n]*)", l) for l in dawn]
        lim = [m for m in lim if m]
        if lim:
            kind = "주간" if lim[-1].group(1) == "weekly" else "5시간"
            hints.append(f"Claude 사용량 한도 초과({kind} 한도 · 초기화 {lim[-1].group(2).strip()}) — 새벽 세션이 시작되지 못했습니다"
                         "(대화 세션과 새벽 작업은 같은 한도를 씁니다)")
        if any("session_stale_relogin" in l and ("Cannot start session" in l or "oauth failed" in l) for l in recent):
            hints.append("Claude 앱 로그인 만료(session_stale_relogin) — 앱에서 다시 로그인해야 새벽 작업이 시작됩니다(약 30일마다 만료)")
        if not lim and any("Not auto-approving" in l for l in dawn):
            hints.append("새벽 세션이 도구 승인 대기로 멈춤(Not auto-approving — 파일명 '~' 등) — SKILL 규칙·권한 확인")
        if not hints and any("Cannot start session" in l for l in recent):
            hints.append("새벽 세션 시작 실패(main.log 'Cannot start session') — 앱 로그 확인")
        return " / ".join(hints)
    except Exception:
        return ""

REPORTS = vault() / "40_Reports"
DAILY_DIR = REPORTS / "데일리브리핑"
WEEKLY_DIR = REPORTS / "주간브리핑"
LOG = vault() / "99_Logs" / "mail_log.json"
# 메일 제목의 이름(2026-11-22 밤 사용자 지시: '오늘의 브리프' → '오늘의 글로벌 산업기술정책 동향' — 볼트 파일명 '… 데일리브리핑.md' 는 그대로)
MAIL_NAME = "오늘의 글로벌 산업기술정책 동향"
MAX_ATTACH = 17 * 1024 * 1024      # 첨부 합계 한도(바이트) — 인코딩하면 약 1.37배라 Gmail 의 25MB 에 가깝다
DOMESTIC_NAME = "주간 국내 산업기술정책 동향"


def load_log() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text(encoding="utf-8"))
    return {}


def save_log(log: dict):
    LOG.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


def cfg():
    c = SETTINGS.get("briefing_mail", {}) or {}
    return {"enabled": c.get("enabled", False), "to": c.get("to", "")}


SITE_NOTE_DEFAULT = ("보내드린 자료의 전문과 문장별 검증표, 수집 문서 요약·원문, 이슈별 정리와 검색은 "
                     "PolicyWiki 산업정책 홈페이지에서 보실 수 있습니다.\n{url}")


def site_url() -> str:
    """운영 사이트 주소 — settings 의 briefing_mail.site_url 이 있으면 그것, 없으면 .site/project.txt 의 Pages 주소"""
    c = SETTINGS.get("briefing_mail") or {}
    if c.get("site_url"):
        return str(c["site_url"]).strip()
    try:
        name = (vault() / ".site" / "project.txt").read_text(encoding="utf-8").strip()
        return f"https://{name}.pages.dev" if re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", name) else ""
    except Exception:
        return ""


def site_note() -> str:
    """메일 맨 끝에 항상 붙는 홈페이지 안내 문단(2026-11-23 사용자 지시 "메일 마지막에 내가 만든 홈페이지 링크도 멘트 적절하게
    넣어서 같이 보내 항상"). 문구는 settings.yaml 의 briefing_mail.site_note — {url} 자리에 사이트 주소가 들어간다.
    설정에 그 줄이 없으면 기본 문구, 빈 값이면 넣지 않는다. 주소를 알 수 없으면 넣지 않는다(주소 없는 안내문은 보내지 않는다)."""
    c = SETTINGS.get("briefing_mail") or {}
    tpl = c.get("site_note", SITE_NOTE_DEFAULT)
    url = site_url()
    if not tpl or not str(tpl).strip() or not url:
        return ""
    tpl = str(tpl).replace("\\n", "\n")
    return (tpl.replace("{url}", url) if "{url}" in tpl else tpl.rstrip() + "\n" + url).strip()


def _brief_body(path: pathlib.Path, text: str) -> str:
    """데일리브리핑 메일 본문 구성 (2026-08-31 사용자 지시:
    첨부는 데일리브리핑 md 하나만, 본문에 주요 내용을 직접 담는다).
    = '오늘의 종합' 전문 + 수록 문서 전체(제목 — 원문 URL) 목록."""
    default = (f"{path.stem} 파일을 첨부드립니다.\n"
               f"(PolicyWiki 자동 발송 — 마크다운 뷰어/Obsidian 에서 열면 링크가 동작합니다)")
    if path.parent.name != "데일리브리핑":
        return default
    body = []
    m = re.search(r"## 오늘의 종합\n+(.*?)(?=\n## |\Z)", text, re.S)
    if m:
        s = m.group(1).strip()
        s = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", s)          # 굵게 마커 제거
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", s)    # md 링크 → 텍스트
        body += ["■ 오늘의 종합", "", s, ""]
    mm = re.search(r"## 수집 문서\n+(.*?)(?=\n## |\Z)", text, re.S)
    if mm:
        lines = []
        for stem in dict.fromkeys(re.findall(r"\[\[([^\]|#]+)", mm.group(1))):
            np = vault() / "20_Notes" / f"{unicodedata.normalize('NFC', stem.strip())}.md"
            title, url = stem.strip(), ""
            if np.exists():
                nt = np.read_text(encoding="utf-8")
                title = (re.search(r'^title:\s*"([^"\n]*)"', nt, re.M)
                         or [None, title])[1] or title
                url = (re.search(r'^source_url:\s*"([^"\n]*)"', nt, re.M) or [None, ""])[1]
                url = url.split("#att:")[0]        # 내부 첨부 키 노출 방지
            lines.append(f"· {title}" + (f"\n  원문: {url}" if url else ""))
        if lines:
            shown = lines[:50]                     # 대량 백필일 때 본문 폭주 방지
            body += [f"■ 수집 문서 {len(lines)}건", ""] + shown
            if len(lines) > 50:
                body.append(f"… 외 {len(lines) - 50}건 (첨부 md 참조)")
            body.append("")
    if not body:
        return default
    body.append("(문서별 요약은 첨부 md 참고 — PolicyWiki 자동 발송)")
    return "\n".join(body)


WD = "월화수목금토일"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"


def daily_context(path: pathlib.Path) -> dict:
    """'오늘의 브리프' 메일(2026-11-22 사용자 지시한 형식)에 필요한 재료를 한 번에 모은다.
    조각 하나가 실패하면 그 조각만 비워 두고 본문에서 해당 문장을 뺀다 — 무엇이 실패해도 발송은 계속된다.
    list=선정목록 md / hwpx=한글 보고서 / pdf=한글 파일을 그대로 변환한 PDF(실패 시 원고 조판) / meta=PDF 쪽 번호·제목 /
    entry=kiat_brief_log 항목 / stats=선정목록 집계"""
    ctx = {"list": None, "hwpx": None, "pdf": None, "meta": {}, "entry": None, "stats": {}}
    try:
        import build_watch_md as BW
        ctx["list"] = BW.build_for_brief(path)
        ctx["stats"] = dict(BW.LAST)
        ctx["entry"] = BW.entry_for(path, BW.kiat_log())
    except Exception as e:
        print(f"  ! 선정목록 md 생성 실패(발송은 계속): {e}")
    e = ctx["entry"] or {}
    if e.get("out") and (vault() / str(e["out"])).is_file():
        ctx["hwpx"] = vault() / str(e["out"])
    else:
        d = path.parent / "첨부" / path.stem
        hw = sorted(d.glob("*.hwpx")) if d.is_dir() else []
        if hw:
            ctx["hwpx"] = hw[-1]
    if ctx["entry"] and ctx["hwpx"]:
        try:
            import build_kiat_pdf as BP
            meta = BP.build_for_entry(ctx["entry"])
            if meta:
                ctx["pdf"], ctx["meta"] = meta["path"], meta
        except Exception as ex:
            print(f"  ! PDF 생성 실패(발송은 계속): {ex}")
    # GPT 에이전트 발행분(2026-11-22 밤 사용자 지시 "메일을 보낼 때 지피티 내용까지 취합해서 보내는 게 목표"):
    # 메일함에서 새 발행분을 받아 두고(gpt_brief.sync — 실행당 한 번), 이 메일에 실을 발행분을 고른다.
    ctx["gpt"], ctx["gpt_status"] = None, "none"
    try:
        import gpt_brief as GB
        global _GPT_SYNCED
        if not _GPT_SYNCED:
            GB.sync()
            _GPT_SYNCED = True
        gkey = str(path.relative_to(vault())).replace("\\", "/")
        ctx["gpt"], ctx["gpt_status"] = GB.issue_for_mail(gkey, _GPT_PICK)
        # 2026-12-03: 이 브리핑보다 뒤 날짜의 자료를 다룬 새 발행분은 이 메일에 싣지 않는다(밀린 메일이 그날 온 발행분을 가져가던 문제)
        held = GB.later_issues(gkey) if ctx["gpt_status"] == "none" else []
        if held:
            ctx["gpt_later"] = GB.label_of(held[0])
            print(f"[GPT브리프] {held[0]['run_id']}({ctx['gpt_later']})은 이 브리핑({path.stem[:8]})보다 뒤 날짜의 자료라 싣지 않음 — 그 날짜의 메일이 싣는다")
    except Exception as ex:
        print(f"  ! GPT 발행분 확인 실패(발송은 계속): {ex}")
    # 주간 국내 산업기술정책 동향(2026-11-22 밤 사용자 지시 "매주 월요일에는 이거까지 같이 메일로 보내"):
    # 기간 마지막 날(일요일) 이후의 첫 메일(= 월요일 새벽 메일)에 한 번 싣는다 — kiat_domestic.issue_for_mail 이 판정한다.
    ctx["dom"], ctx["dom_status"], ctx["dom_enabled"] = None, "none", False
    try:
        import kiat_domestic as KD
        bd = _brief_day(path)
        ctx["dom_enabled"] = bool(KD.load_log())
        if bd:
            ctx["dom"], ctx["dom_status"] = KD.issue_for_mail(bd, path.stem)
    except Exception as ex:
        print(f"  ! 주간 국내 동향 확인 실패(발송은 계속): {ex}")
    # 용량 지키기: 첨부 합계가 MAX_ATTACH 를 넘으면 주간 국내 동향의 PDF 를 뺀다(한글 파일은 남긴다 — 사이트에서 PDF 를 받을 수 있다)
    try:
        total = sum(p.stat().st_size for p, _n in daily_attachments(ctx, path))
        if total > MAX_ATTACH and ctx.get("dom") and ctx.get("dom_status") in ("new", "same"):
            ctx["dom_no_pdf"] = True
            print(f"  ! 첨부 합계 {total // 1048576}MB — 주간 국내 동향의 PDF 는 빼고 보낸다")
    except Exception:
        pass
    return ctx


_GPT_SYNCED = False
_GPT_PICK = None            # --gpt=<run_id>: 이 실행(file 모드 한 통)에 실을 GPT 발행분 지정 — 다시 보낼 때 짝을 바로잡는 용도(2026-12-03)


def model_label(mid: str) -> str:
    """'claude-opus-5-5' → 'Opus 5.5' (이미 사람이 읽는 이름이면 'Claude ' 만 떼고 그대로)"""
    m = re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?", (mid or "").strip())
    if m:
        return f"{m.group(1).capitalize()} {m.group(2)}" + (f".{m.group(3)}" if m.group(3) else "")
    return re.sub(r"^Claude\s+", "", (mid or "").strip())


def claude_model(entry: dict | None) -> str:
    """그 브리프를 실제로 쓴 모델 이름: kiat_brief_log 항목의 model(작업이 적는다) → 없으면 예약작업 SKILL 머리말의 model 줄.
    (2026-11-22 사용자 지시 "오늘의 브리프(Claude-실제 사용한 모델명)", "1. Claude(모델명: )")"""
    if entry and entry.get("model"):
        return model_label(str(entry["model"]))
    if entry and entry.get("mode") not in (None, "scheduled"):
        return ""                                  # 손으로 돌린 실행인데 모델 기록이 없으면 짐작해서 적지 않는다
    try:
        t = (pathlib.Path.home() / ".claude" / "scheduled-tasks" / "policywiki-kiat-brief" / "SKILL.md").read_text(encoding="utf-8")
        m = re.search(r"^model:\s*(\S+)", t, re.M)
        return model_label(m.group(1)) if m else ""
    except Exception:
        return ""


def _gpt_section(ctx: dict) -> list:
    """메일의 '2. GPT(모델명: …)' 묶음 — GPT 발행 메일의 문단을 같은 순서(종합 → 정책브리프 → 동향워치 → 첨부 → 수집 현황)로 옮긴다.
    문장은 GPT 가 쓴 그대로이고(새로 쓰지 않는다), 이 메일에 처음 싣는 발행분이 없으면 그 사실만 적는다."""
    try:
        import gpt_brief as GB
    except Exception:
        return []
    g, stat = ctx.get("gpt"), ctx.get("gpt_status") or "none"
    later = ctx.get("gpt_later")        # 이 브리핑보다 뒤 날짜의 자료를 다룬 새 발행분의 이름(이 메일에는 싣지 않는다 — 2026-12-03)
    if stat == "none" and later:
        return [f"2. GPT(모델명: {(g or {}).get('model') or GB.MODEL})",
                f"이 메일에 실을 GPT 발행분은 없습니다. 새로 받은 발행분({later})은 이 브리핑보다 뒤 날짜의 자료를 다룬 것이라 싣지 않았습니다."]
    if not g:
        return [f"2. GPT(모델명: {GB.MODEL})", "받아 둔 GPT 발행분이 없습니다."]
    P = [f"2. GPT(모델명: {g.get('model') or GB.MODEL})"]
    if stat == "none":
        P.append(f"새로 받은 GPT 발행분이 없습니다. 가장 최근 발행분({GB.label_of(g)})은 앞선 메일에 실었습니다.")
        return P
    gp = GB.parts(g)
    if gp["intro"]:
        P.append(gp["intro"])
    if gp["digest"]:
        P.append("오늘의 종합:\n" + "\n".join("- " + x for x in gp["digest"]))
    if gp["brief"]:
        P.append("정책브리프: " + gp["brief"])
    if gp["watch"]:
        P.append("동향워치: " + gp["watch"])
    if gp["attach"]:
        P.append(gp["attach"] + " 파일 이름은 GPT_ 로 시작합니다.")
    if gp["status"]:
        P.append(gp["status"])
    return P


def _brief_day(path: pathlib.Path):
    m = re.match(r"(\d\d)_(\d\d)_(\d\d)", path.stem)
    try:
        return datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    except ValueError:
        return None


def _dom_section(ctx: dict, path: pathlib.Path) -> list:
    """메일의 셋째 묶음 '3. 주간 국내 산업기술정책 동향(Claude 모델명: …)' — 2026-11-22 밤 사용자 지시
    ("매주 월요일에는 이거까지 같이 메일로 보내", "최대 10건을 나열할 때는 부처별로").
    제목·기간·건수는 기록(kiat_domestic_log.json)에서 가져오고 문장은 틀에 맞춘 것이다(새로 쓰지 않는다).
    이 메일에 실을 호가 없으면 아무것도 넣지 않되, 월요일 메일인데 그 주 호가 없으면 그 사실만 한 줄 적는다."""
    d, stat = ctx.get("dom"), ctx.get("dom_status") or "none"
    bd = _brief_day(path)
    if not d or stat not in ("new", "same"):
        if bd and bd.weekday() == 6 and stat in ("none", "done", "early") and ctx.get("dom_enabled"):
            return [f"3. {DOMESTIC_NAME}", "이번 주 분은 아직 준비되지 않았습니다. 준비되면 다음 메일에 싣습니다."]
        return []
    cm = model_label(str(d.get("model") or ""))
    P = [f"3. {DOMESTIC_NAME}(Claude 모델명: {cm})" if cm else f"3. {DOMESTIC_NAME}(Claude)"]
    items = d.get("items") or []
    P.append(f"{d.get('label') or d.get('period')} 수집 국내 자료에서 고른 {len(items)}건을 부처별로 정리했습니다.")
    groups = []
    for it in items:
        if not groups or groups[-1][0] != it.get("group"):
            groups.append((it.get("group"), []))
        groups[-1][1].append(it)
    P.append("\n".join(f"{g}: " + " ".join(f"{CIRCLED[int(i['no']) - 1] if 0 < int(i['no']) <= len(CIRCLED) else i['no'] + '.'} {i.get('title', '')}"
                                           for i in its) for g, its in groups))
    names = [pathlib.PurePosixPath(str(d.get(k))).name for k in (("hwpx",) if ctx.get("dom_no_pdf") else ("hwpx", "pdf"))
             if d.get(k) and (vault() / str(d[k])).is_file()]
    tail = []
    if names:
        tail.append("첨부는 한글 보고서(HWPX)" + ("와 같은 내용의 PDF" if len(names) > 1 else "") + f"입니다({', '.join(names)}).")
    full = sum(1 for i in items if i.get("read_full", i.get("read_ok")))
    if items and full == len(items):
        tail.append(f"{len(items)}건 모두 원 기관의 원문(첨부 PDF 포함)을 처음부터 끝까지 읽고 썼습니다.")
    elif items and full:
        tail.append(f"{len(items)}건 중 {full}건은 원 기관의 원문(첨부 PDF 포함)을 처음부터 끝까지, 나머지는 요약·서론·결론과 장별 첫 부분을 읽고 썼습니다.")
    if ctx.get("list") and (ctx.get("stats") or {}).get("domestic"):
        tail.append("선정 사유와 원문 열람 범위, 문장별 검증표는 선정목록 끝에 실었습니다.")
    if tail:
        P.append(" ".join(tail))
    return P


def _titles(ctx: dict) -> tuple:
    """정책브리프 제목과 동향워치 제목들 — PDF 조판 결과가 있으면 그것, 없으면 원고에서 직접."""
    meta = ctx.get("meta") or {}
    if meta.get("brief_title"):
        return meta["brief_title"], list(meta.get("watch_titles") or [])
    e = ctx.get("entry") or {}
    try:
        from build_kiat_hwpx import parse_md
        ms = [vault() / str(m) for m in e.get("manuscripts", [])]
        b = next((m for m in ms if "정책브리프" in m.name and m.exists()), None)
        w = [m for m in ms if "동향워치" in m.name and m.exists()]
        bt = parse_md(b).meta.get("title", "") if b else ""
        wt = [t for m in w for _g, ents in parse_md(m).groups for (t, _tag, _bl) in ents]
        return bt, wt
    except Exception:
        return "", []


def _daily_body(path: pathlib.Path, text: str, ctx: dict) -> str:
    """'오늘의 브리프' 메일 본문(2026-11-22 사용자 지시한 형식):
    첫 문장 → 오늘의 종합 → 정책브리프(제목 + 한 문장) → 동향워치 제목 → 첨부 설명(PDF 쪽 안내) → 수집 현황·검증 안내.
    문장마다 근거 자료가 있을 때만 넣는다(없는 것을 지어 쓰지 않는다)."""
    head = path.stem
    m = re.match(r"(\d\d)_(\d\d)_(\d\d)", path.stem)
    if m:
        try:
            dd = datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
            head = f"{dd.month}월 {dd.day}일({WD[dd.weekday()]})"
        except ValueError:
            pass
    stats = ctx.get("stats") or {}
    meta = ctx.get("meta") or {}
    e = ctx.get("entry") or {}
    has_brief = bool(ctx.get("hwpx"))
    with_gpt = bool(ctx.get("gpt")) and (ctx.get("gpt_status") in ("new", "same"))
    with_dom = bool(ctx.get("dom")) and (ctx.get("dom_status") in ("new", "same"))
    dom_note = (f" {DOMESTIC_NAME}({ctx['dom'].get('label') or ctx['dom'].get('period')})도 함께 보냅니다." if with_dom else "")
    P = []
    if has_brief:
        P.append(f"{head} 수집 자료를 정리한 종합평과 산업기술 정책브리프·동향워치를 보내드립니다."
                 + (" Claude 작성분과 GPT 작성분을 차례로 실었습니다." if with_gpt else "") + dom_note)
    else:
        P.append(f"{head} 수집 자료를 정리한 종합평과 선정목록을 보내드립니다. "
                 "Claude 쪽 한글 보고서(정책브리프·동향워치)는 이번에 준비되지 않았습니다."
                 + (" GPT 작성분은 2번에 실었습니다." if with_gpt else "") + dom_note)
    # 2026-11-22 밤 사용자 지시한 형식: "1. Claude(모델명: )" 묶음 → "2. GPT(모델명: )" 묶음(작성 방식은 동일)
    cm = claude_model(e)
    P.append(f"1. Claude(모델명: {cm})" if cm else "1. Claude")
    sm = re.search(r"## 오늘의 종합\n+(.*?)\n+\*\*수집 ", text, re.S)
    if sm and sm.group(1).strip():
        s = sm.group(1).strip()
        s = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", s)          # 굵게 마커 제거
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", s)    # md 링크 → 텍스트
        P.append("오늘의 종합:\n" + s)
    if has_brief:
        bt, wt = _titles(ctx)
        if bt:
            note = str(e.get("mail_note") or "").strip()
            P.append(f"정책브리프: {bt.rstrip('.')}." + (f" {note}" if note else ""))
        if wt:
            P.append("동향워치: " + " ".join(f"{CIRCLED[i]} {t}" for i, t in enumerate(wt[:5])))
    parts = []
    if ctx.get("hwpx"):
        parts.append("한글 보고서(HWPX)")
    if ctx.get("pdf"):
        parts.append("같은 내용의 PDF")
    if ctx.get("list"):
        parts.append(("원문 검증과 일간·주간 브리핑" if stats.get("weekly") else "원문 검증과 일간 브리핑") + "을 담은 선정목록(MD)")
    if parts:
        line = "첨부는 " + ", ".join(parts) + "입니다."
        if ctx.get("pdf") and meta.get("summary_page") and meta.get("watch_page"):
            n = len(meta.get("watch_titles") or [])
            wp = str(meta["watch_page"])                       # PDF 에서 직접 찾은 쪽(보기 프로그램의 쪽 번호)
            if meta.get("watch_page_end") and meta["watch_page_end"] != meta["watch_page"]:
                wp += f"~{meta['watch_page_end']}"             # 두 편이 한 쪽에 안 들어간 날
            line += (f" PDF {meta['summary_page']}쪽에 브리프 요약, {wp}쪽에 동향 "
                     f"{ {1: '한', 2: '두', 3: '세'}.get(n, str(n)) } 편이 있습니다.")
        P.append(line + " 파일 이름은 Claude_ 로 시작합니다.")
    tail = []
    if stats.get("status"):
        try:
            import collect_status as CS
            tail.append(CS.sentence(stats["status"]))
        except Exception:
            pass
    k = (stats.get("read_full") or 0) + (stats.get("read_part") or 0)
    if ctx.get("list") and (k or stats.get("evidence")):
        bits = []
        if k:
            bits.append(f"직접 판독한 독립 원문 {k}건의 확인 범위")
        if stats.get("evidence"):
            bits.append(f"채택 {stats['evidence']}건의 문장별 근거")
        tail.append("와 ".join(bits) + "는 선정목록에 표시했습니다.")
    if tail:
        P.append(" ".join(x for x in tail if x))
    P += _gpt_section(ctx)
    P += _dom_section(ctx, path)
    return "\n\n".join(P)


def daily_attachments(ctx: dict, path: pathlib.Path) -> list:
    """'오늘의 브리프' 메일 첨부: [(파일 경로, 메일에 보이는 이름)].
    Claude 쪽: 한글 보고서(hwpx) → 같은 내용의 PDF → 선정목록 md → 첨부 폴더의 그 밖 파일 (이름 앞에 'Claude_')
    GPT 쪽(이 메일에 싣는 발행분이 있을 때): hwpx → PDF → 선정목록 md → 원고 md (이름 앞에 'GPT_') — 2026-11-22 밤 사용자 지시.
    브리핑 md 자체는 붙이지 않는다(그 내용은 선정목록 md 에 들어 있다). 파일 자체의 이름은 바꾸지 않는다."""
    nfc = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731
    mine = [p for p in (ctx.get("hwpx"), ctx.get("pdf"), ctx.get("list")) if p]
    names = {nfc(p.name) for p in mine}
    d = path.parent / "첨부" / path.stem
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if (p.is_file() and nfc(p.name) not in names and not p.name.startswith("~$")
                    and not p.name.endswith("선정목록.xlsx") and p.stat().st_size <= 20 * 1024 * 1024):
                mine.append(p)
                names.add(nfc(p.name))
    out = [(p, "Claude_" + p.name) for p in mine]
    g = ctx.get("gpt")
    if g and ctx.get("gpt_status") in ("new", "same"):
        try:
            import gpt_brief as GB
            for kind in ("hwpx", "pdf", "list", "brief", "watch"):
                p = GB.file_of(g, kind)
                if p and p.stat().st_size <= 20 * 1024 * 1024:
                    out.append((p, p.name if p.name.upper().startswith("GPT") else "GPT_" + p.name))
        except Exception as ex:
            print(f"  ! GPT 첨부 준비 실패(발송은 계속): {ex}")
    d = ctx.get("dom")                              # 주간 국내 동향: 사용자가 정한 파일 이름(KIAT_산업기술동향워치_국내_{기간}) 그대로
    if d and ctx.get("dom_status") in ("new", "same"):
        for kind in (("hwpx",) if ctx.get("dom_no_pdf") else ("hwpx", "pdf")):
            p = vault() / str(d.get(kind) or "-")
            if d.get(kind) and p.is_file() and p.stat().st_size <= 20 * 1024 * 1024:
                out.append((p, p.name))
    return out


_MIME = {".xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
         ".md": ("text", "markdown"), ".pdf": ("application", "pdf"),
         ".hwpx": ("application", "octet-stream"), ".hwp": ("application", "octet-stream"),
         ".docx": ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document")}


def _mime(p: pathlib.Path):
    return _MIME.get(p.suffix.lower(), ("application", "octet-stream"))


def extra_attachments(path: pathlib.Path) -> list:
    """데일리브리핑 메일의 추가 첨부:
    ①KIAT 선정목록 **md** 를 발송 직전에 생성(build_watch_md — 노트 내용·원문 열람 기록·선정 사유가 그때까지 갱신된 것을 반영).
      2026-11-18 사용자 지시로 엑셀(xlsx) 대신 md 로 보낸다('<br>' 표시 제거, '선정'·'원문 열람' 열 추가).
    ②40_Reports/데일리브리핑/첨부/{브리핑 stem}/ 폴더의 파일 전부(KIAT 한글 파일 등). 예전에 만든 '선정목록.xlsx' 는 제외.
    생성 실패는 발송을 막지 않는다(브리핑 md 만이라도 간다)."""
    if path.parent.name != "데일리브리핑":
        return []
    out = []
    try:
        from build_watch_md import build_for_brief
        x = build_for_brief(path)
        if x:
            out.append(x)
    except Exception as e:
        print(f"  ! 선정목록 md 생성 실패(발송은 계속): {e}")
    d = path.parent / "첨부" / path.stem
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if (p.is_file() and p not in out and not p.name.startswith("~$")
                    and not p.name.endswith("선정목록.xlsx")
                    and p.stat().st_size <= 20 * 1024 * 1024):
                out.append(p)
    return out


def missed_issue_line(path: pathlib.Path) -> str:
    """바로 전날 호(한글 보고서)가 빠졌으면 한 줄(2026-12-16). 전날 것만 보므로 하루만 나가고, 밀려서 늦게 나가는 메일에는 넣지 않는다."""
    import stage as ST
    bd = _brief_day(path)
    if not bd:
        return ""
    r = bd + datetime.timedelta(days=1)                        # 이 메일이 나가는 날
    prev = r - datetime.timedelta(days=1)
    if r < datetime.date.today() or ST.issue_ok(prev):
        return ""
    return (f"⚠️ 어제({prev.month}월 {prev.day}일) 메일에 실렸어야 할 Claude 한글 보고서(정책브리프·동향워치)는 만들지 못했습니다. "
            f"까닭: {ST.miss_cause(prev)}.")


def last_login():
    """Claude 앱에 마지막으로 로그인한 때. 앱 로그의 '로그인 열쇠가 새것으로 바뀜' + 2분 안의 '로그인 화면을 나옴' 두 줄이 함께 있을 때만
    로그인으로 보고(2026-12-07 21:12 실측), settings 의 briefing_mail.login_last 와 견줘 늦은 쪽을 쓴다. 둘 다 없으면 None."""
    raw = (SETTINGS.get("briefing_mail") or {}).get("login_last")
    best = None
    if raw:
        d = raw if isinstance(raw, datetime.date) else datetime.date.fromisoformat(str(raw)[:10])
        best = datetime.datetime.combine(d, datetime.time(12, 0))
    try:
        key = None
        for l in app_log_lines():
            if "[signin]" not in l:
                continue
            t = datetime.datetime.strptime(l[:19], "%Y-%m-%d %H:%M:%S")
            if "cookie sessionKey set" in l and "replaced another key: yes" in l:
                key = t
            elif "left the sign in pages" in l and key and t - key <= datetime.timedelta(minutes=2):
                best = max(best, t) if best else t
    except Exception as ex:
        print(f"  ! 앱 로그에서 로그인 시각을 찾지 못함(설정값으로 계산): {ex}")
    return best


def login_line(now=None) -> str:
    """Claude 앱 로그인 만료(로그인 뒤 약 login_days 일)가 login_warn_days 일 안이면 한 줄(2026-12-16).
    만료 뒤 첫 03시 작업부터 멈추므로 그 전날까지 다시 로그인하라고 적는다. 예상일이 지나고도 같은 일수까지는 알린다."""
    c = SETTINGS.get("briefing_mail") or {}
    days, warn = int(c.get("login_days", 30)), int(c.get("login_warn_days", 5))
    now = now or datetime.datetime.now()
    last = last_login()
    if not last or warn <= 0:
        return ""
    exp = last + datetime.timedelta(days=days)
    left = (exp.date() - now.date()).days
    if left > warn or left < -warn:
        return ""
    stop = datetime.datetime.combine(exp.date(), datetime.time(3, 0))      # 처음으로 멈추는 새벽 작업
    if stop <= exp:
        stop += datetime.timedelta(days=1)
    by = stop.date() - datetime.timedelta(days=1)

    def k(d):
        return f"{d.month}월 {d.day}일({WD[d.weekday()]})"
    if now < stop and by >= now.date():
        return (f"⚠️ Claude 앱 로그인이 {k(exp.date())}에 만료될 것으로 보입니다. "
                f"{k(by)}까지 앱에서 로그아웃한 뒤 다시 로그인해 주세요. 넘기면 {k(stop.date())} 새벽 작업부터 멈춥니다.")
    return (f"⚠️ Claude 앱 로그인 만료 예상일({k(exp.date())})이 지났습니다. 아직 다시 로그인하지 않으셨다면 오늘 앱에서 다시 로그인해 주세요. "
            "로그인이 끊기면 새벽 작업이 멈춥니다.")


def top_notices(path: pathlib.Path) -> list:
    """데일리 메일 맨 위의 안내 줄(빠진 호 · 로그인 만료). 하나가 실패해도 나머지와 발송은 계속된다."""
    out = []
    bd = _brief_day(path)
    if not bd or bd < datetime.date.today() - datetime.timedelta(days=1):      # 밀린 메일에는 넣지 않는다(같은 안내가 여러 통에 되풀이되지 않게)
        return out
    for name, fn in (("빠진 호", lambda: missed_issue_line(path)), ("로그인 만료", login_line)):
        try:
            s = fn()
            if s:
                out.append(s)
        except Exception as ex:
            print(f"  ! {name} 안내 확인 실패(발송은 계속): {ex}")
    return out


def send_one(path: pathlib.Path, dry: bool, force: bool, test: bool = False) -> bool:
    c = cfg()
    if not c["enabled"] or not c["to"]:
        print("[메일] settings.yaml briefing_mail 비활성/수신자 없음 — 건너뜀")
        return False
    key = str(path.relative_to(vault())).replace("\\", "/")
    log = load_log()
    if key in log and not force:
        print(f"[메일] 이미 발송됨 — 건너뜀: {path.name}")
        return False
    if not path.exists():
        print(f"[메일] 파일 없음: {path}")
        return False

    text = path.read_text(encoding="utf-8")
    is_daily = path.parent.name == "데일리브리핑"
    # 메일 제목: 데일리브리핑은 '오늘의 브리프'로 표기(2026-11-22 사용자 지시 — 볼트 파일명은 그대로), 그 밖은 파일 이름
    subject = ("[테스트] " if test else "") + (path.stem.replace("데일리브리핑", MAIL_NAME) if is_daily else path.stem)
    ctx = daily_context(path) if is_daily else {}
    body_txt = _daily_body(path, text, ctx) if is_daily else _brief_body(path, text)
    note = site_note()                         # 모든 메일의 맨 끝: 홈페이지 안내(2026-11-23 사용자 지시 — 항상)
    if note:
        body_txt = body_txt.rstrip() + "\n\n" + note
    # 사용량 조기 경고(2026-11-30 사용자 승인): 새벽 작업이 남긴 기록(usage_note.py)의 주간 사용률이 기준(기본 80%)을 넘으면
    # 데일리 메일 맨 위에 한 줄. 11-27~30 나흘간 주간 한도 소진으로 새벽 작업이 멈췄는데 미리 알 길이 없었다.
    usage_warn = ""
    if is_daily:
        try:
            import usage_note as UN
            usage_warn = UN.warning_line()
        except Exception as ex:
            print(f"  ! 사용량 경고 확인 실패: {ex}")
        if usage_warn:
            body_txt = usage_warn + "\n\n" + body_txt
    # 빠진 호 · 로그인 만료 안내(2026-12-16 발송 안정화): 사용량 주의와 같은 자리, 각각 한 줄
    notices = top_notices(path) if is_daily else []
    if notices:
        body_txt = "\n\n".join(notices) + "\n\n" + body_txt
    atts = daily_attachments(ctx, path) if is_daily else []
    if dry:
        print(f"[메일][dry] 발송 대상: '{subject}' → {c['to']} ({len(text)}자)")
        print("---- 첨부 ----")
        for a, shown in (atts if (is_daily and atts) else [(path, path.name)]):
            print(f"  {shown} ({a.stat().st_size // 1024} KB)")
        print("---- 본문 미리보기 ----")
        print(body_txt[:4000])
        if len(body_txt) > 4000:                 # 긴 본문은 끝(홈페이지 안내)도 보여 준다
            print("…\n" + body_txt[-400:])
        return True

    addr = os.environ.get("GMAIL_ADDRESS")
    pw = os.environ.get("GMAIL_APP_PASSWORD")
    if not (addr and pw):
        print("[메일] .env 에 GMAIL_ADDRESS/GMAIL_APP_PASSWORD 필요 — 발송 불가")
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = addr
    msg["To"] = c["to"]
    # ★ 자가 진단: 데일리브리핑에 '오늘의 종합'이 비어 있으면 새벽 Claude 단계(정밀요약·종합)가
    #   실행되지 않은 것 → 메일 맨 위에 경고해 즉시 알아차리게 한다 (2026-08-23: 일주일간 몰랐던 사고 재발 방지)
    if path.parent.name == "데일리브리핑" and re.search(r"## 오늘의 종합\n+\*\*수집 ", text):
        hint = night_failure_hint()        # 2026-11-08: 원인(로그인 만료/승인 대기)을 메일·health.log 에 같이 적는다
        warn = ("⚠️ 경고: 이 브리핑은 새벽 Claude 작업(종합·정밀요약)이 실행되지 않은 '목록판'입니다. "
                "Claude 앱 실행 여부·권한 승인·사용량 한도를 확인하세요."
                + (f"\n원인 추정: {hint}" if hint else "") + "\n\n")
        body_txt = warn + body_txt
        with open(vault() / "99_Logs" / "health.log", "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\t종합 없음: {path.name}"
                     + (f"\t{hint}" if hint else "") + "\n")
        print(f"  ⚠ 종합 없음 — 경고 포함 발송: {path.name}")
    if usage_warn:
        with open(vault() / "99_Logs" / "health.log", "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\t사용량 주의: {path.name}"
                     f"\t{usage_warn.split(').')[0]})\n")
        print(f"  ⚠ 사용량 주의 문장 포함: {path.name}")
    for n in notices:
        with open(vault() / "99_Logs" / "health.log", "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\t메일 안내: {path.name}\t{n}\n")
    msg.set_content(body_txt)
    # 첨부(2026-11-22 개정): '오늘의 브리프' 메일 = 한글 보고서(hwpx) + 같은 내용의 PDF + 선정목록 md(+ 첨부 폴더의 그 밖 파일).
    # 브리핑 md 는 붙이지 않는다 — 다만 붙일 것이 하나도 없으면(선정목록 생성까지 실패) 예전처럼 브리핑 md 를 붙인다.
    # 주간브리핑 등 그 밖의 메일은 종전대로 md 한 개.
    if not (is_daily and atts):
        msg.add_attachment(text.encode("utf-8"), maintype="text", subtype="markdown",
                           filename=path.name)
    for ap, shown in atts:
        mt, st = _mime(ap)
        msg.add_attachment(ap.read_bytes(), maintype=mt, subtype=st, filename=shown)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(addr, pw)
        s.send_message(msg)

    if test:                                   # 2026-11-12: 테스트 발송은 이력에 남기지 않는다(정규 발송·재발송 판정에 영향 없음)
        print(f"[메일] 테스트 발송 완료: '{subject}' → {c['to']}")
        return True
    log[key] = {"to": c["to"], "at": datetime.datetime.now().isoformat(timespec="seconds"),
                "hash": hashlib.sha256(text.encode()).hexdigest()[:16]}
    save_log(log)
    if is_daily and ctx.get("gpt") and ctx.get("gpt_status") == "new":      # 이 메일에 실은 GPT 발행분을 적어 둔다(다음 메일에 또 싣지 않게)
        try:
            import gpt_brief as GB
            GB.mark_mailed(ctx["gpt"]["run_id"], key)
        except Exception as ex:
            print(f"  ! GPT 발행분 수록 기록 실패: {ex}")
    if is_daily and ctx.get("dom") and ctx.get("dom_status") == "new":      # 이 메일에 실은 주간 국내 동향을 적어 둔다(다음 메일에 또 싣지 않게)
        try:
            import kiat_domestic as KD
            KD.mark_mailed(ctx["dom"]["period"], path.stem)
        except Exception as ex:
            print(f"  ! 주간 국내 동향 수록 기록 실패: {ex}")
    print(f"[메일] 발송 완료: '{subject}' → {c['to']}")
    return True


def current_daily() -> pathlib.Path:
    """지금 완성 중인 대상 브리핑(06시 이전=전날 날짜)."""
    return brief_path(target_day())


def today_weekly() -> pathlib.Path:
    return WEEKLY_DIR / f"{datetime.date.today().isoformat()}_주간브리핑.md"


def run_catchup(dry: bool, force: bool, skip_today: bool = True):
    """아직 안 보낸 브리핑을 일괄 발송.
    skip_today=True(03:05 안전망): 오늘·어제 데일리 제외 — 오늘 새벽 만들어지는 브리핑(전날 날짜)은
      03:17 Claude 가 종합을 채운 뒤 03:50 'all' 이 발송한다.
    skip_today=False(all, 끄기 전 발송): 전부."""
    log = load_log()
    sent = 0
    skip = set()
    if skip_today:
        t = datetime.date.today()
        skip = {brief_path(t.isoformat()).name,
                brief_path((t - datetime.timedelta(days=1)).isoformat()).name}
    t = datetime.date.today()
    recent = {brief_path(t.isoformat()).name,
              brief_path((t - datetime.timedelta(days=1)).isoformat()).name}
    for d in (DAILY_DIR, WEEKLY_DIR):
        if not d.exists():
            continue
        for p in sorted(d.glob("*.md")):
            if p.name in skip:
                continue
            key = str(p.relative_to(vault())).replace("\\", "/")
            if key in log and not force:
                # 최근 2일분 데일리는 발송 후 내용이 갱신됐으면(새벽 수집분 병합 등) 다시 보낸다
                if skip_today or p.name not in recent:
                    continue
                cur = hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()[:16]
                if log[key].get("hash") == cur:
                    continue
                if send_one(p, dry, True):
                    sent += 1
                continue
            if send_one(p, dry, force):
                sent += 1
    if sent == 0:
        print("[메일] 밀린 발송 없음")


def main():
    global _GPT_PICK
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    force = "--force" in sys.argv
    test = "--test" in sys.argv                # 제목에 [테스트], mail_log 미기록 (file 모드)
    mode = args[0] if args else "catchup"
    pick = next((a.split("=", 1)[1].strip() for a in sys.argv[1:] if a.startswith("--gpt=")), None)
    if pick is not None:                       # 2026-12-03: 다시 보낼 때 그 메일에 실을 GPT 발행분을 지정한다(file 모드 한 통에만)
        import gpt_brief as GB
        if mode != "file" or pick not in {m["run_id"] for m in GB.issues()}:
            print(f"[메일] --gpt= 는 file 모드에서, 받아 둔 발행분의 run_id 로만 쓴다: {pick or '(빈 값)'} — 보내지 않음")
            sys.exit(2)
        _GPT_PICK = pick
    if mode == "daily":
        send_one(current_daily(), dry, force)
    elif mode == "weekly":
        send_one(today_weekly(), dry, force)
    elif mode == "all":
        run_catchup(dry, force, skip_today=False)
    elif mode == "file" and len(args) > 1:
        send_one((vault() / args[1]) if not pathlib.Path(args[1]).is_absolute()
                 else pathlib.Path(args[1]), dry, force, test=test)
    else:
        run_catchup(dry, force, skip_today=True)


if __name__ == "__main__":
    main()
