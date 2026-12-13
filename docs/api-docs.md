# API 문서

산돌이 교통정보 서비스(sandol_transportation_manager)의 HTTP API다. 응답 필드는 FastAPI 가 만드는 OpenAPI 스키마(`/openapi.json`)와 같고, 코드가 바뀌면 이 문서도 같이 고친다 (CLAUDE.md 의 문서 갱신 규칙).

## 공통

| 항목 | 내용 |
|---|---|
| 주소 | 컨테이너는 `127.0.0.1:${API_PORT:-8000}` 에만 열린다. 외부에는 sandol-gateway 가 노출한다 |
| 인증 | 없다 |
| 형식 | JSON, 필드 이름은 camelCase |
| 시간대 | KST (UTC+9). 슬롯(`08:00`)과 날짜는 KST 기준이다 |
| 정류소 번호 `{n}` | 숫자 5자리(예: `25173`). GBIS 내부 ID(`stationId`)가 아니다 |
| 노선 이름 `{route}` | `^[0-9A-Za-z-]{1,10}$` (예: `3400`, `P9540`, `11-B`). 괄호 꼬리는 뗀 이름이다 |

### 오류

| 코드 | 의미 | 본문 |
|---|---|---|
| 404 | 없는 정류소 번호 또는 그 정류장에 서지 않는 노선 | `{"detail": "없는 정류소 번호다."}` 또는 `{"detail": "그 정류장에 서지 않는 노선이다."}` |
| 422 | 경로나 쿼리 형식 오류 | FastAPI 검증 오류 (`{"detail": [...]}`) |
| 429 | 분당 요청 한도 초과 | `{"detail": "요청이 너무 많다. 잠시 뒤 다시 시도한다."}`, `Retry-After` 헤더 |
| 503 | 도착 정보를 가져오지 못함 (GBIS 실패와 cache 없음, quota 소진과 cache 없음, Redis 장애) | `{"detail": "도착 정보를 가져오지 못했다."}`. rate limit 카운터가 Redis 장애면 `{"detail": "잠시 뒤 다시 시도한다."}` |

DB 연결 오류는 따로 처리하지 않아서 500 이 난다.

### Rate limit

| 항목 | 내용 |
|---|---|
| 기준 | 클라이언트 IP. gateway 가 넘기는 `X-Real-IP` 를 쓰고 없으면 소켓 주소를 쓴다 |
| 한도 | 분당 `BUS_RATE_LIMIT_PER_MINUTE` (기본 30), 1분 고정 창 |
| 응답 헤더 | `X-RateLimit-Limit`, `X-RateLimit-Remaining`. 초과하면 `Retry-After`(초)가 붙는다 |
| 적용 | `/transportation/stops/{n}/arrivals`, `/transportation/stops/{n}/routes/{route}/arrival`, `/transportation/stops/{n}/stations`, `/transportation/stops/{n}/stats/*`, `/transportation/status` |
| 미적용 | `/transportation/stops`, `/transportation/stops/{n}`, `/transportation/health`, `/transportation/demo` |

## 엔드포인트 목록

| 메서드 | 경로 | 설명 | 항상 열림 |
|---|---|---|---|
| GET | `/transportation/health` | 상태 확인 | 예 |
| GET | `/transportation/stops` | 정류장 목록 | 예 |
| GET | `/transportation/stops/{n}` | 정류장 상세 | 예 |
| GET | `/transportation/stops/{n}/arrivals` | 정류장의 도착 예정 | 예 |
| GET | `/transportation/stops/{n}/routes/{route}/arrival` | 노선 하나의 도착 예정 (항목조회) | 예 |
| GET | `/transportation/stops/{n}/stations` | 노선도용 정류소 순서 | 예 |
| GET | `/transportation/stops/{n}/stats/arrivals` | 기준일별 도착 시각과 슬롯별 도착 대수 | 예 |
| GET | `/transportation/stops/{n}/stats/congestion` | 슬롯별 혼잡도 | 예 |
| GET | `/transportation/status` | 조회 방식과 키별 남은 quota | 아니오 (DEV_FRONTEND_MODE=1) |
| GET | `/transportation/demo`, `/transportation/demo/stops/{n}` | 개발용 키오스크 화면 | 아니오 (DEV_FRONTEND_MODE=1) |

