import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.patient_features import (
    PatientFeatureValidationError,
    _reset_patient_feature_catalog_for_tests,
    get_patient_feature_catalog,
    validate_patient_feature_values,
)
from app.io.feature_loader import _reset_feature_loader_for_tests
from app.main import app
from app.persistence.database import _reset_database_for_tests, get_session_factory
from app.persistence.patient_repository import PatientRepository
from app.predictions.base import RouteDescriptor, RouteNotFoundError
from app.predictions.commute_ndd_provider import CommuteNddProvider
from app.predictions.config import (
    PredictionRoutesConfig,
    RouteConfig,
    load_prediction_routes_config,
)
from app.predictions.demo_provider import InProcessDemoProvider
from app.predictions.features import FeatureSchema
from app.predictions.patient_inputs import (
    PatientInputMappingError,
    PatientInputSource,
    build_route_patient_input_bridge,
)
from app.predictions.providers import ProviderRegistry, _reset_provider_registry_for_tests
from app.predictions.registry import (
    PredictionRouteRegistry,
    _reset_prediction_route_registry_for_tests,
)
from app.settings import _reset_backend_settings_for_tests
from app.utils.datetime import age_on_date


TEST_PROVIDER_ID = "test_patient_route"

SUBSET_SPECS = [
    {
        "id": "sex_at_birth",
        "label": "Sex at birth",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "Male", "value": 0},
            {"label": "Female", "value": 1},
            {"label": "Other", "value": 2},
        ],
    },
    {
        "id": "phq9",
        "label": "PHQ-9",
        "dtype": "numeric",
        "default": 18,
        "min": 0,
        "max": 27,
        "step": 1,
    },
]

ALIAS_SPECS = [
    {
        "id": "sex",
        "label": "Sex",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "Male", "value": 0},
            {"label": "Female", "value": 1},
            {"label": "Other", "value": 2},
        ],
    },
    {
        "id": "covid_severity",
        "label": "COVID severity",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "None", "value": 0},
            {"label": "Mild", "value": 1},
            {"label": "Moderate", "value": 2},
            {"label": "Severe", "value": 3},
        ],
    },
    {
        "id": "age",
        "label": "Age",
        "dtype": "numeric",
        "default": 40,
        "min": 18,
        "max": 100,
        "step": 1,
    },
    {
        "id": "months",
        "label": "Months since COVID",
        "dtype": "numeric",
        "default": 0,
        "min": 0,
        "max": 36,
        "step": 1,
        "required": False,
    },
]

ALIAS_MAPPING = {
    "sex": {"kind": "patient_feature", "id": "sex_at_birth"},
    "covid_severity": {"kind": "patient_feature", "id": "covid_infection_severity"},
    "age": {"kind": "derived", "from": "date_of_birth", "transform": "age"},
    "months": {"kind": "patient_feature", "id": "months_since_covid"},
}


class StubRoute:
    def __init__(self, descriptor: RouteDescriptor) -> None:
        self.descriptor = descriptor

    def predict(self, values: dict[str, Any]) -> list[Any]:
        return []


class IncrementPhq9Resolver:
    mapping = {"phq9": PatientInputSource(kind="patient_feature", id="phq9")}

    def resolve(self, patient: Any) -> dict[str, Any]:
        return {"phq9": patient.clinical_data.clinical_features["phq9"] + 1}


class TestPatientRouteProvider:
    provider_id = TEST_PROVIDER_ID

    def validate_config(self, config: dict[str, Any]) -> None:
        if "specs" in config and not isinstance(config["specs"], list):
            raise ValueError("specs must be a list.")

    def build(self, route_config: RouteConfig) -> StubRoute:
        features = [
            FeatureSchema.model_validate(spec)
            for spec in route_config.config.get("specs", [])
        ]
        route = StubRoute(
            RouteDescriptor(
                id=route_config.id,
                label=route_config.label,
                description=route_config.description,
                features=features,
            )
        )
        if route_config.id == "patient-resolver":
            route.patient_input_resolver = IncrementPhq9Resolver()
        return route


