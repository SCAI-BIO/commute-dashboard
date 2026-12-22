from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.predictions.commute_ndd_provider as commute_provider_module
from app.clients.llm_client import LLMClientError
from app.defaults.commute_ndd_data import (
    COMMUTE_FEATURE_COLUMNS,
    generate_commute_ndd_dataset,
    synthetic_logit,
)
from app.defaults.commute_ndd_model import (
    MODELED_COVID_EXPOSURE,
    get_commute_ndd_model,
)
from app.main import app
from app.predictions.commute_ndd_provider import (
    DEFAULT_FEATURE_SET,
    CommuteNddProvider,
    load_route_feature_set,
)
from app.predictions.config import load_prediction_routes_config
from app.predictions.providers import ProviderRegistry, _reset_provider_registry_for_tests
from app.predictions.registry import (
    PredictionRouteRegistry,
    _reset_prediction_route_registry_for_tests,
)
from app.services import llm_summary_service
from app.settings import _reset_backend_settings_for_tests
from app.utils.datetime import age_on_date


BACKEND_ROOT = Path(__file__).resolve().parents[1]
ROUTE_ID = "commute-ndd-demo"

TYPICAL_PROFILE: dict[str, Any] = {
    "age": 50,
    "sex_at_birth": 0,
    "diabetes": 0,
    "hypertension": 0,
    "cardiovascular_disease": 0,
    "chronic_kidney_disease": 0,
    "immunosuppression": 0,
    "bmi": 25.0,
    "physical_activity_minutes_per_week": 150,
    "smoking_status": 0,
    "alcohol_units_per_week": 0,
    "diet_quality": 1,
    "cognitive_activity": 1,
    "sleep_hours": 7.0,
}
TYPICAL_MODEL_PROFILE = {**TYPICAL_PROFILE, **MODELED_COVID_EXPOSURE}

EXTREME_PROFILE: dict[str, Any] = {
    "age": 100,
    "sex_at_birth": 2,
    "diabetes": 1,
    "hypertension": 1,
    "cardiovascular_disease": 1,
    "chronic_kidney_disease": 1,
    "immunosuppression": 1,
    "bmi": 50.0,
    "physical_activity_minutes_per_week": 0,
    "smoking_status": 2,
    "alcohol_units_per_week": 40,
    "diet_quality": 0,
    "cognitive_activity": 0,
    "sleep_hours": 3.0,
}
EXTREME_MODEL_PROFILE = {**EXTREME_PROFILE, **MODELED_COVID_EXPOSURE}
ROUTE_FEATURE_IDS = tuple(
    feature_id
    for feature_id in COMMUTE_FEATURE_COLUMNS
    if feature_id not in MODELED_COVID_EXPOSURE
)


client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_route_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PREDICTION_ROUTES_CONFIG_PATH", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_PASSWORD", raising=False)
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    yield
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()


@pytest.fixture(scope="module")
def model():
    return get_commute_ndd_model(
        n_samples=300,
        n_estimators=40,
        random_state=7,
        contamination=0.05,
    )


def _builtin_registry() -> PredictionRouteRegistry:
    config = load_prediction_routes_config(
        BACKEND_ROOT / "app" / "defaults" / "prediction_routes.json"
    )
    # These tests exercise the demo route in isolation, independent of whether
    # operator-supplied Fraunhofer artifacts happen to be present locally.
    config.routes = [route for route in config.routes if route.id == ROUTE_ID]
    providers = ProviderRegistry()
    providers.register(CommuteNddProvider())
    return PredictionRouteRegistry(config, providers)


def _route_feature_defaults() -> dict[str, Any]:
    response = client.get("/api/prediction-routes")
    assert response.status_code == 200, response.text
    route = next(route for route in response.json()["routes"] if route["id"] == ROUTE_ID)
    return {feature["id"]: feature["default"] for feature in route["features"]}