## 정류장

대상은 우선순위 1, 2위 정류장 12곳이다 (migrations/seed_stops.sql). `polled` 가 true 인 정류장만 자동 조회와 통계 대상이다.

| 정류소 번호 | 이름 | priority | polled |
|---|---|---|---|
| 25173 | 이마트 | 1 | true |
| 25174 | 이마트 | 1 | true |
| 25854 | 한국공학대.시흥터미널 | 1 | true |
| 25680 | 이마트 | 1 | true |
| 25681 | 한국공학대학교 | 2 | true |
| 25701 | 한국공학대학교 | 2 | true |
| 25835 | 정왕역환승센터 | 2 | false |
| 25198 | 정왕역 | 2 | false |
| 25177 | 경기과학기술대.시흥에코센터 | 2 | false |
| 25779 | 이마트 | 2 | false |
| 22851 | 사당역14번출구 | 2 | false |
| 25484 | 시흥시청역 | 2 | false |

### GET /stops

| 쿼리 | 형식 | 설명 |
|---|---|---|
| direction | `commute` 또는 `return` | 그 방향이 있는 정류장만. `both` 노선은 두 방향에 모두 든다 |
| priority | 1 또는 2 | 우선순위 필터 |

응답 `StopList`: `stops` (StopSummary 배열). 정렬은 priority, id 순이다.

| StopSummary 필드 | 형식 | 설명 |
|---|---|---|
| stationNumber | string | 정류소 번호 |
| name | string | 정류장 이름 |
| priority | integer | 1 또는 2 |
| polled | boolean | 자동 조회 대상 여부 |
| directions | string[] | `commute`(등교), `return`(하교) |
| routes | string[] | 서는 노선 이름 (중복 제거) |

### GET /stops/{n}

응답 `StopDetail`: StopSummary 의 모든 필드에 아래를 더한다.

| 필드 | 형식 | 설명 |
|---|---|---|
| stationId | string | GBIS 정류소 ID |
| routeDetails | RouteInStop[] | 노선별 방향과 경유지 |

RouteInStop: `name`(string), `direction`(`commute`, `return`, `both`), `via`(string 또는 null).

```json
{
  "stationNumber": "25173", "name": "이마트", "priority": 1, "polled": true,
  "directions": ["commute", "return"], "routes": ["P9540", "3400"],
  "stationId": "224000513",
  "routeDetails": [{"name": "3400", "direction": "return", "via": "배곧중심상가, 사당역3번출구"}]
}
```

값은 예시다 (routes 는 일부만 적었다).

## 도착 예정

### GET /stops/{n}/arrivals

| 쿼리 | 형식 | 설명 |
|---|---|---|
| route | 노선 이름 (선택) | 그 노선만 거른다. 그 정류장에 서지 않으면 404 |

응답 `ArrivalsOut`

| 필드 | 형식 | 설명 |
|---|---|---|
| stationNumber | string | 정류소 번호 |
| fetchedAt | date-time | GBIS 에서 받은 시각 |
| source | `live` 또는 `cache` | 이번 요청이 GBIS 를 불렀는지 |
| stale | boolean | true 면 GBIS 실패로 만료된 cache 를 준 것 |
| ttlSeconds | integer | cache 를 신선하다고 보는 시간(초) |
| arrivals | ArrivalOut[] | 통학 노선만 정규화한 도착 예정 |

ArrivalOut

| 필드 | 형식 | 설명 |
|---|---|---|
| route | string | 노선 이름 |
| destName | string | 도착지 이름 |
| staOrder | integer | 그 노선에서 이 정류장의 순번. 회차 전후로 두 번 서면 두 항목이다 |
| state | `running`, `wait`, `none` | 예측이 있으면 running, GBIS 가 대기(WAIT)이면 wait, 그 밖에는 none |
| buses | BusOut[] | 최대 2대 |

BusOut (GBIS 값을 그대로 옮긴다. 없으면 null)

