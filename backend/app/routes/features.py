from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..predictions.base import RouteNotFoundError
from ..predictions.registry import get_prediction_route_registry
from ..security.basic_auth import require_basic_auth
from ..security.rate_limit import limiter

router = APIRouter()


@router.get("/api/features", dependencies=[Depends(require_basic_auth)])
@limiter.limit("60/minute")
def features(request: Request) -> dict[str, Any]:
    try:
        return get_prediction_route_registry().legacy_response("features")
    except RouteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