def _outputs_by_id(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {output["id"]: output for output in body["outputs"]}


# ---------------------------------------------------------------------------
# Synthetic data
# ---------------------------------------------------------------------------


def test_generator_is_reproducible_and_has_the_documented_columns() -> None:
    first_x, first_y = generate_commute_ndd_dataset(n_samples=200, random_state=42)
    second_x, second_y = generate_commute_ndd_dataset(n_samples=200, random_state=42)

    pd.testing.assert_frame_equal(first_x, second_x)
    pd.testing.assert_series_equal(first_y, second_y)
    assert list(first_x.columns) == list(COMMUTE_FEATURE_COLUMNS)
    assert 0.05 < float(first_y.mean()) < 0.70


def test_generator_values_stay_inside_the_documented_ranges() -> None:
    features, _ = generate_commute_ndd_dataset(n_samples=400, random_state=3)

    assert features["age"].between(18, 100).all()
    assert set(features["sex_at_birth"]).issubset({0, 1, 2})
    assert set(features["covid_infection_severity"]).issubset({0, 1, 2, 3})
    assert features["months_since_covid"].between(0, 36).all()
    assert (features.loc[features["covid_infection_severity"] == 0, "months_since_covid"] == 0).all()
    for column in (
        "diabetes",
        "hypertension",
        "cardiovascular_disease",
        "chronic_kidney_disease",
        "immunosuppression",
    ):
        assert set(features[column]).issubset({0, 1})
    assert features["bmi"].between(15, 50).all()
    assert features["physical_activity_minutes_per_week"].between(0, 600).all()
    assert set(features["smoking_status"]).issubset({0, 1, 2})
    assert features["alcohol_units_per_week"].between(0, 40).all()
    assert set(features["diet_quality"]).issubset({0, 1, 2})
    assert set(features["cognitive_activity"]).issubset({0, 1, 2})
    assert features["sleep_hours"].between(3, 12).all()


def test_documented_logit_effects_have_plausible_directions() -> None:
    baseline = pd.DataFrame([TYPICAL_MODEL_PROFILE], columns=list(COMMUTE_FEATURE_COLUMNS))
    baseline_logit = float(synthetic_logit(baseline)[0])

    higher_covid = {
        **TYPICAL_MODEL_PROFILE,
        "covid_infection_severity": 3,
        "months_since_covid": 24,
    }
    higher_activity = {**TYPICAL_MODEL_PROFILE, "physical_activity_minutes_per_week": 600}
    better_diet = {**TYPICAL_MODEL_PROFILE, "diet_quality": 2}
    poorer_sleep = {**TYPICAL_MODEL_PROFILE, "sleep_hours": 3.0}

    def logit(profile: dict[str, Any]) -> float:
        frame = pd.DataFrame([profile], columns=list(COMMUTE_FEATURE_COLUMNS))
        return float(synthetic_logit(frame)[0])

    assert logit(higher_covid) > baseline_logit
    assert logit(higher_activity) < baseline_logit
    assert logit(better_diet) < baseline_logit
    assert logit(poorer_sleep) > baseline_logit


# ---------------------------------------------------------------------------
# In-process model
# ---------------------------------------------------------------------------


def test_model_probabilities_are_bounded_and_risk_difference_is_consistent(model) -> None:
    risk = model.risk_difference(TYPICAL_MODEL_PROFILE)

    assert 0.0 <= risk["risk_with_covid"] <= 1.0
    assert 0.0 <= risk["risk_without_covid"] <= 1.0
    assert risk["risk_difference"] == pytest.approx(
        risk["risk_with_covid"] - risk["risk_without_covid"]
    )
    assert risk["risk_difference"] > 0
    assert model.feature_cols == list(COMMUTE_FEATURE_COLUMNS)


def test_counterfactual_prediction_zeroes_only_the_covid_features(model) -> None:
    expected = model.predict_proba(
        {
            **TYPICAL_MODEL_PROFILE,
            "covid_infection_severity": 0,
            "months_since_covid": 0,
        }
    )

    assert model.predict_counterfactual(TYPICAL_MODEL_PROFILE) == pytest.approx(expected)
    counterfactual = model.counterfactual_features(TYPICAL_MODEL_PROFILE)
    assert counterfactual["covid_infection_severity"] == 0
    assert counterfactual["months_since_covid"] == 0
    assert counterfactual["age"] == TYPICAL_MODEL_PROFILE["age"]
    modeled = model.modeled_covid_profile(TYPICAL_PROFILE)
    assert modeled["covid_infection_severity"] == MODELED_COVID_EXPOSURE[
        "covid_infection_severity"
    ]
    assert modeled["months_since_covid"] == MODELED_COVID_EXPOSURE["months_since_covid"]


def test_shap_difference_matches_the_risk_difference_and_is_additive(model) -> None:
    shap_with_covid = model.get_shap_values(TYPICAL_MODEL_PROFILE)
    counterfactual = model.counterfactual_features(TYPICAL_MODEL_PROFILE)
    shap_without_covid = model.get_shap_values(counterfactual)
    difference = shap_with_covid - shap_without_covid

    assert difference.shape == (len(COMMUTE_FEATURE_COLUMNS),)
    risk_difference = model.risk_difference(TYPICAL_MODEL_PROFILE)["risk_difference"]
    assert float(difference.sum()) == pytest.approx(
        risk_difference,
        abs=model.shap_sum_tolerance,
    )


def test_anomaly_detector_flags_the_extreme_profile_only(model) -> None:
    assert model.is_anomaly(TYPICAL_MODEL_PROFILE) is False
    assert model.is_anomaly(EXTREME_MODEL_PROFILE) is True


def test_model_metadata_marks_the_demo_as_unvalidated(model) -> None:
    metadata = model.metadata()

    assert metadata["demo"] is True
    assert metadata["validated"] is False
    assert metadata["synthetic"] is True
    assert metadata["feature_order"] == list(COMMUTE_FEATURE_COLUMNS)
    assert metadata["anomaly_detector"] == "IsolationForest"
    assert metadata["counterfactual"]["values"] == {
        "covid_infection_severity": 0,
        "months_since_covid": 0,
    }
    assert metadata["modeled_covid_exposure"]["values"] == MODELED_COVID_EXPOSURE
    assert "patient-reported severity" in metadata["modeled_covid_exposure"]["description"]


# ---------------------------------------------------------------------------
# Route-scoped catalog and configuration
# ---------------------------------------------------------------------------


def test_route_scoped_feature_set_uses_commute_categories() -> None:
    features = load_route_feature_set(DEFAULT_FEATURE_SET)

    assert [feature.id for feature in features] == list(ROUTE_FEATURE_IDS)
    assert {feature.category for feature in features} == {
        "demographics",
        "comorbidities",
        "lifestyle",
    }
    assert all(feature.required for feature in features)
    assert {
        "covid_infection_severity",
        "months_since_covid",
    }.isdisjoint(feature.id for feature in features)


def test_builtin_configuration_selects_the_commute_demo_as_default_first_route() -> None:
    registry = _builtin_registry()
    discovery = registry.discovery()

    assert registry.default_route_id == ROUTE_ID
    assert [route["id"] for route in discovery["routes"]] == [ROUTE_ID]
    assert discovery["routes"][0]["default"] is True
    assert discovery["routes"][0]["provider"] == "commute_ndd"


def test_provider_rejects_unknown_feature_sets_and_config_keys() -> None:
    provider = CommuteNddProvider()

    with pytest.raises(Exception, match="feature_set"):
        provider.validate_config({"feature_set": "../features.json"})
    with pytest.raises(Exception, match="unknown config keys"):
        provider.validate_config({"unexpected": True})


def test_configuration_can_register_another_route_without_code_changes() -> None:
    config = load_prediction_routes_config(
        BACKEND_ROOT / "app" / "defaults" / "prediction_routes.json"
    )
    config.routes = [route for route in config.routes if route.id == ROUTE_ID]
    config.routes.append(
        config.routes[0].model_copy(
            update={
                "id": "commute-ndd-alt",
                "label": "Alternative NDD demo route",
                "default": False,
            }
        )
    )
    providers = ProviderRegistry()
    providers.register(CommuteNddProvider())

    registry = PredictionRouteRegistry(config, providers)

    assert registry.default_route_id == ROUTE_ID
    assert [route["id"] for route in registry.discovery()["routes"]] == [
        ROUTE_ID,
        "commute-ndd-alt",
    ]


def test_commute_demo_ships_complete_patient_view_content() -> None:
    features = list(load_route_feature_set(DEFAULT_FEATURE_SET))

    assert {feature.id for feature in features} == set(ROUTE_FEATURE_IDS)
    guided_features = [feature for feature in features if feature.patient_guidance is not None]
    assert guided_features
    for feature in guided_features:
        guidance = feature.patient_guidance
        assert guidance is not None
        assert guidance.negative_contribution, feature.id
        assert guidance.positive_contribution, feature.id
        assert guidance.negative_contribution != guidance.positive_contribution
        assert "associated with" in guidance.negative_contribution.lower()
        assert "associated with" in guidance.positive_contribution.lower()


def test_discovery_includes_commute_patient_view_content_and_guidance() -> None:
    response = client.get("/api/prediction-routes")

    assert response.status_code == 200, response.text
    route = response.json()["routes"][0]
    assert route["views"] == ["medical", "patient"]
    assert route["patient_view"]["introduction"].strip()
    assert route["patient_view"]["result_explanation"].strip()
    assert "NDD risk difference" in route["patient_view"]["result_explanation"]

    assert {feature["id"] for feature in route["features"]} == set(ROUTE_FEATURE_IDS)
    guided_features = [
        feature for feature in route["features"] if "patient_guidance" in feature
    ]
    assert guided_features
    for feature in guided_features:
        guidance = feature["patient_guidance"]
        assert guidance["negative_contribution"].strip()
        assert guidance["positive_contribution"].strip()


def test_demo_default_profile_populates_both_strengths_and_action_items() -> None:
    discovery_response = client.get("/api/prediction-routes")
    assert discovery_response.status_code == 200, discovery_response.text
    guidance_by_id = {
        feature["id"]: feature.get("patient_guidance") or {}
        for feature in discovery_response.json()["routes"][0]["features"]
    }
    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": _route_feature_defaults()},
    )

    assert response.status_code == 200, response.text
    shap_entries = _outputs_by_id(response.json())["shap"]["value"]
    strengths = sorted(
        (
            entry
            for entry in shap_entries
            if entry["shap_value"] < 0
            and guidance_by_id[entry["feature_id"]].get("negative_contribution")
        ),
        key=lambda entry: (-abs(entry["shap_value"]), entry["feature_id"]),
    )[:3]
    action_items = sorted(
        (
            entry
            for entry in shap_entries
            if entry["shap_value"] > 0
            and guidance_by_id[entry["feature_id"]].get("positive_contribution")
        ),
        key=lambda entry: (-entry["shap_value"], entry["feature_id"]),
    )[:3]

    assert len(strengths) == 3
    assert len(action_items) == 3
    for entry in strengths:
        assert guidance_by_id[entry["feature_id"]]["negative_contribution"].strip()
    for entry in action_items:
        assert guidance_by_id[entry["feature_id"]]["positive_contribution"].strip()


