"""
build_watch_xlsx.py - 데일리브리핑 수록 문서를 KIAT 'Policy Brief 산업기술 동향워치 목록' 엑셀 양식으로 변환
(openpyxl, LLM 토큰 0 — 2026-11-03 사용자 지시 "엑셀 양식을 토대로 메일 브리핑을 md 와 엑셀 두 가지로")

- 입력: 데일리브리핑 md(수록 문서 위키링크) → 각 노트의 frontmatter·본문에서 17개 열을 규칙으로 도출
- 출력: 40_Reports/데일리브리핑/첨부/{브리핑 stem}/{브리핑 stem} 선정목록.xlsx
  (send_brief_mail.py 가 발송 직전에 호출해 md 와 함께 첨부한다)
- 열(KIAT 양식 그대로): NO. / 선정여부 / 브리프 후보 / 유형분류 / 언어 / 관련 분야 / 키워드(태그) / 문서유형 /
  대상 국가 / 한글 제목 / 원제목(원문) / 내용 / 발행기관 / 발간일 / 분량 / URL 1 / URL 2
  '선정여부'·'브리프 후보'는 사용자가 채우는 빈 칸. '관련 분야'는 settings.yaml `kiat_fields`(산업→KIAT 분야) 매핑.
  '내용'은 한줄요약(○) + 핵심내용의 개조식 줄(□→○, ㅇ→-, -→·, *→*)을 **셀 안 줄바꿈**으로 잇는다
  (2026-11-18 사용자 지시: '<br>' 같은 표시가 보이지 않게 — HTML 태그·굵게·링크 표시는 clean_text 가 지운다).

★ 2026-11-18 부터 메일에는 엑셀 대신 md 선정목록(build_watch_md.py)이 첨부된다. 이 스크립트는 엑셀이 필요할 때
  손으로 돌리는 용도로만 남긴다(메일 첨부 안 함). 노트 해석·분류 함수는 build_watch_md.py 가 여기서 가져다 쓴다.

사용법:
  python scripts/build_watch_xlsx.py                      # 지금 완성 중인 브리핑(06시 이전=전날)
  python scripts/build_watch_xlsx.py 2026-11-03           # 특정 날짜 브리핑
  python scripts/build_watch_xlsx.py <브리핑 md 경로>
"""
import sys, re, datetime, pathlib, unicodedata, html
from common import vault, SETTINGS
from build_daily_brief import brief_path, members_of, target_day

NOTES = vault() / "20_Notes"
HEAD = ["NO.", "선정여부", "브리프 후보", "유형분류", "언어", "관련 분야", "키워드(태그)", "문서유형", "대상 국가",
        "한글 제목", "원제목(원문)", "내용", "발행기관", "발간일", "분량", "URL 1", "URL 2"]
WIDTHS = {"A": 4.4, "B": 8, "C": 8.5, "D": 10, "E": 8, "F": 13.2, "G": 11.4, "H": 12, "I": 10,
          "J": 39.2, "K": 30, "L": 90.4, "M": 12.8, "N": 13.2, "O": 5.2, "P": 18.9, "Q": 12}

# 유형·문서유형 판정용: 제목에 정책 수단·법령·전략 용어가 있으면 '정책동향'/'정책/전략'
POLICY_RX = re.compile(
    r"법안|법률|법제|규제|전략|계획|정책|행정명령|지침|가이드라인|제도|규획|시행령|고시|규정|협정|관세|조치|지원책|보조금|"
    r"\bAct\b|Executive Order|Strategy|Strategic Plan|Action Plan|Regulation|Directive|Policy|Policies|\bBill\b|Guidance|"
    r"Framework|Tariff|規制|戦略|計画|政策|法案|法律|指針|规划|实施方案|管理办法|指导意见|行动计划|通知|政策", re.I)
GOV_SRC_RX = re.compile(r"White House|산업통상부|METI|MIIT|EU 집행위|유럽의회|DSIT|DOE|NSF|UKRI|에너지부|CRS|의회조사국|WTO|"
                        r"국회|NABO|정부|부처|기획부|과학기술정보통신부|중소벤처기업부|특허청|산업부|"
                        r"\bNIST\b|NEDO|총무성|디지털청|기업총국|프랑스 경제부|디지털부|정책법규|경제정보화위|발전개혁위|시장감독총국|"
                        r"인터넷정보판공실|국가에너지국|경제개발부|WIPO|영국 의회|JRC|전략계획고등|독일 의회|NSTC|NITI Aayog|중국 과학기술부", re.I)
