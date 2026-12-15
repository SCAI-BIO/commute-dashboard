import ast
import json
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.predictions.base import RouteContractError, RouteDescriptor, RouteNotFoundError
from app.predictions.components import (
    ComponentDescriptor,
    ComponentLoadError,
    ComponentRegistry,
)
from app.predictions.config import PredictionRoutesConfig, RouteConfig
from app.predictions.features import FeatureSchema
from app.predictions.loaders import (
    LoaderRegistry,
    PickleLoader,
    _reset_loader_registry_for_tests,
    get_default_loader_registry,
    get_loader,
    loader_ids,
    register_loader,
)
from app.predictions.providers import ProviderRegistry, get_default_provider_registry
from app.predictions.registry import (
    PredictionRouteRegistry,
    _reset_prediction_route_registry_for_tests,
)
from app.schemas.prediction_envelope import OutputBlock, OutputDescriptor
from app.settings import _reset_backend_settings_for_tests


client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Dummy components. They live at module level so pickle can round-trip them.
# ---------------------------------------------------------------------------


class DummyPredictionModel:
    def __init__(self, name: str = "model") -> None:
        self.name = name

    def predict_proba(self, features: Any) -> list[float]:
        return [0.25, 0.75]


class DummyShapExplainer:
    def __init__(self, name: str = "explainer") -> None:
        self.name = name

    def get_shap_values(self, features: Any) -> list[dict[str, Any]]:
        return [{"feature": "x", "value": 0.1}]


class DummyAnomalyDetector:
    def __init__(self, name: str = "anomaly") -> None:
        self.name = name

    def predict(self, features: Any) -> bool:
        return False


class NotAModel:
    def predict(self, features: Any) -> int:
        return 0


class CountingLoader:
    loader_id = "counting"

    def __init__(self) -> None:
        self.calls = 0
        self._lock = Lock()

    def validate(self, config: dict[str, Any]) -> None:
        if "invalid" in config:
            raise ComponentLoadError("counting loader rejected config")

    def load(self, config: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.calls += 1
        time.sleep(0.05)
        return {"loaded": config.get("name", "component")}


class FactoryLoader:
    loader_id = "factory"

    def validate(self, config: dict[str, Any]) -> None:
        if not isinstance(config.get("name"), str) or not config["name"].strip():
            raise ComponentLoadError(
                "factory loader config key 'name' must be a non-empty string"
            )

    def load(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"factory": config["name"]}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_prediction_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PREDICTION_ROUTES_CONFIG_PATH", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_PASSWORD", raising=False)
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    _reset_loader_registry_for_tests()
    yield
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    _reset_loader_registry_for_tests()


def _reset_provider_registry_for_tests() -> None:
    from app.predictions import providers

    providers._reset_provider_registry_for_tests()


