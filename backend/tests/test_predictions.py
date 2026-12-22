import ast
import json
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.predictions.base import (
    InvalidProviderConfigError,
    PredictionConfigurationError,
    RouteContractError,
    RouteNotFoundError,
    RouteOutputError,
    UnknownProviderError,
)
from app.predictions.config import (
    PredictionRoutesConfig,
    RouteConfig,
    load_prediction_routes_config,
)
from app.predictions.features import (
    FeatureSchema,
    validate_feature_values,
)
from app.predictions.providers import (
    ProviderRegistry,
    get_default_provider_registry,
)
from app.predictions.registry import (
    PredictionRouteRegistry,
    _reset_prediction_route_registry_for_tests,
    get_prediction_route_registry,
)
from app.schemas.prediction_envelope import (
    OutputBlock,
    OutputDescriptor,
    SCHEMA_VERSION,
)
from app.settings import _reset_backend_settings_for_tests


client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _reset_prediction_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PREDICTION_ROUTES_CONFIG_PATH", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_PASSWORD", raising=False)
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    yield
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()


def _reset_provider_registry_for_tests() -> None:
    from app.predictions import providers

    providers._reset_provider_registry_for_tests()


def numeric_feature(
    feature_id: str = "x",
    *,
    default: float = 1,
    minimum: float = 0,
    maximum: float = 10,
    **extra: Any,
) -> FeatureSchema:
    return FeatureSchema(
        id=feature_id,
        label=feature_id.title(),
        dtype="numeric",
        default=default,
        min=minimum,
        max=maximum,
        step=extra.pop("step", 1),
        **extra,
    )


def categorical_feature(feature_id: str = "c", *, default: Any = "a") -> FeatureSchema:
    return FeatureSchema(
        id=feature_id,
        label=feature_id.title(),
        dtype="categorical",
        default=default,
        options=[
            {"label": "A", "value": "a"},
            {"label": "B", "value": "b"},
        ],
        widget="select",
    )


def output_descriptor(
    output_type: str = "regression",
    output_id: str = "out",
    *,
    required: bool = True,
) -> OutputDescriptor:
    return OutputDescriptor(type=output_type, id=output_id, label=output_id, required=required)


def output_block(output_type: str, value: Any, output_id: str = "out") -> OutputBlock:
    return OutputBlock(type=output_type, id=output_id, label=output_id, value=value)


def route_config(route_id: str, provider_id: str, **kwargs: Any) -> RouteConfig:
    return RouteConfig(id=route_id, label=route_id, provider=provider_id, **kwargs)


