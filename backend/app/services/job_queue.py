"""
Asynchronous Background Solve Job Queue.
Decouples long-running MILP/ALNS optimizations from HTTP request threads,
supporting non-blocking submission, status polling, and cancellation.
"""
import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Awaitable
from app.schemas.schedule import SolveRequest, SolveResponse
from app.services import schedule_service


@dataclass
class SolveJob:
    job_id: str
    organization_id: str
    plant_id: str
    scenario_id: str
    status: str = "QUEUED"  # QUEUED | RUNNING | COMPLETED | FAILED | CANCELLED
    result: SolveResponse | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    task: asyncio.Task | None = None


class BackgroundSolveQueue:
    def __init__(self) -> None:
        self._jobs: dict[str, SolveJob] = {}

    def enqueue(
        self,
        request: SolveRequest,
        organization_id: str,
        plant_id: str,
        session_factory: Callable[[], Awaitable] | None = None,
    ) -> SolveJob:
        from app.persistence.database import AsyncSessionLocal

        job_id = f"job_{uuid.uuid4().hex[:12]}"
        job = SolveJob(
            job_id=job_id,
            organization_id=organization_id,
            plant_id=plant_id,
            scenario_id=request.scenario_id,
            status="QUEUED",
        )
        self._jobs[job_id] = job

        async def _worker() -> None:
            job.status = "RUNNING"
            try:
                factory = session_factory or AsyncSessionLocal
                async with factory() as session:
                    res = await schedule_service.solve_schedule(
                        session,
                        request,
                        organization_id=organization_id,
                        plant_id=plant_id,
                    )
                    job.result = res
                    job.status = "COMPLETED"
            except asyncio.CancelledError:
                job.status = "CANCELLED"
                raise
            except Exception as exc:
                job.error = str(exc)
                job.status = "FAILED"
            finally:
                job.completed_at = datetime.now(timezone.utc)

        job.task = asyncio.create_task(_worker())
        return job

    def get_job(self, job_id: str, organization_id: str) -> SolveJob | None:
        job = self._jobs.get(job_id)
        if not job or job.organization_id != organization_id:
            return None
        return job

    def cancel_job(self, job_id: str, organization_id: str) -> SolveJob | None:
        job = self.get_job(job_id, organization_id)
        if not job:
            return None
        if job.status in ("QUEUED", "RUNNING") and job.task and not job.task.done():
            job.task.cancel()
            job.status = "CANCELLED"
            job.completed_at = datetime.now(timezone.utc)
        return job

    def active_count(self) -> int:
        return sum(1 for j in self._jobs.values() if j.status in ("QUEUED", "RUNNING"))


solve_job_queue = BackgroundSolveQueue()