def _route_config_payload() -> dict[str, Any]:
    return {
        "routes": [
            {
                "id": "patient-subset",
                "label": "Patient subset",
                "provider": TEST_PROVIDER_ID,
                # Declaring an empty mapping opts in and keeps identity matching.
                "patient_inputs": {},
                "config": {"specs": SUBSET_SPECS},
            },
            {
                "id": "patient-alias",
                "label": "Patient alias",
                "provider": TEST_PROVIDER_ID,
                "patient_inputs": ALIAS_MAPPING,
                "config": {"specs": ALIAS_SPECS},
            },
            {
                "id": "patient-resolver",
                "label": "Patient resolver",
                "provider": TEST_PROVIDER_ID,
                "patient_inputs": {"phq9": {"kind": "patient_feature", "id": "phq9"}},
                "config": {"specs": SUBSET_SPECS[1:]},
            },
            {
                "id": "patient-invalid",
                "label": "Patient invalid",
                "provider": TEST_PROVIDER_ID,
                "patient_inputs": {
                    "phq9": {"kind": "patient_feature", "id": "does_not_exist"}
                },
                "config": {"specs": SUBSET_SPECS[1:]},
            },
            {
                "id": "patient-legacy-only",
                "label": "Legacy-only route",
                "provider": TEST_PROVIDER_ID,
                "config": {"specs": SUBSET_SPECS[1:]},
            },
        ]
    }


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    config_path = tmp_path / "prediction_routes.json"
    config_path.write_text(json.dumps(_route_config_payload()), encoding="utf-8")

    monkeypatch.setenv("BACKEND_DATABASE_URL", f"sqlite:///{tmp_path / 'test.sqlite3'}")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "clinician")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "password")
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", str(config_path))
    monkeypatch.delenv("FEATURES_CONFIG_PATH", raising=False)

    _reset_backend_settings_for_tests()
    _reset_feature_loader_for_tests()
    _reset_patient_feature_catalog_for_tests()
    _reset_database_for_tests()
    _reset_provider_registry_for_tests()
    from app.predictions.providers import get_default_provider_registry

    get_default_provider_registry().register(TestPatientRouteProvider())
    _reset_prediction_route_registry_for_tests()

    with TestClient(app) as test_client:
        yield test_client

    _reset_backend_settings_for_tests()
    _reset_feature_loader_for_tests()
    _reset_patient_feature_catalog_for_tests()
    _reset_database_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()


def _auth() -> tuple[str, str]:
    return ("clinician", "password")


def _patient_payload(*, sex_at_birth: int = 2, phq9: int = 18) -> dict[str, Any]:
    return {
        "first_name": "Ada",
        "last_name": "Lovelace",
        "clinical_data": {
            "date_of_birth": "1985-12-10",
            "diagnosis": "F33.1",
            "clinical_features": {
                "sex_at_birth": sex_at_birth,
                "phq9": phq9,
                "duration_months": 8,
                "previous_failures": 1,
                "sleep_severity": 1,
                "substance_use": 0,
                "comorbid_anxiety": 1,
            },
            "genetics": {"available": False},
            "proteomics": {"available": False},
        },
    }


def _create_patient(client: TestClient, **kwargs: Any) -> dict[str, Any]:
    response = client.post("/api/patients", json=_patient_payload(**kwargs), auth=_auth())
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Canonical catalog
# ---------------------------------------------------------------------------


def test_catalog_covers_legacy_patient_and_route_features_without_treatment_fields() -> None:
    catalog = get_patient_feature_catalog()
    ids = set(catalog.ids())

    legacy_clinical = {
        "sex_at_birth",
        "phq9",
        "duration_months",
        "previous_failures",
        "sleep_severity",
        "substance_use",
        "comorbid_anxiety",
    }
    commute_route_features = {
        "age",
        "sex_at_birth",
        "covid_infection_severity",
        "months_since_covid",
        "diabetes",
        "hypertension",
        "cardiovascular_disease",
        "chronic_kidney_disease",
        "immunosuppression",
        "bmi",
        "physical_activity_minutes_per_week",
        "smoking_status",
        "alcohol_units_per_week",
        "diet_quality",
        "cognitive_activity",
        "sleep_hours",
    }
    assert legacy_clinical <= ids
    assert commute_route_features <= ids
    assert {"medications", "adherence", "sertraline_mg", "adherence_pct"}.isdisjoint(ids)

    age = catalog.get("age")
    assert (age.storage, age.derived_from, age.transform) == (
        "derived",
        "date_of_birth",
        "age",
    )
    assert catalog.get("date_of_birth").storage == "demographic"
    assert catalog.get("diagnosis").storage == "demographic"