# ---------------------------------------------------------------------------
# Discovery and HTTP envelopes
# ---------------------------------------------------------------------------


def test_discovery_lists_the_commute_route_with_features_outputs_and_endpoints() -> None:
    response = client.get("/api/prediction-routes")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["default_route_id"] == ROUTE_ID
    assert [route["id"] for route in body["routes"]] == [ROUTE_ID]

    route = body["routes"][0]
    assert route["label"] == "NDD risk difference (demo)"
    assert route["default"] is True
    assert route["supports_explain"] is True
    assert route["endpoints"]["predict"] == f"/api/prediction-routes/{ROUTE_ID}/predict"
    assert route["endpoints"]["explain"] == f"/api/prediction-routes/{ROUTE_ID}/explain"
    assert [feature["id"] for feature in route["features"]] == list(ROUTE_FEATURE_IDS)
    assert {output["type"] for output in route["outputs"]} == {
        "classification",
        "shap",
        "anomaly",
        "text_explanation",
    }
    assert "demo" in route["description"].lower()


def test_predict_returns_classification_shap_and_anomaly_without_explanation() -> None:
    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": TYPICAL_PROFILE},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route_id"] == ROUTE_ID
    assert body["features"] == TYPICAL_PROFILE
    assert body["model"]["demo"] is True
    assert body["model"]["validated"] is False
    assert "demo" in body["disclaimer"].lower()

    outputs = _outputs_by_id(body)
    assert set(outputs) == {"risk_difference", "shap", "anomaly"}

    classification = outputs["risk_difference"]["value"]
    for field in (
        "score",
        "label",
        "risk_with_covid",
        "risk_without_covid",
        "risk_difference",
        "direction",
        "counterfactual",
        "thresholds",
    ):
        assert field in classification
    assert classification["label"] == "Increased risk"
    assert classification["direction"] == "increased"
    assert classification["risk_difference"] == pytest.approx(
        classification["risk_with_covid"] - classification["risk_without_covid"],
        abs=1e-6,
    )
    assert classification["thresholds"] == {
        "increased_above": 0.005,
        "decreased_below": -0.005,
    }

    shap_block = outputs["shap"]
    shap_entries = shap_block["value"]
    assert shap_block["label"] == "Risk-difference feature contributions"
    assert len(shap_entries) == len(ROUTE_FEATURE_IDS)
    assert {entry["feature_id"] for entry in shap_entries} == set(ROUTE_FEATURE_IDS)
    assert "covid_infection_severity" not in {
        entry["feature_id"] for entry in shap_entries
    }
    assert "months_since_covid" not in {
        entry["feature_id"] for entry in shap_entries
    }
    assert [entry["abs_shap_value"] for entry in shap_entries] == sorted(
        [entry["abs_shap_value"] for entry in shap_entries],
        reverse=True,
    )
    assert shap_block["metadata"]["basis"] == "risk_difference_contrast"
    assert "estimated NDD risk difference" in shap_block["metadata"]["basis_description"]
    assert "not baseline risk alone" in shap_block["metadata"]["basis_note"]
    assert "omitted fixed exposure features account for the remainder" in (
        shap_block["metadata"]["sum_note"]
    )
    assert "authoritative total" in shap_block["metadata"]["sum_note"]
    assert "increases the estimated risk difference" in (
        shap_block["metadata"]["direction_note"]
    )
    assert set(shap_block["metadata"]["excluded_features"]) == {
        "covid_infection_severity",
        "months_since_covid",
    }
    assert all("shap_difference" not in entry for entry in shap_entries)
    assert all("is_counterfactual_contrast" not in entry for entry in shap_entries)

    model = get_commute_ndd_model()
    modeled_profile = model.modeled_covid_profile(TYPICAL_PROFILE)
    counterfactual = model.counterfactual_features(modeled_profile)
    shap_with_covid = model.get_shap_values(modeled_profile)
    shap_without_covid = model.get_shap_values(counterfactual)
    expected_contrast = {
        feature_id: float(shap_with_covid[index]) - float(shap_without_covid[index])
        for index, feature_id in enumerate(model.feature_cols)
        if feature_id in ROUTE_FEATURE_IDS
    }
    expected_with_covid = {
        feature_id: float(shap_with_covid[index])
        for index, feature_id in enumerate(model.feature_cols)
        if feature_id in ROUTE_FEATURE_IDS
    }
    expected_without_covid = {
        feature_id: float(shap_without_covid[index])
        for index, feature_id in enumerate(model.feature_cols)
        if feature_id in ROUTE_FEATURE_IDS
    }
    for entry in shap_entries:
        feature_id = entry["feature_id"]
        assert entry["shap_value"] == pytest.approx(
            expected_contrast[feature_id], abs=1e-6
        )
        assert entry["shap_with_covid"] == pytest.approx(
            expected_with_covid[feature_id], abs=1e-6
        )
        assert entry["shap_without_covid"] == pytest.approx(
            expected_without_covid[feature_id], abs=1e-6
        )
    assert any(
        abs(entry["shap_value"] - expected_without_covid[entry["feature_id"]]) > 1e-9
        for entry in shap_entries
    )

    anomaly = outputs["anomaly"]
    assert isinstance(anomaly["value"], bool)
    assert anomaly["metadata"]["answer"] in {"yes", "no"}


