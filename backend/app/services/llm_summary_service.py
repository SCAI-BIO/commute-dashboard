import json
from typing import Any

from ..settings import get_backend_settings
from ..clients.client_factory import create_llm_client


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


# ---------------------------------------------------------------------------
# COMMUTE NDD risk demo prompt
# ---------------------------------------------------------------------------

COMMUTE_LLM_SYSTEM_PROMPT = (
    "You explain a synthetic NDD risk demonstration model. "
    "Use only the supplied JSON payload. This is a demo, not a validated model, "
    "and the predicted risk is model-derived rather than a clinical or causal "
    "estimate. Do not mention treatment resistance, antidepressants, or "
    "treatment plans, and do not invent PMIDs, papers, evidence, or clinical "
    "claims. Do not give medical advice."
)

COMMUTE_FEATURE_UNITS = {
    "age": "years",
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
            "risk_contribution": round(contribution, 6),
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
    risk_probability: float,
    label: str,
    shap_entries: list[dict[str, Any]],
    is_anomaly: bool,
) -> str:
    """Build a grounded prompt for the COMMUTE NDD risk demo."""

    influential = _commute_influential_features(values, features, shap_entries)
    prompt_payload = {
        "task": (
            "Explain, in plain language, the model-derived NDD risk for this "
            "synthetic demo using only the supplied values, feature "
            "contributions, and risk definition."
        ),
        "demo_model": True,
        "validated_model": False,
        "risk_definition": (
            "Model-predicted probability of the synthetic NDD outcome from the "
            "demo RandomForestClassifier."
        ),
        "risk_probability": round(float(risk_probability), 4),
        "risk_label": label,
        "anomaly_flag": bool(is_anomaly),
        "feature_contributions_basis": (
            "SHAP contributions to the estimated NDD risk for each clinical "
            "feature; positive values raise the estimated risk and negative "
            "values lower it"
        ),
        "feature_contributions_note": (
            "Feature contributions explain the deviation of this prediction "
            "from the model's background expected risk. The classification "
            "block is the authoritative total."
        ),
        "features_raising_risk": influential["raising"],
        "features_lowering_risk": influential["lowering"],
        "rules": [
            "Use plain language and keep the explanation to 2-4 short sentences.",
            "Only mention features and values supplied in this payload.",
            "Use features_raising_risk and features_lowering_risk to explain contributions to the estimated NDD risk.",
            "Do not present feature contributions as causal effects.",
            "Do not claim that the listed contributions alone reconcile the total risk; the classification block is the authoritative total.",
            "State that this is a synthetic demonstration model, not a validated COMMUTE model.",
            "State that the predicted risk is model-derived and is not a diagnosis or a validated clinical prediction.",
            "Do not mention treatment resistance, antidepressants, or treatment plans.",
            "Do not invent PMIDs, papers, evidence, clinical guidelines, or clinical claims.",
            "Do not give medical advice.",
        ],
    }
    return json.dumps(prompt_payload, indent=2)


def generate_commute_ndd_summary(
    *,
    values: dict[str, Any],
    features: list[Any],
    risk_probability: float,
    label: str,
    shap_entries: list[dict[str, Any]],
    is_anomaly: bool,
) -> str:
    prompt = build_commute_ndd_llm_prompt(
        values=values,
        features=features,
        risk_probability=risk_probability,
        label=label,
        shap_entries=shap_entries,
        is_anomaly=is_anomaly,
    )
    return fetch_llm_summary(prompt, system_prompt=COMMUTE_LLM_SYSTEM_PROMPT)