def _write_pickle(path: Path, component: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        pickle.dump(component, handle)
    return str(path)


def _pickle_registry() -> LoaderRegistry:
    registry = LoaderRegistry()
    registry.register(PickleLoader())
    return registry


def _numeric_feature(feature_id: str = "x") -> FeatureSchema:
    return FeatureSchema(
        id=feature_id,
        label=feature_id.title(),
        dtype="numeric",
        default=1,
        min=0,
        max=10,
        step=1,
    )


def _output_descriptor(
    output_type: str = "regression",
    output_id: str = "out",
    *,
    required: bool = True,
) -> OutputDescriptor:
    return OutputDescriptor(
        type=output_type, id=output_id, label=output_id, required=required  # type: ignore[arg-type]
    )


def _output_block(output_type: str, value: Any, output_id: str = "out") -> OutputBlock:
    return OutputBlock(type=output_type, id=output_id, label=output_id, value=value)  # type: ignore[arg-type]


def _descriptor(
    route_config: RouteConfig,
    outputs: list[OutputDescriptor],
    *,
    features: list[FeatureSchema] | None = None,
) -> RouteDescriptor:
    return RouteDescriptor(
        id=route_config.id,
        label=route_config.label,
        description=route_config.description,
        features=features if features is not None else [_numeric_feature()],
        outputs=outputs,
    )


class StubRoute:
    def __init__(
        self,
        descriptor: RouteDescriptor,
        predict_fn: Callable[[dict[str, Any]], list[OutputBlock]],
    ) -> None:
        self.descriptor = descriptor
        self._predict_fn = predict_fn

    def predict(self, values: dict[str, Any]) -> list[OutputBlock]:
        return self._predict_fn(values)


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


class ComponentAwareProvider(FunctionProvider):
    """Provider that parses its own component descriptors and builds a route."""

    def __init__(
        self,
        provider_id: str,
        component_payloads: list[dict[str, Any]],
        route_factory: Callable[[RouteConfig, ComponentRegistry], Any],
    ) -> None:
        def builder(route_config: RouteConfig):
            components = ComponentRegistry(component_payloads, route_id=route_config.id)
            return route_factory(route_config, components)

        super().__init__(provider_id, builder)


def _route_config(route_id: str, provider_id: str, **kwargs: Any) -> RouteConfig:
    return RouteConfig(id=route_id, label=route_id, provider=provider_id, **kwargs)


def _make_registry(
    routes: list[RouteConfig],
    providers: list[FunctionProvider],
) -> PredictionRouteRegistry:
    provider_registry = ProviderRegistry()
    for provider in providers:
        provider_registry.register(provider)
    return PredictionRouteRegistry(PredictionRoutesConfig(routes=routes), provider_registry)


def _configure_global_routes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    payload: dict[str, Any],
) -> None:
    config_path = tmp_path / "prediction_routes.json"
    config_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", str(config_path))
    _reset_backend_settings_for_tests()
    _reset_prediction_route_registry_for_tests()


def _plain_provider(provider_id: str = "plain") -> FunctionProvider:
    def builder(route_config: RouteConfig):
        return StubRoute(
            _descriptor(route_config, [_output_descriptor("regression", "out")]),
            lambda values: [_output_block("regression", {"value": values["x"]}, "out")],
        )

    return FunctionProvider(provider_id, builder)


# ---------------------------------------------------------------------------
# Descriptors and loader registry
# ---------------------------------------------------------------------------


def test_component_descriptor_defaults_to_required() -> None:
    descriptor = ComponentDescriptor.model_validate(
        {
            "id": "primary-model",
            "role": "model",
            "loader": "pickle",
            "config": {"path": "/models/model.pkl"},
        }
    )

    assert descriptor.required is True
    assert descriptor.config == {"path": "/models/model.pkl"}


def test_component_descriptor_rejects_extra_keys() -> None:
    with pytest.raises(ValidationError):
        ComponentDescriptor.model_validate(
            {"id": "m", "role": "model", "loader": "pickle", "python_path": "os.system"}
        )


def test_loader_registry_registers_and_rejects_duplicates() -> None:
    registry = LoaderRegistry()
    registry.register(FactoryLoader())

    assert registry.get("factory").loader_id == "factory"
    assert registry.loader_ids() == ["factory"]
    with pytest.raises(ComponentLoadError, match="Duplicate component loader id"):
        registry.register(FactoryLoader())


def test_loader_registry_rejects_objects_without_loader_contract() -> None:
    registry = LoaderRegistry()

    with pytest.raises(ComponentLoadError, match="must define validate"):
        registry.register(object(), loader_id="broken")  # type: ignore[arg-type]


def test_unknown_loader_is_actionable() -> None:
    with pytest.raises(ComponentLoadError, match="Unknown component loader 'missing'") as info:
        ComponentRegistry(
            [
                {
                    "id": "primary-model",
                    "role": "model",
                    "loader": "missing",
                    "config": {},
                }
            ],
            route_id="route-a",
            loaders=LoaderRegistry(),
        )

    assert "route-a" in str(info.value)
    assert "primary-model" in str(info.value)


