from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..persistence.database import get_session
from ..predictions.base import RouteNotFoundError
from ..predictions.registry import get_prediction_route_registry
from ..schemas.patient_schema import (
    PatientCreate,
    PatientGeneticsUpdate,
    PatientRead,
    PatientRouteInputsRead,
    PatientUpdate,
)
from ..persistence.patient_repository import PatientRepository
from ..security.basic_auth import get_current_clinician_id
from ..services.patient_service import PatientService

router = APIRouter()


def get_patient_service(
    session: Annotated[Session, Depends(get_session)],
) -> PatientService:
    return PatientService(PatientRepository(session))


@router.post("/api/patients", response_model=PatientRead, status_code=201)
def create_patient(
    payload: PatientCreate,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> PatientRead:
    return service.create_patient(clinician_id, payload)


@router.get("/api/patients", response_model=list[PatientRead])
def list_patients(
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> list[PatientRead]:
    return service.list_patients(clinician_id)


@router.get("/api/patients/{patient_id}", response_model=PatientRead)
def get_patient(
    patient_id: str,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> PatientRead:
    return service.get_patient(clinician_id, patient_id)


@router.patch("/api/patients/{patient_id}", response_model=PatientRead)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> PatientRead:
    return service.update_patient(clinician_id, patient_id, payload)


@router.get(
    "/api/patients/{patient_id}/routes/{route_id}/inputs",
    response_model=PatientRouteInputsRead,
)
def get_patient_route_inputs(
    patient_id: str,
    route_id: str,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> PatientRouteInputsRead:
    patient = service.get_patient(clinician_id, patient_id)
    try:
        resolution = get_prediction_route_registry().resolve_patient_inputs(route_id, patient)
    except RouteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PatientRouteInputsRead(
        route_id=resolution.route_id,
        patient_id=resolution.patient_id,
        values=resolution.values,
        missing=[missing.model_dump() for missing in resolution.missing],
        sources=resolution.sources,
    )


@router.patch("/api/patients/{patient_id}/genetics", response_model=PatientRead)
def update_patient_genetics(
    patient_id: str,
    payload: PatientGeneticsUpdate,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> PatientRead:
    return service.update_patient_genetics(clinician_id, patient_id, payload)


@router.delete("/api/patients/{patient_id}", status_code=204)
def delete_patient(
    patient_id: str,
    clinician_id: Annotated[str, Depends(get_current_clinician_id)],
    service: Annotated[PatientService, Depends(get_patient_service)],
) -> Response:
    service.delete_patient(clinician_id, patient_id)
    return Response(status_code=204)