def test_explain_adds_the_text_explanation(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_explanation(**_kwargs: Any) -> str:
        return "Synthetic demo explanation grounded in the supplied risk difference."

    monkeypatch.setattr(
        llm_summary_service,
        "generate_commute_ndd_summary",
        fake_explanation,
    )

    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/explain",
        json={"features": TYPICAL_PROFILE},
    )

    assert response.status_code == 200, response.text
    outputs = _outputs_by_id(response.json())
    assert outputs["explanation"]["type"] == "text_explanation"
    assert outputs["explanation"]["value"] == (
        "Synthetic demo explanation grounded in the supplied risk difference."
    )


def test_explain_returns_502_when_the_llm_is_unavailable_but_predict_still_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(**_kwargs: Any) -> str:
        raise LLMClientError("Prediction explanation unavailable: upstream LLM HTTP 500.")

    monkeypatch.setattr(llm_summary_service, "generate_commute_ndd_summary", unavailable)

    explain = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/explain",
        json={"features": TYPICAL_PROFILE},
    )
    predict = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": TYPICAL_PROFILE},
    )

    assert explain.status_code == 502
    assert "Prediction explanation unavailable" in explain.json()["detail"]
    assert predict.status_code == 200


def test_explain_keeps_the_existing_daily_cap_behavior(monkeypatch: pytest.MonkeyPatch) -> None:
    def cap_reached() -> None:
        raise HTTPException(status_code=503, detail="Daily demo budget reached.")

    monkeypatch.setattr(commute_provider_module, "_check_global_cap", cap_reached)

    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/explain",
        json={"features": TYPICAL_PROFILE},
    )

    assert response.status_code == 503
    assert "Daily demo budget" in response.json()["detail"]


