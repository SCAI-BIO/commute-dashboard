"""In-process demo provider that preserves the current treatment-resistance demo.

It contains no pickle loading of its own; model artifacts remain the existing
model loader's concern until reusable component loaders arrive in #5. The
provider owns its internal model lifecycle and may cache the loaded model, but
never caches per-feature-value predictions.
"""

from __future__ import annotations

from threading import Lock
from typing import Any

from ..io.feature_loader import get_features_ui
from ..io.model_loader import get_model, model_source
from ..schemas.prediction_envelope import OutputBlock, OutputDescriptor
from ..services.feature_service import get_features_response, parse_prediction_payload
from ..services.prediction_service import (
    CONFIDENCE_LEVEL_DEFAULT,
    build_explanation_response,
    build_prediction_response,
    get_tsne_response,
)
from .base import (
    InvalidProviderConfigError,
    PredictionRoute,
    RouteDescriptor,
)
from .config import RouteConfig
from .features import feature_schema_from_legacy


DISCLAIMER = (
    "This demo uses synthetic data for illustration purposes only. "
    "It is not a medical device and must not be used for diagnosis or treatment decisions."
)

_ALLOWED_CONFIG_KEYS = {"confidence_level"}


class InProcessDemoProvider:
    provider_id = "inprocess_demo"

    def validate_config(self, config: dict[str, Any]) -> None:
        unknown = sorted(set(config) - _ALLOWED_CONFIG_KEYS)
        if unknown:
            raise InvalidProviderConfigError(
                "inprocess_demo accepts only confidence_level; "
                f"unknown config keys: {', '.join(unknown)}."
            )
        if "confidence_level" in config:
            level = config["confidence_level"]
            if isinstance(level, bool) or not isinstance(level, int):
                raise InvalidProviderConfigError("inprocess_demo confidence_level must be an integer.")
            if level < 80 or level > 99:
                raise InvalidProviderConfigError(
                    "inprocess_demo confidence_level must be between 80 and 99."
                )

    def build(self, route_config: RouteConfig) -> PredictionRoute:
        return DemoPredictionRoute(route_config)


class DemoPredictionRoute:
    def __init__(self, route_config: RouteConfig) -> None:
        self._route_config = route_config
        self._confidence_level = int(
            route_config.config.get("confidence_level", CONFIDENCE_LEVEL_DEFAULT)
        )
        self._lock = Lock()
        self._model: Any | None = None
        self._descriptor: RouteDescriptor | None = None

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                self._model = get_model()
            return self._model

    @property
    def descriptor(self) -> RouteDescriptor:
        if self._descriptor is None:
            self._descriptor = RouteDescriptor(
                id=self._route_config.id,
                label=self._route_config.label,
                description=self._route_config.description,
                features=[
                    feature_schema_from_legacy(feature) for feature in get_features_ui()
                ],
                outputs=[
                    OutputDescriptor(
                        type="classification",
                        id="prediction",
                        label="Prediction",
                    ),
                    OutputDescriptor(
                        type="shap",
                        id="shap_values",
                        label="Feature contributions",
                    ),
                    OutputDescriptor(
                        type="json",
                        id="top_contributors",
                        label="Top contributors",
                        required=False,
                    ),
                    OutputDescriptor(
                        type="json",
                        id="tsne",
                        label="t-SNE position",
                        required=False,
                    ),
                    OutputDescriptor(
                        type="text_explanation",
                        id="explanation",
                        label="Explanation",
                        required=False,
                    ),
                ],
                disclaimer=DISCLAIMER,
            )
        return self._descriptor

    def model_metadata(self) -> dict[str, Any]:
        model = self._get_model()
        return {
            "type": "RandomForestClassifier",
            "auc": round(float(model.auc), 6),
            "feature_order": list(model.feature_cols),
            "training_rows": len(model.X),
            "synthetic": model_source() == "synthetic",
        }

    def _classification_block(self, prediction: dict[str, Any]) -> OutputBlock:
        return OutputBlock(
            type="classification",
            id="prediction",
            label="Prediction",
            value={
                "label": prediction["predicted_class"],
                "score": prediction["probability_resistance"],
                "conformal_prediction": prediction["conformal_prediction"],
            },
        )

    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        response = build_prediction_response(values, self._confidence_level).model_dump()
        return [
            self._classification_block(response["prediction"]),
            OutputBlock(
                type="shap",
                id="shap_values",
                label="Feature contributions",
                value=response["shap_values"],
            ),
            OutputBlock(
                type="json",
                id="top_contributors",
                label="Top contributors",
                value=response["top_contributors"],
            ),
            OutputBlock(
                type="json",
                id="tsne",
                label="t-SNE position",
                value=response["tsne"],
            ),
        ]

    def explain(self, values: dict[str, Any]) -> list[OutputBlock]:
        response = build_prediction_response(values, self._confidence_level).model_dump()
        explanation = build_explanation_response(values, self._confidence_level)
        return [
            self._classification_block(response["prediction"]),
            OutputBlock(
                type="shap",
                id="shap_values",
                label="Feature contributions",
                value=response["shap_values"],
            ),
            OutputBlock(
                type="json",
                id="top_contributors",
                label="Top contributors",
                value=response["top_contributors"],
            ),
            OutputBlock(
                type="text_explanation",
                id="explanation",
                label="Explanation",
                value=explanation.explanation,
            ),
        ]

    # Legacy adapters. Handlers select this route via legacy_route_id; no
    # route id is hard-coded in HTTP handlers and the legacy shapes are
    # produced by the existing services unchanged.

    def legacy_features(self) -> dict[str, Any]:
        return get_features_response()

    def legacy_predict(self, payload: Any) -> dict[str, Any]:
        values, confidence_level = parse_prediction_payload(payload)
        return build_prediction_response(values, confidence_level).model_dump()

    def legacy_explain(self, payload: Any) -> dict[str, Any]:
        values, confidence_level = parse_prediction_payload(payload)
        return build_explanation_response(values, confidence_level).model_dump()

    def legacy_tsne(self) -> dict[str, Any]:
        return get_tsne_response().model_dump()