class PredictOnlyRoute:
    def __init__(
        self,
        descriptor,
        predict_fn: Callable[[dict[str, Any]], list[OutputBlock]],
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.descriptor = descriptor
        self._predict_fn = predict_fn
        self._metadata = metadata or {}

    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        return self._predict_fn(values)

    def model_metadata(self) -> dict[str, Any]:
        return dict(self._metadata)


class ExplainingRoute(PredictOnlyRoute):
    def __init__(self, *args: Any, explain_fn: Callable[[dict[str, Any]], list[OutputBlock]], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._explain_fn = explain_fn

    def explain(self, values: dict[str, Any]) -> list[OutputBlock]:
        return self._explain_fn(values)


class FunctionProvider:
    def __init__(
        self,
        provider_id: str,
        builder: Callable[[RouteConfig], Any],
        validator: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.provider_id = provider_id
        self._builder = builder
        self._validator = validator

    def validate_config(self, config: dict[str, Any]) -> None:
        if self._validator is not None:
            self._validator(config)

    def build(self, route_config: RouteConfig):
        return self._builder(route_config)


def make_registry(
    routes: list[RouteConfig],
    providers: list[FunctionProvider],
) -> PredictionRouteRegistry:
    config = PredictionRoutesConfig(routes=routes)
    provider_registry = ProviderRegistry()
    for provider in providers:
        provider_registry.register(provider)
    return PredictionRouteRegistry(config, provider_registry)


def simple_regression_provider(
    value_fn: Callable[[dict[str, Any]], float],
    *,
    provider_id: str = "dummy",
    output_id: str = "out",
    required: bool = True,
    metadata: dict[str, Any] | None = None,
) -> FunctionProvider:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[output_descriptor("regression", output_id, required=required)],
            metadata=metadata,
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("regression", {"value": value_fn(values)}, output_id)],
            metadata=metadata,
        )

    return FunctionProvider(provider_id, builder)


def make_descriptor(
    route_config: RouteConfig,
    *,
    features: list[FeatureSchema] | None = None,
    outputs: list[OutputDescriptor] | None = None,
    metadata: dict[str, Any] | None = None,
    patient_view: dict[str, Any] | None = None,
):
    from app.predictions.base import RouteDescriptor

    return RouteDescriptor(
        id=route_config.id,
        label=route_config.label,
        description=route_config.description,
        features=features if features is not None else [numeric_feature()],
        outputs=outputs or [output_descriptor()],
        patient_view=patient_view,
        model_metadata=metadata or {},
    )


def _configure_global_route(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    payload: dict[str, Any],
) -> None:
    config_path = tmp_path / "prediction_routes.json"
    config_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", str(config_path))
    _reset_backend_settings_for_tests()
    _reset_prediction_route_registry_for_tests()


# ---------------------------------------------------------------------------
# Provider registry
# ---------------------------------------------------------------------------


def test_provider_registry_register_and_lookup() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = ProviderRegistry()

    registry.register(provider)

    assert registry.get("dummy") is provider
    assert registry.provider_ids() == ["dummy"]


def test_provider_registry_rejects_duplicate_provider_ids() -> None:
    registry = ProviderRegistry()
    registry.register(simple_regression_provider(lambda values: values["x"]))

    with pytest.raises(PredictionConfigurationError, match="Duplicate provider id"):
        registry.register(simple_regression_provider(lambda values: values["x"]))


def test_unknown_provider_in_config_fails() -> None:
    with pytest.raises(UnknownProviderError, match="Unknown prediction provider"):
        make_registry([route_config("route-a", "missing")], [])


def test_provider_rejecting_its_config_fails_with_route_context() -> None:
    def validator(config: dict[str, Any]) -> None:
        if config.get("bad"):
            raise InvalidProviderConfigError("bad provider option")

    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(make_descriptor(route), lambda values: []),
        validator,
    )

    with pytest.raises(InvalidProviderConfigError, match="route-a"):
        make_registry([route_config("route-a", "dummy", config={"bad": True})], [provider])


def test_provider_build_errors_become_actionable_contract_errors() -> None:
    def broken_builder(route: RouteConfig):
        raise ValueError("boom")

    with pytest.raises(RouteContractError, match="failed to build route 'route-a'"):
        make_registry([route_config("route-a", "dummy")], [FunctionProvider("dummy", broken_builder)])


def test_descriptor_id_must_match_route_config() -> None:
    def builder(route: RouteConfig):
        from app.predictions.base import RouteDescriptor

        descriptor = RouteDescriptor(id="different", label="Different")
        return PredictOnlyRoute(descriptor, lambda values: [])

    with pytest.raises(RouteContractError, match="descriptor id"):
        make_registry([route_config("route-a", "dummy")], [FunctionProvider("dummy", builder)])


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------


def test_builtin_route_config_loads() -> None:
    config = load_prediction_routes_config(BACKEND_ROOT / "app" / "defaults" / "prediction_routes.json")

    assert [route.id for route in config.routes] == [
        "commute-ndd-demo",
        "commute-fraunhofer",
    ]

    commute_route = config.routes[0]
    assert commute_route.provider == "commute_ndd"
    assert commute_route.default is True
    assert commute_route.discoverable is True
    assert commute_route.patient_inputs == {}
    assert commute_route.patient_input_defaults is True

    fraunhofer_route = config.routes[1]
    assert fraunhofer_route.provider == "commute_fraunhofer"
    assert fraunhofer_route.default is False
    assert fraunhofer_route.views == ["medical"]
    assert fraunhofer_route.discoverable is True
    assert fraunhofer_route.patient_input_defaults is True


def test_duplicate_route_ids_are_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate route ids"):
        PredictionRoutesConfig.model_validate(
            {
                "routes": [
                    {"id": "same", "label": "One", "provider": "p"},
                    {"id": "same", "label": "Two", "provider": "p"},
                ]
            }
        )