# ---------------------------------------------------------------------------
# Pickle loader
# ---------------------------------------------------------------------------


def test_pickle_loader_loads_model_explainer_and_anomaly_detector(tmp_path: Path) -> None:
    model_path = _write_pickle(tmp_path / "model.pkl", DummyPredictionModel("primary"))
    explainer_path = _write_pickle(tmp_path / "explainer.pkl", DummyShapExplainer())
    anomaly_path = _write_pickle(tmp_path / "anomaly.pkl", DummyAnomalyDetector())

    components = ComponentRegistry(
        [
            {
                "id": "primary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": model_path, "interface": "PredictionModel"},
            },
            {
                "id": "explainer",
                "role": "explainer",
                "loader": "pickle",
                "config": {"path": explainer_path, "interface": "ShapExplainer"},
            },
            {
                "id": "anomaly",
                "role": "anomaly",
                "loader": "pickle",
                "config": {"path": anomaly_path, "interface": "AnomalyDetector"},
            },
        ],
        route_id="route-a",
        loaders=_pickle_registry(),
    )

    assert isinstance(components.require("primary-model"), DummyPredictionModel)
    assert isinstance(components.require("explainer"), DummyShapExplainer)
    assert isinstance(components.require("anomaly"), DummyAnomalyDetector)


def test_pickle_loader_returns_arbitrary_objects_without_a_role(tmp_path: Path) -> None:
    bundle_path = _write_pickle(tmp_path / "bundle.pkl", {"preprocessor": [1, 2, 3]})

    components = ComponentRegistry(
        [
            {
                "id": "bundle",
                "role": "preprocessor",
                "loader": "pickle",
                "config": {"path": bundle_path},
            }
        ],
        route_id="route-a",
        loaders=_pickle_registry(),
    )

    assert components.require("bundle") == {"preprocessor": [1, 2, 3]}


def test_pickle_loader_rejects_missing_and_non_file_paths(tmp_path: Path) -> None:
    loader = PickleLoader()
    artifact = _write_pickle(tmp_path / "value.pkl", {"value": 1})

    with pytest.raises(ComponentLoadError, match="config key 'path' does not exist"):
        loader.validate({"path": str(tmp_path / "missing.pkl")})
    with pytest.raises(ComponentLoadError, match="must point to a file"):
        loader.validate({"path": str(tmp_path)})
    with pytest.raises(ComponentLoadError, match="config key 'path' must be a non-empty string"):
        loader.validate({})
    with pytest.raises(ComponentLoadError, match="does not support config key"):
        loader.validate({"path": artifact, "unknown": True})
    with pytest.raises(ComponentLoadError, match="unknown interface"):
        loader.validate({"path": artifact, "interface": "NotAnInterface"})


def test_pickle_loader_caches_by_path_and_mtime(tmp_path: Path) -> None:
    artifact = tmp_path / "value.pkl"
    loader = PickleLoader()
    config = {"path": str(artifact)}

    _write_pickle(artifact, {"value": 1})
    first = loader.load(config)
    second = loader.load(config)
    assert first is second
    assert loader.cache_size == 1

    _write_pickle(artifact, {"value": 2})
    bumped = artifact.stat().st_mtime_ns + 1_000_000
    os.utime(artifact, ns=(bumped, bumped))
    assert loader.load(config) == {"value": 2}
    assert loader.cache_size == 2

    loader.clear_cache()
    assert loader.cache_size == 0


def test_pickle_loader_interface_mismatch_is_actionable(tmp_path: Path) -> None:
    artifact = _write_pickle(tmp_path / "not-a-model.pkl", NotAModel())

    components = ComponentRegistry(
        [
            {
                "id": "primary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": artifact, "interface": "PredictionModel"},
            }
        ],
        route_id="route-a",
        loaders=_pickle_registry(),
    )

    with pytest.raises(ComponentLoadError) as info:
        components.get("primary-model")

    message = str(info.value)
    assert "route-a" in message
    assert "primary-model" in message
    assert "pickle" in message
    assert "PredictionModel" in message
    assert "config key 'path'" in message


