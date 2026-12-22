import ast
import copy
import importlib.util
import json
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from app.predictions.base import (
    InvalidProviderConfigError,
    RouteNotFoundError,
    RouteOutputError,
)
from app.predictions.commute_fraunhofer_provider import (
    COMPONENT_NAMES,
    DEFAULT_FEATURE_SET,
    PROVIDER_ID,
    CommuteFraunhoferProvider,
    CommuteFraunhoferWorkerError,
    load_route_feature_set,
)
from app.predictions.components import ComponentLoadError
from app.predictions.config import load_prediction_routes_config
from app.predictions.providers import (
    _reset_provider_registry_for_tests,
    get_default_provider_registry,
)
from app.predictions.registry import (
    _reset_prediction_route_registry_for_tests,
    build_prediction_route_registry,
)
from app.settings import _reset_backend_settings_for_tests


BACKEND_ROOT = Path(__file__).resolve().parents[1]
ROUTES_PATH = BACKEND_ROOT / "app" / "defaults" / "prediction_routes.json"
WORKER_PATH = BACKEND_ROOT / "scripts" / "commute_fraunhofer_worker.py"
SMOKE_PATH = BACKEND_ROOT / "scripts" / "smoke_commute_fraunhofer.py"
ROUTE_ID = "commute-fraunhofer"
DEMO_ROUTE_ID = "commute-ndd-demo"
HORIZON = 601.2987772461456

RAW_FEATURE_IDS = (
    "exposed",
    "age_at_index",
    "sex",
    "num_visits",
    "days_since_last_visit",
    "bmi",
    "no2",
    "sleep_duration",
    "deprivation",
    "blood_pressure_diastolic",
    "blood_pressure_systolic",
    "pm2510",
    "diabetes",
    "hearing_impairment",
    "depression",
    "cardiovascular_disease",
    "obesity",
    "income",
    "sleep_insomnia",
    "smoking_curr",
    "smoking_prev",
    "education",
)
DIRECT_MODEL_FEATURE_IDS = (
    "age_at_index",
    "sex",
    "num_visits",
    "days_since_last_visit",
    "bmi",
    "no2",
    "sleep_duration",
    "deprivation",
    "blood_pressure_diastolic",
    "blood_pressure_systolic",
    "pm2510",
    "diabetes",
    "hearing_impairment",
    "depression",
    "cardiovascular_disease",
    "obesity",
)
ONE_HOT_COLUMNS = (
    "income_2.0",
    "income_3.0",
    "income_4.0",
    "income_5.0",
    "sleep_insomnia_2.0",
    "sleep_insomnia_3.0",
    "smoking_curr_1.0",
    "smoking_curr_2.0",
    "smoking_prev_2.0",
    "smoking_prev_3.0",
    "smoking_prev_4.0",
    "education_2.0",
    "education_3.0",
    "education_4.0",
    "education_5.0",
    "education_6.0",
)
MODEL_FEATURE_IDS = DIRECT_MODEL_FEATURE_IDS + ONE_HOT_COLUMNS
EXPLAINER_FEATURE_IDS = ("exposed", *MODEL_FEATURE_IDS)
ISOLATION_FOREST_FEATURE_IDS = (
    "age_at_index",
    "sex",
    "diabetes",
    "obesity",
    "depression",
    "cardiovascular_disease",
    "bmi",
    "blood_pressure_systolic",
    "blood_pressure_diastolic",
)