_JP_NEW = r"다이와총연|하마긴|SOMPO|미쓰비시종합|미쓰이물산|마루베니|닛세이|KDDI|경단련|NEDO|총무성|디지털청"          # 2026-12-16 더한 곳
JP_SRC_RX = re.compile(r"METI|JETRO|IPA|JRI|NRI|CRIEPI|JSIM|일본|経済産業省|" + _JP_NEW, re.I)
# 대상 국가: 제목 언급(앞의 것 우선) → 없으면 출처 기관의 나라
COUNTRY_RX = [
    ("미국", r"미국|美国|米国|\bU\.?S\.?\b|United States|America|White House|Trump|Congress|CHIPS Act|Washington"),
    ("중국", r"중국|中国|中國|China|Chinese|Beijing"),
    ("일본", r"일본|日本|Japan|経済産業省"),
    ("EU", r"\bEU\b|유럽연합|유럽|Europe|European|欧州|EU集"),
    ("영국", r"영국|\bUK\b|United Kingdom|Britain|British|英国"),
    ("독일", r"독일|Germany|German|ドイツ"), ("프랑스", r"프랑스|France|French"),
    ("대만", r"대만|Taiwan|台湾|台灣"), ("인도네시아", r"인도네시아|Indonesia"), ("인도", r"인도(?!네시아)|\bIndia\b|インド"),
    ("베트남", r"베트남|Vietnam"), ("ASEAN", r"ASEAN|아세안"), ("호주", r"호주|Australia"), ("캐나다", r"캐나다|Canada"),
    ("중동", r"중동|Middle East|MENA|사우디|UAE"), ("한국", r"한국|우리나라|국내|Korea"),
]
SRC_COUNTRY = [
    # 2026-12-16 더한 수집처는 이름으로 나라를 안다(나라 고르기 규칙이 이 값을 쓴다)
    (r"\bNIST\b|\bETO\b|반도체산업협회|데이터혁신센터", "미국"), (_JP_NEW, "일본"), (r"프랑스 (?:기업총국|경제부|전략계획)", "프랑스"), (r"독일 (?:연방|의회)", "독일"), (r"NSTC", "대만"), (r"NITI Aayog", "인도"),
    (r"상하이시|베이징시|광둥성|중국 (?:국가|시장감독|인터넷정보|과학기술부)", "중국"), (r"캐나다 혁신", "캐나다"), (r"WIPO", "국제"),
    (r"White House|DOE|에너지부|CRS|NSF|CSIS|CSET|ITIF|RAND|Brookings|McKinsey|Kearney|PIIE|Hudson|AEI|Carnegie", "미국"), (r"Fraunhofer", "독일"),
    (r"METI|JETRO|IPA|JRI|NRI|CRIEPI|JSIM|일본|経済産業省", "일본"), (r"MIIT|공업정보화부|CAICT", "중국"),
    (r"EU|유럽|Bruegel|CEPS|ECIPE", "EU"), (r"DSIT|DBT|UKRI|영국", "영국"), (r"WTO|OECD|WEF|IEA|IRENA|국제", "국제"),
    (r"KIET|KIEP|KDI|NABO|국회|BOK|한국은행|산업통상부|kiep|nabo|한국|STEPI|KISTEP|KISDI|KITA|KOTRA", "한국"),
]
GAEJO_MAP = {"□": "○", "■": "○", "ㅇ": "-", "○": "○", "-": "·", "*": "*", "·": "·", "•": "·", "※": "※"}


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def parse_note(p: pathlib.Path) -> dict | None:
    t = p.read_text(encoding="utf-8")
    m = re.search(r"^---\n(.*?)\n---", t, re.S)
    if not m:
        return None
    fm, body = m.group(1), t[m.end():]

    def g(key):
        mm = re.search(rf'^{key}:\s*"?(.*?)"?\s*$', fm, re.M)
        return (mm.group(1).strip().replace('\\"', '"') if mm else "")

    inds = re.findall(r"^\s+- (.+)$", (re.search(r"industries:\n((?:\s+- .*\n)+)", fm + "\n") or [None, ""])[1], re.M)
    try:
        pages = int(g("pages") or 0)
    except ValueError:
        pages = 0
    return {"title": g("title"), "date": g("date"), "source": g("source"), "url": g("source_url").split("#att:")[0],
            "series": g("series"), "industry": inds[0].strip() if inds else "", "pages": pages, "body": body,
            "status": g("status"), "file": g("file"), "added": g("added"), "stem": nfc(p.stem)}


