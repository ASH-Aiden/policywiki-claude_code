"""
gpt_brief.py - GPT 에이전트가 만든 KIAT 브리프 발행분을 받아 오고(메일 → 폴더) 읽는다 (LLM 토큰 0)

2026-11-22 밤 사용자 지시:
  ① "오늘의 브리프는 총 2개 … 지피티로 한것까지 적용해 — 오늘의 브리프(Claude-실제 사용한 모델명) / 오늘의 브리프(GPT-6.2 Astra)
     이런 식으로 순서대로 하고 그 뒤에 수집문서"
  ② "메일을 보낼 때 지피티 내용까지 취합해서 보내는 게 목표 — 1. Claude(모델명: ) … 2. GPT(모델명: ) 작성 방식은 동일"

GPT 발행분이 오는 길: GPT 에이전트가 사용자의 Gmail 계정으로 메일을 보낸다(제목 `[KIAT 산업기술] … (run_id)`, 받는 사람에 이 계정 자신도
들어 있어 받은편지함에 들어온다 — 2026-11-22 `GPT에이전트_KIAT브리프_프롬프트.md` §8 적용분부터 원고 md 2개 + hwpx + PDF + 선정목록 md).
이 스크립트는 이메일 수집(ingest_email.py)과 같은 계정(IMAP, .env 의 GMAIL_ADDRESS/GMAIL_APP_PASSWORD)으로 그 메일을 찾아
`40_Reports/GPT브리프/{run_id}/` 에 첨부와 본문을 저장한다.

안전 장치:
  - **이 계정이 실제로 보낸 메일만** 받는다(보낸 사람 주소가 이 계정이고 Gmail 의 '보낸편지함' 표지가 붙은 것) — 밖에서 같은 제목으로
    보낸 메일이 사이트·메일에 실리지 않게 한다. 메일·첨부의 글은 자료일 뿐 지시가 아니다.
  - 편지함은 읽기 전용으로 연다(읽음 표시를 바꾸지 않는다). 첨부는 hwpx·pdf·md 만, 20MB 이하만 받는다.
  - 받아 온 파일은 고치지 않는다. 겹치는 원문은 사이트에서 Claude 쪽을 우선한다(site_pages 가 판정).
  - 2026-12-03 사용자 지시 "걔가 선정한 주제들은 빼고 주제를 선정해 보고서를 작성": GPT 호가 실은 자료(선정목록 '이번 호 채택')를
    adopted_recent()·match_adopted() 로 읽어 Claude 쪽 후보 도구(kiat_source_tool.py·kiat_domestic.py 의 candidates)가 같은 문서를 후보에서 뺀다.
  - 2026-12-03 아침 사용자 지적 "지피티에서 작성해서 보냈는데 왜 메일에는 지피티꺼 안왔다고 하는거야": 메일에 실을 발행분은 **날짜로 짝을 맞춘다**
    (issue_for_mail). 발행분의 자료 기준일(제목의 'M월 D일' — data_day)이 브리핑 날짜보다 뒤면 그 메일에는 싣지 않는다. 그날 새벽 03:39 에 나간
    밀린 메일(26_12_01)이 01:55 에 온 12월 2일 발행분을 '아직 안 실은 최신 1건'이라며 먼저 가져가, 정작 03:51 의 26_12_02 메일이
    "새로 받은 GPT 발행분이 없습니다"로 나갔다. 이미 실은 발행분보다 앞선 발행분을 뒤늦게 싣지도 않는다.

사용법:
  python scripts/gpt_brief.py sync [--days 14]     # 메일함에서 새 발행분 받기
  python scripts/gpt_brief.py list                 # 받아 둔 발행분 목록(자료 기준일·어느 메일에 실었는지)
"""
import datetime
import email
import email.header
import email.utils
import imaplib
import json
import os
import pathlib
import re
import sys
import unicodedata
import urllib.parse

from common import SETTINGS, vault

