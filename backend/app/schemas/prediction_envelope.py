"""Versioned prediction envelope and the closed v1 output-type registry.

Field sets inside each output ``value``/``metadata`` are deliberately
provisional: unknown fields are preserved and optional fields may be omitted.
The output type names themselves are closed and versioned here so providers
cannot invent ad-hoc block types.
"""

from __future__ import annotations

import json
import math
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, field_validator, model_validator


SCHEMA_VERSION = "1"

OutputType = Literal[
    "classification",
    "regression",
    "score",
    "shap",
    "text_explanation",
    "embedding",
    "anomaly",
    "table",
    "cif_curve",
    "counterfactual_cif_curve",
    "ite",
    "json",
]

OUTPUT_TYPES: tuple[OutputType, ...] = (
    "classification",
    "regression",
    "score",
    "shap",
    "text_explanation",
    "embedding",
    "anomaly",
    "table",
    "cif_curve",
    "counterfactual_cif_curve",
    "ite",
    "json",
)


def _finite_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    return number


def _finite_list(value: Any, field_name: str) -> list[float]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of finite numbers.")
    return [_finite_number(item, field_name) for item in value]


def _dump(model: BaseModel) -> Any:
    # Exclude only fields the provider never supplied; explicitly-provided
    # extra fields (including None) are preserved.
    return model.model_dump(exclude_unset=True)


class _ExtraModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class ClassificationValue(_ExtraModel):
    label: str
    score: float

    @field_validator("label")
    @classmethod
    def _validate_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("classification label must not be empty.")
        return stripped

    @field_validator("score", mode="before")
    @classmethod
    def _validate_score(cls, value: Any) -> float:
        return _finite_number(value, "classification score")


class RegressionValue(_ExtraModel):
    value: float
    unit: str | None = None
    interval: Any | None = None

    @field_validator("value", mode="before")
    @classmethod
    def _validate_value(cls, value: Any) -> float:
        return _finite_number(value, "regression value")


class ScoreValue(_ExtraModel):
    range: Any | None = None
    unit: str | None = None

    @model_validator(mode="after")
    def _require_named_scalar(self) -> "ScoreValue":
        extras = self.model_extra or {}
        for key, value in extras.items():
            if key in {"range", "unit"}:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if math.isfinite(float(value)):
                return self
        raise ValueError("score value must contain at least one finite named scalar.")


class ShapValue(RootModel[list[dict[str, Any]]]):
    """Array of per-feature contribution entries."""


class EmbeddingValue(_ExtraModel):
    points: Any | None = None
    coordinates: Any | None = None

    @model_validator(mode="after")
    def _require_coordinates(self) -> "EmbeddingValue":
        if self.points is None and self.coordinates is None:
            raise ValueError("embedding value must include 'points' or 'coordinates'.")
        return self


class TableValue(_ExtraModel):
    columns: list[Any]
    rows: list[Any]


class CifCurveValue(_ExtraModel):
    time: list[float]
    values: list[float]
    lower: list[float] | None = None
    upper: list[float] | None = None
    unit: str | None = None

    @field_validator("time", "values", "lower", "upper", mode="before")
    @classmethod
    def _validate_series(cls, value: Any, info: Any) -> list[float] | None:
        if value is None:
            return None
        return _finite_list(value, f"{info.field_name}")

    @model_validator(mode="after")
    def _validate_lengths(self) -> "CifCurveValue":
        length = len(self.time)
        if length != len(self.values):
            raise ValueError("cif_curve time and values must have equal length.")
        if self.lower is not None and len(self.lower) != length:
            raise ValueError("cif_curve lower must have the same length as time.")
        if self.upper is not None and len(self.upper) != length:
            raise ValueError("cif_curve upper must have the same length as time.")
        return self


