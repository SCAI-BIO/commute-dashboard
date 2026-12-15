from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from ..predictions.base import RouteNotFoundError
from ..predictions.registry import get_prediction_route_registry
from ..schemas.prediction_schema import ExplainResponse, PredictionResponse
from ..security.basic_auth import require_basic_auth
from ..security.rate_limit import limiter

router = APIRouter()


def _legacy_response(operation: str, payload: Any) -> Any:
    try:
        return get_prediction_route_registry().legacy_response(operation, payload)
    except RouteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/predict", dependencies=[Depends(require_basic_auth)])
@limiter.limit("30/minute")
def predict(request: Request, payload: Any = Body(...)) -> PredictionResponse:
    return _legacy_response("predict", payload)


@router.post("/api/explain", dependencies=[Depends(require_basic_auth)])
@limiter.limit("10/minute; 100/day")
def explain(request: Request, payload: Any = Body(...)) -> ExplainResponse:
    return _legacy_response("explain", payload)