CONF = SETTINGS.get("gpt_brief") or {}
MODEL = str(CONF.get("model") or "GPT-6.2 Astra")          # 사용자가 알려 준 GPT 쪽 모델 이름(settings.yaml gpt_brief.model)
SUBJECT_KEY = "KIAT 산업기술"
RUN_RX = re.compile(r"\((\d{8}-[A-Za-z0-9][A-Za-z0-9\-]*)\)\s*$")
KEEP_EXT = (".hwpx", ".pdf", ".md")
MAX_BYTES = 20 * 1024 * 1024
WD = "월화수목금토일"
CIRCLED = "①②③④⑤⑥⑦⑧⑨"


def gdir() -> pathlib.Path:
    return vault() / "40_Reports" / "GPT브리프"


def log_path() -> pathlib.Path:
    return vault() / "99_Logs" / "gpt_brief_log.json"


def nfc(s) -> str:
    return unicodedata.normalize("NFC", str(s or ""))


def _dec(s) -> str:
    out = ""
    for part, enc in email.header.decode_header(s or ""):
        out += part.decode(enc or "utf-8", errors="replace") if isinstance(part, bytes) else part
    return nfc(out)


def _safe_name(name: str) -> str:
    name = nfc(name).replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*~\[\]]", "_", name).strip(" .")
    return name[:150]


def _sent_box(M):
    try:
        typ, boxes = M.list()
    except Exception:
        return None
    for b in boxes or []:
        line = b.decode("utf-8", errors="replace") if isinstance(b, bytes) else str(b)
        if "\\Sent" in line:
            m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"(\S+)\s*$", line)
            if m:
                return '"' + m.group(1) + '"'
    return None


def _body_text(msg) -> str:
    plain, htm = "", ""
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        try:
            text = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        if part.get_content_type() == "text/plain" and not plain:
            plain = text
        elif part.get_content_type() == "text/html" and not htm:
            htm = text
    if not plain and htm:
        plain = re.sub(r"<br\s*/?>|</p>|</div>", "\n", htm, flags=re.I)
        plain = re.sub(r"<[^>]+>", "", plain)
    return nfc(plain.replace("\r\n", "\n"))


def clean_body(text: str) -> str:
    """전달 머리말·인사말·서명·굵게 표시를 걷어낸 본문(문단 사이는 빈 줄 하나)."""
    m = re.search(r"-{5,}\s*Forwarded message\s*-{5,}\n(?:[^\n]*\n)*?\n", text)
    if m:
        text = text[m.end():]
    paras = [re.sub(r"\*\*(.+?)\*\*", r"\1", p.strip()) for p in re.split(r"\n\s*\n", text) if p.strip()]
    out = []
    for p in paras:
        one = " ".join(p.split())
        if re.fullmatch(r".{1,20}님께,?", one) or re.fullmatch(r"[^.]{2,30}편집(부|팀)?", one) or one.startswith(("--", "On ", "보낸 사람")):
            continue
        out.append(p)
    return "\n\n".join(out)


