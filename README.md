# PolicyWiki 이식 키트

산업기술 정책자료를 자동으로 모아 요약하고, 매일 브리핑·한글 보고서·메일·웹사이트로 내보내는 PolicyWiki 를 다른 컴퓨터에 세우는 묶음이다. 개인용 비공개 저장소다.

## 받아서 설치하기
1. 이 저장소를 받는다. `Code` → `Download ZIP` 으로 받아서 풀거나 `git clone` 한다.
2. 푼 폴더에서 `python install.py --dry` 로 할 일을 먼저 보고, `python install.py` 로 설치한다.
3. 자세한 순서와 직접 해야 하는 일(비밀값 입력, Claude 권한 설정, 예약작업 만들기)은 [00_먼저_읽기.md](00_먼저_읽기.md)에 있다.

Claude 에게 맡기려면 푼 폴더를 Claude 데스크톱 앱(Code 탭)에서 열고 "00_먼저_읽기.md 를 읽고 10번 절차대로 설치해 줘"라고 한다.

## 들어 있는 것
| 자리 | 내용 |
|---|---|
| `install.py` | 설치 도구(파일 복사, 경로 바꿔 쓰기, 패키지 설치, 예약 등록, 점검) |
| `project/CLAUDE.md` | 운영 규칙 — Claude 가 이 프로젝트에서 따르는 모든 약속 |
| `project/PolicyWiki/scripts` | 수집·처리·브리핑·한글 보고서·메일·웹사이트 스크립트 |
| `project/PolicyWiki/config` | 설정, 수집처, 산업 분류표, KIAT 브리프 작성 규칙, 한글 양식 |
| `project/PolicyWiki/.site` | 웹사이트 디자인·검색·AI 검색 소스 |
| `claude/scheduled-tasks` | Claude 앱 예약작업 4개의 지시문 |
| `claude/memory` | Claude 가 대화 사이에 기억해 두는 메모 |
| `fonts` | 한글 양식이 쓰는 글꼴 5개 |

## 들어 있지 않은 것
- 비밀값(`.env`): Gmail 앱 비밀번호와 Cloudflare 토큰은 새 컴퓨터에서 직접 채운다.
- 모아 둔 자료(원본 PDF·노트·보고서·기록): 용량이 크고 다른 기관의 문서라 올리지 않는다. 이어서 쓰려면 원래 컴퓨터의 `PolicyWiki_데이터백업_날짜.zip` 을 따로 옮겨 `python install.py --data <그 파일>` 로 되살린다. 없으면 빈 상태에서 새로 모으기 시작한다.
- 사이트 배포 도구(Node·wrangler): 데이터 백업에 들어 있다. 없으면 Node.js 를 설치한 뒤 `python install.py --site-tools`.

## 주의
- 받는 사람 주소 같은 개인 정보와 기관 양식이 들어 있다. 공개로 바꾸기 전에 `project/PolicyWiki/config/settings.yaml`, `project/CLAUDE.md`, `claude/memory`, `fonts`, 한글 양식을 먼저 살핀다.
- 두 컴퓨터에서 동시에 가동하지 않는다(메일이 두 번 나간다).
- 이 저장소의 파일을 직접 고치지 않는다. 운영 중인 컴퓨터의 `이식키트/만들기/sync_repo.py` 가 키트를 다시 만들어 이 폴더에 맞춰 놓는다.

만든 날 2026-12-02
