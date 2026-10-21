"""Boundary tests: real application and ORS adapter; only external HTTP is substituted."""
import json
from copy import deepcopy
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

SECRET = "test-private-key-never-visible"
REQUEST = {
    "origin": {"id": "a", "label": "Trafalgar Square", "lon": -0.1281, "lat": 51.508},
    "destination": {"id": "b", "label": "British Museum", "lon": -0.1269, "lat": 51.5194},
    "profile": {"max_incline_pct": 6, "min_width_m": 0.9, "max_kerb_m": 0.03},
}
ROUTE_RESPONSE = {
    "type": "FeatureCollection",
    "features": [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-0.1281, 51.508], [-0.1269, 51.5194]]},
                  "properties": {"summary": {"distance": 1560.4, "duration": 1680.0},
                                 "segments": [{"steps": [{"instruction": "Head north", "distance": 100, "duration": 80}]}]}}],
    "metadata": {"engine": {"version": "test"}},
}


@contextmanager
def application(handler=None, key=SECRET):
    from london_nav.app import create_app
    from london_nav.config import Settings
    from london_nav.ors import OrsGateway
    settings = Settings(ors_api_key=key, _env_file=None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler or (lambda r: httpx.Response(200, json=ROUTE_RESPONSE))))
    gateway = OrsGateway(settings, client)
    with TestClient(create_app(settings, gateway)) as app:
        yield app


def test_ors_coordinate_order_and_constraints():
    def upstream(request):
        assert request.url.host == "api.openrouteservice.org"
        assert request.url.path == "/v2/directions/wheelchair/geojson"
        assert request.headers["Authorization"] == SECRET
        body = json.loads(request.content)
        assert body["coordinates"] == [[-0.1281, 51.508], [-0.1269, 51.5194]]
        assert "steps" in body["options"]["avoid_features"]
        assert body["options"]["profile_params"]["restrictions"] == {"maximum_incline": 6, "minimum_width": 0.9, "maximum_sloped_kerb": 0.03}
        return httpx.Response(200, json=ROUTE_RESPONSE)
    with application(upstream) as app:
        response = app.post("/api/routes", json=REQUEST)
        assert response.status_code == 200
        data = response.json()
        assert data["routes"][0]["distance_m"] == 1560.4
        assert data["routes"][0]["duration_s"] == 1680
        assert data["dynamic_data_checked"] is False
        assert data["routes"][0]["geometry"]["type"] == "LineString"
        assert SECRET not in response.text


def test_geocoder_requires_selection_and_filters_outside_area():
    features = [{"properties": {"gid": str(i), "label": label}, "geometry": {"type": "Point", "coordinates": coords}}
                for i, (label, coords) in enumerate([("Museum A", [-0.12, 51.51]), ("Museum B", [-0.13, 51.52]), ("Paris", [2.35, 48.86])])]
    with application(lambda r: httpx.Response(200, json={"features": features})) as app:
        response = app.get("/api/places", params={"q": "museum"})
        assert response.status_code == 200
        assert [p["label"] for p in response.json()["places"]] == ["Museum A", "Museum B"]
        assert response.json()["requires_selection"] is True


@pytest.mark.parametrize("status,body", [(200, {"features": []}), (404, {"error": {"code": 2010, "message": SECRET}})])
def test_no_route_does_not_fabricate_geometry(status, body):
    with application(lambda r: httpx.Response(status, json=body)) as app:
        response = app.post("/api/routes", json=REQUEST)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "no_route"
        assert "geometry" not in response.text
        assert SECRET not in response.text


@pytest.mark.parametrize("status,expected", [(401, "provider_auth"), (403, "provider_auth"), (429, "provider_rate_limit"), (500, "provider_unavailable")])
def test_provider_errors_are_sanitized(status, expected):
    with application(lambda r: httpx.Response(status, text=SECRET)) as app:
        response = app.post("/api/routes", json=REQUEST)
        assert response.json()["error"]["code"] == expected
        assert SECRET not in response.text


def test_missing_key_keeps_page_usable():
    with application(key="") as app:
        assert app.get("/").status_code == 200
        assert app.get("/api/status").json()["ors_configured"] is False
        response = app.post("/api/routes", json=REQUEST)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "missing_key"


@pytest.mark.parametrize("change", [
    {"origin": {"id": "x", "label": "Paris", "lon": 2.35, "lat": 48.86}},
    {"profile": {"min_width_m": -1}},
    {"profile": {"max_incline_pct": 999}},
    {"profile": {"avoid_steps": False}},
    {"destination": REQUEST["origin"]},
])
def test_invalid_request_never_calls_provider(change):
    def upstream(r):
        pytest.fail("Invalid request must not spend API quota")
    with application(upstream) as app:
        assert app.post("/api/routes", json={**REQUEST, **change}).status_code == 422


def test_timeout_returns_actionable_error():
    def upstream(r):
        raise httpx.ReadTimeout("contains " + SECRET)
    with application(upstream) as app:
        response = app.post("/api/routes", json=REQUEST)
        assert response.status_code == 504
        assert SECRET not in response.text


def test_malformed_provider_result_rejected():
    with application(lambda r: httpx.Response(200, json={"features": [{"geometry": {"type": "Point", "coordinates": [-0.12, 51.51]}}]})) as app:
        assert app.post("/api/routes", json=REQUEST).status_code == 502


def test_private_files_are_not_served():
    with application() as app:
        for path in ["/.env", "/api/.env", "/api/api.md", "/static/../../api/api.md"]:
            assert app.get(path).status_code == 404
        assert SECRET not in app.get("/api/status").text


@pytest.mark.parametrize("segments", [[None], [{"steps": None}], {"unexpected": "value"}])
def test_malformed_provider_steps_return_sanitized_error(segments):
    payload = deepcopy(ROUTE_RESPONSE)
    payload["features"][0]["properties"]["segments"] = segments
    with application(lambda r: httpx.Response(200, json=payload)) as app:
        response = app.post("/api/routes", json=REQUEST)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "invalid_provider_response"
