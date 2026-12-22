"""Provider/route contracts and prediction-domain errors.

This module is format-agnostic: it does not import pickle, sklearn, shap, or
any model-loading library. Providers own their internal composition.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..schemas.prediction_envelope import OutputBlock, OutputDescriptor
from .features import FeatureSchema, validate_feature_schemas


if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import RouteConfig


class PredictionError(Exception):
    """Base class for prediction-route errors."""


class PredictionConfigurationError(PredictionError):
    """Raised when route/provider configuration is invalid."""


class UnknownProviderError(PredictionConfigurationError):
    """Raised when config selects a provider that is not registered."""


class InvalidProviderConfigError(PredictionConfigurationError):
    """Raised when a provider rejects its opaque config."""


class RouteContractError(PredictionConfigurationError):
    """Raised when a provider builds an invalid route or descriptor."""


class RouteNotFoundError(PredictionError):
    """Raised when a route is absent, disabled, or does not support an operation."""


class RouteOutputError(PredictionError):
    """Raised when a provider returns a malformed or undeclared response."""


class InvalidFeatureValuesError(ValueError):
    """Raised when submitted feature values do not match a route schema."""


class PatientViewContent(BaseModel):
    """Route-owned plain-language content for the patient-facing view."""

    model_config = ConfigDict(extra="forbid")

    introduction: str = Field(min_length=1)
    result_explanation: str = Field(min_length=1)

    @field_validator("introduction", "result_explanation", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()


class RouteDescriptor(BaseModel):
    """Static description of a route: features, outputs, and metadata."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    description: str = ""
    features: list[FeatureSchema] = Field(default_factory=list)
    outputs: list[OutputDescriptor] = Field(default_factory=list)
    disclaimer: str = ""
    # Optional contract required when a route selects the patient view.
    patient_view: PatientViewContent | None = None
    model_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id", "label")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty.")
        return stripped

    @model_validator(mode="after")
    def _validate_descriptor(self) -> "RouteDescriptor":
        validate_feature_schemas(self.features)
        output_ids = [output.id for output in self.outputs]
        if len(output_ids) != len(set(output_ids)):
            raise ValueError("output descriptor ids must be unique.")
        return self


@runtime_checkable
class PredictionRoute(Protocol):
    """A built route. ``explain`` is optional; callers use ``getattr``."""

    @property
    def descriptor(self) -> RouteDescriptor:
        ...

    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        ...


@runtime_checkable
class RouteProvider(Protocol):
    """A code-level provider registered by id.

    Config can only select a registered provider id and pass opaque JSON
    options. It cannot import modules or execute arbitrary code.
    """

    provider_id: str

    def validate_config(self, config: dict[str, Any]) -> None:
        ...

    def build(self, route_config: "RouteConfig") -> PredictionRoute:
        ...