def split_title(title: str) -> tuple[str, str]:
    """'한글 번역 (원제)' → (한글, 원제). 괄호가 없거나 괄호 안이 한글이면 둘 다 제목."""
    m = re.match(r"^(.*?)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*$", title)
    if m and not re.search(r"[가-힣]", m.group(2)) and re.search(r"[A-Za-z぀-ヿ一-鿿]", m.group(2)):
        return m.group(1).strip(), m.group(2).strip()
    return title, title


def lang_of(orig: str, source: str) -> str:
    if re.search(r"[぀-ヿ]", orig) or (JP_SRC_RX.search(source) and re.search(r"[一-鿿]", orig)):
        return "일어"
    if re.search(r"[가-힣]", orig):
        return "한국어"
    if re.search(r"[一-鿿]", orig):
        return "중국어"
    return "영어"


def country_of(title: str, source: str, series: str) -> str:
    for name, rx in COUNTRY_RX:
        if re.search(rx, title):
            return name
    hay = f"{series} {source}"
    for rx, name in SRC_COUNTRY:
        if re.search(rx, hay, re.I):
            return name
    return ""


def publisher_of(n: dict) -> str:
    s = n["series"].strip()
    if s:
        return s
    src = re.sub(r"^email:\s*", "", n["source"]).strip()
    src = re.sub(r"\s*<[^>]*>", "", src).strip().strip('"')
    if src.startswith("KDI정책정보"):
        return "KDI 경제정보센터"
    return src or "-"


def keywords_of(body: str) -> str:
    m = re.search(r"## 키워드\n+([^\n]+)", body)
    if not m:
        return ""
    kws = [k.strip(" -·*") for k in re.split(r"[,、，/]", m.group(1)) if k.strip(" -·*")]
    return ", ".join(kws[:4])


def clean_text(s: str) -> str:
    """표·메일에 그대로 실을 평문으로: HTML 태그(<br> 등)·엔티티, 굵게 표시, 위키링크·md 링크, 백틱을 지운다"""
    s = re.sub(r"<\s*br\s*/?\s*>", " ", s or "", flags=re.I)
    s = re.sub(r"</?(?:p|div|span|b|i|u|em|strong|sup|sub|font|a|li|ul|ol|table|thead|tbody|tr|td|th|h\d|hr|img)\b[^>]*>", "", s, flags=re.I)
    s = html.unescape(s)
    s = re.sub(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", lambda x: x.group(2) or x.group(1), s)   # 위키링크 → 표시 글
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)                                         # md 링크·이미지 → 글
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)                                                 # 굵게
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = s.replace("`", "")
    return re.sub(r"[ \t ]+", " ", s).strip()


def one_line(body: str) -> str:
    """한줄요약(정밀요약) 또는 대략 요약 첫 줄"""
    m = re.search(r"## 한줄요약\n+([^\n]+)", body)
    if m:
        return clean_text(m.group(1))
    m = re.search(r"## 대략 요약[^\n]*\n- ([^\n]+)", body)
    return clean_text(m.group(1))[:200] if m else ""


