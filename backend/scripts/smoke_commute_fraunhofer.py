#!/usr/bin/env python3
"""Local smoke test for the COMMUTE Fraunhofer route.

Run this script with the isolated model environment Python, for example::

    uv run --project backend/models/commute-fraunhofer \
      python backend/scripts/smoke_commute_fraunhofer.py \
      --model-dir backend/models/commute-fraunhofer/second-wave

It reads the route configuration and default feature definitions from the
repository, sends one synthetic-or-default profile to the standalone worker
using the current (model environment) interpreter, and prints the JSON result.
The script uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


BACKEND_ROOT = Path(__file__).resolve().parents[1]
ROUTE_CONFIG_PATH = BACKEND_ROOT / "app" / "defaults" / "prediction_routes.json"
FEATURE_DEFINITIONS_PATH = (
    BACKEND_ROOT
    / "app"
    / "defaults"
    / "commute_fraunhofer_feature_definitions.json"
)
WORKER_PATH = Path(__file__).resolve().with_name("commute_fraunhofer_worker.py")
ROUTE_ID = "commute-fraunhofer"


class SmokeError(RuntimeError):
    pass


def _read_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SmokeError(f"Unable to read {label} at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SmokeError(f"Invalid JSON in {label} at {path}: {exc}") from exc


def _route_config(path: Path) -> dict[str, Any]:
    payload = _read_json(path, "prediction route configuration")
    if not isinstance(payload, dict) or not isinstance(payload.get("routes"), list):
        raise SmokeError("Prediction route configuration must contain a 'routes' list.")
    for route in payload["routes"]:
        if isinstance(route, dict) and route.get("id") == ROUTE_ID:
            config = route.get("config")
            if not isinstance(config, dict):
                raise SmokeError(f"Route '{ROUTE_ID}' has no config object.")
            return config
    raise SmokeError(f"Route '{ROUTE_ID}' was not found in {path}.")


def _feature_definitions(path: Path) -> list[dict[str, Any]]:
    payload = _read_json(path, "feature definitions")
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise SmokeError("Feature definitions must contain a 'features' list.")
    return [feature for feature in payload["features"] if isinstance(feature, dict)]


def _parse_override(text: str, features: dict[str, dict[str, Any]]) -> tuple[str, Any]:
    if "=" not in text:
        raise SmokeError(f"Feature override must use key=value form: {text!r}.")
    key, raw_value = text.split("=", 1)
    key = key.strip()
    if key not in features:
        raise SmokeError(f"Unknown feature override '{key}'.")
    feature = features[key]
    raw_value = raw_value.strip()
    if feature.get("dtype") == "numeric":
        try:
            return key, float(raw_value)
        except ValueError as exc:
            raise SmokeError(f"Feature '{key}' requires a numeric value.") from exc

    options = feature.get("options") or []
    for option in options:
        if str(option.get("value")) == raw_value:
            return key, option.get("value")
    for option in options:
        if str(option.get("label", "")).strip().lower() == raw_value.lower():
            return key, option.get("value")
    raise SmokeError(f"Feature '{key}' has no option matching {raw_value!r}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one local COMMUTE Fraunhofer worker inference."
    )
    parser.add_argument(
        "--model-dir",
        required=True,
        help="Path to the second-wave artifact directory (never committed).",
    )
    parser.add_argument(
        "--route-config",
        default=str(ROUTE_CONFIG_PATH),
        help="Path to prediction_routes.json (defaults to the built-in route config).",
    )
    parser.add_argument(
        "--feature-definitions",
        default=str(FEATURE_DEFINITIONS_PATH),
        help="Path to the route feature definitions JSON.",
    )
    parser.add_argument(
        "--horizon",
        type=float,
        default=None,
        help="Override the configured prediction horizon in days.",
    )
    parser.add_argument(
        "--feature",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override a route feature default; may be repeated.",
    )
    args = parser.parse_args(argv)

    try:
        route_config = _route_config(Path(args.route_config).expanduser())
        definitions = _feature_definitions(
            Path(args.feature_definitions).expanduser()
        )
        feature_by_id = {str(feature["id"]): feature for feature in definitions}
        features = {
            str(feature["id"]): feature["default"] for feature in definitions
        }
        for override in args.feature:
            key, value = _parse_override(override, feature_by_id)
            features[key] = value

        model_dir = Path(args.model_dir).expanduser().resolve()
        if not model_dir.is_dir():
            raise SmokeError(f"Model directory does not exist: {model_dir}")
        raw_components = route_config.get("components")
        if not isinstance(raw_components, dict):
            raise SmokeError("Route config must define component paths.")
        components = {
            name: str(model_dir / str(relative_path))
            for name, relative_path in raw_components.items()
        }
        payload = {
            "model_dir": str(model_dir),
            "components": components,
            "estimand": route_config.get("estimand", "cif_diff"),
            "cause": route_config.get("cause", 1),
            "horizon": (
                args.horizon
                if args.horizon is not None
                else route_config.get("horizon")
            ),
            "features": features,
        }
        if payload["horizon"] is None:
            raise SmokeError("No horizon configured; pass --horizon.")

        completed = subprocess.run(
            [sys.executable, str(WORKER_PATH)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            raise SmokeError(
                f"Worker failed with exit code {completed.returncode}: {detail}"
            )
        try:
            response = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise SmokeError(
                f"Worker returned invalid JSON: {exc}"
            ) from exc
    except SmokeError as exc:
        sys.stderr.write(f"smoke_commute_fraunhofer: {exc}\n")
        return 1

    print(json.dumps(response, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