@pytest.fixture(autouse=True)
def _reset_route_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PREDICTION_ROUTES_CONFIG_PATH", raising=False)
    monkeypatch.delenv("BACKEND_MODELS_DIR", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("BACKEND_BASIC_AUTH_PASSWORD", raising=False)
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    yield
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()


@pytest.fixture(scope="module")
def worker_module():
    spec = importlib.util.spec_from_file_location(
        "commute_fraunhofer_worker_test", WORKER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _feature_defaults() -> dict[str, Any]:
    return {
        feature.id: feature.default
        for feature in load_route_feature_set(DEFAULT_FEATURE_SET)
    }


def _builtin_route_entry(route_id: str = ROUTE_ID) -> dict[str, Any]:
    payload = json.loads(ROUTES_PATH.read_text(encoding="utf-8"))
    return next(route for route in payload["routes"] if route["id"] == route_id)


def _base_provider_config() -> dict[str, Any]:
    return copy.deepcopy(_builtin_route_entry()["config"])


def _write_fake_model_tree(
    models_dir: Path,
    *,
    include_python: bool = True,
    skip_component: str | None = None,
    raw_fitted: str | None = None,
) -> Path:
    env_dir = models_dir / "commute-fraunhofer"
    model_dir = env_dir / "second-wave"
    hte_dir = model_dir / "hte_learner"
    hte_dir.mkdir(parents=True, exist_ok=True)
    if include_python:
        python_path = env_dir / ".venv" / "bin" / "python"
        python_path.parent.mkdir(parents=True, exist_ok=True)
        python_path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        python_path.chmod(0o755)
    component_files = {
        "imputer": "imputer.pkl",
        "hte_learner": "hte_learner/pickle.pkl",
        "explainer": "explainer.pkl",
        "isolation_forest": "isolation_forest.pkl",
    }
    for name, relative_path in component_files.items():
        if name == skip_component:
            continue
        artifact_path = model_dir / relative_path
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(b"fake-artifact-not-a-pickle")
    fitted_text = (
        raw_fitted
        if raw_fitted is not None
        else json.dumps({"feature_names_in_": list(MODEL_FEATURE_IDS)})
    )
    (hte_dir / "fitted.json").write_text(fitted_text, encoding="utf-8")
    (hte_dir / "config.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "learner": "causurv.learners.t_learner.TLearner",
                "pickle": True,
            }
        ),
        encoding="utf-8",
    )
    return model_dir


def _configure_models_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    **tree_kwargs: Any,
) -> Path:
    models_dir = tmp_path / "models"
    _write_fake_model_tree(models_dir, **tree_kwargs)
    monkeypatch.setenv("BACKEND_MODELS_DIR", str(models_dir))
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()
    return models_dir


def _worker_response(
    *,
    anomaly: bool = True,
    estimate: float = -0.0123456,
    horizon: float = HORIZON,
) -> dict[str, Any]:
    contributions = [
        {
            "feature_id": feature_id,
            "shap_value": float((index - 10) * 0.001),
        }
        for index, feature_id in enumerate(RAW_FEATURE_IDS)
    ]
    return {
        "ite": {
            "estimate": estimate,
            "time": [horizon],
            "difference": [estimate],
            "estimand": "cif_diff",
            "cause": 1,
        },
        "shap": {
            "columns": list(EXPLAINER_FEATURE_IDS),
            "values": [0.0] * len(EXPLAINER_FEATURE_IDS),
            "feature_contributions": contributions,
        },
        "anomaly": anomaly,
        "imputer": {
            "loaded": True,
            "used": False,
            "training_outcome_columns": ["endpoint", "time_to_endpoint"],
        },
        "model": {
            "learner": "causurv.learners.t_learner.TLearner",
            "config_format_version": 1,
            "model_feature_count": 32,
            "explainer_feature_count": 33,
            "isolation_forest_feature_count": 9,
        },
    }