def test_create_keeps_legacy_clinical_defaults_and_does_not_store_derived_age() -> None:
    values = validate_patient_feature_values({}, include_defaults=True)

    assert set(values) == {
        "sex_at_birth",
        "phq9",
        "duration_months",
        "previous_failures",
        "sleep_severity",
        "substance_use",
        "comorbid_anxiety",
    }
    assert "age" not in values
    assert "covid_infection_severity" not in values


def test_patient_feature_validation_rejects_unknown_derived_and_bad_values() -> None:
    with pytest.raises(PatientFeatureValidationError, match="Unknown clinical values"):
        validate_patient_feature_values({"nope": 1})
    with pytest.raises(PatientFeatureValidationError, match="derived"):
        validate_patient_feature_values({"age": 40})
    with pytest.raises(PatientFeatureValidationError, match="must be numeric"):
        validate_patient_feature_values({"phq9": "high"})
    with pytest.raises(PatientFeatureValidationError, match="between 0 and 27"):
        validate_patient_feature_values({"phq9": 100})
    with pytest.raises(PatientFeatureValidationError, match="invalid categorical"):
        validate_patient_feature_values({"sleep_severity": 9})


# ---------------------------------------------------------------------------
# Patient update path
# ---------------------------------------------------------------------------


def test_create_patient_accepts_and_returns_new_canonical_features(client: TestClient) -> None:
    payload = _patient_payload()
    payload["clinical_data"]["clinical_features"]["covid_infection_severity"] = 2
    payload["clinical_data"]["clinical_features"]["bmi"] = 24.5

    response = client.post("/api/patients", json=payload, auth=_auth())

    assert response.status_code == 201, response.text
    features = response.json()["clinical_data"]["clinical_features"]
    assert features["covid_infection_severity"] == 2
    assert features["bmi"] == 24.5
    assert features["phq9"] == 18


def test_patch_patient_updates_names_demographics_and_merges_clinical_features(
    client: TestClient,
) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={
            "last_name": "Byron",
            "date_of_birth": "2000-01-01",
            "diagnosis": "F41.1",
            "clinical_features": {
                "covid_infection_severity": 3,
                "months_since_covid": 12,
                "bmi": 27.5,
            },
        },
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["last_name"] == "Byron"
    assert body["clinical_data"]["date_of_birth"] == "2000-01-01"
    assert body["clinical_data"]["diagnosis"] == "F41.1"
    assert body["clinical_data"]["clinical_features"]["covid_infection_severity"] == 3
    assert body["clinical_data"]["clinical_features"]["months_since_covid"] == 12
    assert body["clinical_data"]["clinical_features"]["bmi"] == 27.5
    # Existing values are preserved by the partial merge.
    assert body["clinical_data"]["clinical_features"]["phq9"] == 18

    persisted = client.get(f"/api/patients/{patient['id']}", auth=_auth())
    assert persisted.json()["clinical_data"]["clinical_features"]["bmi"] == 27.5


@pytest.mark.parametrize(
    ("features", "message"),
    [
        ({"unknown_feature": 1}, "Unknown clinical values"),
        ({"phq9": "high"}, "must be numeric"),
        ({"previous_failures": 10}, "between 0 and 5"),
        ({"sleep_severity": 9}, "invalid categorical"),
        ({"age": 50}, "derived"),
        ({"date_of_birth": "2000-01-01"}, "demographic"),
    ],
)
def test_patch_patient_rejects_invalid_feature_updates_with_400(
    client: TestClient,
    features: dict[str, Any],
    message: str,
) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"clinical_features": features},
        auth=_auth(),
    )

    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_patch_patient_rejects_out_of_range_derived_age_with_400(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"date_of_birth": "2015-01-01"},
        auth=_auth(),
    )

    assert response.status_code == 400
    assert "Derived age must be between" in response.json()["detail"]


