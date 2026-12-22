"""Route configuration validation.

Configuration is plain JSON: it can select a registered provider and pass
opaque, provider-specific options, but it can never import code or reference
arbitrary Python paths.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .patient_inputs import PatientInputSource


RouteView = Literal["medical", "patient"]


class RouteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    label: str = Field(min_length=1)
    description: str = ""
    enabled: bool = True
    discoverable: bool = True
    default: bool = False
    # Presentation modes this route supports. The first entry is the default
    # view when the URL does not select an available view. Omitted configs
    # keep the historical medical-only behavior.
    views: list[RouteView] = Field(default_factory=lambda: ["medical"])
    provider: str = Field(min_length=1)
    config: dict[str, Any] = Field(default_factory=dict)
    # Optional per-route patient input mapping. Its presence opts the route
    # into the patient-centric resolver; absent means the route is not
    # patient-centric.
    patient_inputs: dict[str, PatientInputSource] | None = None
    # When true, a route feature with no stored or derived patient value may
    # fall back to the feature's declared default. This keeps route defaults
    # usable without writing them into every patient record.
    patient_input_defaults: bool = False
    rate_limits: dict[str, str] | None = None

    @field_validator("id", "label", "provider", mode="before")
    @classmethod
    def _strip_required_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("views")
    @classmethod
    def _validate_views(cls, value: list[RouteView]) -> list[RouteView]:
        if not value:
            raise ValueError("views must contain at least one view.")
        if len(value) != len(set(value)):
            raise ValueError("views must not contain duplicate view names.")
        return value

    @field_validator("description", mode="before")
    @classmethod
    def _strip_description(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return value.strip()


class PredictionRoutesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    routes: list[RouteConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_routes(self) -> "PredictionRoutesConfig":
        route_ids = [route.id for route in self.routes]
        if len(route_ids) != len(set(route_ids)):
            raise ValueError("Route configuration contains duplicate route ids.")

        defaults = [route for route in self.routes if route.default]
        if len(defaults) > 1:
            raise ValueError("At most one route may be marked default: true.")
        if defaults:
            default_route = defaults[0]
            if not default_route.enabled or not default_route.discoverable:
                raise ValueError("The default route must be enabled and discoverable.")
        return self


def load_prediction_routes_config(path: Path) -> PredictionRoutesConfig:
    try:
        with path.open("r", encoding="utf-8") as handle:
            raw_payload = json.load(handle)
    except OSError as exc:
        raise RuntimeError(f"Unable to read prediction route configuration {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in prediction route configuration {path}: {exc}") from exc

    if not isinstance(raw_payload, dict):
        raise RuntimeError(f"Prediction route configuration must be a JSON object: {path}.")
    try:
        return PredictionRoutesConfig.model_validate(raw_payload)
    except ValidationError as exc:
        raise RuntimeError(f"Invalid prediction route configuration in {path}: {exc}") from exc
