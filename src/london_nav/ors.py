from .localization import t
import math
from datetime import datetime, timezone

import httpx
from pydantic import ValidationError

from .config import Settings
from .schemas import LONDON_BOUNDS, Instruction, Place, Route, RouteRequest

BASE_URL = "https://api.openrouteservice.org"


class ProviderError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


def malformed():
    return ProviderError("invalid_provider_response", t('路线服务返回的数据不完整，请稍后重试。'), 502)


def offset_m(lon, lat, point):
    a, b = math.radians(lat), math.radians(point[1])
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(point[0] - lon) / 2) ** 2
    return round(6371000 * 2 * math.asin(math.sqrt(min(1, max(0, h)))), 1)


class OrsGateway:
    """Fixed-origin provider; injectable HTTP client supports alternate transports."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings, self.client = settings, client

    async def request(self, method, path, **kwargs):
        if not self.settings.ors_configured:
            raise ProviderError("missing_key", t('请先在 api/.env 中填写 ORS_API_KEY，然后重启网站。'), 503)
        try:
            response = await self.client.request(
                method, BASE_URL + path, headers={
                    "Authorization": self.settings.ors_api_key.get_secret_value().strip(),
                    "User-Agent": "LondonWheelchairLocal/0.1",
                }, timeout=25, follow_redirects=False, **kwargs,
            )
        except httpx.TimeoutException:
            raise ProviderError("provider_timeout", t('路线服务响应超时，请稍后重试。'), 504) from None
        except httpx.HTTPError:
            raise ProviderError("provider_unavailable", t('暂时无法连接路线服务，请检查网络后重试。'), 502) from None
        if response.status_code in (401, 403):
            raise ProviderError("provider_auth", t('ORS 密钥无效或该接口未获授权，请检查账号配置。'), 502)
        if response.status_code == 429:
            raise ProviderError("provider_rate_limit", t('ORS 请求额度或频率已达限制，请稍后再试。'), 429)
        if response.status_code == 404:
            raise ProviderError("no_route", t('没有找到符合当前条件的路线。请检查选点或调整你能接受的通行条件。'), 404)
        if response.status_code >= 500:
            raise ProviderError("provider_unavailable", t('路线服务暂时不可用，请稍后重试。'), 502)
        if response.status_code >= 400:
            raise ProviderError("provider_rejected", t('路线服务无法处理当前选点或条件，请检查后重试。'), 422)
        if response.status_code != 200:
            raise malformed()
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (ValueError, TypeError):
            raise malformed() from None

    async def geocode(self, query: str) -> list[Place]:
        west, south, east, north = LONDON_BOUNDS
        data = await self.request("GET", "/geocode/search", params={
            "text": query, "size": 6, "boundary.country": "GB",
            "boundary.rect.min_lon": west, "boundary.rect.min_lat": south,
            "boundary.rect.max_lon": east, "boundary.rect.max_lat": north,
            "focus.point.lon": -0.1276, "focus.point.lat": 51.5072,
        })
        features = data.get("features")
        if not isinstance(features, list):
            raise malformed()
        places = []
        for item in features:
            try:
                props, coords = item["properties"], item["geometry"]["coordinates"]
                places.append(Place(id=str(props["gid"]), label=props["label"], lon=coords[0], lat=coords[1]))
            except (KeyError, TypeError, IndexError, ValidationError):
                continue
        return places

    async def directions(self, request: RouteRequest) -> dict:
        restrictions = {}
        for field, name in [("max_incline_pct", "maximum_incline"), ("min_width_m", "minimum_width"), ("max_kerb_m", "maximum_sloped_kerb")]:
            value = getattr(request.profile, field)
            if value is not None and request.travel_mode == "wheelchair":
                restrictions[name] = value
        options = {"avoid_features": ["ferries"] if request.travel_mode == "taxi" else ["steps", "ferries"]}
        if restrictions:
            options["profile_params"] = {"restrictions": restrictions}
        profile = {"wheelchair": "wheelchair", "walking": "foot-walking", "taxi": "driving-car"}[request.travel_mode]
        data = await self.request("POST", f"/v2/directions/{profile}/geojson", json={
            "coordinates": [[request.origin.lon, request.origin.lat], [request.destination.lon, request.destination.lat]],
            "options": options, "instructions": True, "language": "en", "units": "m",
        })
        features = data.get("features")
        if not isinstance(features, list):
            raise malformed()
        if not features:
            raise ProviderError("no_route", t('没有找到符合当前条件的路线，请重新选择地点或检查通行条件。'), 404)
        routes = []
        try:
            for i, feature in enumerate(features):
                props, geometry = feature["properties"], feature["geometry"]
                summary = props["summary"]
                segments = props.get("segments", [])
                if not isinstance(segments, list):
                    raise malformed()
                instructions = []
                for segment in segments:
                    if not isinstance(segment, dict) or not isinstance(segment.get("steps", []), list):
                        raise malformed()
                    for step in segment.get("steps", []):
                        instructions.append(Instruction(text=step["instruction"], distance_m=step["distance"]))
                routes.append(Route(
                    id=f"ors-{i}", travel_mode=request.travel_mode, geometry=geometry, distance_m=summary["distance"], duration_s=summary["duration"],
                    instructions=instructions,
                    applied_constraints={"avoid_steps": request.travel_mode != "taxi", "avoid_ferries": True, **restrictions},
                    start_offset_m=offset_m(request.origin.lon, request.origin.lat, geometry["coordinates"][0]),
                    end_offset_m=offset_m(request.destination.lon, request.destination.lat, geometry["coordinates"][-1]),
                ))
        except (KeyError, TypeError, IndexError, ValueError, ValidationError):
            raise malformed() from None
        return {"routes": [r.model_dump() for r in routes], "dynamic_data_checked": False,
                "queried_at": datetime.now(timezone.utc).isoformat(),
                "source": {"name": "openrouteservice / OpenStreetMap", "url": "https://openrouteservice.org/"},
                "limitations": [t('尚未检查实时施工、封路或电梯状态。'), t('坡度、路宽和路缘信息可能缺失；设置限制不代表沿途均已核实。'), t('终点为附近路网位置，建筑无障碍入口与最后一段通行仍需确认。'), t('时间为路线服务估计，未针对个人速度校准。')]}