def test_patch_patient_requires_auth(client: TestClient) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={"clinical_features": {"phq9": 20}},
    )

    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Route mapping validation
# ---------------------------------------------------------------------------


def _breakdown_registry(
    *,
    patient_inputs: dict[str, Any] | None,
    features: list[FeatureSchema] | None = None,
    patient_input_defaults: bool = False,
) -> PredictionRouteRegistry:
    provider = TestPatientRouteProvider()
    providers = ProviderRegistry()
    providers.register(provider)
    config = PredictionRoutesConfig(
        routes=[
            RouteConfig(
                id="route",
                label="Route",
                provider=TEST_PROVIDER_ID,
                patient_inputs=patient_inputs,
                patient_input_defaults=patient_input_defaults,
                config={
                    "specs": [
                        feature.model_dump(exclude_none=True)
                        for feature in (
                            features
                            or [
                                FeatureSchema(
                                    id="phq9",
                                    label="PHQ-9",
                                    dtype="numeric",
                                    default=0,
                                    min=0,
                                    max=27,
                                    step=1,
                                )
                            ]
                        )
                    ]
                },
            )
        ]
    )
    return PredictionRouteRegistry(config, providers)


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        ({"not_a_feature": {"kind": "patient_feature", "id": "phq9"}}, "unknown feature"),
        (
            {"phq9": {"kind": "patient_feature", "id": "does_not_exist"}},
            "unknown canonical patient feature",
        ),
        ({"phq9": {"kind": "derived", "from": "diagnosis", "transform": "age"}}, "non-date"),
        ({"phq9": {"kind": "default", "value": 99}}, "invalid default source value"),
    ],
)
def test_invalid_mappings_make_only_that_route_unavailable(
    mapping: dict[str, Any],
    message: str,
) -> None:
    registry = _breakdown_registry(patient_inputs=mapping)

    assert registry.discovery()["routes"] == []
    assert "route" in registry.unavailable_routes()
    assert message in registry.unavailable_routes()["route"]
    with pytest.raises(RouteNotFoundError, match="unavailable"):
        registry.predict("route", {"phq9": 1})


def test_required_feature_without_source_is_an_invalid_mapping() -> None:
    feature = FeatureSchema(
        id="not_in_catalog",
        label="Not in catalog",
        dtype="numeric",
        default=1,
        min=0,
        max=10,
    )
    with pytest.raises(PatientInputMappingError, match="no source for required feature"):
        build_route_patient_input_bridge(
            RouteConfig(
                id="route",
                label="Route",
                provider=TEST_PROVIDER_ID,
                patient_inputs={},
            ),
            StubRoute(
                RouteDescriptor(
                    id="route",
                    label="Route",
                    features=[feature],
                )
            ),
            RouteDescriptor(id="route", label="Route", features=[feature]),
        )


def _bridge_for(feature: FeatureSchema, patient_inputs: dict[str, Any] | None = None):
    descriptor = RouteDescriptor(id="route", label="Route", features=[feature])
    return build_route_patient_input_bridge(
        RouteConfig(
            id="route",
            label="Route",
            provider=TEST_PROVIDER_ID,
            patient_inputs=patient_inputs or {},
        ),
        StubRoute(descriptor),
        descriptor,
    )


