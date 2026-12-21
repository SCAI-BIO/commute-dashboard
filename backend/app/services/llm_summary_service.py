import json
from typing import Any

import numpy as np

from ..defaults.feature_evidence import FEATURE_EVIDENCE
from ..io.feature_loader import get_feature_option_labels, get_features_by_id
from ..settings import get_backend_settings
from ..clients.client_factory import create_llm_client


TOP_FEATURES_PER_DIRECTION = 3


def format_feature_value(feature_id: str, value: Any) -> str:
    feature_option_labels = get_feature_option_labels()
    if feature_id in feature_option_labels:
        option_label = feature_option_labels[feature_id].get(value, str(value))
        if feature_id == "early_improvement":
            return "Yes" if value == 1 else "No"
        return option_label

    integer_value = int(round(float(value)))
    if feature_id == "age":
        return f"{integer_value} years"
    if feature_id == "phq9":
        return f"{integer_value}/27"
    if feature_id == "duration_months":
        return f"{integer_value} months"
    if feature_id == "previous_failures":
        return str(integer_value)
    if feature_id == "adherence_pct":
        return f"{integer_value}%"
    if feature_id.endswith("_mg"):
        return f"{integer_value} mg/day"
    return str(integer_value)


def _build_feature_item(feature_id: str, value: Any, shap_value: float) -> dict[str, Any]:
    evidence = FEATURE_EVIDENCE.get(feature_id)
    return {
        "feature_id": feature_id,
        "feature_label": get_features_by_id()[feature_id].label,
        "selected_value": format_feature_value(feature_id, value),
        "shap_value": round(float(shap_value), 4),
        "direction": "raises" if shap_value > 0 else "lowers",
        "evidence_association": (
            evidence.association
            if evidence
            else "No supporting literature entry was provided in the README for this feature."
        ),
        "evidence_pmids": evidence.pmids if evidence else [],
        "evidence_note": (
            evidence.note
            if evidence
            else "Treat this as a model-specific pattern rather than a literature-supported claim."
        ),
    }