| 필드 | 형식 | 설명 |
|---|---|---|
| predictSec | integer | 도착까지 예상 초 |
| predictMinutes | integer | 도착까지 예상 분 |
| plateNo | string | 차량 번호 |
| locationNo | integer | 버스 위치. 현재 위치 순번은 `staOrder - locationNo` 로 구한다 |
| remainSeatCnt | integer | 남은 좌석 수 |
| crowded | integer | 혼잡도 (GBIS 값, 0 의 의미는 확인하지 못했다) |
| lowPlate | integer | 저상버스 구분 (GBIS 값) |

동작

| 항목 | 내용 |
|---|---|
| cache | 같은 정류장의 신선한 cache 가 있으면 GBIS 를 부르지 않는다 |
| ttl | 자동 조회 중인 정류장은 조회 주기 + 10초, 그 밖에는 `BUS_ON_DEMAND_TTL_SECONDS`(기본 40) |
| 동시 요청 | 같은 정류장의 동시 요청은 GBIS 호출 한 번으로 합친다 |
| 실패 | GBIS 가 실패하면 만료된 cache 를 `stale: true` 로 준다. cache 도 없으면 503 이다 |
| 키 | 남은 quota 가 `BUS_QUOTA_THRESHOLD` 이하인 키는 건너뛰고 다음 키를 쓴다. 모두 소진되면 cache 가 있을 때 stale, 없으면 503 이다 |

```json
{
  "stationNumber": "25173",
  "fetchedAt": "2026-12-08T08:00:12+09:00",
  "source": "live", "stale": false, "ttlSeconds": 40,
  "arrivals": [{
    "route": "3400", "destName": "삼성서초역삼세무서", "staOrder": 3, "state": "running",
    "buses": [{"predictSec": 240, "predictMinutes": 4, "plateNo": "경기70사1234",
               "locationNo": 3, "remainSeatCnt": 20, "crowded": 1, "lowPlate": 0}]
  }]
}
```

값은 예시다.

### GET /stops/{n}/routes/{route}/arrival

노선 하나를 GBIS 항목조회로 본다. 목록조회 cache 와 quota 를 쓰지 않는다.

| 항목 | 내용 |
|---|---|
| 경로 | `{route}` 가 그 정류장에 서지 않으면 404 |
| 응답 | `ArrivalsOut` 과 같다 |
| ttl | `BUS_ON_DEMAND_TTL_SECONDS` |
| 회차 | 같은 노선이 두 번 서면 `staOrder` 별로 따로 조회해 합친다. `fetchedAt` 은 가장 오래된 값이다 |

### GET /stops/{n}/stations

노선도용 정류소 순서다. 정류장에 서는 한 번(노선, staOrder)마다 그 노선의 전체 정류소 순서를 준다.

응답 `LinesOut`: `lines` (LineOut 배열)

| LineOut 필드 | 형식 | 설명 |
|---|---|---|
| route | string | 노선 이름 |
| staOrder | integer | 이 정류장의 순번 |
| stations | StationOut[] | 노선의 정류소 순서 |

StationOut: `seq`(integer), `name`(string), `turn`(boolean, 회차 정류소 여부).

노선 정류소 순서는 하루 cache 를 쓴다. 갱신에 실패하면 만료된 cache 를 주고, cache 도 없으면 503 이다.

## 도착 통계

자동 조회가 켜져 있을 때(`BUS_FETCH_ON_DEMAND_ONLY=0`) `polled` 정류장의 도착 기록이 쌓이고, 두 API 는 저장된 기록만 읽는다. GBIS 는 부르지 않는다. 기록이 없는 정류장은 빈 결과와 `insufficientData: true` 를 준다.

### 도착 기록이 만들어지는 방식

| 항목 | 내용 |
|---|---|
| 판정 | 직전 조회에 보이던 버스(정류장, 노선, `plateNo` 기준)가 이번 조회 목록에서 사라지면 사건 하나로 본다 |
| arrived | 사라진 버스의 마지막 예측이 `BUS_ARRIVAL_THRESHOLD_SECONDS`(기본 120) 이하 |
| unknown | 마지막 예측이 임계값 초과. 결행이나 조회 누락 후보라 통계에서 뺀다 |
| 도착 시각 | 마지막 관측 시각 + 마지막 예측. 오차는 조회 주기만큼이다 |
| 제외 | `plateNo` 나 예측값이 없는 버스, 요청 시 조회로 얻은 결과 |
| 보관 | `BUS_STATS_RETENTION_DAYS`(기본 56)일. 하루에 한 번 지난 기록을 지운다 |
| 한계 | 직전 조회를 메모리에 두므로 재시작 직후에 사라지는 버스는 놓친다. 조회 중지 시간대에는 기록이 없다 |

