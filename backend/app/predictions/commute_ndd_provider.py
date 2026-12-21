"""In-process provider for the COMMUTE NDD risk-difference demo route.

This route is a demonstration placeholder. It uses a synthetic in-process
model, exposes a route-scoped feature catalog, and never reads a treatment
plan. Future real COMMUTE prediction routes register alongside it through the
same provider/route configuration mechanism.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

from ..clients.llm_client import LLMClientError
from ..defaults.commute_ndd_model import (
    COVID_FEATURE_IDS,
    DEFAULT_CONTAMINATION,
    DEFAULT_N_ESTIMATORS,
    DEFAULT_N_SAMPLES,
    MODELED_COVID_EXPOSURE,
    MODELED_COVID_EXPOSURE_DESCRIPTION,
    SHAP_SUM_TOLERANCE,
    CommuteNddModel,
    get_commute_ndd_model,
)
from ..defaults.commute_ndd_data import RANDOM_STATE
from ..schemas.prediction_envelope import OutputBlock, OutputDescriptor
from ..services import llm_summary_service
from .base import (
    InvalidProviderConfigError,
    PatientViewContent,
    PredictionRoute,
    RouteDescriptor,
)
from .config import RouteConfig
from .features import FeatureSchema, validate_feature_schemas


logger = logging.getLogger("commute.api")

PROVIDER_ID = "commute_ndd"
DEFAULT_FEATURE_SET = "commute_ndd"
RISK_DIFFERENCE_INCREASED_ABOVE = 0.005
RISK_DIFFERENCE_DECREASED_BELOW = -0.005

_FEATURE_SET_PATHS: dict[str, Path] = {
    "commute_ndd": Path(__file__).resolve().parents[1]
    / "defaults"
    / "commute_feature_definitions.json",
}

_ALLOWED_CONFIG_KEYS = {
    "feature_set",
    "n_samples",
    "n_estimators",
    "random_state",
    "contamination",
}

DISCLAIMER = (
    "COMMUTE NDD risk-difference demo. This is a synthetic, in-process "
    "demonstration model, not a validated COMMUTE WP3 model. The risk "
    "difference is a model-based comparison, not a validated causal estimate, "
    "and it must not be used for diagnosis, prognosis, or treatment decisions."
)

COUNTERFACTUAL_DESCRIPTION = (
    "The same fitted model with a fixed modeled COVID-19 exposure "
    "(covid_infection_severity=3 and months_since_covid=12) compared with the "
    "same profile with both exposure features set to 0. The exposure is a demo "
    "assumption, not patient-reported severity."
)

PATIENT_INTRODUCTION = (
    "Welcome to your COMMUTE assessment summary. This page explains the "
    "factors associated with your estimated NDD risk difference in plain "
    "language, using the health information you have shared."
)

PATIENT_RESULT_EXPLANATION = (
    "This assessment compares two model-based estimates for your profile: one "
    "with a fixed, modeled COVID-19 exposure and one without it. The difference "
    "between them is your estimated NDD risk difference. This is a "
    "demonstration estimate only; it is not a diagnosis, a validated causal "
    "prediction, or a treatment recommendation."
)

EXPLAIN_GLOBAL_DAILY_CAP = int(os.getenv("EXPLAIN_GLOBAL_DAILY_CAP", "5000"))
_explain_usage = {"day": "", "count": 0}


def _check_global_cap() -> None:
    if EXPLAIN_GLOBAL_DAILY_CAP <= 0:  # 0 = deactivated
        return
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if _explain_usage["day"] != today:
        _explain_usage.update(day=today, count=0)
    _explain_usage["count"] += 1
    if _explain_usage["count"] > EXPLAIN_GLOBAL_DAILY_CAP:
        logger.warning("Global explain cap reached (%s)", EXPLAIN_GLOBAL_DAILY_CAP)
        raise HTTPException(
            status_code=503,
            detail="Daily demo budget reached. Please try again tomorrow.",
            headers={"Retry-After": "3600"},
        )


def load_route_feature_set(feature_set_id: str) -> list[FeatureSchema]:
    """Load a provider-owned, route-scoped feature catalog by configured name."""

    try:
        path = _FEATURE_SET_PATHS[feature_set_id]
    except KeyError as exc:
        available = ", ".join(sorted(_FEATURE_SET_PATHS))
        raise InvalidProviderConfigError(
            f"Unknown route feature set '{feature_set_id}'. Available feature sets: {available}."
        ) from exc

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidProviderConfigError(
            f"Unable to read route feature set '{feature_set_id}' from {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise InvalidProviderConfigError(
            f"Invalid JSON in route feature set '{feature_set_id}' ({path}): {exc}"
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise InvalidProviderConfigError(
            f"Route feature set '{feature_set_id}' must be an object with a 'features' list."
        )
    if not payload["features"]:
        raise InvalidProviderConfigError(
            f"Route feature set '{feature_set_id}' must declare at least one feature."
        )

    try:
        features = [FeatureSchema.model_validate(item) for item in payload["features"]]
        validate_feature_schemas(features)
    except (ValidationError, ValueError) as exc:
        raise InvalidProviderConfigError(
            f"Invalid feature schema in route feature set '{feature_set_id}': {exc}"
        ) from exc
    return features


def _integer_config(
    config: dict[str, Any],
    key: str,
    default: int,
    *,
    minimum: int,
) -> int:
    value = config.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidProviderConfigError(f"commute_ndd config key '{key}' must be an integer.")
    if value < minimum:
        raise InvalidProviderConfigError(
            f"commute_ndd config key '{key}' must be at least {minimum}."
        )
    return value


def _contamination_config(config: dict[str, Any]) -> float:
    value = config.get("contamination", DEFAULT_CONTAMINATION)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidProviderConfigError(
            "commute_ndd config key 'contamination' must be numeric."
        )
    contamination = float(value)
    if not 0.0 < contamination < 0.5:
        raise InvalidProviderConfigError(
            "commute_ndd config key 'contamination' must be between 0 and 0.5."
        )
    return contamination


class CommuteNddProvider:
    provider_id = PROVIDER_ID

    def validate_config(self, config: dict[str, Any]) -> None:
        unknown = sorted(set(config) - _ALLOWED_CONFIG_KEYS)
        if unknown:
            raise InvalidProviderConfigError(
                "commute_ndd accepts only feature_set, n_samples, n_estimators, "
                f"random_state, and contamination; unknown config keys: {', '.join(unknown)}."
            )
        feature_set = config.get("feature_set", DEFAULT_FEATURE_SET)
        if not isinstance(feature_set, str) or not feature_set.strip():
            raise InvalidProviderConfigError(
                "commute_ndd config key 'feature_set' must be a non-empty string."
            )
        if feature_set.strip() not in _FEATURE_SET_PATHS:
            available = ", ".join(sorted(_FEATURE_SET_PATHS))
            raise InvalidProviderConfigError(
                f"commute_ndd config key 'feature_set' must be one of: {available}."
            )
        _integer_config(config, "n_samples", DEFAULT_N_SAMPLES, minimum=10)
        _integer_config(config, "n_estimators", DEFAULT_N_ESTIMATORS, minimum=10)
        _integer_config(config, "random_state", RANDOM_STATE, minimum=0)
        _contamination_config(config)

    def build(self, route_config: RouteConfig) -> PredictionRoute:
        feature_set = str(route_config.config.get("feature_set", DEFAULT_FEATURE_SET)).strip()
        features = load_route_feature_set(feature_set)
        return CommuteNddRoute(route_config, features)


class CommuteNddRoute:
    def __init__(self, route_config: RouteConfig, features: list[FeatureSchema]) -> None:
        self._route_config = route_config
        self._features = list(features)
        self._feature_by_id = {feature.id: feature for feature in self._features}
        self._n_samples = _integer_config(
            route_config.config, "n_samples", DEFAULT_N_SAMPLES, minimum=10
        )
        self._n_estimators = _integer_config(
            route_config.config, "n_estimators", DEFAULT_N_ESTIMATORS, minimum=10
        )
        self._random_state = _integer_config(
            route_config.config, "random_state", RANDOM_STATE, minimum=0
        )
        self._contamination = _contamination_config(route_config.config)
        self._lock = Lock()
        self._model: CommuteNddModel | None = None
        self._descriptor: RouteDescriptor | None = None

    def _get_model(self) -> CommuteNddModel:
        with self._lock:
            if self._model is None:
                self._model = get_commute_ndd_model(
                    n_samples=self._n_samples,
                    n_estimators=self._n_estimators,
                    random_state=self._random_state,
                    contamination=self._contamination,
                )
            return self._model

    @property
    def descriptor(self) -> RouteDescriptor:
        with self._lock:
            if self._descriptor is None:
                self._descriptor = RouteDescriptor(
                    id=self._route_config.id,
                    label=self._route_config.label,
                    description=self._route_config.description,
                    features=list(self._features),
                    outputs=[
                        OutputDescriptor(
                            type="classification",
                            id="risk_difference",
                            label="Estimated NDD risk difference",
                        ),
                        OutputDescriptor(
                            type="shap",
                            id="shap",
                            label="Risk-difference feature contributions",
                        ),
                        OutputDescriptor(
                            type="anomaly",
                            id="anomaly",
                            label="Anomaly flag (yes/no)",
                        ),
                        OutputDescriptor(
                            type="text_explanation",
                            id="explanation",
                            label="Explanation",
                            required=False,
                        ),
                    ],
                    disclaimer=DISCLAIMER,
                    patient_view=PatientViewContent(
                        introduction=PATIENT_INTRODUCTION,
                        result_explanation=PATIENT_RESULT_EXPLANATION,
                    ),
                    model_metadata={
                        "demo": True,
                        "validated": False,
                        "synthetic": True,
                        "model_family": "in_process_synthetic",
                        "risk_difference_definition": (
                            "risk_with_covid - risk_without_covid from the same fitted model"
                        ),
                        "modeled_covid_exposure": {
                            "description": MODELED_COVID_EXPOSURE_DESCRIPTION,
                            "values": dict(MODELED_COVID_EXPOSURE),
                        },
                        "counterfactual": COUNTERFACTUAL_DESCRIPTION,
                        "shap_sum_tolerance": SHAP_SUM_TOLERANCE,
                    },
                )
            return self._descriptor

    def model_metadata(self) -> dict[str, Any]:
        return self._get_model().metadata()

    # ------------------------------------------------------------------
    # Prediction
    # ------------------------------------------------------------------
    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        return self._outputs(values, include_explanation=False)

    def explain(self, values: dict[str, Any]) -> list[OutputBlock]:
        _check_global_cap()
        return self._outputs(values, include_explanation=True)

    def _outputs(
        self,
        values: dict[str, Any],
        *,
        include_explanation: bool,
    ) -> list[OutputBlock]:
        model = self._get_model()
        route_profile = {feature.id: values[feature.id] for feature in self._features}
        profile = model.modeled_covid_profile(route_profile)
        counterfactual = model.counterfactual_features(profile)

        risk_with_covid = model.predict_proba(profile)
        risk_without_covid = model.predict_proba(counterfactual)
        risk_difference = risk_with_covid - risk_without_covid
        label, direction = self._classify(risk_difference)

        shap_with_covid = model.get_shap_values(profile)
        shap_without_covid = model.get_shap_values(counterfactual)
        shap_entries = self._shap_entries(
            profile,
            shap_with_covid,
            shap_without_covid,
        )
        is_anomaly = model.is_anomaly(profile)

        blocks = [
            OutputBlock(
                type="classification",
                id="risk_difference",
                label="Estimated NDD risk difference",
                value={
                    "label": label,
                    "score": _round(risk_difference),
                    "risk_with_covid": _round(risk_with_covid),
                    "risk_without_covid": _round(risk_without_covid),
                    "risk_difference": _round(risk_difference),
                    "direction": direction,
                    "counterfactual": {
                        "description": COUNTERFACTUAL_DESCRIPTION,
                        "modeled_exposure": dict(MODELED_COVID_EXPOSURE),
                        "changed_features": {
                            "covid_infection_severity": 0,
                            "months_since_covid": 0,
                        },
                    },
                    "thresholds": {
                        "increased_above": RISK_DIFFERENCE_INCREASED_ABOVE,
                        "decreased_below": RISK_DIFFERENCE_DECREASED_BELOW,
                    },
                },
                metadata={
                    "demo": True,
                    "validated": False,
                    "counterfactual_description": COUNTERFACTUAL_DESCRIPTION,
                    "thresholds": {
                        "increased_above": RISK_DIFFERENCE_INCREASED_ABOVE,
                        "decreased_below": RISK_DIFFERENCE_DECREASED_BELOW,
                    },
                },
            ),
            OutputBlock(
                type="shap",
                id="shap",
                label="Risk-difference feature contributions",
                value=shap_entries,
                metadata={
                    "basis": "risk_difference_contrast",
                    "basis_description": (
                        "SHAP contribution to the estimated NDD risk difference "
                        "for each clinical feature: modeled-exposure SHAP minus "
                        "not-exposed counterfactual SHAP."
                    ),
                    "basis_note": (
                        "These clinical entries explain contributions to the "
                        "estimated NDD risk difference, not baseline risk alone."
                    ),
                    "sum_note": (
                        "The omitted fixed exposure features account for the "
                        "remainder of the risk difference. The classification "
                        "block is the authoritative total; the displayed clinical "
                        "entries do not reconcile it by themselves."
                    ),
                    "excluded_features": list(COVID_FEATURE_IDS),
                    "excluded_note": (
                        "covid_infection_severity and months_since_covid are "
                        "fixed modeling assumptions, not patient-settable inputs, "
                        "so they are not chart entries."
                    ),
                    "chart_note": (
                        "Bars show each clinical feature's contribution to the "
                        "estimated NDD risk difference; the omitted fixed exposure "
                        "features account for the remainder."
                    ),
                    "direction_note": (
                        "direction=raises means the feature increases the "
                        "estimated risk difference; direction=lowers means it "
                        "decreases it."
                    ),
                    "sorted_by": "abs_shap_value",
                },
            ),
            OutputBlock(
                type="anomaly",
                id="anomaly",
                label="Anomaly flag (yes/no)",
                value=bool(is_anomaly),
                metadata={
                    "question": "Is this profile unusual for the synthetic population?",
                    "answer": "yes" if is_anomaly else "no",
                    "detector": "IsolationForest",
                    "contamination": self._contamination,
                },
            ),
        ]

        if include_explanation:
            try:
                explanation = llm_summary_service.generate_commute_ndd_summary(
                    values=profile,
                    features=self._features,
                    risk_with_covid=risk_with_covid,
                    risk_without_covid=risk_without_covid,
                    risk_difference=risk_difference,
                    label=label,
                    shap_entries=shap_entries,
                    is_anomaly=is_anomaly,
                )
            except LLMClientError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            blocks.append(
                OutputBlock(
                    type="text_explanation",
                    id="explanation",
                    label="Explanation",
                    value=explanation,
                )
            )

        return blocks

    def _classify(self, risk_difference: float) -> tuple[str, str]:
        if risk_difference > RISK_DIFFERENCE_INCREASED_ABOVE:
            return "Increased risk", "increased"
        if risk_difference < RISK_DIFFERENCE_DECREASED_BELOW:
            return "Decreased risk", "decreased"
        return "No meaningful change", "unchanged"

    def _shap_entries(
        self,
        profile: dict[str, Any],
        shap_with_covid: Any,
        shap_without_covid: Any,
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for index, feature_id in enumerate(self._get_model().feature_cols):
            if feature_id in COVID_FEATURE_IDS:
                continue
            feature = self._feature_by_id[feature_id]
            with_covid = float(shap_with_covid[index])
            without_covid = float(shap_without_covid[index])
            difference = with_covid - without_covid
            entries.append(
                {
                    "feature_id": feature_id,
                    "feature_label": feature.label,
                    "category": feature.category,
                    "selected_value": profile[feature_id],
                    "selected_value_label": llm_summary_service.format_commute_feature_value(
                        feature, profile[feature_id]
                    ),
                    "shap_with_covid": _round(with_covid),
                    "shap_without_covid": _round(without_covid),
                    "shap_value": _round(difference),
                    "abs_shap_value": _round(abs(difference)),
                    "direction": (
                        "raises" if difference > 0 else "lowers" if difference < 0 else "neutral"
                    ),
                }
            )
        return sorted(entries, key=lambda entry: entry["abs_shap_value"], reverse=True)


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)