def select_influential_features(
    values_dict: dict[str, Any],
    shap_vals: np.ndarray,
    feature_order: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    ordered_features = feature_order or list(get_features_by_id())
    ranked = sorted(
        zip(ordered_features, np.asarray(shap_vals, dtype=float)),
        key=lambda item: abs(item[1]),
        reverse=True,
    )
    positive, negative = [], []
    for feature_id, shap_value in ranked:
        if shap_value > 0 and len(positive) < TOP_FEATURES_PER_DIRECTION:
            positive.append(_build_feature_item(feature_id, values_dict[feature_id], shap_value))
        elif shap_value < 0 and len(negative) < TOP_FEATURES_PER_DIRECTION:
            negative.append(_build_feature_item(feature_id, values_dict[feature_id], shap_value))
    return {"positive": positive, "negative": negative}


def build_llm_prompt(
    values_dict: dict[str, Any],
    probability: float,
    shap_vals: np.ndarray,
    feature_order: list[str] | None = None,
) -> str:
    influential = select_influential_features(values_dict, shap_vals, feature_order)
    prompt_payload = {
        "task": "Summarize why the model predicted this resistance probability using only the supplied SHAP-based feature list and evidence notes.",
        "prediction_probability_of_resistance": round(float(probability), 4),
        "features_pushing_higher": influential["positive"],
        "features_pushing_lower": influential["negative"],
        "rules": [
            "Use plain language and keep the explanation concise.",
            "Only mention features listed in the payload.",
            "Treat SHAP direction as the source of truth for whether a feature pushed the current prediction up or down.",
            "Cite supporting evidence inline as '(PMID: <id>)' with plain ASCII parentheses, and only cite PMIDs that appear in evidence_pmids for the same feature.",
            "Do not invent papers, PMIDs, mechanisms, or unsupported clinical facts.",
            "If the evidence note says the evidence is weak, mixed, indirect, or treatment-focused rather than predictor-focused, say that clearly.",
            "If a feature has no PMIDs, say that no supporting PMID was provided and avoid a literature-backed claim.",
            "Do not give medical advice and do not claim causality.",
            "Return markdown with: one short opening sentence, then a 'Factors pushing higher' bullet list, then a 'Factors pushing lower' bullet list.",
        ],
    }
    return json.dumps(prompt_payload, indent=2)


def fetch_llm_summary(prompt: str, *, system_prompt: str | None = None) -> str:
    settings = get_backend_settings()
    client = create_llm_client(
        url=settings.llm_provider_url,
        model=settings.llm_provider_model,
        secret=settings.llm_provider_key,
    )
    if system_prompt is not None:
        client.system_prompt = system_prompt
    return client.complete(prompt)


def generate_prediction_summary(
    values_dict: dict[str, Any],
    probability: float,
    shap_vals: np.ndarray,
    feature_order: list[str] | None = None,
) -> str:
    return fetch_llm_summary(build_llm_prompt(values_dict, probability, shap_vals, feature_order))


# ---------------------------------------------------------------------------
# COMMUTE NDD risk-difference demo prompt
# ---------------------------------------------------------------------------

COMMUTE_LLM_SYSTEM_PROMPT = (
    "You explain a synthetic NDD risk-difference demonstration model. "
    "Use only the supplied JSON payload. This is a demo, not a validated model, "
    "and the risk difference is model-based rather than a causal estimate. "
    "Do not mention treatment resistance, depression, antidepressants, or "
    "treatment plans, and do not invent PMIDs, papers, evidence, or clinical "
    "claims. Do not give medical advice."
)

COMMUTE_FEATURE_UNITS = {
    "age": "years",
    "months_since_covid": "months",
    "bmi": "kg/m2",
    "physical_activity_minutes_per_week": "minutes/week",
    "alcohol_units_per_week": "units/week",
    "sleep_hours": "hours",
}

MAX_COMMUTE_INFLUENTIAL_FEATURES = 5


def _format_commute_number(value: Any) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def format_commute_feature_value(feature: Any, value: Any) -> str:
    """Format one COMMUTE feature value using the route's catalog metadata."""

    if value is None:
        return "not provided"

    options = getattr(feature, "options", None) or []
    for option in options:
        option_value = getattr(option, "value", None)
        option_label = getattr(option, "label", None)
        if isinstance(option, dict):
            option_value = option.get("value")
            option_label = option.get("label")
        if option_value == value:
            return str(option_label)

    unit = getattr(feature, "unit", None) or COMMUTE_FEATURE_UNITS.get(
        getattr(feature, "id", "")
    )
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        formatted = _format_commute_number(value)
        return f"{formatted} {unit}" if unit else formatted
    return str(value)


def _commute_influential_features(
    values: dict[str, Any],
    features: list[Any],
    shap_entries: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    features_by_id = {getattr(feature, "id", ""): feature for feature in features}
    raising: list[dict[str, Any]] = []
    lowering: list[dict[str, Any]] = []
    for entry in shap_entries:
        feature_id = entry["feature_id"]
        feature = features_by_id.get(feature_id)
        contribution = float(entry.get("shap_value", 0.0))
        item = {
            "feature_id": feature_id,
            "feature_label": entry.get("feature_label")
            or getattr(feature, "label", feature_id),
            "selected_value": entry.get("selected_value_label")
            or (
                format_commute_feature_value(feature, values.get(feature_id))
                if feature is not None
                else values.get(feature_id)
            ),
            "risk_difference_contribution": round(contribution, 6),
        }
        if contribution > 0 and len(raising) < MAX_COMMUTE_INFLUENTIAL_FEATURES:
            bucket = raising
        elif contribution < 0 and len(lowering) < MAX_COMMUTE_INFLUENTIAL_FEATURES:
            bucket = lowering
        else:
            continue
        bucket.append(item)
    return {"raising": raising, "lowering": lowering}


def build_commute_ndd_llm_prompt(
    *,
    values: dict[str, Any],
    features: list[Any],
    risk_with_covid: float,
    risk_without_covid: float,
    risk_difference: float,
    label: str,
    shap_entries: list[dict[str, Any]],
    is_anomaly: bool,
) -> str:
    """Build a grounded prompt for the COMMUTE NDD risk-difference demo."""

    influential = _commute_influential_features(values, features, shap_entries)
    prompt_payload = {
        "task": (
            "Explain, in plain language, the model-derived NDD risk difference "
            "for this synthetic demo using only the supplied values, "
            "risk-difference feature contributions, and risk-difference "
            "definition."
        ),
        "demo_model": True,
        "validated_model": False,
        "risk_difference_definition": (
            "risk_with_covid minus risk_without_covid from the same fitted model"
        ),
        "counterfactual_definition": (
            "The same fitted model with a fixed modeled COVID-19 exposure "
            "(covid_infection_severity=3, months_since_covid=12) compared with "
            "the same profile with both exposure features set to 0. The "
            "exposure is a demo assumption, not patient-reported severity."
        ),
        "risk_with_covid": round(float(risk_with_covid), 4),
        "risk_without_covid": round(float(risk_without_covid), 4),
        "risk_difference": round(float(risk_difference), 6),
        "risk_label": label,
        "anomaly_flag": bool(is_anomaly),
        "feature_contributions_basis": (
            "risk-difference contrast: modeled-exposure SHAP minus "
            "not-exposed counterfactual SHAP for each clinical feature; "
            "positive values raise the estimated risk difference and "
            "negative values lower it"
        ),
        "feature_contributions_note": (
            "Feature contributions explain the estimated NDD risk difference, "
            "not baseline risk alone. The omitted fixed exposure features "
            "account for the remainder of the risk difference: COVID-19 "
            "severity and months since COVID are fixed modeling assumptions, "
            "not patient-settable inputs. The classification block is the "
            "authoritative total."
        ),
        "features_raising_risk": influential["raising"],
        "features_lowering_risk": influential["lowering"],
        "rules": [
            "Use plain language and keep the explanation to 2-4 short sentences.",
            "Only mention features and values supplied in this payload.",
            "Use features_raising_risk and features_lowering_risk to explain contributions to the estimated NDD risk difference.",
            "Do not present feature contributions as baseline-risk-only contributions.",
            "Do not claim the listed clinical features alone reconcile the total risk difference; the omitted fixed exposure features account for the remainder, and the classification block is the authoritative total.",
            "Do not include COVID-19 severity or months since COVID in the feature contributions; they are fixed modeling assumptions and are not patient-settable inputs.",
            "The COVID-19 exposure is a fixed modeling assumption for this demo, not patient-reported severity.",
            "State that this is a synthetic demonstration model, not a validated COMMUTE model.",
            "State that the risk difference is model-based, not a validated causal estimate.",
            "Do not mention treatment resistance, depression, antidepressants, or treatment plans.",
            "Do not invent PMIDs, papers, evidence, clinical guidelines, or clinical claims.",
            "Do not claim that COVID-19 causes a neurodegenerative disease; describe only what the demo model computes.",
            "Do not give medical advice.",
        ],
    }
    return json.dumps(prompt_payload, indent=2)


def generate_commute_ndd_summary(
    *,
    values: dict[str, Any],
    features: list[Any],
    risk_with_covid: float,
    risk_without_covid: float,
    risk_difference: float,
    label: str,
    shap_entries: list[dict[str, Any]],
    is_anomaly: bool,
) -> str:
    prompt = build_commute_ndd_llm_prompt(
        values=values,
        features=features,
        risk_with_covid=risk_with_covid,
        risk_without_covid=risk_without_covid,
        risk_difference=risk_difference,
        label=label,
        shap_entries=shap_entries,
        is_anomaly=is_anomaly,
    )
    return fetch_llm_summary(prompt, system_prompt=COMMUTE_LLM_SYSTEM_PROMPT)
