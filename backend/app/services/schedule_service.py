import copy
import uuid
import io
import csv
import asyncio
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from app.domain.enums import Algorithm, SolverStatus
from app.schemas.schedule import (
    SolveRequest,
    SolveResponse,
    RunSummary,
    AssignmentResponse,
    ViolationResponse,
    MetricsResponse,
)
from app.validation.input_validator import validate_scenario
from app.validation.schedule_validator import validate_assignments
from app.validation.shortage_explainer import explain_unfilled_positions
from app.optimization.milp_scheduler import MILPScheduler
from app.optimization.recovery_milp_scheduler import RecoveryMILPScheduler
from app.optimization.greedy_scheduler import GreedyScheduler
from app.optimization.alns_scheduler import ALNSScheduler
from app.metrics.schedule_metrics import compute_metrics
from app.services.scenario_service import get_scenario_domain, ValidationFailedError
from app.persistence import repository


class RunNotFoundError(Exception):
    pass


class ExportNotPermittedError(Exception):
    pass


async def solve_schedule(
    session: AsyncSession,
    request: SolveRequest,
    organization_id: str = repository.DEFAULT_ORG_ID,
    plant_id: str = repository.DEFAULT_PLANT_ID,
) -> SolveResponse:
    # 1. Load scenario (tenant-scoped)
    base_scenario = await get_scenario_domain(
        session, request.scenario_id, organization_id=organization_id
    )
    scenario = copy.deepcopy(base_scenario)

    # Apply optional runtime disruption / policy overrides without mutating stored base scenario
    if request.absent_employee_ids:
        absent_set = set(request.absent_employee_ids)
        for emp in scenario.employees:
            if emp.id in absent_set:
                emp.is_absent = True

    if request.absenteeism_rate is not None and request.absenteeism_rate > 0.0:
        target_absent = min(
            len(scenario.employees),
            round(len(scenario.employees) * request.absenteeism_rate),
        )
        already_absent = sum(1 for emp in scenario.employees if emp.is_absent)
        for emp in scenario.employees:
            if already_absent >= target_absent:
                break
            if not emp.is_absent:
                emp.is_absent = True
                already_absent += 1

    if request.demand_multiplier is not None and request.demand_multiplier != 1.0:
        for d in scenario.demands:
            d.required_headcount = max(1, round(d.required_headcount * request.demand_multiplier))

    if request.overtime_enabled is False:
        for emp in scenario.employees:
            emp.overtime_opt_in = False
            emp.max_overtime_hours = 0.0

    # 2. Input validation
    val_result = validate_scenario(scenario)
    if not val_result.is_valid:
        raise ValidationFailedError(
            f"Scenario '{scenario.id}' failed input validation",
            errors=val_result.errors,
        )

    # 3. Choose scheduler
    if request.algorithm == Algorithm.MILP:
        if request.objective.recovery_mode:
            scheduler = RecoveryMILPScheduler()
        else:
            scheduler = MILPScheduler()
    elif request.algorithm == Algorithm.GREEDY:
        scheduler = GreedyScheduler()
    elif request.algorithm == Algorithm.ALNS:
        scheduler = ALNSScheduler()
    else:
        raise ValueError(f"Unsupported algorithm: {request.algorithm}")

    # 4. Execute optimization
    outcome = await asyncio.to_thread(
        scheduler.solve,
        scenario,
        request.objective,
        time_limit=request.time_limit_seconds,
    )

    # 5. Independent schedule validation
    schedule_val = validate_assignments(
        outcome.assignments,
        scenario,
        min_rest_hours=request.objective.min_rest_hours,
        qualification_policy=request.objective.qualification_policy,
    )

    # 6. Compute metrics
    metrics = compute_metrics(
        assignments=outcome.assignments,
        scenario=scenario,
        runtime_seconds=outcome.runtime_seconds,
        objective_value=outcome.objective_value,
        violation_count=len(schedule_val.errors),
    )

    # 7. Build violations list
    violations: list[ViolationResponse] = []
    for issue in schedule_val.errors + schedule_val.warnings:
        violations.append(
            ViolationResponse(
                code=issue.code,
                message=issue.message,
                severity=issue.severity,
                employee_id=issue.employee_id,
                unit_id=issue.unit_id,
                shift_id=issue.shift_id,
            )
        )

    # Collect warnings
    warnings: list[str] = [w.message for w in val_result.warnings]
    warnings.extend([w.message for w in schedule_val.warnings])
    if outcome.message:
        warnings.append(outcome.message)

    # 8. Build SolveResponse DTO
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    assignment_responses = [
        AssignmentResponse(
            employee_id=a.employee_id,
            unit_id=a.unit_id,
            shift_id=a.shift_id,
            hours=a.hours,
        )
        for a in outcome.assignments
    ]

    explanations: list[str] = []
    if metrics.unfilled_positions > 0 or outcome.status == SolverStatus.INFEASIBLE:
        explanations = explain_unfilled_positions(
            scenario=scenario,
            assignments=outcome.assignments,
            status=outcome.status,
            min_rest_hours=request.objective.min_rest_hours,
            qualification_policy=request.objective.qualification_policy,
        )

    response = SolveResponse(
        run_id=run_id,
        scenario_id=scenario.id,
        algorithm=request.algorithm,
        status=outcome.status,
        runtime_seconds=round(outcome.runtime_seconds, 4),
        objective_value=outcome.objective_value,
        assignments=assignment_responses,
        metrics=metrics,
        violations=violations,
        warnings=warnings,
        explanations=explanations,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )

    # 9. Persist run
    await repository.save_run(
        session, response, organization_id=organization_id, plant_id=plant_id
    )
    return response


async def get_run(
    session: AsyncSession,
    run_id: str,
    organization_id: str | None = None,
) -> SolveResponse:
    run = await repository.get_run(session, run_id, organization_id=organization_id)
    if not run:
        raise RunNotFoundError(f"Schedule run '{run_id}' not found")
    return run


async def list_runs(
    session: AsyncSession,
    scenario_id: str | None = None,
    organization_id: str | None = None,
) -> list[RunSummary]:
    return await repository.list_runs(
        session, scenario_id=scenario_id, organization_id=organization_id
    )


async def get_run_metrics(
    session: AsyncSession,
    run_id: str,
    organization_id: str | None = None,
) -> MetricsResponse:
    run = await get_run(session, run_id, organization_id=organization_id)
    return run.metrics


async def export_schedule_csv(
    session: AsyncSession,
    run_id: str,
    organization_id: str | None = None,
) -> str:
    run = await get_run(session, run_id, organization_id=organization_id)
    if run.status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
        raise ExportNotPermittedError(
            f"Cannot export schedule with status {run.status.value}"
        )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "run_id",
        "scenario_id",
        "algorithm",
        "status",
        "employee_id",
        "unit_id",
        "shift_id",
        "hours",
    ])

    for a in run.assignments:
        writer.writerow([
            run.run_id,
            run.scenario_id,
            run.algorithm.value,
            run.status.value,
            a.employee_id,
            a.unit_id,
            a.shift_id,
            a.hours,
        ])

    return output.getvalue()
