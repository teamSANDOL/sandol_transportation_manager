from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import KST
from app.subway import SubwayService, TimetableUnavailable, day_type_of
from app.tago import TagoClient, TagoError
from tests.conftest import make_redis

KEY = "secret-key-value"
START = datetime(2026, 11, 3, 8, 0, tzinfo=KST)


def row(dep: str, dest: str = "오이도") -> dict:
    return {"depTime": dep, "arrTime": dep, "endSubwayStationNm": dest}


def page(rows: list[dict], total: int | None = None) -> httpx.Response:
    items = {"item": rows} if rows else ""
    return httpx.Response(
        200,
        json={
            "response": {
                "header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE."},
                "body": {
                    "items": items,
                    "numOfRows": 200,
                    "pageNo": 1,
                    "totalCount": len(rows) if total is None else total,
                },
            }
        },
    )


class Upstream:
    """TAGO 대역. 호출마다 params 를 남기고 handler 로 응답한다."""

    def __init__(self, handler=None) -> None:
        self.calls: list[dict] = []
        self.handler = handler or (lambda p: page([row("053000"), row("061500")]))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        self.calls.append(params)
        return self.handler(params)


def service(upstream: Upstream, clock=lambda: START, keys=(KEY,)) -> SubwayService:
    http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    return SubwayService(make_redis(), TagoClient(http), keys, clock)


def test_day_type_of_uses_weekday_only() -> None:
    assert day_type_of(datetime(2026, 11, 6).date()) == "weekday"
    assert day_type_of(datetime(2026, 11, 7).date()) == "saturday"
    assert day_type_of(datetime(2026, 11, 8).date()) == "holiday"


async def test_client_reads_every_page_and_sends_ids() -> None:
    def handler(params: dict) -> httpx.Response:
        first = params["pageNo"] == "1"
        return page([row("050000")] if first else [row("060000")], total=2)

    upstream = Upstream(handler)
    http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))

    rows = await TagoClient(http).timetable("MTRKR4455", "01", "D", KEY)

    assert [r["depTime"] for r in rows] == ["050000", "060000"]
    assert upstream.calls[0]["subwayStationId"] == "MTRKR4455"
    assert upstream.calls[0]["dailyTypeCode"] == "01"
    assert upstream.calls[0]["upDownTypeCode"] == "D"


async def test_client_error_message_has_no_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, text="<xml>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</xml>"
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    with pytest.raises(TagoError) as error:
        await TagoClient(http).timetable("MTRKR4455", "01", "D", KEY)

    assert KEY not in str(error.value)


async def test_timetable_merges_lines_and_directions_sorted() -> None:
    def handler(params: dict) -> httpx.Response:
        dep = "070000" if params["upDownTypeCode"] == "U" else "060000"
        return page([row(dep, "금정" if params["upDownTypeCode"] == "U" else "오이도")])

    result = await service(Upstream(handler)).timetable("weekday")

    assert len(result.trains) == 4
    assert [t["dep"] for t in result.trains] == ["06:00:00"] * 2 + ["07:00:00"] * 2
    assert {t["line"] for t in result.trains} == {"4호선", "수인분당선"}
    assert {t["direction"] for t in result.trains} == {"up", "down"}


async def test_malformed_times_are_skipped() -> None:
    upstream = Upstream(lambda p: page([row("0530"), row("053000"), row("")]))

    result = await service(upstream).timetable("weekday")

    assert {t["dep"] for t in result.trains} == {"05:30:00"}


async def test_second_call_within_a_day_uses_cache() -> None:
    upstream = Upstream()
    svc = service(upstream)

    await svc.timetable("weekday")
    calls = len(upstream.calls)
    again = await svc.timetable("weekday")

    assert len(upstream.calls) == calls and not again.stale


async def test_stale_copy_is_served_when_refresh_fails_and_retry_waits() -> None:
    now = [START]
    upstream = Upstream()
    svc = service(upstream, clock=lambda: now[0])
    first = await svc.timetable("weekday")
    now[0] += timedelta(hours=25)
    upstream.handler = lambda p: httpx.Response(500)

    stale = await svc.timetable("weekday")
    calls = len(upstream.calls)
    await svc.timetable("weekday")

    assert stale.stale and stale.trains == first.trains
    assert len(upstream.calls) == calls


async def test_refresh_that_drops_most_trains_is_rejected() -> None:
    now = [START]
    upstream = Upstream(lambda p: page([row(f"05{n:02d}00") for n in range(40)]))
    svc = service(upstream, clock=lambda: now[0])
    first = await svc.timetable("weekday")
    now[0] += timedelta(hours=25)
    upstream.handler = lambda p: page([row("050000")])

    result = await svc.timetable("weekday")

    assert result.stale and len(result.trains) == len(first.trains)


async def test_saturday_falls_back_to_holiday_data() -> None:
    def handler(params: dict) -> httpx.Response:
        return page([] if params["dailyTypeCode"] == "02" else [row("080000")])

    result = await service(Upstream(handler)).timetable("saturday")

    assert (result.day_type, result.source_day_type) == ("saturday", "holiday")
    assert result.trains


async def test_no_cache_and_no_key_is_unavailable() -> None:
    with pytest.raises(TimetableUnavailable):
        await service(Upstream(), keys=()).timetable("weekday")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_GO_KR_KEY1", KEY)
    http = httpx.AsyncClient(transport=httpx.MockTransport(Upstream()))
    with TestClient(create_app(make_redis(), http)) as client:
        yield client


def test_api_returns_timetable_with_etag_and_304(client: TestClient) -> None:
    first = client.get("/subway/timetable", params={"date": "2026-11-03"})
    body = first.json()
    again = client.get(
        "/subway/timetable",
        params={"date": "2026-11-03"},
        headers={"If-None-Match": first.headers["etag"]},
    )

    assert first.status_code == 200
    assert (body["station"], body["dayType"], body["stale"]) == (
        "정왕",
        "weekday",
        False,
    )
    assert body["trains"][0]["dep"] == "05:30:00"
    assert again.status_code == 304


def test_api_holiday_override_and_bad_date(client: TestClient) -> None:
    body = client.get(
        "/subway/timetable", params={"date": "2026-11-03", "dayType": "holiday"}
    ).json()

    assert body["dayType"] == "holiday"
    assert (
        client.get("/subway/timetable", params={"date": "2999-01-01"}).status_code
        == 422
    )
    assert client.get("/subway/timetable", params={"dayType": "x"}).status_code == 422


def test_api_503_when_upstream_and_cache_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATA_GO_KR_KEY1", KEY)
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    with TestClient(create_app(make_redis(), http)) as client:
        assert client.get("/subway/timetable").status_code == 503