def test_required_component_error_has_structured_context(tmp_path: Path) -> None:
    with pytest.raises(ComponentLoadError) as info:
        ComponentRegistry(
            [
                {
                    "id": "primary-model",
                    "role": "model",
                    "loader": "pickle",
                    "config": {"path": str(tmp_path / "missing.pkl")},
                }
            ],
            route_id="route-a",
            loaders=_pickle_registry(),
        )

    error = info.value
    assert error.route_id == "route-a"
    assert error.component_id == "primary-model"
    assert error.loader_id == "pickle"
    assert "route-a" in str(error)
    assert "primary-model" in str(error)
    assert "pickle" in str(error)
    assert "path" in str(error)


def test_invalid_loader_config_is_actionable() -> None:
    with pytest.raises(ComponentLoadError, match="config key 'path'") as info:
        ComponentRegistry(
            [
                {
                    "id": "primary-model",
                    "role": "model",
                    "loader": "pickle",
                    "config": {},
                }
            ],
            route_id="route-a",
            loaders=_pickle_registry(),
        )

    assert "route-a" in str(info.value)
    assert "primary-model" in str(info.value)


def test_duplicate_component_ids_are_rejected() -> None:
    descriptor = {
        "id": "primary-model",
        "role": "model",
        "loader": "factory",
        "config": {"name": "primary"},
    }
    loaders = LoaderRegistry()
    loaders.register(FactoryLoader())

    with pytest.raises(ComponentLoadError, match="duplicate component id") as info:
        ComponentRegistry(
            [descriptor, dict(descriptor)],
            route_id="route-a",
            loaders=loaders,
        )

    assert info.value.route_id == "route-a"
    assert info.value.component_id == "primary-model"


def test_invalid_descriptor_is_a_component_load_error() -> None:
    with pytest.raises(ComponentLoadError, match="invalid component descriptor"):
        ComponentRegistry(
            [{"id": "primary-model", "role": "model"}],  # missing loader
            route_id="route-a",
            loaders=LoaderRegistry(),
        )


# ---------------------------------------------------------------------------
# Optional vs required semantics
# ---------------------------------------------------------------------------


def test_optional_failure_is_recorded_and_omits_its_output(tmp_path: Path) -> None:
    def route_factory(route_config: RouteConfig, components: ComponentRegistry) -> StubRoute:
        descriptor = _descriptor(
            route_config,
            [
                _output_descriptor("regression", "out"),
                _output_descriptor("json", "extra", required=False),
            ],
        )

        def predict(values: dict[str, Any]) -> list[OutputBlock]:
            outputs = [_output_block("regression", {"value": values["x"]}, "out")]
            extra = components.get("optional-explainer")
            if extra is not None:
                outputs.append(_output_block("json", {"kind": "extra"}, "extra"))
            return outputs

        return StubRoute(descriptor, predict)

    provider = ComponentAwareProvider(
        "component-provider",
        [
            {
                "id": "optional-explainer",
                "role": "explainer",
                "loader": "pickle",
                "required": False,
                "config": {"path": str(tmp_path / "missing.pkl")},
            }
        ],
        route_factory,
    )
    registry = _make_registry([_route_config("route-a", "component-provider")], [provider])

    assert [route["id"] for route in registry.discovery()["routes"]] == ["route-a"]
    envelope = registry.predict("route-a", {"x": 2})

    assert [block.id for block in envelope.outputs] == ["out"]


