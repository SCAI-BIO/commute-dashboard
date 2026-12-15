from fastapi import APIRouter, Depends, HTTPException, Request

from ..predictions.base import RouteNotFoundError
from ..predictions.registry import get_prediction_route_registry
from ..schemas.prediction_schema import TsneResponse
from ..security.basic_auth import require_basic_auth
from ..security.rate_limit import limiter

router = APIRouter()


@router.get("/api/tsne", dependencies=[Depends(require_basic_auth)])
@limiter.limit("30/minute")
def tsne(request: Request) -> TsneResponse:
    try:
        return get_prediction_route_registry().legacy_response("tsne")
    except RouteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
