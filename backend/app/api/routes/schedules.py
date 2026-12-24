from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import io
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import get_current_user
from app.persistence.database import get_session
from app.schemas.schedule import (
    SolveRequest,
    SolveResponse,
    RunSummary,
    MetricsResponse,
)
from app.services import schedule_service
from app.services.job_queue import solve_job_queue

router = APIRouter()


class SolveJobStatusResponse(BaseModel):
    job_id: str
    scenario_id: str
    status: str
    result: SolveResponse | None = None
    error: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


@router.post(
    "/schedules/solve",
    response_model=SolveResponse,
    status_code=status.HTTP_200_OK,
)
async def solve_schedule_endpoint(
    request: SolveRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await schedule_service.solve_schedule(
        session,
        request,
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )


@router.post(
    "/schedules/jobs",
    response_model=SolveJobStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def enqueue_solve_job(
    request: SolveRequest,
    current_user: dict = Depends(get_current_user),
):
    job = solve_job_queue.enqueue(
        request=request,
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )
    return SolveJobStatusResponse(
        job_id=job.job_id,
        scenario_id=job.scenario_id,
        status=job.status,
        created_at=job.created_at,
    )


@router.get("/schedules/jobs/{job_id}", response_model=SolveJobStatusResponse)
async def get_solve_job_status(
    job_id: str,
    current_user: dict = Depends(get_current_user),
):
    job = solve_job_queue.get_job(job_id, organization_id=current_user["organization_id"])
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return SolveJobStatusResponse(
        job_id=job.job_id,
        scenario_id=job.scenario_id,
        status=job.status,
        result=job.result,
        error=job.error,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.post("/schedules/jobs/{job_id}/cancel", response_model=SolveJobStatusResponse)
async def cancel_solve_job(
    job_id: str,
    current_user: dict = Depends(get_current_user),
):
    job = solve_job_queue.cancel_job(job_id, organization_id=current_user["organization_id"])
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return SolveJobStatusResponse(
        job_id=job.job_id,
        scenario_id=job.scenario_id,
        status=job.status,
        result=job.result,
        error=job.error,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/schedules", response_model=list[RunSummary])
async def list_runs(
    scenario_id: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await schedule_service.list_runs(
        session,
        scenario_id=scenario_id,
        organization_id=current_user["organization_id"],
    )


@router.get("/schedules/{run_id}", response_model=SolveResponse)
async def get_run(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await schedule_service.get_run(
        session, run_id, organization_id=current_user["organization_id"]
    )


@router.get("/schedules/{run_id}/metrics", response_model=MetricsResponse)
async def get_run_metrics(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await schedule_service.get_run_metrics(
        session, run_id, organization_id=current_user["organization_id"]
    )


@router.get("/schedules/{run_id}/export")
async def export_schedule_csv(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    csv_data = await schedule_service.export_schedule_csv(
        session, run_id, organization_id=current_user["organization_id"]
    )
    return StreamingResponse(
        io.StringIO(csv_data),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=schedule_{run_id}.csv"
        },
    )
