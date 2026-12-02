---
name: work-env-vdi
description: "사용자의 회사(공기업) 외부망 VDI 제약 — 파일 일일 삭제, 클라우드 차단, 회사에서 위키 열람 희망"
metadata: 
  node_type: memory
  type: user
  originSessionId: 174ca71f-3f54-4728-b0e2-c7a946dd6dc8
  modified: 2026-08-30T15:30:07.786Z
---

사용자는 PolicyWiki 를 개인 PC(새벽 03~04시만 가동)에서 수집하지만, 주 소비처는 회사이길 원한다 (2026-08-30).

회사 환경 제약:
- 공기업, 망분리 — 외부망 VDI 사용
- VDI 는 PDF 등 로컬 파일을 **매일 자동 삭제**, 소프트웨어 설치 불가(추정)
- Google Drive 등 클라우드 저장소 차단(2026-08 무렵부터)
- 회사 메일 policy_research@kiat.or.kr 은 정상 수신 (브리핑 메일 채널로 이미 사용 중)

VDI 테스트 결과(2026-08-31): **Cloudflare 만 접속 가능, GitHub Pages(facebook.github.io)는 차단**.
→ GitHub 없이 wrangler 직접 업로드 구조로 2026-08-31 구축 완료:
- `PolicyWiki/.site/` 에 포터블 Node v24 + wrangler 4.x 내장(관리자 권한·설치 프로그램 없음)
- `scripts/publish_site.py`: 볼트→위키링크 변환→mkdocs-material 빌드→Cloudflare Pages 배포
- 사이트 주소: **https://policywiki-d95ba8.pages.dev** (무작위 접미사 `.site/project.txt` 고정, robots/noindex)
- 자동화: daily.py 9단계(03:05 1차) + run_mail.bat(03:50 종합 반영 재배포)
- 차단 우회용 타 클라우드 탐색·VPN 은 권하지 않기로 함(보안정책 준수)

2026-08-31 사용자가 CF 계정·토큰 입력 완료 → **첫 배포 성공, 사이트 라이브 확인**
(노트 200 / PDF application/pdf 200 / X-Robots-Tag noindex / robots.txt Disallow 전부 검증).

**남은 확인 1개**: 회사 VDI 브라우저에서 https://policywiki-d95ba8.pages.dev 가 실제로 열리는지
(pages.dev 도메인까지 막혀 있으면 커스텀 도메인 연결이 대안).

관련: [[policywiki-project]]