def test_at_most_one_default_route_is_allowed() -> None:
    with pytest.raises(ValidationError, match="At most one route"):
        PredictionRoutesConfig.model_validate(
            {
                "routes": [
                    {"id": "one", "label": "One", "provider": "p", "default": True},
                    {"id": "two", "label": "Two", "provider": "p", "default": True},
                ]
            }
        )


def test_default_route_must_be_enabled_and_discoverable() -> None:
    with pytest.raises(ValidationError, match="default route must be enabled and discoverable"):
        PredictionRoutesConfig.model_validate(
            {
                "routes": [
                    {
                        "id": "one",
                        "label": "One",
                        "provider": "p",
                        "default": True,
                        "discoverable": False,
                    }
                ]
            }
        )


def test_route_requires_a_provider() -> None:
    with pytest.raises(ValidationError):
        RouteConfig.model_validate({"id": "one", "label": "One"})


def test_config_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        RouteConfig.model_validate(
            {"id": "one", "label": "One", "provider": "p", "python_path": "os.system"}
        )


def test_invalid_config_json_raises_actionable_error(tmp_path: Path) -> None:
    bad_path = tmp_path / "routes.json"
    bad_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(RuntimeError, match="Invalid JSON"):
        load_prediction_routes_config(bad_path)


def test_startup_registry_build_fails_on_unknown_provider(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "prediction_routes.json"
    config_path.write_text(
        json.dumps({"routes": [{"id": "route-a", "label": "Route A", "provider": "missing"}]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", str(config_path))
    _reset_backend_settings_for_tests()
    _reset_prediction_route_registry_for_tests()

    with pytest.raises(UnknownProviderError):
        get_prediction_route_registry()


# ---------------------------------------------------------------------------
# Multiple routes, providers, and internal models
# ---------------------------------------------------------------------------


def test_multiple_providers_build_independent_routes() -> None:
    provider_a = simple_regression_provider(lambda values: 1, provider_id="provider-a")
    provider_b = simple_regression_provider(lambda values: 2, provider_id="provider-b")
    registry = make_registry(
        [route_config("route-a", "provider-a"), route_config("route-b", "provider-b")],
        [provider_a, provider_b],
    )

    envelope_a = registry.predict("route-a", {"x": 1})
    envelope_b = registry.predict("route-b", {"x": 1})

    assert envelope_a.route_id == "route-a"
    assert envelope_a.outputs[0].value["value"] == 1.0
    assert envelope_b.route_id == "route-b"
    assert envelope_b.outputs[0].value["value"] == 2.0
    assert [route["id"] for route in registry.discovery()["routes"]] == ["route-a", "route-b"]


def test_provider_with_multiple_internal_models_is_opaque_to_the_core() -> None:
    def builder(route_config: RouteConfig):
        factual_model = {"name": "factual"}
        counterfactual_model = {"name": "counterfactual"}
        metadata = {"model_count": 2, "models": [factual_model["name"], counterfactual_model["name"]]}

        def predict(values: dict[str, Any]) -> list[OutputBlock]:
            return [
                output_block(
                    "json",
                    {
                        "models": [factual_model["name"], counterfactual_model["name"]],
                        "combined": values["x"] + 1,
                    },
                    "combined",
                )
            ]

        descriptor = make_descriptor(
            route_config,
            outputs=[output_descriptor("json", "combined")],
            metadata=metadata,
        )
        return PredictOnlyRoute(descriptor, predict, metadata=metadata)

    registry = make_registry(
        [route_config("multi", "multi-provider")],
        [FunctionProvider("multi-provider", builder)],
    )

    envelope = registry.predict("multi", {"x": 2})

    assert envelope.model["model_count"] == 2
    assert envelope.outputs[0].value["models"] == ["factual", "counterfactual"]
    assert envelope.outputs[0].value["combined"] == 3


# ---------------------------------------------------------------------------
# Output contract
# ---------------------------------------------------------------------------


def test_missing_required_output_is_a_server_side_contract_error() -> None:
    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(make_descriptor(route), lambda values: []),
    )
    registry = make_registry([route_config("route-a", "dummy")], [provider])

    with pytest.raises(RouteOutputError, match="omitted required outputs"):
        registry.predict("route-a", {"x": 1})


def test_absent_optional_output_is_valid() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[
                output_descriptor("regression", "required"),
                output_descriptor("json", "optional", required=False),
            ],
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("regression", {"value": values["x"]}, "required")],
        )

    registry = make_registry(
        [route_config("route-a", "dummy")],
        [FunctionProvider("dummy", builder)],
    )

    envelope = registry.predict("route-a", {"x": 1})

    assert [block.id for block in envelope.outputs] == ["required"]
    discovery_outputs = registry.discovery()["routes"][0]["outputs"]
    assert [(o["id"], o["required"]) for o in discovery_outputs] == [
        ("required", True),
        ("optional", False),
    ]


def test_undeclared_output_id_is_rejected() -> None:
    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(
            make_descriptor(route),
            lambda values: [output_block("regression", {"value": 1}, "undeclared")],
        ),
    )
    registry = make_registry([route_config("route-a", "dummy")], [provider])

    with pytest.raises(RouteOutputError, match="undeclared output id"):
        registry.predict("route-a", {"x": 1})