class IteValue(_ExtraModel):
    estimate: float
    time: list[float] | None = None
    difference: list[float] | None = None
    lower: float | list[float] | None = None
    upper: float | list[float] | None = None
    unit: str | None = None

    @field_validator("estimate", mode="before")
    @classmethod
    def _validate_estimate(cls, value: Any) -> float:
        return _finite_number(value, "ite estimate")

    @field_validator("time", "difference", mode="before")
    @classmethod
    def _validate_optional_series(cls, value: Any, info: Any) -> list[float] | None:
        if value is None:
            return None
        return _finite_list(value, f"ite {info.field_name}")

    @field_validator("lower", "upper", mode="before")
    @classmethod
    def _validate_interval(cls, value: Any, info: Any) -> float | list[float] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return _finite_list(value, f"ite {info.field_name}")
        return _finite_number(value, f"ite {info.field_name}")

    @model_validator(mode="after")
    def _validate_pairing(self) -> "IteValue":
        if (self.time is None) != (self.difference is None):
            raise ValueError("ite time and difference must be supplied together.")
        curve_length = len(self.time) if self.time is not None else None
        if curve_length is not None:
            if curve_length == 0:
                raise ValueError("ite time and difference must not be empty.")
            if curve_length != len(self.difference or []):
                raise ValueError("ite time and difference must have equal length.")
        lower_is_series = isinstance(self.lower, list)
        upper_is_series = isinstance(self.upper, list)
        if lower_is_series and curve_length is not None and len(self.lower) != curve_length:
            raise ValueError("ite lower must have the same length as time.")
        if upper_is_series and curve_length is not None and len(self.upper) != curve_length:
            raise ValueError("ite upper must have the same length as time.")
        if lower_is_series and upper_is_series and len(self.lower) != len(self.upper):
            raise ValueError("ite lower and upper must have equal length.")
        return self


def _validate_json_value(value: Any) -> Any:
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("json output value must be JSON-serializable and finite.") from exc
    return value


def _validate_model(model_type: type[BaseModel], value: Any) -> Any:
    try:
        return _dump(model_type.model_validate(value))
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc


def _validate_shap(value: Any) -> Any:
    try:
        return ShapValue.model_validate(value).model_dump()
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc


def _validate_text_explanation(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("text_explanation value must be a string.")
    return value


def _validate_anomaly(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("anomaly value must be a boolean.")
    return value


_VALUE_VALIDATORS: dict[str, Callable[[Any], Any]] = {
    "classification": lambda value: _validate_model(ClassificationValue, value),
    "regression": lambda value: _validate_model(RegressionValue, value),
    "score": lambda value: _validate_model(ScoreValue, value),
    "shap": _validate_shap,
    "text_explanation": _validate_text_explanation,
    "embedding": lambda value: _validate_model(EmbeddingValue, value),
    "anomaly": _validate_anomaly,
    "table": lambda value: _validate_model(TableValue, value),
    "cif_curve": lambda value: _validate_model(CifCurveValue, value),
    "counterfactual_cif_curve": lambda value: _validate_model(CifCurveValue, value),
    "ite": lambda value: _validate_model(IteValue, value),
    "json": _validate_json_value,
}


def validate_output_value(output_type: str, value: Any) -> Any:
    """Validate a block value against the closed output-type registry.

    Unknown types are rejected. Extra ``value`` fields are preserved.
    """

    validator = _VALUE_VALIDATORS.get(output_type)
    if validator is None:
        raise ValueError(
            f"Unknown output type '{output_type}'. Allowed types: {', '.join(OUTPUT_TYPES)}."
        )
    return validator(value)


class OutputBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: OutputType
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    value: Any
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id", "label")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty.")
        return stripped

    @model_validator(mode="after")
    def _validate_value(self) -> "OutputBlock":
        try:
            self.value = validate_output_value(self.type, self.value)
        except ValueError as exc:
            raise ValueError(f"Invalid value for output type '{self.type}': {exc}") from exc
        return self


class OutputDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: OutputType
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    required: bool = True

    @field_validator("id", "label")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty.")
        return stripped


class PredictionEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=SCHEMA_VERSION, min_length=1)
    route_id: str = Field(min_length=1)
    features: dict[str, Any]
    outputs: list[OutputBlock]
    model: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = ""
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_output_ids(self) -> "PredictionEnvelope":
        output_ids = [block.id for block in self.outputs]
        if len(output_ids) != len(set(output_ids)):
            raise ValueError("output block ids must be unique.")
        return self
