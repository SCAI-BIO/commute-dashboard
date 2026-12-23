import json

from app.predictions.commute_ndd_provider import load_route_feature_set
from app.services.llm_summary_service import (
    build_commute_ndd_llm_prompt,
    format_commute_feature_value,
)


def test_commute_ndd_prompt_is_grounded_and_forbids_clinical_claims() -> None:
    features = load_route_feature_set("commute_ndd")
    features_by_id = {feature.id: feature for feature in features}
    values = {
        "age": 62,
        "sex_at_birth": 1,
        "family_history": 1,
        "hypertension": 1,
        "obesity": 1,
        "high_cholesterol": 1,
        "diabetes": 1,
        "head_injury": 0,
        "depression": 0,
        "hearing_impairment": 0,
        "hearing_aid": 0,
        "smoking": 0,
        "alcohol": 0,
        "living_alone": 0,
        "social_interaction": 1,
        "physical_activity": 1,
        "loneliness": 0,
        "vision_loss": 0,
        "education": 2,
    }
    shap_entries = [
        {
            "feature_id": "family_history",
            "feature_label": "Family history of dementia or other neurodegenerative disease",
            "selected_value_label": "Yes",
            "shap_value": 0.01,
        },
        {
            "feature_id": "physical_activity",
            "feature_label": "Physical activity",
            "selected_value_label": "Not very active",
            "shap_value": -0.02,
        },
    ]

    prompt = build_commute_ndd_llm_prompt(
        values=values,
        features=features,
        risk_probability=0.35,
        label="Lower risk",
        shap_entries=shap_entries,
        is_anomaly=False,
    )
    payload = json.loads(prompt)

    assert payload["demo_model"] is True
    assert payload["validated_model"] is False
    assert payload["risk_probability"] == 0.35
    assert payload["risk_label"] == "Lower risk"
    assert "synthetic NDD outcome" in payload["risk_definition"]
    assert payload["features_raising_risk"][0]["feature_id"] == "family_history"
    assert payload["features_raising_risk"][0]["selected_value"] == "Yes"
    assert payload["features_raising_risk"][0]["risk_contribution"] == 0.01
    assert payload["features_lowering_risk"][0]["feature_id"] == "physical_activity"
    assert payload["features_lowering_risk"][0]["selected_value"] == "Not very active"
    assert "SHAP contributions to the estimated NDD risk" in (
        payload["feature_contributions_basis"]
    )
    assert "background expected risk" in payload["feature_contributions_note"]
    assert "authoritative total" in payload["feature_contributions_note"]
    assert "PMID" not in json.dumps(payload["features_raising_risk"])
    rules = " ".join(payload["rules"]).lower()
    assert "not a validated commute model" in rules
    assert "predicted risk is model-derived" in rules
    assert "contributions to the estimated ndd risk" in rules
    assert "do not present feature contributions as causal effects" in rules
    assert "do not claim that the listed contributions alone reconcile" in rules
    assert "do not invent pmids" in rules
    assert "do not mention treatment resistance" in rules
    assert "do not give medical advice" in rules
    assert "covid" not in prompt.lower()

    assert "covid_infection_severity" not in features_by_id
    assert "bmi" not in features_by_id
    assert format_commute_feature_value(features_by_id["age"], 62) == "62 years"
    assert (
        format_commute_feature_value(features_by_id["physical_activity"], 1)
        == "Not very active"
    )