def test_unknown_output_type_is_rejected() -> None:
    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(
            make_descriptor(route),
            lambda values: [
                {"type": "bogus", "id": "out", "label": "Out", "value": {"value": 1}}
            ],
        ),
    )
    registry = make_registry([route_config("route-a", "dummy")], [provider])

    with pytest.raises(RouteOutputError, match="invalid output block"):
        registry.predict("route-a", {"x": 1})


def test_declared_output_type_mismatch_is_rejected() -> None:
    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(
            make_descriptor(route),
            lambda values: [output_block("json", {"value": 1}, "out")],
        ),
    )
    registry = make_registry([route_config("route-a", "dummy")], [provider])

    with pytest.raises(RouteOutputError, match="declared output id 'out'"):
        registry.predict("route-a", {"x": 1})


def test_duplicate_output_ids_are_rejected() -> None:
    provider = FunctionProvider(
        "dummy",
        lambda route: PredictOnlyRoute(
            make_descriptor(route),
            lambda values: [
                output_block("regression", {"value": 1}),
                output_block("regression", {"value": 2}),
            ],
        ),
    )
    registry = make_registry([route_config("route-a", "dummy")], [provider])

    with pytest.raises(RouteOutputError, match="duplicate output id"):
        registry.predict("route-a", {"x": 1})


# ---------------------------------------------------------------------------
# CIF / ITE routes
# ---------------------------------------------------------------------------


def test_cif_counterfactual_and_ite_curve_roundtrip() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[
                output_descriptor("cif_curve", "factual"),
                output_descriptor("counterfactual_cif_curve", "counterfactual"),
                output_descriptor("ite", "ite"),
            ],
        )

        def predict(values: dict[str, Any]) -> list[OutputBlock]:
            return [
                output_block(
                    "cif_curve",
                    {"time": [0, 3], "values": [0.1, 0.2], "unit": "months"},
                    "factual",
                ),
                output_block(
                    "counterfactual_cif_curve",
                    {"time": [0, 3], "values": [0.2, 0.3], "unit": "months"},
                    "counterfactual",
                ),
                output_block(
                    "ite",
                    {
                        "estimate": 0.1,
                        "time": [0, 3],
                        "difference": [0.1, 0.1],
                        "unit": "risk difference",
                    },
                    "ite",
                ),
            ]

        return PredictOnlyRoute(descriptor, predict)

    registry = make_registry([route_config("cif", "dummy")], [FunctionProvider("dummy", builder)])
    envelope = registry.predict("cif", {"x": 1})

    assert [block.type for block in envelope.outputs] == [
        "cif_curve",
        "counterfactual_cif_curve",
        "ite",
    ]
    assert envelope.outputs[2].value["difference"] == [0.1, 0.1]
    assert [o["type"] for o in registry.discovery()["routes"][0]["outputs"]] == [
        "cif_curve",
        "counterfactual_cif_curve",
        "ite",
    ]


