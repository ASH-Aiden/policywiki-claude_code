"""
daily.py - 매일 자동 실행 오케스트레이터
  1) 이메일 수집  2) 웹 크롤링  3) PDF 처리(요약/분류/노트)
보고서는 '필요할 때' build_report.py 로 별도 생성(자동 아님 → 토큰 절감).
"""
import traceback
import ingest_email, ingest_web, ingest_rss, ingest_navercafe, ingest_kdi_policy, process
import koreanize_backlog
import build_daily_brief, refresh_wiki, check_integrity
import send_brief_mail, publish_site

def step(name, fn):
    print(f"\n===== {name} =====")
    try:
        fn()
    except Exception:
        print(f"[오류] {name}\n{traceback.format_exc()}")

def main():
    import common
    step("0. 해시 색인 재구축(중복방지 자가치유)",
         lambda: print(f"  해시 {common.rebuild_hash_index()}개"))
    step("1. 이메일 수집", ingest_email.run)
    step("2. RSS 수집", ingest_rss.run)
    step("3. 웹 크롤링", ingest_web.main)
    step("3.5 네이버 카페", ingest_navercafe.run)
    step("3.7 KDI 경제정책정보", ingest_kdi_policy.run)
    step("4. 문서 처리(PDF/기사)", process.main)
    # 수집 시 번역 실패로 영문으로 남은 요약을 매일 소화(2026-09-13 — 9월분 12% 잔류 재발 방지)
    step("4.6 영문 요약 한글화 잔량", koreanize_backlog.run)
    step("5. 데일리브리핑 생성", build_daily_brief.main)
    step("6. 대시보드·MOC 재생성", refresh_wiki.main)
    step("7. 정합성·중복 검사", check_integrity.main)   # 문제가 있으면 로그에 남김
    # 어제까지 발송 못 한 브리핑 처리. 오늘자는 제외 —
    # 03:10 Claude 작업이 '오늘의 종합'을 채운 뒤 03:50 PolicyWiki_Mail 이 발송한다.
    step("8. 브리핑 메일 밀린 발송", lambda: send_brief_mail.run_catchup(dry=False, force=False))
    # 회사 VDI 열람용 웹사이트 (03:50 run_mail.bat 이 종합 반영판으로 한 번 더 배포)
    step("9. 웹사이트 빌드·배포", publish_site.main)
    print("\n[완료] 오늘 수집·처리 종료. 문제 여부는 99_Logs/integrity_last.txt 확인.")

if __name__ == "__main__":
    main()
