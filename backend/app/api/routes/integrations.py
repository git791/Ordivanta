"""
Enterprise Integration Adapters: HRMS Employee Sync, Time & Attendance Webhook, and Payroll Export.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import get_current_user, require_roles
from app.domain.enums import Algorithm, SolverStatus, UserRole
from app.domain.schedule_lifecycle import ScheduleLifecycleStatus
from app.persistence import repository
from app.persistence.database import get_session
from app.persistence.repository import ScheduleLifecycleORM
from app.schemas.employee import EmployeeCreate
from app.schemas.schedule import ObjectiveConfig, SolveRequest, SolveResponse
from app.services import schedule_service

router = APIRouter(prefix="/integrations", tags=["integrations"])


class HrSyncRequest(BaseModel):
    source_system: str = "HRMS"
    employees: list[EmployeeCreate]


class HrSyncResponse(BaseModel):
    source_system: str
    synced_count: int
    organization_id: str


class AttendanceWebhookRequest(BaseModel):
    employee_id: str
    event_type: str  # UNPLANNED_ABSENCE | LATE_ARRIVAL | CHECK_IN
    scenario_id: str | None = None
    auto_recover: bool = False


class AttendanceWebhookResponse(BaseModel):
    accepted: bool
    employee_id: str
    event_type: str
    recovery_run: SolveResponse | None = None


class PayrollLineItem(BaseModel):
    employee_id: str
    total_hours: float
    regular_hours: float
    overtime_hours: float
    estimated_labor_cost: float | None = None


class PayrollExportResponse(BaseModel):
    run_id: str
    scenario_id: str
    lifecycle_status: str
    total_labor_cost: float | None = None
    items: list[PayrollLineItem]


@router.post("/hr/sync-employees", response_model=HrSyncResponse)
async def sync_hr_employees(
    req: HrSyncRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(UserRole.PLANT_PLANNER.value, UserRole.OPERATIONS_MANAGER.value)
    ),
):
    org_id = current_user["organization_id"]
    plant_id = current_user["plant_id"]
    for emp in req.employees:
        await repository.save_employee(
            session, emp, organization_id=org_id, plant_id=plant_id
        )
    return HrSyncResponse(
        source_system=req.source_system,
        synced_count=len(req.employees),
        organization_id=org_id,
    )


@router.post("/attendance/webhook", response_model=AttendanceWebhookResponse)
async def attendance_webhook(
    req: AttendanceWebhookRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(
            UserRole.SHIFT_SUPERVISOR.value,
            UserRole.PLANT_PLANNER.value,
            UserRole.OPERATIONS_MANAGER.value,
        )
    ),
):
    recovery_run: SolveResponse | None = None
    if req.event_type == "UNPLANNED_ABSENCE" and req.auto_recover and req.scenario_id:
        recovery_run = await schedule_service.solve_schedule(
            session,
            SolveRequest(
                scenario_id=req.scenario_id,
                algorithm=Algorithm.MILP,
                objective=ObjectiveConfig(recovery_mode=True),
                absent_employee_ids=[req.employee_id],
            ),
            organization_id=current_user["organization_id"],
            plant_id=current_user["plant_id"],
        )

    return AttendanceWebhookResponse(
        accepted=True,
        employee_id=req.employee_id,
        event_type=req.event_type,
        recovery_run=recovery_run,
    )


@router.get("/payroll/export/{run_id}", response_model=PayrollExportResponse)
async def export_payroll_summary(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    org_id = current_user["organization_id"]
    run = await schedule_service.get_run(session, run_id, organization_id=org_id)
    if run.status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR, SolverStatus.NOT_SOLVED):
        raise HTTPException(
            status_code=409,
            detail="Cannot export payroll for an infeasible or unsolved schedule run.",
        )

    lc = await session.get(ScheduleLifecycleORM, run_id)
    lc_status = lc.lifecycle_status if lc and lc.organization_id == org_id else ScheduleLifecycleStatus.DRAFT.value
    if lc_status not in (
        ScheduleLifecycleStatus.APPROVED.value,
        ScheduleLifecycleStatus.PUBLISHED.value,
    ):
        raise HTTPException(
            status_code=409,
            detail="Schedule run must be APPROVED or PUBLISHED before payroll export.",
        )

    scenario = await repository.get_scenario(session, run.scenario_id, organization_id=org_id)
    emp_map = {e.id: e for e in scenario.employees} if scenario else {}

    items: list[PayrollLineItem] = []
    for emp_id, total_h in sorted(run.metrics.employee_hours.items()):
        emp = emp_map.get(emp_id)
        reg_cap = (
            emp.regular_hours_limit
            if emp and emp.regular_hours_limit is not None
            else (emp.max_hours if emp else 40.0)
        )
        reg_h = min(total_h, reg_cap)
        ot_h = max(0.0, total_h - reg_cap)
        est_cost: float | None = None
        if emp and emp.base_hourly_rate > 0:
            ot_rate = emp.base_hourly_rate + (
                emp.overtime_hourly_premium if emp.overtime_hourly_premium > 0 else emp.base_hourly_rate * 0.5
            )
            est_cost = round(reg_h * emp.base_hourly_rate + ot_h * ot_rate, 2)
        items.append(
            PayrollLineItem(
                employee_id=emp_id,
                total_hours=round(total_h, 2),
                regular_hours=round(reg_h, 2),
                overtime_hours=round(ot_h, 2),
                estimated_labor_cost=est_cost,
            )
        )

    return PayrollExportResponse(
        run_id=run.run_id,
        scenario_id=run.scenario_id,
        lifecycle_status=lc_status,
        total_labor_cost=run.metrics.total_labor_cost,
        items=items,
    )