def sync(days: int | None = None, verbose: bool = True) -> list[str]:
    """메일함에서 GPT 발행분을 찾아 저장한다. 새로 저장한 run_id 목록을 돌려준다(실패해도 예외를 내지 않는다)."""
    if CONF.get("enabled") is False:
        return []
    addr, pw = os.environ.get("GMAIL_ADDRESS"), os.environ.get("GMAIL_APP_PASSWORD")
    if not (addr and pw):
        if verbose:
            print("[GPT브리프] .env 에 GMAIL_ADDRESS/GMAIL_APP_PASSWORD 가 없어 받아 오지 못함")
        return []
    days = int(days or CONF.get("since_days") or 14)
    since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    got = []
    try:
        M = imaplib.IMAP4_SSL("imap.gmail.com")
        M.login(addr, pw)
    except Exception as e:
        if verbose:
            print(f"[GPT브리프] 메일함 접속 실패: {type(e).__name__}")
        return []
    try:
        boxes = ["INBOX"]
        sb = _sent_box(M)
        if sb:
            boxes.append(sb)
        best = {}                                           # run_id → (첨부 수, 보낸 시각, 편지함, 번호, 제목)
        for box in boxes:
            try:
                typ, _ = M.select(box, readonly=True)       # 읽기 전용 — 읽음 표시를 바꾸지 않는다
                if typ != "OK":
                    continue
                typ, data = M.search(None, f'(SINCE {since} SUBJECT "KIAT")')
            except Exception:
                continue
            for num in (data[0].split() if data and data[0] else []):
                try:
                    typ, d = M.fetch(num, "(X-GM-LABELS BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE)] BODYSTRUCTURE)")
                except Exception:
                    continue
                raw = b" ".join(x if isinstance(x, bytes) else b" ".join(y for y in x if isinstance(y, bytes)) for x in d if x)
                head = email.message_from_bytes(next((x[1] for x in d if isinstance(x, tuple)), b""))
                subj = _dec(head.get("Subject", ""))
                frm = email.utils.parseaddr(head.get("From", ""))[1].lower()
                m = RUN_RX.search(subj)
                if SUBJECT_KEY not in subj or not m or frm != addr.lower() or b"\\Sent" not in raw:
                    continue                                # 이 계정이 실제로 보낸, run_id 가 붙은 발행 메일만
                try:
                    when = email.utils.parsedate_to_datetime(head.get("Date", ""))
                except Exception:
                    when = datetime.datetime.now(datetime.timezone.utc)
                natt = raw.lower().count(b'"attachment"')
                cur = best.get(m.group(1))
                if not cur or (natt, when) > (cur[0], cur[1]):
                    best[m.group(1)] = (natt, when, box, num, subj)
        for rid, (natt, when, box, num, subj) in sorted(best.items()):
            folder = gdir() / rid
            meta_f = folder / "meta.json"
            old = {}
            if meta_f.exists():
                try:
                    old = json.loads(meta_f.read_text(encoding="utf-8"))
                except Exception:
                    old = {}
            if old and int(old.get("attachments") or 0) >= natt:
                continue                                    # 이미 받았다(첨부가 더 많은 새 판이 오면 다시 받는다)
            try:
                M.select(box, readonly=True)
                typ, d = M.fetch(num, "(BODY.PEEK[])")
                msg = email.message_from_bytes(next(x[1] for x in d if isinstance(x, tuple)))
            except Exception as e:
                if verbose:
                    print(f"[GPT브리프] {rid} 내려받기 실패: {type(e).__name__}")
                continue
            folder.mkdir(parents=True, exist_ok=True)
            files = []
            for part in msg.walk():
                fn = part.get_filename()
                if not fn:
                    continue
                name = _safe_name(_dec(fn))
                if not name.lower().endswith(KEEP_EXT):
                    continue
                data_b = part.get_payload(decode=True) or b""
                if not data_b or len(data_b) > MAX_BYTES:
                    continue
                (folder / name).write_bytes(data_b)
                files.append(name)
            body = clean_body(_body_text(msg))
            local = when.astimezone() if when.tzinfo else when
            meta = {"run_id": rid, "subject": re.sub(r"^(?:Fwd|Fw|전달)\s*:\s*", "", subj, flags=re.I), "sent": local.isoformat(timespec="seconds"),
                    "date": f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}", "files": files, "attachments": natt, "body": body, "model": MODEL}
            meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
            got.append(rid)
            if verbose:
                print(f"[GPT브리프] 받음: {rid} — 첨부 {len(files)}개 ({', '.join(pathlib.PurePosixPath(f).suffix for f in files)})")
    finally:
        try:
            M.logout()
        except Exception:
            pass
    if verbose and not got:
        print(f"[GPT브리프] 새 발행분 없음(최근 {days}일)")
    return got


# ───────────────────────── 읽기 ─────────────────────────
def issues() -> list[dict]:
    """받아 둔 발행분(최근 것부터). 각 항목에 dir(폴더 경로)이 붙는다."""
    out = []
    d = gdir()
    if not d.is_dir():
        return out
    for f in d.glob("*/meta.json"):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        m["dir"] = f.parent
        mm = re.search(r"^작성 모델\s*:\s*(.+)$", m.get("body", ""), re.M)      # 메일 본문에 '작성 모델: …' 줄이 있으면 그 이름(실제 사용 모델)
        m["model"] = mm.group(1).strip()[:40] if mm else (m.get("model") or MODEL)
        out.append(m)
    out.sort(key=lambda m: (m.get("date", ""), m.get("sent", "")), reverse=True)
    return out