def test_required_failure_marks_only_that_route_unavailable(tmp_path: Path) -> None:
    def route_factory(route_config: RouteConfig, components: ComponentRegistry) -> StubRoute:
        return StubRoute(
            _descriptor(route_config, [_output_descriptor()]),
            lambda values: [_output_block("regression", {"value": values["x"]})],
        )

    broken = ComponentAwareProvider(
        "broken-provider",
        [
            {
                "id": "primary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": str(tmp_path / "missing.pkl")},
            }
        ],
        route_factory,
    )
    registry = _make_registry(
        [
            _route_config("broken", "broken-provider"),
            _route_config("healthy", "plain"),
        ],
        [broken, _plain_provider()],
    )

    discovery = registry.discovery()
    assert [route["id"] for route in discovery["routes"]] == ["healthy"]
    assert discovery["default_route_id"] == "healthy"
    assert list(registry.unavailable_routes()) == ["broken"]
    with pytest.raises(RouteNotFoundError, match="unavailable"):
        registry.predict("broken", {"x": 1})
    assert registry.predict("healthy", {"x": 3}).outputs[0].value["value"] == 3.0


def test_non_component_build_errors_keep_fail_fast_behavior() -> None:
    def broken_builder(route_config: RouteConfig):
        raise ValueError("provider bug")

    with pytest.raises(RouteContractError, match="failed to build route 'route-a'"):
        _make_registry(
            [_route_config("route-a", "broken")],
            [FunctionProvider("broken", broken_builder)],
        )


# ---------------------------------------------------------------------------
# Custom loaders and multiple components
# ---------------------------------------------------------------------------


def test_custom_factory_loader_is_registered_and_selected_by_id() -> None:
    register_loader("factory", FactoryLoader())
    assert get_loader("factory").loader_id == "factory"
    assert "factory" in loader_ids()

    components = ComponentRegistry(
        [
            {
                "id": "custom-model",
                "role": "model",
                "loader": "factory",
                "config": {"name": "custom"},
            }
        ],
        route_id="route-a",
    )

    assert components.require("custom-model") == {"factory": "custom"}


def test_route_with_multiple_models_and_components_loads_each_once(tmp_path: Path) -> None:
    paths = {
        "primary": _write_pickle(tmp_path / "primary.pkl", DummyPredictionModel("primary")),
        "secondary": _write_pickle(tmp_path / "secondary.pkl", DummyPredictionModel("secondary")),
        "explainer": _write_pickle(tmp_path / "explainer.pkl", DummyShapExplainer()),
        "anomaly": _write_pickle(tmp_path / "anomaly.pkl", DummyAnomalyDetector()),
    }

    def route_factory(route_config: RouteConfig, components: ComponentRegistry) -> StubRoute:
        descriptor = _descriptor(route_config, [_output_descriptor("json", "summary")])

        def predict(values: dict[str, Any]) -> list[OutputBlock]:
            primary = components.require("primary-model")
            secondary = components.require("secondary-model")
            explainer = components.require("explainer")
            anomaly = components.require("anomaly")
            return [
                _output_block(
                    "json",
                    {
                        "models": [primary.name, secondary.name],
                        "explainer": explainer.name,
                        "anomaly": anomaly.name,
                    },
                    "summary",
                )
            ]

        return StubRoute(descriptor, predict)

    provider = ComponentAwareProvider(
        "multi",
        [
            {
                "id": "primary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": paths["primary"], "interface": "PredictionModel"},
            },
            {
                "id": "secondary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": paths["secondary"], "interface": "PredictionModel"},
            },
            {
                "id": "explainer",
                "role": "explainer",
                "loader": "pickle",
                "config": {"path": paths["explainer"], "interface": "ShapExplainer"},
            },
            {
                "id": "anomaly",
                "role": "anomaly",
                "loader": "pickle",
                "config": {"path": paths["anomaly"], "interface": "AnomalyDetector"},
            },
        ],
        route_factory,
    )
    registry = _make_registry([_route_config("multi", "multi")], [provider])

    envelope = registry.predict("multi", {"x": 1})

    assert envelope.outputs[0].value == {
        "models": ["primary", "secondary"],
        "explainer": "explainer",
        "anomaly": "anomaly",
    }


