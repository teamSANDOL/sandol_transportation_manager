"""국토교통부 TAGO 지하철정보 호출. 지하철 시간표를 받는 유일한 경로다."""

import logging
from typing import Any

import httpx

# httpx 의 INFO 로그는 serviceKey 가 든 요청 URL 을 그대로 남긴다.
logging.getLogger("httpx").setLevel(logging.WARNING)

BASE_URL = "https://apis.data.go.kr/1613000/SubwayInfo"
TIMEOUT = httpx.Timeout(10.0)
ATTEMPTS = 2
PAGE_SIZE = 200
MAX_PAGES = 10


class TagoError(Exception):
    """TAGO 호출 실패. 메시지에 키나 URL 을 넣지 않는다."""


def _rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    items = body.get("items")
    # 결과가 없으면 items 가 빈 문자열로 온다.
    if not isinstance(items, dict):
        return []
    item = items.get("item")
    return item if isinstance(item, list) else [item] if item else []


class TagoClient:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def timetable(
        self, station_id: str, daily_type: str, up_down: str, key: str
    ) -> list[dict[str, Any]]:
        """역 하나의 요일별, 상하행별 열차 시각 전부(GetSubwaySttnAcctoSchdulList)."""
        rows: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            body = await self._get(
                {
                    "subwayStationId": station_id,
                    "dailyTypeCode": daily_type,
                    "upDownTypeCode": up_down,
                    "pageNo": str(page),
                    "numOfRows": str(PAGE_SIZE),
                },
                key,
            )
            page_rows = _rows(body)
            rows.extend(page_rows)
            total = body.get("totalCount")
            if not page_rows or not isinstance(total, int) or len(rows) >= total:
                return rows
        raise TagoError("too many pages")

    async def _get(self, params: dict[str, str], key: str) -> dict[str, Any]:
        query = {**params, "serviceKey": key, "_type": "json"}
        reason = "unknown"
        for _ in range(ATTEMPTS):
            try:
                response = await self._http.get(
                    f"{BASE_URL}/GetSubwaySttnAcctoSchdulList",
                    params=query,
                    timeout=TIMEOUT,
                )
            except httpx.TimeoutException:
                reason = "timeout"
                continue
            except httpx.TransportError:
                reason = "connection"
                continue
            if response.status_code >= 500:
                reason = f"http {response.status_code}"
                continue
            return self._parse(response)
        raise TagoError(reason)

    @staticmethod
    def _parse(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            raise TagoError(f"http {response.status_code}")
        try:
            body = response.json()["response"]
            code = body["header"]["resultCode"]
            result = body["body"]
        except (ValueError, KeyError, TypeError):
            # 인증 오류는 JSON 이 아니라 XML 로 온다.
            raise TagoError("unexpected body") from None
        if code != "00":
            raise TagoError(f"resultCode {code}")
        return result