@pytest.mark.parametrize(
    ("features", "message"),
    [
        ({"not_a_feature": 1}, "Unknown features provided"),
        ({"age": 101}, "must be between"),
        ({"sex_at_birth": 9}, "invalid categorical"),
    ],
)
def test_predict_rejects_invalid_feature_values(
    features: dict[str, Any],
    message: str,
) -> None:
    payload = {**_route_feature_defaults(), **features}

    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": payload},
    )

    assert response.status_code == 400
    assert message in response.json()["detail"]
    if features == {"not_a_feature": 1}:
        assert "not_a_feature" in response.json()["detail"]


def test_predict_rejects_missing_features_naming_them() -> None:
    payload = _route_feature_defaults()
    payload.pop("bmi")

    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": payload},
    )

    assert response.status_code == 400
    assert "Missing required features" in response.json()["detail"]
    assert "bmi" in response.json()["detail"]


def test_predict_rejects_patient_facing_covid_exposure_inputs() -> None:
    payload = {
        **_route_feature_defaults(),
        "covid_infection_severity": None,
        "months_since_covid": None,
    }

    response = client.post(
        f"/api/prediction-routes/{ROUTE_ID}/predict",
        json={"features": payload},
    )

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "Unknown features provided" in detail
    assert "covid_infection_severity" in detail
    assert "months_since_covid" in detail


