import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.patient_features import (
    PatientFeatureValidationError,
    _reset_patient_feature_catalog_for_tests,
    get_patient_feature_catalog,
    validate_patient_feature_values,
)
from app.main import app
from app.persistence.database import _reset_database_for_tests, get_session_factory
from app.persistence.patient_repository import PatientRepository
from app.predictions.base import RouteDescriptor, RouteNotFoundError
from app.predictions.config import (
    PredictionRoutesConfig,
    RouteConfig,
)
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
            {"label": "Female", "value": 0},
            {"label": "Male", "value": 1},
        ],
    },
    {
        "id": "family_history",
        "label": "Family history of dementia or other neurodegenerative disease",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "No", "value": 0},
            {"label": "Yes", "value": 1},
        ],
    },
]

ALIAS_SPECS = [
    {
        "id": "sex",
        "label": "Sex",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "Female", "value": 0},
            {"label": "Male", "value": 1},
        ],
    },
    {
        "id": "social",
        "label": "Social interaction",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "No", "value": 0},
            {"label": "Yes", "value": 1},
        ],
    },
    {
        "id": "age",
        "label": "Age",
        "dtype": "numeric",
        "default": 70,
        "min": 18,
        "max": 100,
        "step": 1,
    },
    {
        "id": "vision",
        "label": "History of vision loss",
        "dtype": "categorical",
        "default": 0,
        "options": [
            {"label": "No", "value": 0},
            {"label": "Yes", "value": 1},
        ],
        "required": False,
        "widget": "select",
    },
]

ALIAS_MAPPING = {
    "sex": {"kind": "patient_feature", "id": "sex_at_birth"},
    "social": {"kind": "patient_feature", "id": "social_interaction"},
    "age": {"kind": "derived", "from": "date_of_birth", "transform": "age"},
    "vision": {"kind": "patient_feature", "id": "vision_loss"},
}


class StubRoute:
    def __init__(self, descriptor: RouteDescriptor) -> None:
        self.descriptor = descriptor

    def predict(self, values: dict[str, Any]) -> list[Any]:
        return []