def test_scalar_only_ite_and_optional_cif_omission_are_valid() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[
                output_descriptor("ite", "ite"),
                output_descriptor("cif_curve", "factual", required=False),
            ],
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("ite", {"estimate": 0.25}, "ite")],
        )

    registry = make_registry([route_config("scalar", "dummy")], [FunctionProvider("dummy", builder)])
    envelope = registry.predict("scalar", {"x": 1})

    assert [block.type for block in envelope.outputs] == ["ite"]
    assert envelope.outputs[0].value["estimate"] == 0.25


# ---------------------------------------------------------------------------
# Feature specs and presentation hints
# ---------------------------------------------------------------------------


def test_feature_hints_survive_discovery() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            features=[
                numeric_feature(
                    "age",
                    default=50,
                    minimum=18,
                    maximum=90,
                    step=1,
                    widget="slider",
                    unit="years",
                    help="Age in years",
                ),
                categorical_feature("sex"),
            ],
            outputs=[output_descriptor("regression", "out")],
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("regression", {"value": values["age"]})],
        )

    registry = make_registry([route_config("hints", "dummy")], [FunctionProvider("dummy", builder)])
    features = registry.discovery()["routes"][0]["features"]

    age = next(feature for feature in features if feature["id"] == "age")
    sex = next(feature for feature in features if feature["id"] == "sex")
    assert age["widget"] == "slider"
    assert age["unit"] == "years"
    assert age["help"] == "Age in years"
    assert (age["min"], age["max"], age["step"]) == (18, 90, 1)
    assert sex["widget"] == "select"
    assert sex["options"][0] == {"label": "A", "value": "a"}


def test_invalid_widget_is_rejected() -> None:
    with pytest.raises(ValidationError):
        FeatureSchema(
            id="x",
            label="X",
            dtype="numeric",
            default=1,
            min=0,
            max=10,
            widget="checkbox",
        )


def test_feature_value_validation_rejects_unknown_missing_and_out_of_range() -> None:
    features = [numeric_feature("x", minimum=0, maximum=10)]

    with pytest.raises(ValueError, match="Unknown features"):
        validate_feature_values(features, {"x": 1, "y": 2})
    with pytest.raises(ValueError, match="Missing required features"):
        validate_feature_values(features, {})
    with pytest.raises(ValueError, match="must be between"):
        validate_feature_values(features, {"x": 99})


# ---------------------------------------------------------------------------
# Stateless recalculation
# ---------------------------------------------------------------------------


def test_predictions_are_stateless_and_echo_submitted_values() -> None:
    registry = make_registry(
        [route_config("recalc", "dummy")],
        [simple_regression_provider(lambda values: values["x"] * 2)],
    )

    first = registry.predict("recalc", {"x": 2})
    second = registry.predict("recalc", {"x": 5})

    assert first.outputs[0].value["value"] == 4.0
    assert first.features == {"x": 2}
    assert second.outputs[0].value["value"] == 10.0
    assert second.features == {"x": 5}


# ---------------------------------------------------------------------------
# Default selection and discovery
# ---------------------------------------------------------------------------


def test_configured_default_route_is_honored() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = make_registry(
        [
            route_config("first", "dummy"),
            route_config("second", "dummy", default=True),
        ],
        [provider],
    )

    discovery = registry.discovery()

    assert discovery["default_route_id"] == "second"
    assert [(route["id"], route["default"]) for route in discovery["routes"]] == [
        ("first", False),
        ("second", True),
    ]


def test_default_falls_back_to_first_discoverable_route() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = make_registry(
        [
            route_config("hidden", "dummy", discoverable=False),
            route_config("first-visible", "dummy"),
            route_config("second-visible", "dummy"),
        ],
        [provider],
    )

    discovery = registry.discovery()

    assert discovery["default_route_id"] == "first-visible"
    assert [route["id"] for route in discovery["routes"]] == [
        "first-visible",
        "second-visible",
    ]


def test_hidden_route_is_buildable_but_omitted_from_discovery() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = make_registry(
        [route_config("hidden", "dummy", discoverable=False)],
        [provider],
    )

    envelope = registry.predict("hidden", {"x": 3})

    assert envelope.route_id == "hidden"
    assert registry.discovery()["routes"] == []


def test_disabled_route_is_not_discoverable_or_predictable() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = make_registry(
        [route_config("disabled", "dummy", enabled=False)],
        [provider],
    )

    assert registry.discovery()["routes"] == []
    with pytest.raises(RouteNotFoundError, match="disabled"):
        registry.predict("disabled", {"x": 1})