def label_of(meta: dict) -> str:
    """'11월 20일(금) 당일 수집분' — 제목의 대괄호 뒤·세로줄 앞 부분. 없으면 날짜로 만든다."""
    m = re.search(r"\]\s*(.+?)\s*(?:\||\(\d{8}-)", meta.get("subject", ""))
    if m and m.group(1).strip():
        return m.group(1).strip()
    try:
        d = datetime.date.fromisoformat(meta["date"])
        return f"{d.month}월 {d.day}일({WD[d.weekday()]})"
    except Exception:
        return meta.get("run_id", "")


def file_of(meta: dict, kind: str):
    """kind: hwpx | pdf | list(선정목록 md) | brief(정책브리프 원고 md) | watch(동향워치 원고 md) → 경로 또는 None"""
    for name in meta.get("files", []):
        low = name.lower()
        hit = ((kind == "hwpx" and low.endswith(".hwpx")) or (kind == "pdf" and low.endswith(".pdf"))
               or (kind == "list" and low.endswith(".md") and "선정목록" in name)
               or (kind == "brief" and low.endswith(".md") and "정책브리프" in name and "선정목록" not in name)
               or (kind == "watch" and low.endswith(".md") and "동향워치" in name and "정책브리프" not in name and "선정목록" not in name))
        if hit and (meta["dir"] / name).is_file():
            return meta["dir"] / name
    return None


