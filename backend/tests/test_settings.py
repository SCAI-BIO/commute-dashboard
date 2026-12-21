from pathlib import Path

import pytest

from app import settings


@pytest.fixture(autouse=True)
def _reset_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_name in (
        "BACKEND_CONFIG_FILE",
        "LOG_LEVEL",
        "APP_VERSION",
        "BACKEND_CORS_ORIGINS",
        "BACKEND_BASIC_AUTH_USERNAME",
        "BACKEND_BASIC_AUTH_PASSWORD",
        "BACKEND_DATABASE_URL",
        "BACKEND_MODELS_DIR",
        "PREDICTION_ROUTES_CONFIG_PATH",
        "GENETICS_CONFIG_PATH",
        "LLM_PROVIDER_URL",
        "LLM_PROVIDER_MODEL",
        "LLM_PROVIDER_KEY",
    ):
        monkeypatch.delenv(env_name, raising=False)
    settings._reset_backend_settings_for_tests()
    yield
    settings._reset_backend_settings_for_tests()


def test_settings_default_to_blablador(monkeypatch: pytest.MonkeyPatch) -> None:
    backend_settings = settings.get_backend_settings()

    assert backend_settings.llm_provider_url == "https://api.blablador.fz-juelich.de/v1"
    assert backend_settings.llm_provider_model == "alias-fast"
    assert backend_settings.llm_provider_key is None


def test_settings_read_llm_provider_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER_URL", "https://fhgenie.fraunhofer.de/v1")
    monkeypatch.setenv("LLM_PROVIDER_MODEL", "Qwen/Qwen3-Coder-Next-FP8")
    monkeypatch.setenv("LLM_PROVIDER_KEY", "provider-secret")

    backend_settings = settings.get_backend_settings()

    assert backend_settings.llm_provider_url == "https://fhgenie.fraunhofer.de/v1"
    assert backend_settings.llm_provider_model == "Qwen/Qwen3-Coder-Next-FP8"
    assert backend_settings.llm_provider_key == "provider-secret"


def test_settings_use_environment_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "https://one.example, https://two.example")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "dashboard-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "dashboard-password")
    monkeypatch.setenv("BACKEND_DATABASE_URL", "sqlite:///./env.sqlite3")
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", "/configs/prediction_routes.json")
    monkeypatch.setenv("GENETICS_CONFIG_PATH", "/configs/genetics.json")
    monkeypatch.setenv("LLM_PROVIDER_URL", "http://localhost:11434")
    monkeypatch.setenv("LLM_PROVIDER_MODEL", "llama3")
    monkeypatch.setenv("LLM_PROVIDER_KEY", "local-secret")

    backend_settings = settings.get_backend_settings()

    assert backend_settings.log_level == "DEBUG"
    assert backend_settings.app_version == "1.2.3"
    assert backend_settings.backend_cors_origins == ["https://one.example", "https://two.example"]
    assert backend_settings.backend_basic_auth_username == "dashboard-user"
    assert backend_settings.backend_basic_auth_password == "dashboard-password"
    assert backend_settings.backend_database_url == "sqlite:///./env.sqlite3"
    assert backend_settings.prediction_routes_config_path == "/configs/prediction_routes.json"
    assert backend_settings.genetics_config_path == "/configs/genetics.json"
    assert backend_settings.llm_provider_url == "http://localhost:11434"
    assert backend_settings.llm_provider_model == "llama3"
    assert backend_settings.llm_provider_key == "local-secret"


def test_settings_models_dir_defaults_to_package_models_directory() -> None:
    backend_settings = settings.get_backend_settings()

    package_dir = Path(settings.__file__).resolve().parent
    assert Path(backend_settings.models_dir) == package_dir.parent / "models"
    assert backend_settings.models_dir == str(package_dir.parent / "models")


def test_settings_models_dir_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    models_dir = tmp_path / "custom-models"
    monkeypatch.setenv("BACKEND_MODELS_DIR", f"  {models_dir}  ")

    backend_settings = settings.get_backend_settings()

    assert backend_settings.models_dir == str(models_dir)


def test_settings_load_values_from_toml_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "backend.toml"
    config_path.write_text(
        "\n".join(
            [
                'log_level = "WARNING"',
                'backend_cors_origins = ["https://file.example"]',
                'backend_basic_auth_username = "file-user"',
                'backend_basic_auth_password = "file-password"',
                'backend_database_url = "sqlite:///./file.sqlite3"',
                'prediction_routes_config_path = "/file/prediction_routes.json"',
                'genetics_config_path = "/file/genetics.json"',
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("BACKEND_CONFIG_FILE", str(config_path))

    backend_settings = settings.get_backend_settings()

    assert backend_settings.log_level == "WARNING"
    assert backend_settings.backend_cors_origins == ["https://file.example"]
    assert backend_settings.backend_basic_auth_username == "file-user"
    assert backend_settings.backend_basic_auth_password == "file-password"
    assert backend_settings.backend_database_url == "sqlite:///./file.sqlite3"
    assert backend_settings.prediction_routes_config_path == "/file/prediction_routes.json"
    assert backend_settings.genetics_config_path == "/file/genetics.json"


def test_settings_env_overrides_file_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "backend.toml"
    config_path.write_text(
        "\n".join(
            [
                'log_level = "WARNING"',
                'backend_cors_origins = ["https://file.example"]',
                'backend_basic_auth_username = "file-user"',
                'backend_basic_auth_password = "file-password"',
                'backend_database_url = "sqlite:///./file.sqlite3"',
                'prediction_routes_config_path = "/file/prediction_routes.json"',
                'genetics_config_path = "/file/genetics.json"',
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("BACKEND_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "https://env.example")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_USERNAME", "env-user")
    monkeypatch.setenv("BACKEND_BASIC_AUTH_PASSWORD", "env-password")
    monkeypatch.setenv("BACKEND_DATABASE_URL", "sqlite:///./env.sqlite3")
    monkeypatch.setenv("PREDICTION_ROUTES_CONFIG_PATH", "/env/prediction_routes.json")

    backend_settings = settings.get_backend_settings()

    assert backend_settings.log_level == "DEBUG"
    assert backend_settings.backend_cors_origins == ["https://env.example"]
    assert backend_settings.backend_basic_auth_username == "env-user"
    assert backend_settings.backend_basic_auth_password == "env-password"
    assert backend_settings.backend_database_url == "sqlite:///./env.sqlite3"
    assert backend_settings.prediction_routes_config_path == "/env/prediction_routes.json"


def test_removed_model_and_feature_paths_are_not_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MODEL_ARTIFACT_PATH", "/models/model.pkl")
    monkeypatch.setenv("FEATURES_CONFIG_PATH", "/configs/features.json")

    backend_settings = settings.get_backend_settings()

    assert "model_artifact_path" not in settings.BackendSettings.model_fields
    assert "features_config_path" not in settings.BackendSettings.model_fields
    assert not hasattr(backend_settings, "model_artifact_path")
    assert not hasattr(backend_settings, "features_config_path")
