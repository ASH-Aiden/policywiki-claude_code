"""
ingest_catalog.py - 받은 편지함에서 뽑아둔 카탈로그(config/inbox_catalog.yaml)의
보고서 PDF를 일괄 다운로드한다. (Windows에서 최초 1회 실행 권장)
  - direct_pdf=True  : 바로 다운로드
  - direct_pdf=False : 상세페이지를 열어 그 안의 PDF까지 2단계 수집
이후 process.py 를 실행하면 전문 요약으로 시드 노트가 대체됩니다.
"""
import yaml, pathlib
from common import ROOT
from ingest_web import download, harvest_pdfs_from_page

def main():
    cat = yaml.safe_load((ROOT / "config" / "inbox_catalog.yaml").read_text(encoding="utf-8"))
    items = cat.get("items", [])
    print(f"[카탈로그] {len(items)}건 처리")
    got = 0
    for it in items:
        src = it["source"]; url = it["url"]
        if it.get("direct_pdf"):
            if download(url, src): got += 1
        else:
            n = harvest_pdfs_from_page(url, src, limit=3); got += n
    print(f"→ 신규 PDF {got}건 다운로드. 이제 'python scripts/process.py' 실행하세요.")

if __name__ == "__main__":
    main()