def _completed_process(
    response: dict[str, Any] | None,
    *,
    returncode: int = 0,
    stdout: str | None = None,
    stderr: str = "",
) -> subprocess.CompletedProcess:
    if stdout is None:
        stdout = "" if response is None else json.dumps(response)
    return subprocess.CompletedProcess(
        args=["python", "worker"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def _patch_worker(
    monkeypatch: pytest.MonkeyPatch,
    responder: Callable[..., subprocess.CompletedProcess],
) -> list[tuple[list[str], dict[str, Any]]]:
    import app.predictions.commute_fraunhofer_provider as provider_module

    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        calls.append((command, kwargs))
        return responder(command, **kwargs)

    monkeypatch.setattr(provider_module.subprocess, "run", fake_run)
    return calls


# ---------------------------------------------------------------------------
# Feature schema
# ---------------------------------------------------------------------------


def test_feature_definitions_declare_all_22_raw_model_features() -> None:
    features = load_route_feature_set(DEFAULT_FEATURE_SET)
    by_id = {feature.id: feature for feature in features}

    assert len(features) == 22
    assert set(by_id) == set(RAW_FEATURE_IDS)
    assert "hearing_impairment" in by_id
    assert "smoking_curr" in by_id
    assert "smoking_current" not in by_id

    for feature in features:
        assert feature.required is True
        assert feature.label.strip()
        if feature.dtype == "numeric":
            assert feature.min is not None and feature.max is not None
            assert feature.min <= feature.default <= feature.max
        else:
            assert feature.options
            assert feature.default in [option.value for option in feature.options]

    assert by_id["age_at_index"].unit == "months"
    assert by_id["age_at_index"].default == 840
    assert [option.value for option in by_id["sex"].options] == [0, 1]
    assert {option.label for option in by_id["sex"].options} == {"Female", "Male"}
    for feature_id in ("diabetes", "depression", "cardiovascular_disease", "obesity"):
        assert by_id[feature_id].default == 0
        assert [option.value for option in by_id[feature_id].options] == [1, 0]


# ---------------------------------------------------------------------------
# Route configuration and provider registration
# ---------------------------------------------------------------------------


def test_builtin_route_config_declares_fraunhofer_route_and_keeps_demo_default() -> None:
    route = _builtin_route_entry()
    config = load_prediction_routes_config(ROUTES_PATH)
    by_id = {item.id: item for item in config.routes}

    assert route["id"] == ROUTE_ID
    assert route["provider"] == PROVIDER_ID
    assert route["default"] is False
    assert route["enabled"] is True
    assert route["discoverable"] is True
    assert route["views"] == ["medical"]
    assert route["patient_input_defaults"] is True
    assert set(route["patient_inputs"]) == set(RAW_FEATURE_IDS)

    provider_config = route["config"]
    assert provider_config["model_dir"] == "commute-fraunhofer/second-wave"
    assert provider_config["model_env_dir"] == "commute-fraunhofer"
    assert provider_config["components"] == {
        "imputer": "imputer.pkl",
        "hte_learner": "hte_learner/pickle.pkl",
        "explainer": "explainer.pkl",
        "isolation_forest": "isolation_forest.pkl",
    }
    assert provider_config["feature_set"] == DEFAULT_FEATURE_SET
    assert provider_config["estimand"] == "cif_diff"
    assert provider_config["cause"] == 1
    assert provider_config["horizon"] == pytest.approx(HORIZON)

    assert by_id[DEMO_ROUTE_ID].default is True
    assert by_id[ROUTE_ID].default is False


def test_default_provider_registry_includes_fraunhofer_without_model_imports() -> None:
    providers = get_default_provider_registry()

    assert providers.provider_ids() == ["commute_fraunhofer", "commute_ndd"]
    assert providers.get(PROVIDER_ID).provider_id == PROVIDER_ID

    forbidden_model_roots = {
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
        "causurv",
        "missforest",
        "tausurv",
        "src",
    }

    def imported_roots(path: Path) -> set[str]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        return roots

    provider_roots = imported_roots(
        BACKEND_ROOT / "app" / "predictions" / "commute_fraunhofer_provider.py"
    )
    assert not (provider_roots & forbidden_model_roots)

    worker_roots = imported_roots(WORKER_PATH)
    assert "fastapi" not in worker_roots
    assert "app" not in worker_roots
    assert not (worker_roots & {"causurv", "missforest", "tausurv"})


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda c: c.update({"unexpected": True}), "does not support config key"),
        (lambda c: c.pop("horizon"), "missing required key"),
        (lambda c: c.update({"model_dir": "/abs/model"}), "relative path"),
        (lambda c: c.update({"model_dir": "../escape"}), "without '\\.\\.'"),
        (lambda c: c.update({"model_env_dir": "/abs/env"}), "relative path"),
        (lambda c: c.update({"feature_set": "unknown"}), "feature_set"),
        (lambda c: c.update({"estimand": "rmst"}), "estimand"),
        (lambda c: c.update({"cause": 0}), "cause"),
        (lambda c: c.update({"cause": True}), "cause"),
        (lambda c: c.update({"horizon": 0}), "horizon"),
        (lambda c: c.update({"horizon": "601"}), "horizon"),
        (lambda c: c["components"].pop("explainer"), "components"),
        (
            lambda c: c["components"].update({"imputer": "/abs/imputer.pkl"}),
            "components\\.imputer",
        ),
        (
            lambda c: c["components"].update({"explainer": "../explainer.pkl"}),
            "components\\.explainer",
        ),
    ],
)
def test_provider_rejects_invalid_config(
    mutate: Callable[[dict[str, Any]], Any],
    message: str,
) -> None:
    config = _base_provider_config()
    mutate(config)

    with pytest.raises(InvalidProviderConfigError, match=message):
        CommuteFraunhoferProvider().validate_config(config)


