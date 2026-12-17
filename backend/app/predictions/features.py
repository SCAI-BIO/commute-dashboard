"""Provider-supplied feature schemas and presentation hints.

The core validates feature ids/consistency and passes presentation hints
through to discovery. It never assumes a global feature catalog or a
``model_feature_order``; those belong to providers/legacy adapters.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..domain.feature import Feature


Widget = Literal["slider", "number", "select"]
FeatureDType = Literal["numeric", "categorical"]


class FeatureOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    value: Any

    @field_validator("label")
    @classmethod
    def _strip_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty.")
        return stripped


class FeatureSchema(BaseModel):
    """A route-specific feature specification.

    ``widget``/``unit``/``help`` are optional presentation hints. The core
    passes them through unchanged; the frontend decides how to render them.
    Extra provider-specific hint fields are preserved.
    """

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    dtype: FeatureDType
    default: Any
    # Resolution metadata only. ``/predict`` keeps its existing contract of
    # accepting every declared feature value explicitly.
    required: bool = True
    category: str | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[FeatureOption] | None = None
    widget: Widget | None = None
    unit: str | None = None
    help: str | None = None

    @field_validator("id", "label", mode="before")
    @classmethod
    def _strip_required_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("category", "unit", "help", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_dtype_contract(self) -> "FeatureSchema":
        if self.dtype == "numeric":
            if self.min is None or self.max is None:
                raise ValueError("numeric features require min and max.")
            if self.options is not None:
                raise ValueError("numeric features must not define options.")
            if self.max < self.min:
                raise ValueError("max must be greater than or equal to min.")
            if self.step is not None and self.step <= 0:
                raise ValueError("step must be positive.")
            default = _numeric_value(self.default, "default")
            if not self.min <= default <= self.max:
                raise ValueError("default must be within configured bounds.")
            if self.widget == "select":
                raise ValueError("numeric features cannot use the 'select' widget.")
        else:
            if not self.options:
                raise ValueError("categorical features require a non-empty options list.")
            if self.min is not None or self.max is not None or self.step is not None:
                raise ValueError("categorical features must not define min/max/step.")
            option_values = [option.value for option in self.options]
            if self.default not in option_values:
                raise ValueError("default must match one of the configured option values.")
            if self.widget in {"slider", "number"}:
                raise ValueError("categorical features may only use the 'select' widget.")
        return self


def _numeric_value(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    return number


def validate_feature_schemas(features: Iterable[FeatureSchema]) -> None:
    """Validate route-level feature consistency."""

    feature_list = list(features)
    feature_ids = [feature.id for feature in feature_list]
    if len(feature_ids) != len(set(feature_ids)):
        raise ValueError("Feature schemas contain duplicate feature ids.")


def coerce_feature_value(feature: FeatureSchema, value: Any) -> Any:
    """Validate and normalize one value against a route feature schema.

    Numeric inputs stay numeric and categorical inputs must match a declared
    option. Used by both request validation and patient-input resolution.
    """

    if feature.dtype == "numeric":
        number = _numeric_value(value, f"Feature '{feature.id}'")
        if feature.min is not None and number < feature.min:
            raise ValueError(f"Feature '{feature.id}' must be between {feature.min} and {feature.max}.")
        if feature.max is not None and number > feature.max:
            raise ValueError(f"Feature '{feature.id}' must be between {feature.min} and {feature.max}.")
        return int(number) if number.is_integer() else number

    option_values = [option.value for option in (feature.options or [])]
    if value not in option_values:
        raise ValueError(f"Feature '{feature.id}' has an invalid categorical value.")
    return value


def validate_feature_values(features: Iterable[FeatureSchema], values: Any) -> dict[str, Any]:
    """Validate submitted values against the route's feature schemas.

    All declared features must be supplied. Values are normalized so numeric
    inputs stay numeric and categorical inputs must match a declared option.
    """

    feature_list = list(features)
    if not isinstance(values, dict):
        raise ValueError("Request field 'features' must be a JSON object.")
    known_ids = {feature.id for feature in feature_list}
    unknown = sorted(set(values) - known_ids)
    if unknown:
        raise ValueError(f"Unknown features provided: {', '.join(unknown)}.")
    missing = [feature.id for feature in feature_list if feature.id not in values]
    if missing:
        raise ValueError(f"Missing required features: {', '.join(missing)}.")

    return {
        feature.id: coerce_feature_value(feature, values[feature.id])
        for feature in feature_list
    }


def feature_schema_from_legacy(feature: Feature) -> FeatureSchema:
    """Adapt the existing global feature definitions to a route schema.

    Legacy numeric features map to ``widget: "slider"`` and categorical
    features to ``widget: "select"`` for parity with the current frontend.
    """

    if feature.dtype == "numeric":
        return FeatureSchema(
            id=feature.id,
            label=feature.label,
            dtype="numeric",
            default=feature.default,
            category=feature.category,
            min=feature.params["min"],
            max=feature.params["max"],
            step=feature.params.get("step", 1),
            widget="slider",
        )
    return FeatureSchema(
        id=feature.id,
        label=feature.label,
        dtype="categorical",
        default=feature.default,
        category=feature.category,
        options=[
            {"label": option["label"], "value": option["value"]}
            for option in feature.params["options"]
        ],
        widget="select",
    )
