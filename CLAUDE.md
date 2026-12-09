# sandol_transportation_manager

산돌이 교통정보 서비스다. 한국공학대 주변 정류장 12곳의 실시간 버스 도착 정보를 GBIS 에서 받아 REST API 로 주고, 자동 조회 결과로 도착 기록과 통계를 만든다.

## 문서 갱신 규칙

코드를 바꿀 때마다 같은 PR 에서 아래 표대로 문서도 고친다. 문서를 고치지 않은 변경은 미완성이다.

| 변경 | 같이 고칠 곳 |
|---|---|
| 엔드포인트, 파라미터, 응답 필드, 오류 코드 | docs/api-docs.md, README.md 의 API 표 |
| 환경 변수 추가, 변경, 삭제 | .env.example, docker-compose.yml, docs/api-docs.md 의 설정 표 |
| 파일이나 모듈 추가와 삭제, 명령, 규칙 | 이 문서의 구조 표와 해당 절 |

docker-compose.yml 은 `environment` 에 변수를 하나씩 나열한다. 여기에 없는 변수는 `.env` 에 적어도 컨테이너에 전달되지 않는다.

## 스택

| 구분 | 내용 |
|---|---|
| 언어, 프레임워크 | Python 3.11, FastAPI |
| 저장소 | PostgreSQL 15 (정류장, 노선, 도착 기록), Redis 7.4 (cache, quota, rate limit) |
| 패키지 | uv (pyproject.toml, uv.lock) |
| 배포 | docker compose, 127.0.0.1:API_PORT 에만 열고 sandol-gateway 가 앞단에 선다 |
| 외부 API | GBIS 경기도 버스도착정보 (data.go.kr), 인증키 최대 4개 |

## 구조

| 경로 | 역할 |
|---|---|
| app/main.py | 앱 생성, 라우터 등록, 자동 조회 루프 시작 |
| app/config.py | 환경 변수 읽기와 검증 |
| app/models.py | 테이블 (Stop, Route, StopRoute, ArrivalEvent) |
| app/init_db.py | 시작할 때 create_all 과 seed migration 실행 |
| app/stops.py | /transportation/stops API |
| app/arrivals.py, app/arrivals_api.py | 도착정보 조회 (cache, 동시 요청 합치기, 키 선택), /arrivals 계열 API |
| app/gbis.py, app/normalize.py | GBIS 호출, 응답 정규화 |
| app/store.py | 키별 quota 기록 |
| app/ratelimit.py | IP 별 분당 요청 제한 |
| app/poller.py | 자동 조회 루프 |
| app/events.py, app/recorder.py | 도착 사건 추론, arrival_events 저장과 보관 기간 정리 |
| app/daytype.py, app/reference.py | 날짜 유형 분류, 통계 기준일 선택 |
| app/stats.py, app/stats_api.py | 통계 집계, /stats API |
| app/demo.py, app/web/ | 개발용 키오스크 화면 (DEV_FRONTEND_MODE=1 일 때만) |
| migrations/ | 정류장과 노선 seed |
| tests/ | pytest, fixtures/ 에 GBIS 응답 사본 |
| docs/api-docs.md | API 문서 |

## 명령

```bash
uv sync --locked
uv run pytest
uv run ruff check . && uv run ruff format --check .
docker compose up --build   # .env 의 POSTGRES_PASSWORD, DATA_GO_KR_KEY1 필요
```

- DB 테스트는 `TEST_DATABASE_URL` 이 있을 때만 돈다. 테스트가 그 DB 의 테이블을 지우므로 개발 DB 를 가리키지 않는다.
- 테스트는 실제 HTTP 전송 계층을 막는다. GBIS 는 MockTransport 나 fixture 로 흉내 낸다.
- 새 기능은 테스트를 먼저 쓴다 (RED, GREEN, REFACTOR).

## 코드 규칙

- GBIS 는 반드시 ArrivalService 를 거쳐 부른다. cache, 동시 요청 합치기, 키별 quota 가 거기에 있다.
- 인증 없는 API 에서 GBIS 로 나갈 수 있는 경로에는 `rate_limit` 의존성을 건다.
- API 키 값은 로그, 응답, Redis 에 남기지 않고 번호만 남긴다.
- 응답 JSON 은 camelCase 다 (`Camel` 기반 모델).
- 테이블은 models 로 만든다. 데이터가 쌓인 뒤 구조를 바꾸려면 구조 migration 이 필요하다 (create_all 은 없는 테이블만 만든다).
- 주석은 한국어 평서형(~다)으로 쓰고 왜 그런지만 적는다. 장식 기호와 이모지는 쓰지 않는다.
- 객체는 새로 만들어 돌려주고 기존 객체를 바꾸지 않는다.

## 브랜치, 커밋, PR

- 브랜치: `feat/TASK-N-설명`, 태스크 번호는 udally 의 TASK-N 이다.
- 커밋 제목: `type(scope): 명사형 제목 (TASK-N)`. 본문은 리스트와 표로 쓴다.
- PR 본문: 수정 사항 개요, 세부 내용(주요 기능과 엔드포인트), 테스트 결과 및 결과 세 절이다. 1000자 안쪽으로 쓴다.
- 확인하지 못한 것과 가정은 PR 본문에 그대로 적는다.