def test_incompatible_bounds_and_options_are_invalid_mappings() -> None:
    narrow = FeatureSchema(
        id="phq9",
        label="PHQ-9",
        dtype="numeric",
        default=0,
        min=0,
        max=10,
        step=1,
    )
    with pytest.raises(PatientInputMappingError, match="bounds"):
        _bridge_for(narrow)

    categorical = FeatureSchema(
        id="sex_at_birth",
        label="Sex at birth",
        dtype="categorical",
        default=0,
        options=[
            {"label": "Male", "value": 0},
            {"label": "Female", "value": 1},
        ],
        widget="select",
    )
    with pytest.raises(PatientInputMappingError, match="option value"):
        _bridge_for(categorical)

    wrong_type = FeatureSchema(
        id="phq9",
        label="PHQ-9",
        dtype="categorical",
        default="mild",
        options=[{"label": "Mild", "value": "mild"}],
        widget="select",
    )
    with pytest.raises(PatientInputMappingError, match="categorical"):
        _bridge_for(wrong_type)


def test_optional_feature_may_have_no_source() -> None:
    feature = FeatureSchema(
        id="not_in_catalog",
        label="Optional, not in catalog",
        dtype="numeric",
        default=1,
        min=0,
        max=10,
        required=False,
    )
    bridge = build_route_patient_input_bridge(
        RouteConfig(
            id="route",
            label="Route",
            provider=TEST_PROVIDER_ID,
            patient_inputs={},
        ),
        StubRoute(RouteDescriptor(id="route", label="Route", features=[feature])),
        RouteDescriptor(id="route", label="Route", features=[feature]),
    )

    assert bridge is not None
    assert bridge.mapping == {}


def test_explicit_default_source_counts_as_a_source() -> None:
    registry = _breakdown_registry(
        patient_inputs={"phq9": {"kind": "default", "value": 20}},
    )

    resolution = registry.resolve_patient_inputs(
        "route",
        type(
            "Patient",
            (),
            {
                "id": "patient-1",
                "clinical_data": type(
                    "ClinicalData", (), {"clinical_features": {}, "date_of_birth": None, "diagnosis": None}
                )(),
            },
        )(),
    )

    assert resolution.values == {"phq9": 20}
    assert resolution.missing == []
    assert resolution.sources["phq9"] == {"kind": "default", "value": 20}


def test_route_feature_defaults_can_fill_missing_patient_values_without_persisting() -> None:
    registry = _breakdown_registry(
        patient_inputs={},
        patient_input_defaults=True,
    )

    resolution = registry.resolve_patient_inputs(
        "route",
        type(
            "Patient",
            (),
            {
                "id": "patient-1",
                "clinical_data": type(
                    "ClinicalData", (), {"clinical_features": {}, "date_of_birth": None, "diagnosis": None}
                )(),
            },
        )(),
    )

    assert resolution.values == {"phq9": 0}
    assert resolution.missing == []
    assert resolution.sources["phq9"] == {
        "kind": "patient_feature",
        "id": "phq9",
        "default_applied": True,
        "value": 0,
    }


# ---------------------------------------------------------------------------
# Resolver endpoint
# ---------------------------------------------------------------------------


def test_resolver_returns_only_the_route_subset(client: TestClient) -> None:
    patient = _create_patient(client, sex_at_birth=2, phq9=18)

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-subset/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route_id"] == "patient-subset"
    assert body["patient_id"] == patient["id"]
    assert body["values"] == {"sex_at_birth": 2, "phq9": 18}
    assert body["missing"] == []
    assert body["sources"]["sex_at_birth"] == {
        "kind": "patient_feature",
        "id": "sex_at_birth",
    }


def test_resolver_resolves_aliases_derived_age_and_missing_inputs(client: TestClient) -> None:
    patient = _create_patient(client, sex_at_birth=1, phq9=18)

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-alias/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["values"] == {
        "sex": 1,
        "age": age_on_date(date(1985, 12, 10)),
    }
    missing = {entry["feature_id"]: entry for entry in body["missing"]}
    assert missing["covid_severity"] == {
        "feature_id": "covid_severity",
        "label": "COVID severity",
        "required": True,
    }
    assert missing["months"] == {
        "feature_id": "months",
        "label": "Months since COVID",
        "required": False,
    }
    assert body["sources"]["sex"] == {"kind": "patient_feature", "id": "sex_at_birth"}
    assert body["sources"]["age"] == {
        "kind": "derived",
        "from": "date_of_birth",
        "transform": "age",
    }