### 기준일

`date`(기본 오늘)의 날짜 유형에 따라 기준일 3개를 고른다. 유형이 다른 날은 빼고 한 주씩 더 거슬러 채우며 한도는 6주다.

| 대상 날짜 | 기준일 |
|---|---|
| 어제도 평일인 평일 | 대상일, 어제, 7일 전 |
| 그 밖의 평일, 토요일, 일요일 | 같은 요일의 대상일, 7일 전, 14일 전 |
| 공휴일 | 대상일과 직전 공휴일들. 6주 안에 모자라면 일요일로 채우고 `fallback` 이 `sunday` 가 된다 |

공휴일은 대체공휴일까지 `holidays` 패키지로 판단하고, 아직 반영되지 않은 임시공휴일은 `BUS_EXTRA_HOLIDAYS` 로 더한다.

### 공통 쿼리와 머리 필드

| 쿼리 | 형식 | 설명 |
|---|---|---|
| route | 노선 이름 (선택) | 그 노선의 기록만 쓴다. 그 정류장에 서지 않으면 404 |
| date | YYYY-MM-DD (선택) | 대상 날짜. 기본은 오늘(KST). 형식이 틀리면 422 |

| 머리 필드 | 형식 | 설명 |
|---|---|---|
| stationNumber | string | 정류소 번호 |
| route | string 또는 null | 요청한 노선 |
| date | date | 대상 날짜 |
| dayType | `weekday`, `saturday`, `sunday`, `holiday` | 대상 날짜의 유형 |
| referenceDays | date[] | 고른 기준일 (기록 유무와 무관) |
| fallback | `sunday` 또는 null | 공휴일 기준일을 일요일로 채웠는지 |
| sampleDays | integer | 도착 통계는 도착 기록이 있는 기준일 수, 혼잡도 통계는 `crowded` 1~4가 있는 기준일 수 |
| insufficientData | boolean | sampleDays 가 2 미만이면 true |

### GET /stops/{n}/stats/arrivals

머리 필드에 아래를 더한다.

| 필드 | 형식 | 설명 |
|---|---|---|
| days | DayArrivalsOut[] | 기록이 있는 기준일별 도착 목록 (기준일 순서) |
| slots | ArrivalSlotOut[] | 10분 슬롯별 도착 대수 |

| 하위 필드 | 형식 | 설명 |
|---|---|---|
| DayArrivalsOut.date | date | 기준일 |
| DayArrivalsOut.arrivals | ArrivalTimeOut[] | 도착 시각 순서 |
| ArrivalTimeOut | `route`(string), `time`(`HH:MM`, KST), `crowded`(integer 또는 null) | 마지막 관측 때의 혼잡도 |
| ArrivalSlotOut.slot | string | 슬롯 시작 시각 (`08:00` 은 08:00 에서 08:09) |
| ArrivalSlotOut.medianCount | number | 기록이 있는 기준일들의 도착 대수 중앙값 (도착이 없던 날은 0 으로 센다) |
| ArrivalSlotOut.days | integer | 그 슬롯의 중앙값에 쓴 기준일 수 |

- 대상이 오늘이면 아직 오지 않은 슬롯에는 오늘을 세지 않는다.
- 도착이 하나도 없던 슬롯은 `slots` 에 나오지 않는다.

```json
{
  "stationNumber": "25173", "route": "3400", "date": "2026-12-08",
  "dayType": "weekday",
  "referenceDays": ["2026-12-08", "2026-12-07", "2026-12-01"],
  "fallback": null, "sampleDays": 3, "insufficientData": false,
  "days": [{"date": "2026-12-07", "arrivals": [{"route": "3400", "time": "08:10", "crowded": 3}]}],
  "slots": [{"slot": "08:00", "medianCount": 1.0, "days": 3}]
}
```

