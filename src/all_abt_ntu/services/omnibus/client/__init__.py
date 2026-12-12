"""Public NTU Omnibus shuttle client."""

from datetime import datetime, timezone
from time import monotonic
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
from pydantic import Field

from .. import parser
from ..contracts import (
    ArrivalSource,
    CAMPUS_ROUTES,
    CampusRoute,
    LTA_SERVICES,
    Query,
    RouteFilter,
)
from ..models import (
    Arrivals,
    BusPositions,
    LtaArrival,
    OmnibusError,
    Routes,
    ServiceStatus,
    ShuttleArrival,
    Stop,
    Stops,
)

from .constants import (
    _ALLOWED_HOSTS,
    _ASSETS,
    _BASE,
    _CALL_PATTERN,
    _MAX_ATTEMPTS,
    _MAX_RESPONSE_BYTES,
    _ORIGIN,
    _ROUTE_CODES,
    _ROUTE_COLORS,
    _SGH_ROUTE_COLORS,
    _STOP_CACHE_TTL_SECONDS,
)
from .http import OmnibusSession
from .lta import LTAClient


class OmnibusClient(OmnibusSession):
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        lta_transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._lta = LTAClient(transport=lta_transport)
        self._stop_cache: dict[
            str, tuple[float, datetime, list[Stop], tuple[str, ...]]
        ] = {}

    def close(self) -> None:
        with self._lock:
            try:
                super().close()
            finally:
                self._lta.http.close()
                self._stop_cache.clear()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    @staticmethod
    def _local_now():
        return datetime.now(ZoneInfo("Asia/Singapore")).strftime("%d-%m-%Y %H:%M:%S")

    @staticmethod
    def _empty_map_variables():
        return {
            "MarkerList": {
                "List": [],
                "EmptyListItem": {
                    "Latitude": "0",
                    "Longitude": "0",
                    "Address": "",
                    "LabelClass": "",
                    "LabelPositionX": "",
                    "LabelPositionY": "",
                    "IconURL": "",
                    "UniqueId": "",
                    "Code": "",
                    "ShortName": "",
                    "IsFavBusStop": False,
                },
            },
            "DirectionJson": "",
            "MarkerJson": "",
            "RouteId": "",
            "DirectionList": {"List": [], "EmptyListItem": {"lat": "0", "lng": ""}},
            "SpecialMakerList": {
                "List": [],
                "EmptyListItem": {
                    "Vehplate": "",
                    "Lat": "0",
                    "Lng": "0",
                    "Speed": "0",
                    "Direction": "0",
                    "IconURL": "",
                    "UniqueId": 0,
                },
            },
            "CounterUniqueId": -1,
            "IsSBS_Route": False,
            "CurrDateTime_Local": OmnibusClient._local_now(),
            "RouteColorCode": "",
            "IsRouteDisabled": False,
            "intervalId": "",
            "RouteName": "",
            "ImageUrl": "",
            "IsPrevBlank": False,
            "HasDifference": False,
            "MsgNoOperations": "",
            "MsgNoActiveBus": "",
            "FavoriteRecord": {
                "Id": "0",
                "Name": "",
                "LongName": "",
                "IsFavorite": False,
                "ArrivalTime": "",
                "NextArrivalTime": "",
                "RouteId": "",
                "BusStopCode": "",
                "IsSBS": False,
                "ServiceId": "",
                "BusRouteLongName": "",
                "ColorCode": "",
                "Route": "",
            },
            "IsDestroyed": False,
            "NewInterval_Id": "",
            "OldInterval_Id": "",
            "IsShowLocalLoadingView": False,
            "UserCurrLat": "1.2804",
            "_userCurrLatInDataFetchStatus": 1,
            "UserCurrLng": "103.8348",
            "_userCurrLngInDataFetchStatus": 1,
            "CurrDateTime": "1900-01-01T00:00:00",
            "_currDateTimeInDataFetchStatus": 1,
            "CheckIsScreenActive": True,
            "_checkIsScreenActiveInDataFetchStatus": 1,
            "IsRenderMapActive": True,
            "_isRenderMapActiveInDataFetchStatus": 1,
        }

    @staticmethod
    def _client_variables(route_code="Blue"):
        return {
            "SGHO_RouteColorCode": _SGH_ROUTE_COLORS,
            "SelectedRoute": route_code,
            "NTU_RouteColorCode": _ROUTE_COLORS,
        }

    def get_live_buses(self, route_code: CampusRoute = "Blue") -> BusPositions:
        "Get current live vehicle positions for one NTU campus shuttle route. An empty list means no positions were reported in this snapshot; source timestamps may be unavailable."
        data, url = self._post(
            "DataActionGetActiveBusServicesData",
            "MainFlow.Shuttle",
            screen_variables=dict(self._empty_map_variables(), RouteId=route_code),
            client_variables=self._client_variables(route_code),
        )
        buses, count, timestamp = parser.bus_positions(data)
        return BusPositions(
            retrieved_at=self._now(),
            source_urls=[url],
            route_code=route_code,
            reported_bus_count=count,
            source_timestamp=timestamp,
            buses=buses,
        )

    def list_routes(self) -> Routes:
        "List public NTU shuttle routes and their published display colors. This does not include route path geometry."
        route_data, route_url = self._post(
            "DataActionGetRoutesList",
            "MainFlow.Shuttle",
            screen_variables=self._empty_map_variables(),
            client_variables=self._client_variables(),
        )
        color_data, color_url = self._post(
            "GetRoutesCodejson", "MainFlow.Shuttle", inputs={}
        )
        colors_text = color_data.get("Json")
        if not isinstance(colors_text, str):
            raise OmnibusError("NTU Omnibus returned no route-color data.")
        route_rows, colors = parser.routes(route_data, colors_text)
        return Routes(
            retrieved_at=self._now(),
            source_urls=[route_url, color_url],
            routes=route_rows,
            colors=colors,
        )

    def _stop_records(self, route_codes=None):
        codes = route_codes or _ROUTE_CODES
        if any(code not in _ROUTE_CODES for code in codes):
            raise OmnibusError(
                "Choose a campus shuttle route or a supported LTA service."
            )
        records: list[Stop] = []
        urls: list[str] = []
        retrieved_times: list[datetime] = []
        uncovered: list[str] = []
        all_cached = True
        for code in codes:
            # Share stop metadata across lookups without caching live estimates.
            # Route filters bound the size of the cache.
            with self._lock:
                if self._closed:
                    raise OmnibusError("The NTU Omnibus client is closed.")
                entry = self._stop_cache.get(code)
                if entry is None or monotonic() - entry[0] >= _STOP_CACHE_TTL_SECONDS:
                    if code in LTA_SERVICES:
                        stops, stop_urls, retrieved_at = self._lta.list_stops(code)
                    else:
                        data, url = self._post(
                            "DataActionGetPickupCheckPoints",
                            "MainFlow.Shuttle",
                            screen_variables=dict(
                                self._empty_map_variables(), RouteId=code
                            ),
                            client_variables=self._client_variables(code),
                        )
                        stops = parser.pickup_stops(data, code)
                        stop_urls, retrieved_at = (url,), self._now()
                    # A newly assembled route can use directory data already in cache.
                    age = max(0.0, (self._now() - retrieved_at).total_seconds())
                    entry = (monotonic() - age, retrieved_at, stops, stop_urls)
                    self._stop_cache[code] = entry
                    all_cached = False
                _, retrieved_at, stops, stop_urls = entry
                if not stops:
                    uncovered.append(code)
                records.extend(stop.model_copy(deep=True) for stop in stops)
                urls.extend(stop_urls)
                retrieved_times.append(retrieved_at)
        return (
            records,
            list(dict.fromkeys(urls)),
            min(retrieved_times),
            all_cached,
            uncovered,
        )

    def list_stops(
        self,
        query: Query = "",
        route_code: RouteFilter | None = None,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 20,
        offset: Annotated[int, Field(ge=0, strict=True)] = 0,
    ) -> Stops:
        "Search NTU shuttle and LTA bus stops by stop name or code, optionally limited to a route/service. Follow next_offset for more results."
        self._query(query)
        records, urls, retrieved_at, cached, uncovered = self._stop_records(
            [route_code] if route_code else None
        )
        filtered = self._filter_stops(records, query)
        page = filtered[offset : offset + limit]
        next_offset = offset + len(page) if offset + len(page) < len(filtered) else None
        return Stops(
            retrieved_at=retrieved_at,
            source_urls=urls,
            cached=cached,
            stops=page,
            total_count=len(filtered),
            next_offset=next_offset,
            routes_without_stop_data=uncovered,
        )

    @staticmethod
    def _filter_stops(stops: list[Stop], query: str) -> list[Stop]:
        query = query.casefold().strip()
        return [
            stop
            for stop in stops
            if query in stop.name.casefold() or query in stop.stop_code.casefold()
        ]

    @staticmethod
    def _query(query):
        if (
            not isinstance(query, str)
            or len(query) > 120
            or any(ord(c) < 32 or ord(c) == 127 for c in query)
        ):
            raise OmnibusError(
                "Use at most 120 search characters without control characters."
            )

    def get_arrivals(
        self,
        route_filter: RouteFilter | None = None,
        stop_query: Query = "",
        source: ArrivalSource = "all",
    ) -> Arrivals:
        "Get arrival estimates for NTU shuttles and LTA services 179, 179A, 179B, and 199. Filter by route and stop name or code. A call can fetch up to 20 matching route-stop pairs. LTA estimates come from ArriveLah. Missing estimates are null."
        self._query(stop_query)
        if source not in {"all", "shuttle", "lta"}:
            raise OmnibusError("Choose all, shuttle, or lta arrival sources.")
        codes = list(
            CAMPUS_ROUTES
            if source == "shuttle"
            else LTA_SERVICES
            if source == "lta"
            else CAMPUS_ROUTES + LTA_SERVICES
        )
        if route_filter:
            if route_filter not in codes:
                raise OmnibusError(
                    "The selected route does not match the arrival source; choose the matching shuttle or lta source."
                )
            codes = [route_filter]
        stops, source_urls, _, _, uncovered = self._stop_records(codes)
        stops = self._filter_stops(stops, stop_query)
        if len(stops) > 20:
            raise OmnibusError(
                "More than 20 stops match this request. Choose one route or a more specific stop name for live arrivals."
            )
        shuttle_rows: list[ShuttleArrival] = []
        lta_rows: list[LtaArrival] = []
        predictions_by_stop = {}
        for stop in stops:
            if stop.is_lta_service:
                if stop.stop_code not in predictions_by_stop:
                    predictions, url = self._lta.predictions(stop.stop_code)
                    predictions_by_stop[stop.stop_code] = predictions
                    source_urls.append(url)
                estimates = predictions_by_stop[stop.stop_code].get(stop.route_code, ())
                lta_rows.append(self._lta.arrival(stop, estimates))
                continue
            data, url = self._post(
                "GetETAAndNextETA_FMS",
                "MainFlow.Shuttle",
                inputs={"BusStopCode": stop.stop_code, "RouteCode": stop.route_code},
            )
            shuttle_rows.append(parser.stop_arrival(data, stop))
            source_urls.append(url)
        return Arrivals(
            retrieved_at=self._now(),
            source_urls=list(dict.fromkeys(source_urls)),
            route_filter=route_filter,
            stop_query=stop_query,
            shuttle_arrivals=shuttle_rows,
            lta_arrivals=lta_rows,
            routes_without_stop_data=uncovered,
        )

    def get_service_status(self, route_code: CampusRoute = "Blue") -> ServiceStatus:
        "Get the published first/last bus schedule, public-holiday/special-day flags, and temporary notices for an NTU campus shuttle route."
        schedule_data, schedule_url = self._post(
            "GetRoutesMinMax", "MainFlow.Shuttle", inputs={"RouteCode": route_code}
        )
        special_data, special_url = self._post(
            "CheckPHSpecialDay", "MainFlow.Shuttle", inputs={"RouteCode": route_code}
        )
        message_data, message_url = self._post(
            "GetTempMessages", "MainFlow.Shuttle", inputs={}
        )
        try:
            schedules = parser.schedules(schedule_data, route_code)
            result = message_data["Result"]
            if not isinstance(result, dict):
                raise TypeError
            is_local = schedule_data["IsFromLocalDB"]
            is_holiday = special_data["IsTodayPublicHoliday"]
            is_special = special_data["IsTodaySpecialDay"]
            has_message = result["IsShowTemp"]
            for value in (is_local, is_holiday, is_special, has_message):
                if type(value) is not bool:
                    raise TypeError
        except (KeyError, TypeError):
            raise OmnibusError(
                "NTU Omnibus returned an unexpected service-status response."
            ) from None
        return ServiceStatus(
            retrieved_at=self._now(),
            source_urls=[schedule_url, special_url, message_url],
            route_code=route_code,
            schedules=schedules,
            schedule_from_local_db=is_local,
            is_public_holiday=is_holiday,
            is_special_day=is_special,
            special_day_notice=parser.optional_text(
                special_data.get("SpecialDayTextVal")
            ),
            has_temporary_message=has_message,
            temporary_message=parser.optional_text(result.get("TempMessageContent")),
            no_active_bus_message=parser.optional_text(result.get("MsgNoActiveBus")),
            no_operations_message=parser.optional_text(result.get("MsgNoOperations")),
        )


__all__ = [
    "OmnibusClient",
    "_ALLOWED_HOSTS",
    "_ASSETS",
    "_BASE",
    "_CALL_PATTERN",
    "_MAX_ATTEMPTS",
    "_MAX_RESPONSE_BYTES",
    "_ORIGIN",
    "_ROUTE_CODES",
    "_ROUTE_COLORS",
    "_SGH_ROUTE_COLORS",
    "_STOP_CACHE_TTL_SECONDS",
]