# ---------------------------------------------------------------------------
# Discovery / predict / explain endpoints
# ---------------------------------------------------------------------------


def _global_regression_route(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    provider_id: str = "dummy",
    route_id: str = "route-a",
    value_fn: Callable[[dict[str, Any]], float] | None = None,
    required: bool = True,
    outputs: list[OutputDescriptor] | None = None,
    explaining: bool = False,
) -> None:
    if outputs is None:
        outputs = [output_descriptor("regression", "out", required=required)]

    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(route_config, outputs=outputs)

        def predict(values: dict[str, Any]) -> list[OutputBlock]:
            fn = value_fn or (lambda submitted: submitted["x"])
            return [output_block("regression", {"value": fn(values)}, "out")]

        if explaining:
            return ExplainingRoute(
                descriptor,
                predict,
                explain_fn=lambda values: [
                    output_block("regression", {"value": values["x"]}, "out"),
                    output_block(
                        "text_explanation",
                        f"explained {values['x']}",
                        "explanation",
                    ),
                ],
            )
        return PredictOnlyRoute(descriptor, predict)

    get_default_provider_registry().register(FunctionProvider(provider_id, builder))
    _configure_global_route(
        monkeypatch,
        tmp_path,
        {
            "routes": [
                {"id": route_id, "label": route_id, "provider": provider_id},
            ]
        },
    )