값은 예시다 (days 는 하루만 적었다).

### GET /stops/{n}/stats/congestion

머리 필드에 아래를 더한다.

| 필드 | 형식 | 설명 |
|---|---|---|
| slots | CongestionSlotOut[] | 10분 슬롯별 혼잡도 |

| 하위 필드 | 형식 | 설명 |
|---|---|---|
| slot | string | 슬롯 시작 시각 |
| meanCrowded | number | `crowded` 평균 (소수 둘째 자리 반올림) |
| samples | integer | 평균에 쓴 도착 기록 수 |

`crowded` 가 1~4인 기록만 평균과 `sampleDays` 집계에 쓴다. 0 을 정보 없음으로 본 것은 응답 사양으로 확인한 값이 아니라 가정이다.
유효한 혼잡도 기록이 하나도 없으면 `slots` 는 비고 `insufficientData` 는 true 다.

## 상태와 개발용 경로

`DEV_FRONTEND_MODE=1` 일 때만 등록된다. 꺼져 있으면 404 이고, 운영에서는 0 으로 둔다. gateway 에 열지 않는다.

### GET /status

| 필드 | 형식 | 설명 |
|---|---|---|
| fetchMode | `on_demand` 또는 `polling` | 조회 방식 |
| keysConfigured | integer | 설정된 키 수 |
| quota | object | 서비스(`list`, `item`, `route`)별 `[{keyNo, remaining}]`. 아직 기록이 없으면 remaining 이 null |
| quotaGuard | boolean | 목록조회에 쓸 키가 없으면 true |
| lastPolledAt | string 또는 null | 마지막 자동 조회 시각 |

Redis 오류는 503 으로 응답한다.

### GET /health

`{"status": "ok"}`. 컨테이너 healthcheck 가 쓴다.

### 개발용 화면

`/transportation/demo` 는 정류장을 고르면 키오스크 형태의 도착 정보를 보여 주는 화면이다. `/transportation/demo/stops/{n}` 은 그 정류장이 선택된 상태다. `/transportation/static` 이 같이 열린다. 스키마(`/openapi.json`)에는 나오지 않는다.

## 설정

API 동작에 영향을 주는 환경 변수다. 전체 목록과 설명은 `.env.example` 에 있다.

| 변수 | 기본값 | 영향 |
|---|---|---|
| BUS_FETCH_ON_DEMAND_ONLY | 1 | 1 이면 자동 조회가 없다. 통계 기록도 쌓이지 않는다 |
| BUS_POLL_PEAK_WINDOWS | 0700-1000,1600-2000 | 피크 시간대 |
| BUS_POLL_PEAK_SECONDS | 30 | 피크 조회 주기(초). 0 이면 조회하지 않는다 |
| BUS_POLL_OFFPEAK_SECONDS | 0 | 비피크 조회 주기(초). 0 이면 조회하지 않는다 |
| BUS_POLL_PAUSE_WINDOWS | 0230-0500 | 조회하지 않는 시간대 (피크보다 우선) |
| BUS_ON_DEMAND_TTL_SECONDS | 40 | 요청 시 조회 cache 의 신선한 시간 |
| BUS_RATE_LIMIT_PER_MINUTE | 30 | IP 별 분당 한도 |
| BUS_QUOTA_THRESHOLD | 10 | 남은 quota 가 이 값 이하인 키는 건너뛴다 |
| BUS_ARRIVAL_THRESHOLD_SECONDS | 120 | 도착 판정 임계값 |
| BUS_STATS_RETENTION_DAYS | 56 | 도착 기록 보관 일수 (기준일이 6주까지 거슬러 가므로 42 이상 권장) |
| BUS_EXTRA_HOLIDAYS | 빈 값 | 임시공휴일 (YYYY-MM-DD, 쉼표 구분) |
| DEV_FRONTEND_MODE | 0 | 1 이면 `/transportation/status`, `/transportation/demo`, `/transportation/static` 을 연다 |
| DATA_GO_KR_KEY1 ~ KEY4 | 빈 값 | GBIS 인증키. 1번부터 쓰고 빈 번호는 건너뛴다 |
