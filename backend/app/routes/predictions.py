"""Discovery and standardized prediction endpoints.

Handlers contain no route-specific branching: they resolve a route id in the
registry and return the versioned envelope.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from ..predictions.base import (
    InvalidFeatureValuesError,
    PredictionError,
    RouteNotFoundError,
)
from ..predictions.registry import get_prediction_route_registry
from ..schemas.prediction_envelope import PredictionEnvelope
from ..security.basic_auth import require_basic_auth
from ..security.rate_limit import limiter


router = APIRouter()


def _extract_feature_values(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")
    features = payload.get("features")
    if features is None:
        return payload
    if not isinstance(features, dict):
        raise ValueError("Request field 'features' must be a JSON object.")
    return features


def _predict(route_id: str, payload: Any, *, explain: bool) -> PredictionEnvelope:
    try:
        values = _extract_feature_values(payload)
        registry = get_prediction_route_registry()
        if explain:
            return registry.explain(route_id, values)
        return registry.predict(route_id, values)
    except RouteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidFeatureValuesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PredictionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/api/prediction-routes", dependencies=[Depends(require_basic_auth)])
@limiter.limit("60/minute")
def list_prediction_routes(request: Request) -> dict[str, Any]:
    return get_prediction_route_registry().discovery()


@router.post(
    "/api/prediction-routes/{route_id}/predict",
    response_model=PredictionEnvelope,
    dependencies=[Depends(require_basic_auth)],
)
@limiter.limit("30/minute")
def predict_route(
    route_id: str,
    request: Request,
    payload: Any = Body(...),
) -> PredictionEnvelope:
    return _predict(route_id, payload, explain=False)


@router.post(
    "/api/prediction-routes/{route_id}/explain",
    response_model=PredictionEnvelope,
    dependencies=[Depends(require_basic_auth)],
)
@limiter.limit("10/minute; 100/day")
def explain_route(
    route_id: str,
    request: Request,
    payload: Any = Body(...),
) -> PredictionEnvelope:
    return _predict(route_id, payload, explain=True)