def test_provider_rejects_missing_models_dir_artifacts() -> None:
    config = _base_provider_config()

    with pytest.raises(ComponentLoadError, match="model_dir"):
        CommuteFraunhoferProvider().validate_config(config)


# ---------------------------------------------------------------------------
# Missing-artifact isolation
# ---------------------------------------------------------------------------


def test_missing_artifacts_isolate_only_fraunhofer_route(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    monkeypatch.setenv("BACKEND_MODELS_DIR", str(models_dir))
    _reset_backend_settings_for_tests()
    _reset_provider_registry_for_tests()
    _reset_prediction_route_registry_for_tests()

    registry = build_prediction_route_registry()
    discovery = registry.discovery()

    assert registry.default_route_id == DEMO_ROUTE_ID
    assert [route["id"] for route in discovery["routes"]] == [DEMO_ROUTE_ID]
    unavailable = registry.unavailable_routes()
    assert set(unavailable) == {ROUTE_ID}
    assert "model_dir" in unavailable[ROUTE_ID]
    with pytest.raises(RouteNotFoundError, match="unavailable"):
        registry.get(ROUTE_ID)


def test_missing_model_environment_isolates_fraunhofer_route(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path, include_python=False)

    registry = build_prediction_route_registry()

    assert registry.default_route_id == DEMO_ROUTE_ID
    assert [route["id"] for route in registry.discovery()["routes"]] == [DEMO_ROUTE_ID]
    assert "model environment Python" in registry.unavailable_routes()[ROUTE_ID]


def test_missing_component_artifact_isolates_fraunhofer_route(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path, skip_component="explainer")

    registry = build_prediction_route_registry()

    assert registry.default_route_id == DEMO_ROUTE_ID
    assert [route["id"] for route in registry.discovery()["routes"]] == [DEMO_ROUTE_ID]
    assert "explainer" in registry.unavailable_routes()[ROUTE_ID]


# ---------------------------------------------------------------------------
# Worker schema, one-hot expansion, and aggregation
# ---------------------------------------------------------------------------


def test_worker_builds_exact_model_explainer_and_isolation_forest_orders(
    worker_module,
) -> None:
    features = _feature_defaults()
    features.update(
        {
            "exposed": 1,
            "age_at_index": 1000,
            "sex": 1,
            "num_visits": 5,
            "days_since_last_visit": 12,
            "bmi": 27.5,
            "no2": 14,
            "sleep_duration": 7.5,
            "deprivation": 23,
            "blood_pressure_diastolic": 82,
            "blood_pressure_systolic": 128,
            "pm2510": 9.5,
            "diabetes": 1,
            "hearing_impairment": 1,
            "depression": 1,
            "cardiovascular_disease": 1,
            "obesity": 1,
            "income": 3,
            "sleep_insomnia": 2,
            "smoking_curr": 1,
            "smoking_prev": 4,
            "education": 2,
        }
    )

    rows = worker_module.build_input_rows(features)

    expected_model = [
        1000.0,
        1.0,
        5.0,
        12.0,
        27.5,
        14.0,
        7.5,
        23.0,
        82.0,
        128.0,
        9.5,
        1.0,
        1.0,
        1.0,
        1.0,
        1.0,
        # income: reference 1, value 3 -> income_3.0 only
        0.0,
        1.0,
        0.0,
        0.0,
        # sleep_insomnia: reference 1, value 2 -> sleep_insomnia_2.0 only
        1.0,
        0.0,
        # smoking_curr: reference 0, value 1 -> smoking_curr_1.0 only
        1.0,
        0.0,
        # smoking_prev: reference 1, value 4 -> smoking_prev_4.0 only
        0.0,
        0.0,
        1.0,
        # education: reference 1, value 2 -> education_2.0 only
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
    ]
    assert rows["model"] == expected_model
    assert rows["explainer"] == [1.0, *expected_model]
    assert rows["isolation_forest"] == [
        1000.0,
        1.0,
        1.0,
        1.0,
        1.0,
        1.0,
        27.5,
        128.0,
        82.0,
    ]

    reference_features = _feature_defaults()
    reference_features.update(
        {
            "income": 1,
            "sleep_insomnia": 1,
            "smoking_curr": 0,
            "smoking_prev": 1,
            "education": 1,
        }
    )
    reference_values = dict(
        zip(
            MODEL_FEATURE_IDS,
            worker_module.build_input_rows(reference_features)["model"],
        )
    )
    assert all(
        reference_values[column] == 0.0
        for column in ONE_HOT_COLUMNS
    )

    smoking_two = _feature_defaults()
    smoking_two.update(
        {"smoking_curr": 2, "smoking_prev": 1, "income": 1, "education": 1}
    )
    smoking_values = dict(
        zip(
            MODEL_FEATURE_IDS,
            worker_module.build_input_rows(smoking_two)["model"],
        )
    )
    assert smoking_values["smoking_curr_1.0"] == 0.0
    assert smoking_values["smoking_curr_2.0"] == 1.0


def test_worker_rejects_invalid_feature_sets_and_training_outcome_columns(
    worker_module,
) -> None:
    defaults = _feature_defaults()

    for mutate, message in [
        (lambda values: values.pop("hearing_impairment"), "Missing route feature"),
        (lambda values: values.update({"unexpected": 1}), "Unknown route feature"),
        (
            lambda values: values.update({"endpoint": 0}),
            "Training outcome column",
        ),
        (
            lambda values: values.update({"time_to_endpoint": 10}),
            "Training outcome column",
        ),
        (lambda values: values.update({"income": 99}), "not one of"),
        (lambda values: values.update({"exposed": True}), "must be numeric"),
    ]:
        values = dict(defaults)
        mutate(values)
        with pytest.raises(Exception, match=message):
            worker_module.build_input_rows(values)


def test_worker_aggregates_one_hot_shap_columns_to_raw_feature_ids(
    worker_module,
) -> None:
    values = [0.0] * len(EXPLAINER_FEATURE_IDS)
    values[0] = 0.25  # exposed
    values[1] = -0.5  # age_at_index
    index = {column: position for position, column in enumerate(EXPLAINER_FEATURE_IDS)}
    values[index["income_2.0"]] = 0.1
    values[index["income_3.0"]] = 0.2
    values[index["income_4.0"]] = 0.3
    values[index["income_5.0"]] = 0.4
    values[index["smoking_curr_1.0"]] = -0.05
    values[index["smoking_curr_2.0"]] = 0.15
    values[index["education_6.0"]] = 0.7

    aggregated = worker_module.aggregate_shap_values(values, list(EXPLAINER_FEATURE_IDS))

    assert set(aggregated) == set(RAW_FEATURE_IDS)
    assert aggregated["exposed"] == pytest.approx(0.25)
    assert aggregated["age_at_index"] == pytest.approx(-0.5)
    assert aggregated["income"] == pytest.approx(1.0)
    assert aggregated["smoking_curr"] == pytest.approx(0.1)
    assert aggregated["education"] == pytest.approx(0.7)
    assert aggregated["bmi"] == 0.0


def test_worker_validates_imputer_without_invoking_it(worker_module) -> None:
    valid_imputer = SimpleNamespace(
        column_order=[
            "age_at_index",
            "endpoint",
            "time_to_endpoint",
            "bmi",
        ],
        transform=lambda frame: frame,
    )

    metadata = worker_module.validate_imputer(valid_imputer)

    assert metadata["loaded"] is True
    assert metadata["used"] is False
    assert metadata["training_outcome_columns"] == [
        "endpoint",
        "time_to_endpoint",
    ]

    with pytest.raises(Exception, match="column_order"):
        worker_module.validate_imputer(SimpleNamespace(transform=lambda frame: frame))
    with pytest.raises(Exception, match="transform"):
        worker_module.validate_imputer(SimpleNamespace(column_order=["bmi"]))


# ---------------------------------------------------------------------------
# Route outputs and worker execution
# ---------------------------------------------------------------------------


def test_route_returns_ite_shap_and_anomaly_blocks_from_worker_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    models_dir = _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    features = _feature_defaults()
    features["exposed"] = 1
    features["bmi"] = 27.5
    calls = _patch_worker(
        monkeypatch,
        lambda command, **kwargs: _completed_process(
            _worker_response(anomaly=True)
        ),
    )

    envelope = registry.predict(ROUTE_ID, features)
    outputs = {block.id: block for block in envelope.outputs}

    assert registry.default_route_id == DEMO_ROUTE_ID
    assert envelope.route_id == ROUTE_ID
    assert set(outputs) == {"ite", "shap", "anomaly"}
    assert outputs["ite"].type == "ite"
    assert outputs["ite"].value["estimate"] == pytest.approx(-0.0123456, abs=1e-6)
    assert outputs["ite"].value["time"] == [pytest.approx(HORIZON, abs=1e-6)]
    assert outputs["ite"].value["difference"] == [
        pytest.approx(-0.0123456, abs=1e-6)
    ]
    assert outputs["ite"].metadata["estimand"] == "cif_diff"
    assert outputs["ite"].metadata["cause"] == 1
    assert outputs["ite"].metadata["horizon"] == pytest.approx(HORIZON)
    assert outputs["ite"].metadata["prediction_type"] == "cif_1"
    assert outputs["ite"].metadata["imputer"]["used"] is False

    shap_entries = outputs["shap"].value
    assert outputs["shap"].type == "shap"
    assert len(shap_entries) == 22
    assert {entry["feature_id"] for entry in shap_entries} == set(RAW_FEATURE_IDS)
    assert shap_entries == sorted(
        shap_entries, key=lambda entry: entry["abs_shap_value"], reverse=True
    )
    exposed_entry = next(
        entry for entry in shap_entries if entry["feature_id"] == "exposed"
    )
    assert exposed_entry["feature_label"] == "COVID-19 Exposure"
    assert exposed_entry["selected_value"] == 1
    assert exposed_entry["direction"] == "lowers"
    education_entry = next(
        entry for entry in shap_entries if entry["feature_id"] == "education"
    )
    assert education_entry["feature_label"] == "Education level"
    assert education_entry["direction"] == "raises"
    assert outputs["shap"].metadata["aggregated_feature_count"] == 22
    assert outputs["shap"].metadata["explainer_feature_count"] == 33

    assert outputs["anomaly"].type == "anomaly"
    assert outputs["anomaly"].value is True
    assert outputs["anomaly"].metadata["answer"] == "yes"
    assert outputs["anomaly"].metadata["prediction_code"] == -1

    assert len(calls) == 1
    command, kwargs = calls[0]
    expected_env_dir = models_dir / "commute-fraunhofer"
    assert command == [
        str(expected_env_dir / ".venv" / "bin" / "python"),
        str(WORKER_PATH),
    ]
    request = json.loads(kwargs["input"])
    assert request["model_dir"] == str(expected_env_dir / "second-wave")
    assert request["components"] == {
        "imputer": str(expected_env_dir / "second-wave" / "imputer.pkl"),
        "hte_learner": str(
            expected_env_dir / "second-wave" / "hte_learner" / "pickle.pkl"
        ),
        "explainer": str(expected_env_dir / "second-wave" / "explainer.pkl"),
        "isolation_forest": str(
            expected_env_dir / "second-wave" / "isolation_forest.pkl"
        ),
    }
    assert request["estimand"] == "cif_diff"
    assert request["cause"] == 1
    assert request["horizon"] == pytest.approx(HORIZON)
    assert set(request["features"]) == set(RAW_FEATURE_IDS)
    assert request["features"]["bmi"] == 27.5
    assert request["features"]["exposed"] == 1


def test_route_maps_anomaly_false_without_inverting_the_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    _patch_worker(
        monkeypatch,
        lambda command, **kwargs: _completed_process(
            _worker_response(anomaly=False)
        ),
    )

    envelope = registry.predict(ROUTE_ID, _feature_defaults())
    anomaly = next(block for block in envelope.outputs if block.id == "anomaly")

    assert anomaly.value is False
    assert anomaly.metadata["answer"] == "no"
    assert anomaly.metadata["prediction_code"] == 1


def test_route_and_discovery_expose_fraunhofer_metadata_when_available(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    discovery = registry.discovery()
    built = registry.get(ROUTE_ID)

    assert discovery["default_route_id"] == DEMO_ROUTE_ID
    assert [route["id"] for route in discovery["routes"]] == [
        DEMO_ROUTE_ID,
        ROUTE_ID,
    ]
    route_payload = discovery["routes"][1]
    assert route_payload["default"] is False
    assert route_payload["views"] == ["medical"]
    assert route_payload["provider"] == PROVIDER_ID
    assert built.supports_explain is False
    assert set(route_payload["endpoints"]) == {"predict"}
    assert "patient_view" not in route_payload
    assert {feature["id"] for feature in route_payload["features"]} == set(
        RAW_FEATURE_IDS
    )
    assert {output["type"] for output in route_payload["outputs"]} == {
        "ite",
        "shap",
        "anomaly",
    }
    assert route_payload["outputs"][0]["id"] == "ite"


def test_route_patient_inputs_map_only_compatible_canonical_features(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    patient = SimpleNamespace(
        id="fraunhofer-patient",
        clinical_data=SimpleNamespace(
            date_of_birth=date(1985, 12, 10),
            had_covid=True,
            clinical_features={
                "sex_at_birth": 1,
                "bmi": 27.5,
                "diabetes": 1,
                "cardiovascular_disease": 0,
                "sleep_hours": 7.5,
            },
        ),
    )

    resolution = registry.resolve_patient_inputs(ROUTE_ID, patient)

    assert resolution.missing == []
    assert set(resolution.values) == set(RAW_FEATURE_IDS)
    assert resolution.values["bmi"] == 27.5
    assert resolution.values["diabetes"] == 1
    assert resolution.values["cardiovascular_disease"] == 0
    assert resolution.values["sleep_duration"] == 7.5
    assert resolution.values["age_at_index"] == 840
    assert resolution.values["sex"] == 0
    assert resolution.values["exposed"] == 0
    assert resolution.sources["bmi"] == {"kind": "patient_feature", "id": "bmi"}
    assert resolution.sources["sleep_duration"] == {
        "kind": "patient_feature",
        "id": "sleep_hours",
    }
    assert resolution.sources["age_at_index"] == {"kind": "default", "value": 840}
    assert resolution.sources["sex"] == {"kind": "default", "value": 0}

    sparse_patient = SimpleNamespace(
        id="fraunhofer-defaults-patient",
        clinical_data=SimpleNamespace(
            date_of_birth=date(1985, 12, 10),
            had_covid=False,
            clinical_features={"sex_at_birth": 1},
        ),
    )
    sparse_resolution = registry.resolve_patient_inputs(ROUTE_ID, sparse_patient)

    assert sparse_resolution.missing == []
    assert set(sparse_resolution.values) == set(RAW_FEATURE_IDS)
    assert sparse_resolution.values["bmi"] == 0
    assert sparse_resolution.sources["bmi"] == {
        "kind": "patient_feature",
        "id": "bmi",
        "default_applied": True,
        "value": 0,
    }


# ---------------------------------------------------------------------------
# Worker failure and output validation
# ---------------------------------------------------------------------------


def test_worker_process_failure_is_isolated_to_fraunhofer_predictions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    _patch_worker(
        monkeypatch,
        lambda command, **kwargs: _completed_process(
            None,
            returncode=1,
            stdout="",
            stderr='{"error": "model environment exploded"}',
        ),
    )

    with pytest.raises(CommuteFraunhoferWorkerError, match="model environment exploded"):
        registry.predict(ROUTE_ID, _feature_defaults())

    assert registry.default_route_id == DEMO_ROUTE_ID
    assert registry.get(DEMO_ROUTE_ID).descriptor.id == DEMO_ROUTE_ID


def test_worker_invalid_json_and_malformed_outputs_raise_route_output_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _configure_models_dir(monkeypatch, tmp_path)
    registry = build_prediction_route_registry()
    defaults = _feature_defaults()

    _patch_worker(
        monkeypatch,
        lambda command, **kwargs: _completed_process(None, stdout="not-json"),
    )
    with pytest.raises(RouteOutputError, match="invalid JSON"):
        registry.predict(ROUTE_ID, defaults)

    malformed_responses: list[tuple[Callable[[dict[str, Any]], None], str]] = [
        (
            lambda response: response["ite"].update({"estimate": "not-a-number"}),
            "must be a number",
        ),
        (
            lambda response: response["shap"]["feature_contributions"].pop(),
            "omitted SHAP contributions",
        ),
        (
            lambda response: response["shap"]["feature_contributions"].append(
                {"feature_id": "unknown", "shap_value": 0.1}
            ),
            "unknown SHAP feature",
        ),
        (
            lambda response: response.update({"anomaly": "yes"}),
            "must be a boolean",
        ),
        (
            lambda response: response["imputer"].update({"used": True}),
            "must not invoke the training imputer",
        ),
        (
            lambda response: response["ite"].update({"time": [HORIZON + 10]}),
            "does not match the configured horizon",
        ),
    ]
    for mutate, message in malformed_responses:
        response = _worker_response()
        mutate(response)
        _patch_worker(
            monkeypatch,
            lambda command, response=response, **kwargs: _completed_process(response),
        )
        with pytest.raises(RouteOutputError, match=message):
            registry.predict(ROUTE_ID, defaults)


def test_smoke_script_and_worker_are_tracked_standalone_scripts() -> None:
    assert WORKER_PATH.is_file()
    assert SMOKE_PATH.is_file()
    worker_tree = ast.parse(WORKER_PATH.read_text(encoding="utf-8"))
    smoke_tree = ast.parse(SMOKE_PATH.read_text(encoding="utf-8"))
    for tree in (worker_tree, smoke_tree):
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        assert "fastapi" not in roots
        assert "app" not in roots