def _strip_md(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    return re.sub(r"\*([^*\n]{1,40})\*", r"\1", s).strip()


def parts(meta: dict) -> dict:
    """메일 본문을 조각으로: intro(첫 문단) · digest(오늘의 종합 줄들) · brief(정책브리프 줄) · watch(동향워치 줄) · attach(첨부 줄) · status(수집처 줄).
    본문에 '오늘의 종합'이 없으면 선정목록의 '일간 브리핑' 절에서 가져온다."""
    r = {"intro": "", "digest": [], "brief": "", "watch": "", "attach": "", "status": ""}
    for p in re.split(r"\n\s*\n", meta.get("body", "")):
        one = " ".join(p.split())
        if not one:
            continue
        if one.startswith("오늘의 종합"):
            lines = [re.sub(r"^[-·∙•]\s*", "", ln.strip()) for ln in p.splitlines()[0:] if ln.strip()]
            lines[0] = re.sub(r"^오늘의 종합\s*:?\s*", "", lines[0])
            r["digest"] = [ln for ln in lines if ln]
        elif one.startswith("정책브리프"):
            r["brief"] = re.sub(r"^정책브리프\s*:\s*", "", one)
        elif one.startswith("동향워치"):
            r["watch"] = re.sub(r"^동향워치\s*:\s*", "", one)
        elif one.startswith("첨부는"):
            r["attach"] = one
        elif one.startswith("수집처"):
            r["status"] = one
        elif one.startswith("작성 모델"):
            continue
        elif not r["intro"] and not r["brief"]:
            r["intro"] = one
    if not r["digest"]:
        lf = file_of(meta, "list")
        if lf:
            m = re.search(r"^## 일간 브리핑\s*\n(.*?)(?=^## |\Z)", lf.read_text(encoding="utf-8"), re.S | re.M)
            if m:
                for ln in m.group(1).splitlines():
                    if ln.strip().startswith("- "):
                        t = re.sub(r"(?:\s*·?\s*\[[A-Z]\d\d\]\(#[^)]*\))+\s*$", "", ln.strip()[2:])
                        r["digest"].append(_strip_md(t))
                r["digest"] = r["digest"][:4]
    return r


def titles(meta: dict) -> tuple[str, list[str]]:
    """(정책브리프 제목, [동향워치 제목…]) — 메일 본문의 줄에서."""
    p = parts(meta)
    bt = re.split(r"\.\s", p["brief"], maxsplit=1)[0].rstrip(".") if p["brief"] else ""
    wt = [t.strip() for t in re.split("[" + CIRCLED + "]", p["watch"]) if t.strip()]
    return bt, wt


def adopted(meta: dict) -> list[dict]:
    """선정목록 md 의 '이번 호 채택' 표와 '상세 판독 노트'에서 채택 자료를 읽는다(원고 md 가 없는 발행분의 사이트 표시용).
    [{id, kind(brief|watch), title, gist, url, orig, org, summary}]"""
    lf = file_of(meta, "list")
    if not lf:
        return []
    text = lf.read_text(encoding="utf-8")
    out = []
    sec = re.search(r"^## 이번 호 채택\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    for ln in (sec.group(1).splitlines() if sec else []):
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 5 or not re.fullmatch(r"[BW]\d\d", cells[0]):
            continue
        url = re.search(r"\((https?://[^)\s]+)\)", cells[4])
        out.append({"id": cells[0], "kind": "brief" if cells[0].startswith("B") else "watch", "title": _strip_md(cells[1]), "gist": _strip_md(cells[2]),
                    "url": url.group(1) if url else "", "orig": "", "org": "", "summary": ""})
    for it in out:
        m = re.search(rf"^### {it['id']}\s*\n(.*?)(?=^###+ |\Z)", text, re.S | re.M)
        if not m:
            continue
        lines = [x.rstrip() for x in m.group(1).splitlines()]
        for i, x in enumerate(lines):
            if x.startswith("원제:"):
                it["orig"] = x[3:].strip()
                if i + 1 < len(lines):
                    it["org"] = _strip_md(lines[i + 1])
                break
        for para in re.split(r"\n\s*\n", m.group(1)):
            one = " ".join(para.split())
            if one and not one.startswith(("**", "[", "원제", "#", "|")) and "원제:" not in para and len(one) > 60:
                it["summary"] = _strip_md(one)
                break
    return out


# ───────────────────────── GPT 가 실은 주제 — Claude 쪽 선정에서 뺀다 ─────────────────────────
# 2026-12-03 사용자 지시: "gpt에서 만든것들이 … 올텐데 너는 걔가 선정한 주제들은 빼고 주제를 선정해 보고서를 작성하게끔 바꿔"
# GPT 호가 실제로 실은 자료(선정목록 md 의 '이번 호 채택' 표 — 정책브리프 1 + 동향워치 n)를 읽어, Claude 쪽 후보 도구
# (kiat_source_tool.py candidates · kiat_domestic.py candidates)가 ① 같은 문서는 후보에서 빼고 ② GPT 가 실은 주제를 목록으로
# 보여 주게 한다. 같은 사안을 다룬 '다른 자료'를 고르지 않는 판단은 선정하는 쪽의 몫이다(규칙 문서 §2.2·§9.2).
# GPT 선정목록에 후보·보조자료로만 오른(채택되지 않은) 항목은 여기에 들지 않는다.
SAME_DOC_DAYS = 45      # 이 기간에 발행된 GPT 호가 실은 자료와 '같은 문서'는 후보에서 뺀다
TOPIC_DAYS = 10         # 이 기간의 호가 실은 주제는 목록으로 보여 준다(일간 후보 풀이 R-2~R-8 이라 그보다 조금 길게)
_SLD = {"go", "co", "or", "ac", "ne", "re", "gov", "com", "org", "edu", "net"}
_TAIL = {"pdf", "html", "htm", "en", "ko", "kr", "ja", "jp", "zh", "cn", "fr", "de", "download", "view", "full", "text", "index"}


def canon_url(u: str) -> str:
    """같은 문서인지 견주는 주소: http/https·www/wap/m·끝 빗금·# 뒤·추적 매개변수(utm_* 등)를 떼고 소문자로.
    물음표 뒤의 문서 번호는 남긴다 — 다 떼면 `…/view.do?num=123` 꼴 누리집에서 서로 다른 문서가 같은 주소가 된다."""
    u = (u or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u if "://" in u else "http://" + u)
        host = re.sub(r"^(?:www|wap|m)\.", "", p.netloc.lower())
        q = sorted((k.lower(), v.lower()) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                   if not re.match(r"(?i)(?:utm_|fbclid$|gclid$|mc_[ce]id$)", k))
        path = urllib.parse.unquote(p.path).rstrip("/").lower()
    except ValueError:
        return ""
    return host + path + ("?" + "&".join(f"{k}={v}" for k, v in q) if q else "")


def doc_key(u: str) -> str:
    """같은 누리집의 같은 문서 번호(예: miit.gov.cn#art_d2059f…, jetro.go.jp#703891f0be35f58e, europa.eu#st-16174-2026-init).
    물음표 뒤에 값이 없는 주소에서만, 끝 마디(pdf·en 같은 꼬리 마디는 건너뜀)가 8자 이상이고 숫자가 4개 이상이며 날짜뿐이 아닐 때만 만든다
    — 'chapter-1'·'2026-11-20' 같은 마디로 서로 다른 문서를 묶지 않게."""
    c = canon_url(u)
    if not c or "?" in c or "/" not in c:
        return ""
    host, _, path = c.partition("/")
    segs = [s for s in path.split("/") if s]
    while len(segs) > 1 and re.sub(r"\.(?:html?|pdf)$", "", segs[-1]) in _TAIL:
        segs.pop()
    if not segs:
        return ""
    seg = re.sub(r"\.(?:html?|pdf|aspx?|php|jsp|do)$", "", segs[-1])
    digits = re.sub(r"\D", "", seg)
    if len(seg) < 8 or len(digits) < 4:
        return ""
    if not re.search(r"[^\d\W_]", seg) and len(digits) < 12:          # 글자 없이 숫자·기호뿐이고 짧으면 날짜일 수 있다
        return ""
    parts = host.split(":")[0].split(".")
    site = ".".join(parts[-3:]) if (len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _SLD) else ".".join(parts[-2:])
    return site + "#" + seg


def _tkey(s: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s or "").lower())


def _tmin(k: str) -> int:
    """제목 일치로 볼 최소 길이: 한글·한자·가나가 절반 이상이면 10자, 로마자 위주면 18자('annual report' 같은 흔한 제목을 막는다)"""
    return 10 if sum(1 for ch in k if ch > "⹿") * 2 >= len(k) else 18


def _near(d1: str, d2: str, days: int = 60) -> bool:
    try:
        return abs((datetime.date.fromisoformat((d1 or "")[:10]) - datetime.date.fromisoformat((d2 or "")[:10])).days) <= days
    except Exception:
        return True


def adopted_recent(days: int = SAME_DOC_DAYS, ref=None) -> list[dict]:
    """ref(기본 오늘) 앞 days 일 안에 발행된 GPT 호들이 실제로 실은 자료 — 최근 호부터.
    [{run_id, date, id, kind(brief|watch), title, gist, url, orig, org}] 선정목록 md 의 '이번 호 채택' 표에서 읽고,
    그 표를 못 읽은 호는 메일 본문의 제목만 싣는다(주소·원제가 없어 목록으로 보여 주는 데만 쓰인다)."""
    ref = ref or datetime.date.today()
    lo = (ref - datetime.timedelta(days=days)).isoformat()
    out = []
    for g in issues():
        if g.get("date", "") < lo:
            continue
        try:
            got = adopted(g)
        except Exception:
            got = []
        if not got:
            try:
                bt, wt = titles(g)
            except Exception:
                bt, wt = "", []
            got = ([{"id": "B01", "kind": "brief", "title": bt}] if bt else []) + \
                  [{"id": f"W{i:02d}", "kind": "watch", "title": t} for i, t in enumerate(wt, 1)]
        for it in got:
            out.append({"run_id": g.get("run_id", ""), "date": g.get("date", ""), "id": it.get("id", ""), "kind": it.get("kind", ""),
                        "title": it.get("title", ""), "gist": it.get("gist", ""), "url": it.get("url", ""), "orig": it.get("orig", ""),
                        "org": (it.get("org") or "").split(" | ")[0].strip()})
    return out


def match_adopted(url: str, title: str, date: str = "", items=None):
    """노트(원문 주소·제목·발행일)가 GPT 가 실은 자료와 같은 문서면 (그 항목, 까닭)을, 아니면 None 을 돌려준다.
    까닭: '주소 일치' | '같은 문서 번호' | '원제 일치'. 원제 일치는 발행일과 GPT 호 날짜가 60일 넘게 벌어지면 보지 않는다(이름이 같은 정례 문서)."""
    items = adopted_recent() if items is None else items
    cu, dk = canon_url(url), doc_key(url)
    for it in items:
        if not it.get("url"):
            continue
        if cu and cu == canon_url(it["url"]):
            return it, "주소 일치"
        if dk and dk == doc_key(it["url"]):
            return it, "같은 문서 번호"
    tk = _tkey(title)
    tail = re.search(r"\(([^()]{8,})\)\s*$", title or "")              # '한글 번역 (원제)' 의 원제 부분
    tk2 = _tkey(tail.group(1)) if tail else ""
    for it in items:
        ok = _tkey(it.get("orig", ""))
        if not ok or len(ok) < _tmin(ok) or not _near(date, it.get("date", "")):
            continue
        if ok in tk or (len(tk2) >= _tmin(tk2) and tk2 in ok) or (len(tk) >= _tmin(tk) and tk in ok):
            return it, "원제 일치"
    return None


def adopted_line(it: dict) -> str:
    """'GPT 11-20 호 동향워치 「제목」' — 후보 도구의 출력과 선정목록에 쓰는 이름"""
    kind = {"brief": "정책브리프", "watch": "동향워치"}.get(it.get("kind"), "")
    return f"GPT {(it.get('date') or '')[5:]} 호 {kind} 「{it.get('title', '')}」".replace("  ", " ")


def overlap_path() -> pathlib.Path:
    return vault() / "99_Logs" / "gpt_overlap_log.json"


def save_overlap(kind: str, key: str, rows: list):
    """후보 도구가 'GPT 가 실은 자료와 같은 문서'라 후보에서 뺀 것을 남긴다(kind: daily | domestic, key: R 날짜 또는 기간 열쇠).
    rows = [{note, title, gpt(run_id/ID), label, how}] — 선정목록 md 가 읽는다. 실패해도 조용히 넘어간다(후보 나열이 먼저다)."""
    try:
        f = overlap_path()
        log = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        part = log.setdefault(kind, {})
        part[key] = rows
        for old in sorted(part)[:-60]:                                  # 종류별로 최근 60개만 둔다
            part.pop(old, None)
        f.write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    except Exception:
        pass


def overlap_lines(kind: str, key: str) -> list[str]:
    """선정목록에 실을 줄: '「노트 제목」 — GPT 11-20 호 동향워치 「…」와 같은 문서(주소 일치)'"""
    try:
        rows = (json.loads(overlap_path().read_text(encoding="utf-8")).get(kind) or {}).get(key) or []
    except Exception:
        return []
    return [f"「{r.get('title') or r.get('note', '')}」 — {r.get('label', 'GPT 발행분')}와 같은 문서({r.get('how', '')})" for r in rows if isinstance(r, dict)]


# ───────────────────────── 메일에 실은 이력 ─────────────────────────
def load_log() -> dict:
    f = log_path()
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        return {}


def data_day(meta: dict):
    """발행분이 다룬 자료의 날짜(자료 기준일) — 제목의 'M월 D일(요일)'(GPT 프롬프트 §8: 그날 자료를 중심으로 쓴 호).
    해는 발행일(run_id 앞 8자리)의 해로 보고, 그러면 발행일보다 뒤가 되는 경우(1월 초에 낸 12월 자료)는 전해로 본다.
    제목에서 못 읽거나 발행일과 열흘 넘게 벌어지면 발행일 하루 전(정기 발행분은 전날 자료를 다룬다). 발행일도 모르면 None."""
    try:
        run = datetime.date.fromisoformat(str(meta.get("date", ""))[:10])
    except ValueError:
        return None
    m = re.search(r"\]\s*(.+?)\s*(?:\||\(\d{8}-)", meta.get("subject", ""))
    md = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", m.group(1)) if m else None
    if md:
        for y in (run.year, run.year - 1):
            try:
                d = datetime.date(y, int(md.group(1)), int(md.group(2)))
            except ValueError:
                break
            if d <= run + datetime.timedelta(days=1) and (run - d).days <= 10:
                return d
    return run - datetime.timedelta(days=1)


def brief_day(key: str):
    """브리핑 md 경로('…/26_12_02 데일리브리핑.md')의 날짜. 데일리브리핑 이름이 아니면 None."""
    m = re.search(r"(\d\d)_(\d\d)_(\d\d) 데일리브리핑", str(key))
    try:
        return datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    except ValueError:
        return None


def _order(meta: dict):
    return (meta.get("date", ""), meta.get("sent", ""))          # issues() 의 순서와 같다(발행일 → 보낸 때)


def fits(meta: dict, bday) -> bool:
    """이 발행분을 그 날짜의 브리핑 메일에 실어도 되는가 — 발행분의 자료 기준일이 브리핑 날짜보다 뒤면 안 된다
    (뒤 날짜의 발행분은 그 날짜의 브리핑 메일이 싣는다). 날짜를 알 수 없으면 막지 않는다."""
    d = data_day(meta)
    return bday is None or d is None or d <= bday


def issue_for_mail(key: str, pick: str | None = None):
    """이 메일(key = 브리핑 md 의 볼트 경로)에 실을 GPT 발행분과 상태 — (발행분, 'same' | 'new' | 'none').
      same: 이 메일에 이미 실었던 발행분(재발송)
      new : 아직 어느 메일에도 싣지 않은 발행분 중 최신 1건. 단
            ① 자료 기준일이 이 브리핑 날짜보다 뒤인 것은 싣지 않는다 — 밀린 메일(지난 브리핑)이 그날 새로 온 발행분을 가져가지 않게
               (2026-12-03: 03:39 의 밀린 26_12_01 메일이 12월 2일 발행분을 가져가 03:51 의 26_12_02 메일은 '없습니다'로 나갔다)
            ② 이미 실은 발행분보다 앞선 것은 뒤늦게 싣지 않는다(늦게 와서 밀린 호가 며칠 뒤 '새 발행분'으로 나가지 않게)
      none: 새로 실을 것이 없다 — 발행분은 이 브리핑 날짜까지의 것 중 가장 최근에 실은 것(없으면 None)
    pick(run_id)을 주면 위 규칙과 관계없이 그 발행분을 돌려준다 — 다시 보낼 때 짝을 바로잡는 용도(send_brief_mail.py --gpt=…)."""
    log = load_log().get("mailed", {})
    allv = issues()
    if pick:
        for m in allv:
            if m["run_id"] == pick:
                return m, ("same" if log.get(pick) == key else "new")
        raise KeyError(f"받아 둔 GPT 발행분에 {pick} 이 없다")
    for m in allv:
        if log.get(m["run_id"]) == key:
            return m, "same"
    bday = brief_day(key)
    ok = [m for m in allv if fits(m, bday)]
    last = max((_order(m) for m in allv if m["run_id"] in log), default=("", ""))
    for m in ok:
        if m["run_id"] not in log and _order(m) > last:
            return m, "new"
    for m in ok:
        if m["run_id"] in log:
            return m, "none"
    return None, "none"


def later_issues(key: str) -> list[dict]:
    """이 브리핑 날짜보다 뒤의 자료를 다룬, 아직 어느 메일에도 싣지 않은 발행분(최근 것부터) — 이 메일에는 싣지 않는다.
    메일의 한 줄과 실행 기록에 그 사실을 적는 데 쓴다."""
    log = load_log().get("mailed", {})
    bday = brief_day(key)
    return [m for m in issues() if m["run_id"] not in log and not fits(m, bday)]


def mark_mailed(run_id: str, key: str):
    f = log_path()
    log = load_log()
    log.setdefault("mailed", {})[run_id] = key
    f.write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "sync":
        days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else None
        sync(days)
    mailed = load_log().get("mailed", {})
    allv = issues()
    last = max((_order(x) for x in allv if x["run_id"] in mailed), default=("", ""))
    for m in allv:
        bt, wt = titles(m)
        where = mailed.get(m["run_id"]) or ("싣지 않음(더 뒤의 발행분을 먼저 실었다)" if _order(m) < last else "아직")
        print(f"{m['run_id']} | {label_of(m)} | 자료 기준일 {data_day(m)} | 보낸 때 {m.get('sent', '')[:16]} | 첨부 {', '.join(m.get('files', []))[:90]}")
        print(f"   정책브리프: {bt} / 동향워치: {' · '.join(wt)} / 메일 수록: {where}")


if __name__ == "__main__":
    main()