class IncrementFamilyHistoryResolver:
    mapping = {
        "family_history": PatientInputSource(
            kind="patient_feature", id="family_history"
        )
    }

    def resolve(self, patient: Any) -> dict[str, Any]:
        return {
            "family_history": 1
            - patient.clinical_data.clinical_features["family_history"]
        }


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
            route.patient_input_resolver = IncrementFamilyHistoryResolver()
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
                "patient_inputs": {
                    "family_history": {
                        "kind": "patient_feature",
                        "id": "family_history",
                    }
                },
                "config": {"specs": SUBSET_SPECS[1:]},
            },
            {
                "id": "patient-invalid",
                "label": "Patient invalid",
                "provider": TEST_PROVIDER_ID,
                "patient_inputs": {
                    "family_history": {
                        "kind": "patient_feature",
                        "id": "does_not_exist",
                    }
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

    _reset_backend_settings_for_tests()
    _reset_patient_feature_catalog_for_tests()
    _reset_database_for_tests()
    _reset_provider_registry_for_tests()
    from app.predictions.providers import get_default_provider_registry

    get_default_provider_registry().register(TestPatientRouteProvider())
    _reset_prediction_route_registry_for_tests()

    with TestClient(app) as test_client:
        yield test_client

    _reset_backend_settings_for_tests()
    _reset_patient_feature_catalog_for_tests()
    _reset_database_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()


def _auth() -> tuple[str, str]:
    return ("clinician", "password")


def _patient_payload(
    *,
    sex_at_birth: int = 1,
    family_history: int = 0,
    social_interaction: int = 1,
) -> dict[str, Any]:
    return {
        "first_name": "Ada",
        "last_name": "Lovelace",
        "clinical_data": {
            "date_of_birth": "1965-12-10",
            "had_covid": True,
            "clinical_features": {
                "sex_at_birth": sex_at_birth,
                "family_history": family_history,
                "social_interaction": social_interaction,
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


def test_catalog_covers_canonical_route_features_without_legacy_or_treatment_fields() -> None:
    catalog = get_patient_feature_catalog()
    ids = set(catalog.ids())

    commute_route_features = {
        "age",
        "sex_at_birth",
        "family_history",
        "hypertension",
        "obesity",
        "high_cholesterol",
        "diabetes",
        "head_injury",
        "depression",
        "hearing_impairment",
        "hearing_aid",
        "smoking",
        "alcohol",
        "living_alone",
        "social_interaction",
        "physical_activity",
        "loneliness",
        "vision_loss",
        "education",
    }
    assert commute_route_features <= ids
    assert {"date_of_birth", "age"} <= ids
    assert {
        "phq9",
        "duration_months",
        "previous_failures",
        "sleep_severity",
        "substance_use",
        "comorbid_anxiety",
        "bmi",
        "cardiovascular_disease",
        "chronic_kidney_disease",
        "immunosuppression",
        "diagnosis",
        "covid_infection_severity",
        "months_since_covid",
    }.isdisjoint(ids)
    assert {"medications", "adherence", "sertraline_mg", "adherence_pct"}.isdisjoint(ids)

    age = catalog.get("age")
    assert (age.storage, age.derived_from, age.transform) == (
        "derived",
        "date_of_birth",
        "age",
    )
    assert catalog.get("date_of_birth").storage == "demographic"


def test_create_keeps_canonical_clinical_defaults_and_does_not_store_derived_age() -> None:
    values = validate_patient_feature_values({}, include_defaults=True)

    assert values == {"sex_at_birth": 1}
    assert "age" not in values
    assert "covid_infection_severity" not in values


def test_patient_feature_validation_rejects_unknown_derived_and_bad_values() -> None:
    with pytest.raises(PatientFeatureValidationError, match="Unknown clinical values"):
        validate_patient_feature_values({"nope": 1})
    with pytest.raises(PatientFeatureValidationError, match="derived"):
        validate_patient_feature_values({"age": 40})
    with pytest.raises(PatientFeatureValidationError, match="invalid categorical"):
        validate_patient_feature_values({"sex_at_birth": 9})
    with pytest.raises(PatientFeatureValidationError, match="invalid categorical"):
        validate_patient_feature_values({"physical_activity": 9})
    with pytest.raises(PatientFeatureValidationError, match="demographic"):
        validate_patient_feature_values({"date_of_birth": "2000-01-01"})


# ---------------------------------------------------------------------------
# Patient update path
# ---------------------------------------------------------------------------


def test_create_patient_accepts_and_returns_new_canonical_features(client: TestClient) -> None:
    payload = _patient_payload()
    payload["clinical_data"]["clinical_features"]["family_history"] = 1

    response = client.post("/api/patients", json=payload, auth=_auth())

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["clinical_data"]["had_covid"] is True
    features = body["clinical_data"]["clinical_features"]
    assert features["family_history"] == 1
    assert features["sex_at_birth"] == 1
    assert "covid_infection_severity" not in features


def test_patch_patient_updates_names_demographics_and_merges_clinical_features(
    client: TestClient,
) -> None:
    patient = _create_patient(client)

    response = client.patch(
        f"/api/patients/{patient['id']}",
        json={
            "last_name": "Byron",
            "date_of_birth": "1960-01-01",
            "had_covid": False,
            "clinical_features": {"family_history": 1},
        },
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["last_name"] == "Byron"
    assert body["clinical_data"]["date_of_birth"] == "1960-01-01"
    assert body["clinical_data"]["had_covid"] is False
    assert body["clinical_data"]["clinical_features"]["family_history"] == 1
    # Existing values are preserved by the partial merge.
    assert body["clinical_data"]["clinical_features"]["sex_at_birth"] == 1
    assert body["clinical_data"]["clinical_features"]["social_interaction"] == 1

    persisted = client.get(f"/api/patients/{patient['id']}", auth=_auth())
    assert persisted.json()["clinical_data"]["clinical_features"]["family_history"] == 1


@pytest.mark.parametrize(
    ("features", "message"),
    [
        ({"unknown_feature": 1}, "Unknown clinical values"),
        ({"sex_at_birth": 9}, "invalid categorical"),
        ({"physical_activity": 9}, "invalid categorical"),
        ({"age": 50}, "derived"),
        ({"date_of_birth": "1960-01-01"}, "demographic"),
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
        json={"clinical_features": {"family_history": 1}},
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
                                    id="family_history",
                                    label="Family history of dementia or other neurodegenerative disease",
                                    dtype="categorical",
                                    default=0,
                                    options=[
                                        {"label": "No", "value": 0},
                                        {"label": "Yes", "value": 1},
                                    ],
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
        (
            {"not_a_feature": {"kind": "patient_feature", "id": "family_history"}},
            "unknown feature",
        ),
        (
            {"family_history": {"kind": "patient_feature", "id": "does_not_exist"}},
            "unknown canonical patient feature",
        ),
        (
            {"family_history": {"kind": "derived", "from": "family_history", "transform": "age"}},
            "non-date",
        ),
        (
            {"family_history": {"kind": "default", "value": 99}},
            "invalid default source value",
        ),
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
        registry.predict("route", {"family_history": 1})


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
        id="age",
        label="Age",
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
            {"label": "Female", "value": 0},
        ],
        widget="select",
    )
    with pytest.raises(PatientInputMappingError, match="option"):
        _bridge_for(categorical)

    wrong_type = FeatureSchema(
        id="age",
        label="Age",
        dtype="categorical",
        default="adult",
        options=[{"label": "Adult", "value": "adult"}],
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
        patient_inputs={"family_history": {"kind": "default", "value": 1}},
    )

    resolution = registry.resolve_patient_inputs(
        "route",
        type(
            "Patient",
            (),
            {
                "id": "patient-1",
                "clinical_data": type(
                    "ClinicalData", (), {"clinical_features": {}, "date_of_birth": None}
                )(),
            },
        )(),
    )

    assert resolution.values == {"family_history": 1}
    assert resolution.missing == []
    assert resolution.sources["family_history"] == {"kind": "default", "value": 1}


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
                    "ClinicalData", (), {"clinical_features": {}, "date_of_birth": None}
                )(),
            },
        )(),
    )

    assert resolution.values == {"family_history": 0}
    assert resolution.missing == []
    assert resolution.sources["family_history"] == {
        "kind": "patient_feature",
        "id": "family_history",
        "default_applied": True,
        "value": 0,
    }


# ---------------------------------------------------------------------------
# Resolver endpoint
# ---------------------------------------------------------------------------


def test_resolver_returns_only_the_route_subset(client: TestClient) -> None:
    patient = _create_patient(client, sex_at_birth=1, family_history=0)

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-subset/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route_id"] == "patient-subset"
    assert body["patient_id"] == patient["id"]
    assert body["values"] == {"sex_at_birth": 1, "family_history": 0}
    assert body["missing"] == []
    assert body["sources"]["sex_at_birth"] == {
        "kind": "patient_feature",
        "id": "sex_at_birth",
    }


def test_resolver_resolves_aliases_derived_age_and_missing_inputs(client: TestClient) -> None:
    patient = _create_patient(client, sex_at_birth=1, social_interaction=1)

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-alias/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["values"] == {
        "sex": 1,
        "social": 1,
        "age": age_on_date(date(1965, 12, 10)),
    }
    missing = {entry["feature_id"]: entry for entry in body["missing"]}
    assert missing == {
        "vision": {
            "feature_id": "vision",
            "label": "History of vision loss",
            "required": False,
        }
    }
    assert body["sources"]["sex"] == {"kind": "patient_feature", "id": "sex_at_birth"}
    assert body["sources"]["age"] == {
        "kind": "derived",
        "from": "date_of_birth",
        "transform": "age",
    }


def test_resolver_uses_provider_resolver_without_mutating_the_patient(client: TestClient) -> None:
    patient = _create_patient(client, family_history=0)
    before = client.get(f"/api/patients/{patient['id']}", auth=_auth()).json()

    response = client.get(
        f"/api/patients/{patient['id']}/routes/patient-resolver/inputs",
        auth=_auth(),
    )

    assert response.status_code == 200, response.text
    assert response.json()["values"] == {"family_history": 1}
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
                "date_of_birth": date(1960, 1, 1),
                "had_covid": False,
                "clinical_features": {"family_history": 1, "sex_at_birth": 0},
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
