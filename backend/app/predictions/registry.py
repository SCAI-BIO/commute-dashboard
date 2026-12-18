"""Build, validate, look up, and discover prediction routes.

This module is format-agnostic. It treats every route as a black box that
accepts feature values and returns output blocks; model formats, model counts,
and internal composition belong to providers.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..schemas.prediction_envelope import (
    SCHEMA_VERSION,
    OutputBlock,
    PredictionEnvelope,
)
from ..settings import get_backend_settings
from .base import (
    InvalidFeatureValuesError,
    InvalidProviderConfigError,
    PredictionConfigurationError,
    PredictionError,
    PredictionRoute,
    RouteContractError,
    RouteDescriptor,
    RouteNotFoundError,
    RouteOutputError,
)
from .components import ComponentLoadError
from .config import PredictionRoutesConfig, RouteConfig, load_prediction_routes_config
from .features import validate_feature_values
from .patient_inputs import (
    PatientInputBridge,
    PatientInputMappingError,
    PatientInputResolution,
    build_route_patient_input_bridge,
)
from .providers import ProviderRegistry, get_default_provider_registry


_BUILTIN_ROUTES_PATH = Path(__file__).resolve().parents[1] / "defaults" / "prediction_routes.json"


@dataclass(frozen=True)
class BuiltRoute:
    config: RouteConfig
    route: PredictionRoute
    descriptor: RouteDescriptor
    patient_inputs: PatientInputBridge | None = None

    @property
    def supports_explain(self) -> bool:
        return callable(getattr(self.route, "explain", None))


class PredictionRouteRegistry:
    def __init__(self, config: PredictionRoutesConfig, providers: ProviderRegistry) -> None:
        self.config = config
        self.providers = providers
        self._routes: dict[str, BuiltRoute] = {}
        self._order: list[str] = []
        self._unavailable: dict[str, PredictionError] = {}
        self._build()

    def _build(self) -> None:
        for route_config in self.config.routes:
            if route_config.id in self._routes or route_config.id in self._unavailable:
                raise PredictionConfigurationError(
                    f"Duplicate route id '{route_config.id}' in prediction route configuration."
                )
            provider = self.providers.get(route_config.provider)

            try:
                provider.validate_config(dict(route_config.config))
            except ComponentLoadError as exc:
                # Component failures are isolated to this route. Everything
                # else keeps #4's fail-fast startup behavior.
                self._unavailable[route_config.id] = exc
                continue
            except Exception as exc:
                raise InvalidProviderConfigError(
                    f"Provider '{route_config.provider}' rejected config for route "
                    f"'{route_config.id}': {exc}"
                ) from exc

            try:
                route = provider.build(route_config)
                descriptor = getattr(route, "descriptor", None)
                if not isinstance(descriptor, RouteDescriptor):
                    raise RouteContractError(
                        f"Route '{route_config.id}' must expose a RouteDescriptor as .descriptor."
                    )
                if descriptor.id != route_config.id:
                    raise RouteContractError(
                        f"Route '{route_config.id}' returned descriptor id '{descriptor.id}'."
                    )
            except ComponentLoadError as exc:
                self._unavailable[route_config.id] = exc
                continue
            except RouteContractError:
                raise
            except Exception as exc:
                raise RouteContractError(
                    f"Provider '{route_config.provider}' failed to build route "
                    f"'{route_config.id}': {exc}"
                ) from exc

            try:
                patient_inputs = build_route_patient_input_bridge(
                    route_config,
                    route,
                    descriptor,
                )
            except PatientInputMappingError as exc:
                # An invalid patient input mapping isolates only this route,
                # mirroring component-loading failures.
                self._unavailable[route_config.id] = exc
                continue

            self._routes[route_config.id] = BuiltRoute(
                config=route_config,
                route=route,
                descriptor=descriptor,
                patient_inputs=patient_inputs,
            )
            self._order.append(route_config.id)

    def get(self, route_id: str) -> BuiltRoute:
        if route_id in self._unavailable:
            raise RouteNotFoundError(
                f"Prediction route '{route_id}' is unavailable: {self._unavailable[route_id]}"
            )
        try:
            return self._routes[route_id]
        except KeyError as exc:
            raise RouteNotFoundError(f"Unknown prediction route '{route_id}'.") from exc

    def unavailable_routes(self) -> dict[str, str]:
        """Return route ids isolated by component-loading or mapping failures."""

        return {route_id: str(error) for route_id, error in self._unavailable.items()}

    def _enabled_route(self, route_id: str) -> BuiltRoute:
        built = self.get(route_id)
        if not built.config.enabled:
            raise RouteNotFoundError(f"Prediction route '{route_id}' is disabled.")
        return built

    @property
    def default_route_id(self) -> str | None:
        available = [
            route for route in self.config.routes if route.id not in self._unavailable
        ]
        configured = [route for route in available if route.default]
        if configured:
            return configured[0].id
        for route in available:
            if route.enabled and route.discoverable:
                return route.id
        return None

    def legacy_route(self) -> BuiltRoute | None:
        legacy_route_id = self.config.legacy_route_id
        if legacy_route_id is None:
            return None
        built = self._routes.get(legacy_route_id)
        if built is None or not built.config.enabled:
            return None
        return built

    def legacy_response(self, operation: str, *args: Any) -> Any:
        built = self.legacy_route()
        if built is None:
            if self.config.legacy_route_id is None:
                raise RouteNotFoundError(
                    "No legacy prediction route is configured; legacy endpoints are unavailable."
                )
            raise RouteNotFoundError(
                f"Legacy prediction route '{self.config.legacy_route_id}' is absent or disabled."
            )
        adapter = getattr(built.route, f"legacy_{operation}", None)
        if not callable(adapter):
            raise RouteNotFoundError(
                f"Prediction route '{built.config.id}' does not provide legacy {operation}."
            )
        return adapter(*args)

    def discovery(self) -> dict[str, Any]:
        default_route_id = self.default_route_id
        routes: list[dict[str, Any]] = []
        for order, route_config in enumerate(self.config.routes):
            built = self._routes.get(route_config.id)
            if built is None:
                # A route isolated by a component-loading failure is omitted
                # from discovery entirely.
                continue
            if not route_config.enabled or not route_config.discoverable:
                continue
            endpoints = {
                "predict": f"/api/prediction-routes/{route_config.id}/predict",
            }
            if built.supports_explain:
                endpoints["explain"] = f"/api/prediction-routes/{route_config.id}/explain"
            routes.append(
                {
                    "id": route_config.id,
                    "label": route_config.label,
                    "description": route_config.description,
                    "provider": route_config.provider,
                    "order": order,
                    "default": route_config.id == default_route_id,
                    "schema_version": SCHEMA_VERSION,
                    "features": [
                        feature.model_dump(exclude_none=True)
                        for feature in built.descriptor.features
                    ],
                    "outputs": [
                        output.model_dump(exclude_none=True)
                        for output in built.descriptor.outputs
                    ],
                    "endpoints": endpoints,
                    "rate_limits": dict(route_config.rate_limits or {}),
                    "supports_explain": built.supports_explain,
                }
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "default_route_id": default_route_id,
            "routes": routes,
        }

    def _validated_values(self, built: BuiltRoute, values: Any) -> dict[str, Any]:
        try:
            return validate_feature_values(built.descriptor.features, values)
        except ValueError as exc:
            raise InvalidFeatureValuesError(str(exc)) from exc

    def _validated_outputs(
        self,
        built: BuiltRoute,
        raw_blocks: Any,
    ) -> list[OutputBlock]:
        if not isinstance(raw_blocks, list):
            raise RouteOutputError(
                f"Route '{built.config.id}' must return a list of output blocks."
            )
        declared = {output.id: output for output in built.descriptor.outputs}
        validated: list[OutputBlock] = []
        seen_ids: set[str] = set()
        for raw_block in raw_blocks:
            try:
                block = (
                    raw_block
                    if isinstance(raw_block, OutputBlock)
                    else OutputBlock.model_validate(raw_block)
                )
            except ValidationError as exc:
                raise RouteOutputError(
                    f"Route '{built.config.id}' produced an invalid output block: {exc}"
                ) from exc

            if block.id not in declared:
                raise RouteOutputError(
                    f"Route '{built.config.id}' returned undeclared output id '{block.id}'."
                )
            declared_output = declared[block.id]
            if block.type != declared_output.type:
                raise RouteOutputError(
                    f"Route '{built.config.id}' declared output id '{block.id}' as "
                    f"'{declared_output.type}' but returned '{block.type}'."
                )
            if block.id in seen_ids:
                raise RouteOutputError(
                    f"Route '{built.config.id}' returned duplicate output id '{block.id}'."
                )
            seen_ids.add(block.id)
            validated.append(block)

        missing = [
            output.id
            for output in built.descriptor.outputs
            if output.required and output.id not in seen_ids
        ]
        if missing:
            raise RouteOutputError(
                f"Route '{built.config.id}' omitted required outputs: {', '.join(missing)}."
            )
        return validated

    def _model_metadata(self, built: BuiltRoute) -> dict[str, Any]:
        metadata = dict(built.descriptor.model_metadata)
        getter = getattr(built.route, "model_metadata", None)
        if callable(getter):
            extra = getter()
            if extra is None:
                return metadata
            if not isinstance(extra, dict):
                raise RouteOutputError(
                    f"Route '{built.config.id}' model_metadata() must return an object."
                )
            metadata.update(extra)
        return metadata

    def _envelope(
        self,
        built: BuiltRoute,
        values: dict[str, Any],
        outputs: list[OutputBlock],
    ) -> PredictionEnvelope:
        return PredictionEnvelope(
            schema_version=SCHEMA_VERSION,
            route_id=built.config.id,
            features=dict(values),
            outputs=outputs,
            model=self._model_metadata(built),
            disclaimer=built.descriptor.disclaimer,
            warnings=[],
        )

    def predict(self, route_id: str, values: Any) -> PredictionEnvelope:
        built = self._enabled_route(route_id)
        normalized = self._validated_values(built, values)
        raw_outputs = built.route.predict(normalized)
        return self._envelope(built, normalized, self._validated_outputs(built, raw_outputs))

    def resolve_patient_inputs(self, route_id: str, patient: Any) -> PatientInputResolution:
        """Resolve a route's model-facing inputs from a patient, read-only."""

        built = self._enabled_route(route_id)
        if built.patient_inputs is None:
            raise RouteNotFoundError(
                f"Prediction route '{route_id}' does not declare patient input mappings."
            )
        return built.patient_inputs.resolve(patient)

    def explain(self, route_id: str, values: Any) -> PredictionEnvelope:
        built = self._enabled_route(route_id)
        explain_method = getattr(built.route, "explain", None)
        if not callable(explain_method):
            raise RouteNotFoundError(
                f"Prediction route '{route_id}' does not support explain."
            )
        normalized = self._validated_values(built, values)
        raw_outputs = explain_method(normalized)
        return self._envelope(built, normalized, self._validated_outputs(built, raw_outputs))


def _resolve_config_path(config_path: str | Path | None) -> Path:
    if config_path is not None:
        path = Path(config_path)
    else:
        configured_path = get_backend_settings().prediction_routes_config_path
        path = _BUILTIN_ROUTES_PATH if configured_path is None else Path(configured_path)
    if not path.exists():
        raise RuntimeError(f"Prediction route configuration does not exist: {path}.")
    if not path.is_file():
        raise RuntimeError(f"Prediction route configuration must point to a file: {path}.")
    return path


def build_prediction_route_registry(
    config: PredictionRoutesConfig | None = None,
    *,
    providers: ProviderRegistry | None = None,
    config_path: str | Path | None = None,
) -> PredictionRouteRegistry:
    if config is None:
        config = load_prediction_routes_config(_resolve_config_path(config_path))
    if providers is None:
        providers = get_default_provider_registry()
    return PredictionRouteRegistry(config, providers)


_registry: PredictionRouteRegistry | None = None


def get_prediction_route_registry() -> PredictionRouteRegistry:
    global _registry
    if _registry is None:
        _registry = build_prediction_route_registry()
    return _registry


def _reset_prediction_route_registry_for_tests() -> None:
    global _registry
    _registry = None