# ---------------------------------------------------------------------------
# Patient input bridge
# ---------------------------------------------------------------------------


def test_commute_route_resolves_patient_inputs_from_the_canonical_catalog() -> None:
    registry = _builtin_registry()
    date_of_birth = date(1985, 12, 10)
    patient = SimpleNamespace(
        id="commute-patient",
        clinical_data=SimpleNamespace(
            date_of_birth=date_of_birth,
            had_covid=True,
            clinical_features={
                "sex_at_birth": 1,
                "diabetes": 1,
                "hypertension": 0,
                "cardiovascular_disease": 0,
                "chronic_kidney_disease": 0,
                "immunosuppression": 0,
                "bmi": 27.5,
                "physical_activity_minutes_per_week": 120,
                "smoking_status": 1,
                "alcohol_units_per_week": 4,
                "diet_quality": 2,
                "cognitive_activity": 1,
                "sleep_hours": 7.5,
            },
        ),
    )

    resolution = registry.resolve_patient_inputs(ROUTE_ID, patient)

    assert resolution.missing == []
    assert set(resolution.values) == set(ROUTE_FEATURE_IDS)
    assert resolution.values["age"] == age_on_date(date_of_birth)
    assert resolution.values["sex_at_birth"] == 1
    assert "covid_infection_severity" not in resolution.values
    assert "months_since_covid" not in resolution.values
    assert resolution.sources["age"] == {
        "kind": "derived",
        "from": "date_of_birth",
        "transform": "age",
    }
    assert resolution.sources["sex_at_birth"] == {
        "kind": "patient_feature",
        "id": "sex_at_birth",
    }
    assert "sertraline_mg" not in resolution.values
    assert "adherence_pct" not in resolution.values


def test_commute_route_uses_route_defaults_for_unrecorded_patient_values() -> None:
    registry = _builtin_registry()
    date_of_birth = date(1985, 12, 10)
    patient = SimpleNamespace(
        id="commute-defaults-patient",
        clinical_data=SimpleNamespace(
            date_of_birth=date_of_birth,
            had_covid=False,
            clinical_features={"sex_at_birth": 1},
        ),
    )

    resolution = registry.resolve_patient_inputs(ROUTE_ID, patient)

    assert resolution.missing == []
    assert set(resolution.values) == set(ROUTE_FEATURE_IDS)
    assert resolution.values["age"] == age_on_date(date_of_birth)
    assert resolution.values["bmi"] == 25
    assert "covid_infection_severity" not in resolution.values
    assert "months_since_covid" not in resolution.values
    assert resolution.sources["bmi"] == {
        "kind": "patient_feature",
        "id": "bmi",
        "default_applied": True,
        "value": 25,
    }
    assert resolution.sources["sex_at_birth"] == {
        "kind": "patient_feature",
        "id": "sex_at_birth",
    }
