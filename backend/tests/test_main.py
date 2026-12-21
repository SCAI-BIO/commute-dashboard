from fastapi.testclient import TestClient
import pytest

from app.clients.llm_client import LLMClientError
from app.main import app
from app.settings import _reset_backend_settings_for_tests


client = TestClient(app)


def _registered_paths(routes) -> set[str]:
    paths: set[str] = set()
    for route in routes:
        path = getattr(route, "path", None)
        if path is not None:
            paths.add(path)
        included_router = getattr(route, "original_router", None)
        if included_router is not None:
            paths.update(_registered_paths(included_router.routes))
    return paths


@pytest.fixture(autouse=True)
def _clear_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BACKEND_BASIC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_PASSWORD", raising=False)
    _reset_backend_settings_for_tests()


def test_health_endpoint() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_endpoint_is_public() -> None:
    response = client.get("/api/version")

    assert response.status_code == 200
    assert response.json() == {"version": "development"}


def test_version_endpoint_auth_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "dashboard-password")

    response = client.get("/api/version")

    assert response.status_code == 200
    assert response.json() == {"version": "development"}


def test_commute_route_explain_propagates_llm_errors(monkeypatch) -> None:
    routes_response = client.get("/api/prediction-routes")
    assert routes_response.status_code == 200
    route = next(
        route for route in routes_response.json()["routes"] if route["id"] == "commute-ndd-demo"
    )
    defaults = {feature["id"]: feature["default"] for feature in route["features"]}

    def _raise_llm_error(*_args, **_kwargs):
        raise LLMClientError("Prediction explanation unavailable: upstream LLM HTTP 500.")

    monkeypatch.setattr(
        "app.services.llm_summary_service.generate_commute_ndd_summary",
        _raise_llm_error,
    )

    response = client.post(
        "/api/prediction-routes/commute-ndd-demo/explain",
        json={"features": defaults},
    )

    assert response.status_code == 502
    assert "Prediction explanation unavailable" in response.json()["detail"]


def test_auth_status_endpoint_reports_disabled_by_default() -> None:
    response = client.get("/api/auth/status")

    assert response.status_code == 200
    assert response.json() == {"auth_enabled": False}


def test_auth_status_endpoint_reports_enabled_when_credentials_are_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "dashboard-password")

    response = client.get("/api/auth/status")

    assert response.status_code == 200
    assert response.json() == {"auth_enabled": True}


def test_prediction_routes_endpoint_requires_basic_auth_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "dashboard-password")

    response = client.get("/api/prediction-routes")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials."
    # The 401 intentionally omits the WWW-Authenticate header: the SPA renders
    # its own login view, and that header would trigger the browser's native
    # Basic Auth dialog on top of it.
    assert "www-authenticate" not in response.headers


def test_prediction_routes_endpoint_accepts_valid_basic_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "dashboard-password")

    response = client.get("/api/prediction-routes", auth=("dashboard-user", "dashboard-password"))

    assert response.status_code == 200
    assert [route["id"] for route in response.json()["routes"]] == ["commute-ndd-demo"]


def test_auth_status_endpoint_reports_misconfiguration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")

    response = client.get("/api/auth/status")

    assert response.status_code == 500
    assert "misconfigured" in response.json()["detail"]


def test_legacy_prediction_and_feature_endpoints_are_absent() -> None:
    registered_paths = _registered_paths(app.routes)
    for path in ("/api/predict", "/api/explain", "/api/features", "/api/tsne"):
        assert path not in registered_paths

    assert client.get("/api/features").status_code == 404
    assert client.post("/api/predict", json={}).status_code == 404
    assert client.post("/api/explain", json={}).status_code == 404
    assert client.get("/api/tsne").status_code == 404


def test_treatment_plan_endpoints_are_absent() -> None:
    registered_paths = _registered_paths(app.routes)
    assert not any(path.startswith("/api/treatment-plans") for path in registered_paths)
    assert "/api/patients/{patient_id}/treatment-plans" not in registered_paths

    assert client.get("/api/treatment-plans/plan-id").status_code == 404
    assert client.post("/api/treatment-plans/plan-id/predict").status_code == 404
    assert client.post("/api/patients/patient-id/treatment-plans", json={}).status_code == 404
    assert client.get("/api/patients/patient-id/treatment-plans").status_code == 404