def test_discovery_endpoint_lists_routes_and_endpoints(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(monkeypatch, tmp_path)

    response = client.get("/api/prediction-routes")

    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == SCHEMA_VERSION
    assert body["default_route_id"] == "route-a"
    route = body["routes"][0]
    assert route["id"] == "route-a"
    assert route["endpoints"]["predict"] == "/api/prediction-routes/route-a/predict"
    assert route["outputs"] == [
        {
            "type": "regression",
            "id": "out",
            "label": "out",
            "required": True,
        }
    ]


def test_predict_endpoint_returns_versioned_envelope(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(
        monkeypatch,
        tmp_path,
        value_fn=lambda values: values["x"] + 1,
    )

    response = client.post(
        "/api/prediction-routes/route-a/predict",
        json={"features": {"x": 2}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == SCHEMA_VERSION
    assert body["route_id"] == "route-a"
    assert body["features"] == {"x": 2}
    assert body["outputs"][0]["value"]["value"] == 3.0
    assert set(body) == {
        "schema_version",
        "route_id",
        "features",
        "outputs",
        "model",
        "disclaimer",
        "warnings",
    }


def test_predict_endpoint_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(monkeypatch, tmp_path)

    response = client.post(
        "/api/prediction-routes/route-a/predict",
        json={"features": {"x": "not-a-number"}},
    )

    assert response.status_code == 400
    assert "x" in response.json()["detail"]


def test_predict_endpoint_unknown_route_returns_404(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(monkeypatch, tmp_path)

    response = client.post(
        "/api/prediction-routes/missing/predict",
        json={"features": {"x": 1}},
    )

    assert response.status_code == 404


def test_explain_endpoint_returns_404_when_route_has_no_explain(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(monkeypatch, tmp_path)

    response = client.post(
        "/api/prediction-routes/route-a/explain",
        json={"features": {"x": 1}},
    )

    assert response.status_code == 404
    assert "does not support explain" in response.json()["detail"]


def test_explain_endpoint_returns_declared_outputs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(
        monkeypatch,
        tmp_path,
        outputs=[
            output_descriptor("regression", "out"),
            output_descriptor("text_explanation", "explanation", required=False),
        ],
        explaining=True,
    )

    response = client.post(
        "/api/prediction-routes/route-a/explain",
        json={"features": {"x": 1}},
    )

    assert response.status_code == 200
    outputs = response.json()["outputs"]
    explanation = next(block for block in outputs if block["id"] == "explanation")
    assert explanation["type"] == "text_explanation"
    assert explanation["value"] == "explained 1"


def test_missing_required_output_endpoint_returns_500(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def builder(route_config: RouteConfig):
        return PredictOnlyRoute(make_descriptor(route_config), lambda values: [])

    get_default_provider_registry().register(FunctionProvider("dummy", builder))
    _configure_global_route(
        monkeypatch,
        tmp_path,
        {"routes": [{"id": "route-a", "label": "Route A", "provider": "dummy"}]},
    )

    response = client.post(
        "/api/prediction-routes/route-a/predict",
        json={"features": {"x": 1}},
    )

    assert response.status_code == 500
    assert "omitted required outputs" in response.json()["detail"]


def test_global_registry_is_used_by_endpoints(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _global_regression_route(monkeypatch, tmp_path)

    registry = get_prediction_route_registry()

    assert [route_id for route_id in registry._routes] == ["route-a"]


# ---------------------------------------------------------------------------
# Route view modes and patient-view contracts
# ---------------------------------------------------------------------------


def test_route_views_default_to_medical_and_validate_values() -> None:
    default_route = RouteConfig.model_validate(
        {"id": "one", "label": "One", "provider": "p"}
    )
    assert default_route.views == ["medical"]

    configured = RouteConfig.model_validate(
        {"id": "two", "label": "Two", "provider": "p", "views": ["patient", "medical"]}
    )
    assert configured.views == ["patient", "medical"]

    with pytest.raises(ValidationError, match="views must contain at least one view"):
        RouteConfig.model_validate(
            {"id": "three", "label": "Three", "provider": "p", "views": []}
        )
    with pytest.raises(ValidationError, match="duplicate view"):
        RouteConfig.model_validate(
            {
                "id": "four",
                "label": "Four",
                "provider": "p",
                "views": ["medical", "medical"],
            }
        )
    with pytest.raises(ValidationError):
        RouteConfig.model_validate(
            {"id": "five", "label": "Five", "provider": "p", "views": ["clinician"]}
        )


def test_medical_only_route_needs_no_patient_view_contract() -> None:
    provider = simple_regression_provider(lambda values: values["x"])
    registry = make_registry([route_config("med", "dummy")], [provider])

    route = registry.discovery()["routes"][0]

    assert route["views"] == ["medical"]
    assert "patient_view" not in route


def test_patient_view_discovery_exposes_content_and_feature_guidance() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            features=[
                numeric_feature(
                    "x",
                    patient_guidance={
                        "negative_contribution": "X is linked to a lower outcome.",
                        "positive_contribution": "X is linked to a higher outcome.",
                    },
                ),
                numeric_feature(
                    "y",
                    patient_guidance={"negative_contribution": "Only negative text."},
                ),
                numeric_feature("z"),
            ],
            outputs=[output_descriptor("shap", "contributions")],
            patient_view={
                "introduction": "Plain-language introduction.",
                "result_explanation": "Plain-language result explanation.",
            },
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [
                output_block("shap", [{"feature_id": "x", "shap_value": -0.2}], "contributions")
            ],
        )

    registry = make_registry(
        [route_config("generic-patient", "dummy", views=["patient"])],
        [FunctionProvider("dummy", builder)],
    )

    route = registry.discovery()["routes"][0]
    assert route["views"] == ["patient"]
    assert route["patient_view"] == {
        "introduction": "Plain-language introduction.",
        "result_explanation": "Plain-language result explanation.",
    }
    features = {feature["id"]: feature for feature in route["features"]}
    assert features["x"]["patient_guidance"] == {
        "negative_contribution": "X is linked to a lower outcome.",
        "positive_contribution": "X is linked to a higher outcome.",
    }
    assert features["y"]["patient_guidance"] == {
        "negative_contribution": "Only negative text."
    }
    assert "patient_guidance" not in features["z"]


def test_optional_partial_and_empty_patient_guidance_does_not_fail_startup() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            features=[
                numeric_feature("missing"),
                numeric_feature("empty_block", patient_guidance={}),
                numeric_feature(
                    "empty_text",
                    patient_guidance={
                        "negative_contribution": "   ",
                        "positive_contribution": "",
                    },
                ),
                numeric_feature(
                    "partial",
                    patient_guidance={"positive_contribution": "Only positive text."},
                ),
            ],
            outputs=[output_descriptor("shap", "shap")],
            patient_view={
                "introduction": "Introduction.",
                "result_explanation": "Explanation.",
            },
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("shap", [], "shap")],
        )

    registry = make_registry(
        [route_config("optional-guidance", "dummy", views=["patient"])],
        [FunctionProvider("dummy", builder)],
    )

    features = {feature["id"]: feature for feature in registry.discovery()["routes"][0]["features"]}
    assert set(features) == {"missing", "empty_block", "empty_text", "partial"}
    assert features["empty_text"].get("patient_guidance", {}).get("negative_contribution") is None
    assert features["partial"]["patient_guidance"] == {
        "positive_contribution": "Only positive text."
    }


def test_patient_view_route_requires_a_shap_output() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[output_descriptor("regression", "out")],
            patient_view={
                "introduction": "Introduction.",
                "result_explanation": "Explanation.",
            },
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("regression", {"value": 1}, "out")],
        )

    with pytest.raises(RouteContractError, match="shap"):
        make_registry(
            [route_config("patient-missing-shap", "dummy", views=["patient"])],
            [FunctionProvider("dummy", builder)],
        )


def test_patient_view_route_requires_introduction_and_result_explanation() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[output_descriptor("shap", "shap")],
            patient_view=None,
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("shap", [], "shap")],
        )

    with pytest.raises(RouteContractError, match="patient_view"):
        make_registry(
            [route_config("patient-missing-content", "dummy", views=["patient"])],
            [FunctionProvider("dummy", builder)],
        )


@pytest.mark.parametrize(
    "patient_view",
    [
        {"introduction": "   ", "result_explanation": "Explanation."},
        {"introduction": "Introduction.", "result_explanation": ""},
        {"introduction": "Introduction."},
        "not-an-object",
    ],
)
def test_patient_view_rejects_malformed_introduction_or_result(patient_view: Any) -> None:
    from app.predictions.base import RouteDescriptor

    with pytest.raises(ValidationError):
        RouteDescriptor(
            id="route-a",
            label="Route A",
            outputs=[output_descriptor("shap", "shap")],
            patient_view=patient_view,
        )


def test_patient_view_validation_applies_to_routes_offering_both_views() -> None:
    def builder(route_config: RouteConfig):
        descriptor = make_descriptor(
            route_config,
            outputs=[output_descriptor("shap", "shap")],
            patient_view={
                "introduction": "Introduction.",
                "result_explanation": "Explanation.",
            },
        )
        return PredictOnlyRoute(
            descriptor,
            lambda values: [output_block("shap", [], "shap")],
        )

    registry = make_registry(
        [route_config("both-views", "dummy", views=["medical", "patient"])],
        [FunctionProvider("dummy", builder)],
    )

    route = registry.discovery()["routes"][0]
    assert route["views"] == ["medical", "patient"]
    assert route["patient_view"]["introduction"] == "Introduction."


# ---------------------------------------------------------------------------
# Format-agnostic core guard
# ---------------------------------------------------------------------------


CORE_MODULE_PATHS = [
    BACKEND_ROOT / "app" / "predictions" / "base.py",
    BACKEND_ROOT / "app" / "predictions" / "components.py",
    BACKEND_ROOT / "app" / "predictions" / "features.py",
    BACKEND_ROOT / "app" / "predictions" / "interfaces.py",
    BACKEND_ROOT / "app" / "predictions" / "config.py",
    BACKEND_ROOT / "app" / "predictions" / "providers.py",
    BACKEND_ROOT / "app" / "predictions" / "registry.py",
    BACKEND_ROOT / "app" / "schemas" / "prediction_envelope.py",
    BACKEND_ROOT / "app" / "routes" / "predictions.py",
]

FORBIDDEN_MODULE_ROOTS = {
    "pickle",
    "joblib",
    "sklearn",
    "shap",
    "pyod",
    "mapie",
    "torch",
    "xgboost",
    "lightgbm",
    "catboost",
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_core_modules_do_not_import_model_formats_or_libraries() -> None:
    for path in CORE_MODULE_PATHS:
        roots = {
            module.split(".")[0]
            for module in _imported_modules(path)
            if not module.startswith(".")
        }
        assert not (roots & FORBIDDEN_MODULE_ROOTS), f"{path} imports {roots & FORBIDDEN_MODULE_ROOTS}"