# ---------------------------------------------------------------------------
# Lazy loading, caching, reset, and concurrency
# ---------------------------------------------------------------------------


def test_loading_is_lazy_and_cached_and_reset_reloads() -> None:
    loader = CountingLoader()
    loaders = LoaderRegistry()
    loaders.register(loader)
    components = ComponentRegistry(
        [
            {
                "id": "model",
                "role": "model",
                "loader": "counting",
                "config": {"name": "lazy"},
            }
        ],
        route_id="route-a",
        loaders=loaders,
    )

    assert loader.calls == 0
    first = components.require("model")
    second = components.require("model")
    assert first is second
    assert loader.calls == 1

    components.reset()
    reloaded = components.require("model")
    assert reloaded == {"loaded": "lazy"}
    assert loader.calls == 2


def test_concurrent_first_load_runs_once() -> None:
    loader = CountingLoader()
    loaders = LoaderRegistry()
    loaders.register(loader)
    components = ComponentRegistry(
        [
            {
                "id": "model",
                "role": "model",
                "loader": "counting",
                "config": {"name": "shared"},
            }
        ],
        route_id="route-a",
        loaders=loaders,
    )

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: components.get("model"), range(8)))

    assert loader.calls == 1
    assert all(result is results[0] for result in results)


def test_reset_loader_registry_hook_restores_builtins() -> None:
    register_loader("factory", FactoryLoader())
    assert "factory" in get_default_loader_registry().loader_ids()

    _reset_loader_registry_for_tests()

    assert get_default_loader_registry().loader_ids() == ["pickle"]


# ---------------------------------------------------------------------------
# HTTP isolation
# ---------------------------------------------------------------------------


def test_unavailable_route_is_omitted_and_returns_404_while_other_routes_serve(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    broken = ComponentAwareProvider(
        "broken-provider",
        [
            {
                "id": "primary-model",
                "role": "model",
                "loader": "pickle",
                "config": {"path": str(tmp_path / "missing.pkl")},
            }
        ],
        lambda route_config, components: StubRoute(
            _descriptor(route_config, [_output_descriptor()]),
            lambda values: [_output_block("regression", {"value": values["x"]})],
        ),
    )
    get_default_provider_registry().register(broken)
    get_default_provider_registry().register(_plain_provider("plain"))
    _configure_global_routes(
        monkeypatch,
        tmp_path,
        {
            "routes": [
                {"id": "broken", "label": "Broken", "provider": "broken-provider"},
                {"id": "healthy", "label": "Healthy", "provider": "plain"},
            ]
        },
    )

    discovery = client.get("/api/prediction-routes")
    assert discovery.status_code == 200
    body = discovery.json()
    assert [route["id"] for route in body["routes"]] == ["healthy"]
    assert body["default_route_id"] == "healthy"

    broken_response = client.post(
        "/api/prediction-routes/broken/predict",
        json={"features": {"x": 1}},
    )
    assert broken_response.status_code == 404

    healthy_response = client.post(
        "/api/prediction-routes/healthy/predict",
        json={"features": {"x": 4}},
    )
    assert healthy_response.status_code == 200
    assert healthy_response.json()["outputs"][0]["value"]["value"] == 4.0


# ---------------------------------------------------------------------------
# Format-agnostic loader core
# ---------------------------------------------------------------------------


FORBIDDEN_MODEL_LIBRARIES = {
    "joblib",
    "lightgbm",
    "mapie",
    "onnx",
    "onnxruntime",
    "pyod",
    "shap",
    "sklearn",
    "torch",
    "xgboost",
}


def _imported_module_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return {
        module.split(".")[0] for module in modules if not module.startswith(".")
    }


def test_loader_core_does_not_import_model_libraries() -> None:
    roots = _imported_module_roots(BACKEND_ROOT / "app" / "predictions" / "loaders.py")

    assert not (roots & FORBIDDEN_MODEL_LIBRARIES), roots & FORBIDDEN_MODEL_LIBRARIES
