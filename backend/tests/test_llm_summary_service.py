import json

import numpy as np

from app.predictions.commute_ndd_provider import load_route_feature_set
from app.services.llm_summary_service import (
    build_commute_ndd_llm_prompt,
    build_llm_prompt,
    format_commute_feature_value,
)


def _values() -> dict:
    return {"phq9": 20, "duration_months": 24, "previous_failures": 3}


def test_prompt_instructs_inline_pmid_citation_format() -> None:
    shap_vals = np.array([0.5, -0.3, 0.2])

    prompt = build_llm_prompt(_values(), 0.7, shap_vals, list(_values()))

    rules = json.loads(prompt)["rules"]
    assert any("PMID: <id>" in rule for rule in rules)


def test_commute_ndd_prompt_is_grounded_and_forbids_clinical_claims() -> None:
    features = load_route_feature_set("commute_ndd")
    features_by_id = {feature.id: feature for feature in features}
    values = {
        "age": 62,
        "sex_at_birth": 1,
        "diabetes": 1,
        "hypertension": 1,
        "cardiovascular_disease": 0,
        "chronic_kidney_disease": 0,
        "immunosuppression": 0,
        "bmi": 29.5,
        "physical_activity_minutes_per_week": 60,
        "smoking_status": 1,
        "alcohol_units_per_week": 4,
        "diet_quality": 1,
        "cognitive_activity": 1,
        "sleep_hours": 6.5,
    }
    shap_entries = [
        {
            "feature_id": "bmi",
            "feature_label": "Body mass index",
            "selected_value_label": "29.5 kg/m2",
            "shap_value": 0.01,
        },
        {
            "feature_id": "physical_activity_minutes_per_week",
            "feature_label": "Physical activity",
            "selected_value_label": "60 minutes/week",
            "shap_value": -0.02,
        },
    ]

    prompt = build_commute_ndd_llm_prompt(
        values=values,
        features=features,
        risk_with_covid=0.35,
        risk_without_covid=0.15,
        risk_difference=0.20,
        label="Increased risk",
        shap_entries=shap_entries,
        is_anomaly=False,
    )
    payload = json.loads(prompt)

    assert payload["demo_model"] is True
    assert payload["validated_model"] is False
    assert payload["risk_difference"] == 0.2
    assert payload["features_raising_risk"][0]["feature_id"] == "bmi"
    assert payload["features_raising_risk"][0]["selected_value"] == "29.5 kg/m2"
    assert payload["features_raising_risk"][0]["risk_difference_contribution"] == 0.01
    assert payload["features_lowering_risk"][0]["feature_id"] == (
        "physical_activity_minutes_per_week"
    )
    assert "counterfactual_contrast" not in payload
    assert "risk-difference contrast" in payload["feature_contributions_basis"]
    assert "modeled-exposure SHAP minus" in payload["feature_contributions_basis"]
    assert "estimated NDD risk difference" in payload["feature_contributions_note"]
    assert "not baseline risk alone" in payload["feature_contributions_note"]
    assert "omitted fixed exposure features account for the remainder" in (
        payload["feature_contributions_note"]
    )
    assert "authoritative total" in payload["feature_contributions_note"]
    assert "not patient-settable inputs" in payload["feature_contributions_note"]
    assert "fixed modeled COVID-19 exposure" in payload["counterfactual_definition"]
    assert "not patient-reported severity" in payload["counterfactual_definition"]
    assert "PMID" not in json.dumps(payload["features_raising_risk"])
    rules = " ".join(payload["rules"]).lower()
    assert "not a validated commute model" in rules
    assert "not a validated causal estimate" in rules
    assert "contributions to the estimated ndd risk difference" in rules
    assert "do not present feature contributions as baseline-risk-only" in rules
    assert "do not claim the listed clinical features alone reconcile" in rules
    assert "do not include covid-19 severity" in rules
    assert "do not invent pmids" in rules
    assert "do not mention treatment resistance" in rules
    assert "do not give medical advice" in rules

    assert "covid_infection_severity" not in features_by_id
    assert format_commute_feature_value(features_by_id["age"], 62) == "62 years"
    assert format_commute_feature_value(features_by_id["bmi"], 29.5) == "29.5 kg/m2"