def content_lines(body: str, max_lines: int = 10) -> list[tuple[int, str]]:
    """핵심내용의 줄을 (단계 0~3, 평문) 목록으로. 개조식(□/ㅇ/-/*)은 기호로, 옛 불릿형은 들여쓰기로 단계를 정한다.
    정밀요약 전(대략 요약만 있는) 노트는 대략 요약 불릿을 단계 0 으로 돌려준다(첫 줄은 one_line 이 쓰므로 제외)."""
    out = []
    core = re.search(r"## 핵심내용\n(.*?)(?=\n## |\n---|\Z)", body, re.S)
    if core:
        gaejo = bool(re.search(r"^\s*[□■]", core.group(1), re.M))
        for ln in core.group(1).splitlines():
            if not ln.strip() or re.match(r"^\s*\|?\s*:?-{3,}", ln):          # 빈 줄·표 구분선
                continue
            mm = re.match(r"^(\s*)([□■ㅇ○\-\*·•※])\s*(.+)$", ln)
            if mm:
                ind, mark, txt = len(mm.group(1)), mm.group(2), mm.group(3)
                if gaejo:
                    lv = {"□": 0, "■": 0, "ㅇ": 1, "○": 1, "-": 2, "·": 2, "•": 2, "*": 3, "※": 3}.get(mark, 1)
                else:
                    lv = min(3, ind // 2)
            else:
                lv, txt = 1, ln.strip().strip("|").replace("|", " · ")        # 표 행 등
            txt = clean_text(txt)
            if txt:
                out.append((lv, txt))
    else:
        m = re.search(r"## 대략 요약[^\n]*\n((?:- [^\n]+\n?)+)", body)
        if m:
            out = [(0, clean_text(x[2:])) for x in m.group(1).splitlines()[1:] if x.startswith("- ")]
    return out[:max_lines]


def content_of(body: str, max_lines: int = 10) -> str:
    """엑셀 '내용' 칸: 한줄요약 + 핵심내용 줄을 셀 안 줄바꿈으로(표시 문자 '<br>' 없음)"""
    one = one_line(body)
    sym = {0: "○", 1: "-", 2: "·", 3: "*"}
    return "\n".join(([f"○ {one}"] if one else []) + [f"{sym[lv]} {t}" for lv, t in content_lines(body, max_lines)])


def fields_of(n: dict) -> dict:
    """노트 → KIAT 목록의 분류 값(규칙 기반). md·xlsx 공용"""
    ko, orig = split_title(n["title"])
    policy = bool(POLICY_RX.search(n["title"]))
    gov = bool(GOV_SRC_RX.search(f"{n['series']} {n['source']}"))
    fields = SETTINGS.get("kiat_fields") or {}
    return {"ko": ko, "orig": orig, "kind": "정책동향" if (policy or gov) else "산업동향",
            "doc": "정책/전략" if policy else ("보고서" if n["pages"] >= 8 else "산업동향"),
            "lang": lang_of(orig, n["source"]), "field": fields.get(n["industry"], n["industry"]),
            "kw": keywords_of(n["body"]), "country": country_of(n["title"], n["source"], n["series"]),
            "pub": publisher_of(n), "date": n["date"][:10], "vol": f"{n['pages']}p." if n["pages"] > 0 else "web", "url": n["url"]}


def row_of(no: int, n: dict) -> list:
    f = fields_of(n)
    try:
        d = datetime.date.fromisoformat(f["date"])
    except Exception:
        d = n["date"]
    return [no, "", "", f["kind"], f["lang"], f["field"], f["kw"], f["doc"], f["country"], f["ko"], f["orig"],
            content_of(n["body"]), f["pub"], d, f["vol"], f["url"], ""]


def build(brief: pathlib.Path, out: pathlib.Path | None = None) -> pathlib.Path | None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    stems = members_of(brief)
    if not stems:
        print(f"[선정목록] 수록 문서 없음: {brief.name}")
        return None
    order = [nfc(s) for s in re.findall(r"\[\[([^\]|#]+)", brief.read_text(encoding="utf-8").split("## 수집 문서", 1)[-1])]
    notes = []
    for stem in dict.fromkeys(order):
        p = NOTES / f"{stem.strip()}.md"
        if p.exists():
            n = parse_note(p)
            if n:
                notes.append(n)
    if not notes:
        print(f"[선정목록] 노트 파일을 찾지 못함: {brief.name}")
        return None
    day = (re.search(r"created:\s*(\d{4}-\d{2}-\d{2})", brief.read_text(encoding="utf-8")) or [None, ""])[1]
    try:
        dd = datetime.date.fromisoformat(day)
        label = f"{dd.month}월 {dd.day}일"
    except Exception:
        label = day or brief.stem

    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws["A1"] = f"KIAT Policy Brief 산업기술 동향워치 후보 목록 ({label} 수집분)"
    ws.merge_cells("A1:H1")
    ws["A1"].font = Font(bold=True, size=13)
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for i, h in enumerate(HEAD, 1):
        c = ws.cell(row=2, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    for r, n in enumerate(notes, 1):
        vals = row_of(r, n)
        for i, v in enumerate(vals, 1):
            c = ws.cell(row=r + 2, column=i, value=v)
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=(i in (10, 11, 12)))
            if i == 14 and isinstance(v, datetime.date):
                c.number_format = "yyyy-mm-dd"
            if i == 16 and v:
                c.hyperlink = v
                c.font = Font(color="0563C1", underline="single")
    for col, w in WIDTHS.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A3"
    ws.row_dimensions[2].height = 30
    out = out or (brief.parent / "첨부" / brief.stem / f"{brief.stem} 선정목록.xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    try:
        shown = out.relative_to(vault())
    except ValueError:
        shown = out
    print(f"[선정목록] 생성: {shown} ({len(notes)}건)")
    return out


def build_for_brief(brief: pathlib.Path) -> pathlib.Path | None:
    """send_brief_mail 용: 브리핑 md 경로 → xlsx 경로(없으면 None)."""
    return build(brief)


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg and arg.lower().endswith(".md"):
        brief = pathlib.Path(arg) if pathlib.Path(arg).is_absolute() else vault() / arg
    else:
        brief = brief_path(arg or target_day())
    if not brief.exists():
        print(f"[선정목록] 브리핑 없음: {brief}")
        return
    build(brief)


if __name__ == "__main__":
    main()