def test_resolver_uses_provider_resolver_without_mutating_the_patient(client: TestClient) -> None:
    patient = _create_patient(client, phq9=18)
    before = client.get(f"/api/patients/{patient['id']}", auth=_auth()).json()

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-resolver/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    assert response.json()["values"] == {"phq9": 19}
    after = client.get(f"/api/patients/{patient['id']}", auth=_auth()).json()
    assert after["clinical_data"]["clinical_features"] == before["clinical_data"]["clinical_features"]
    assert after["updated_at"] == before["updated_at"]


def test_resolver_returns_404_for_unknown_unavailable_and_non_patient_routes(
    client: TestClient,
) -> None:
    patient = _create_patient(client)
    base = f"/api/patients/{patient['id']}/routes"

    unknown = client.get(f"{base}/nope/inputs", auth=_auth())
    assert unknown.status_code == 404

    invalid = client.get(f"{base}/patient-invalid/inputs", auth=_auth())
    assert invalid.status_code == 404
    assert "unknown canonical patient feature" in invalid.json()["detail"]

    legacy_only = client.get(f"{base}/patient-legacy-only/inputs", auth=_auth())
    assert legacy_only.status_code == 404
    assert "does not declare patient input mappings" in legacy_only.json()["detail"]


def test_builtin_demo_route_resolves_patient_inputs_with_explicit_demo_defaults() -> None:
    config = load_prediction_routes_config(
        Path(__file__).resolve().parents[1] / "app" / "defaults" / "prediction_routes.json"
    )
    providers = ProviderRegistry()
    providers.register(InProcessDemoProvider())
    providers.register(CommuteNddProvider())
    registry = PredictionRouteRegistry(config, providers)

    date_of_birth = date(1985, 12, 10)
    patient = SimpleNamespace(
        id="demo-patient",
        clinical_data=SimpleNamespace(
            date_of_birth=date_of_birth,
            diagnosis="F33.1",
            clinical_features={
                "sex_at_birth": 1,
                "phq9": 18,
                "duration_months": 6,
                "previous_failures": 1,
                "sleep_severity": 1,
                "substance_use": 0,
                "comorbid_anxiety": 0,
            },
        ),
    )

    resolution = registry.resolve_patient_inputs("treatment-resistance-demo", patient)

    assert resolution.missing == []
    assert resolution.values["sex_at_birth"] == 1
    assert resolution.values["phq9"] == 18
    assert resolution.values["age"] == age_on_date(date_of_birth)
    assert resolution.values["sertraline_mg"] == 100
    assert resolution.values["adherence_pct"] == 80
    assert resolution.values["side_effects"] == 1
    assert resolution.sources["phq9"] == {"kind": "patient_feature", "id": "phq9"}
    assert resolution.sources["sertraline_mg"] == {"kind": "default", "value": 100}


def test_resolver_requires_auth_and_patient_scoping(client: TestClient) -> None:
    patient = _create_patient(client)

    unauthenticated = client.get(f"/api/patients/{patient['id']}/routes/patient-subset/inputs")
    assert unauthenticated.status_code == 401

    with get_session_factory()() as session:
        repository = PatientRepository(session)
        other = repository.create_patient(
            clinician_id="other-clinician",
            patient_values={"first_name": "Other", "last_name": "Clinician"},
            clinical_values={
                "date_of_birth": date(1980, 1, 1),
                "diagnosis": "F33.1",
                "clinical_features": {"phq9": 10, "sex_at_birth": 0},
                "genetics": {},
                "proteomics": {},
            },
        )
        other_id = other.id

    scoped = client.get(f"/api/patients/{other_id}/routes/patient-subset/inputs", auth=_auth())
    assert scoped.status_code == 404


def test_discovery_omits_route_with_invalid_mapping(client: TestClient) -> None:
    response = client.get("/api/prediction-routes", auth=_auth())

    assert response.status_code == 200
    route_ids = {route["id"] for route in response.json()["routes"]}
    assert "patient-subset" in route_ids
    assert "patient-alias" in route_ids
    assert "patient-invalid" not in route_ids
