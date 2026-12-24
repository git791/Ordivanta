"""
API Routes for Manufacturing Operations: Persistent Plant Policy, Lifecycle Audit Log, and Replacement Candidates.
"""
import json
import uuid
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import get_current_user, require_roles
from app.persistence.database import get_session
from app.persistence.repository import (
    PlantPolicyORM,
    ScheduleLifecycleORM,
    ScheduleAuditLogORM,
)
from app.domain.plant_policy import (
    PlantPolicy,
    PlantPolicyResponse,
    PlantPolicyUpdateRequest,
)
from app.domain.schedule_lifecycle import (
    ScheduleLifecycleStatus,
    ScheduleLifecycleResponse,
    StatusTransitionRequest,
)
from app.services.scenario_service import get_scenario_domain
from app.services.replacement_service import find_replacement_candidates
from app.domain.enums import QualificationPolicy, UserRole

router = APIRouter(prefix="/manufacturing", tags=["manufacturing"])


@router.get("/policy", response_model=PlantPolicyResponse)
async def get_current_plant_policy(
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    """Retrieve active manufacturing plant policy for the caller's organization."""
    org_id = current_user["organization_id"]
    plant_id = current_user["plant_id"]
    stmt = select(PlantPolicyORM).where(
        PlantPolicyORM.organization_id == org_id,
        PlantPolicyORM.is_active == True,  # noqa: E712
    )
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()

    if not row:
        default_p = PlantPolicy(
            policy_id=f"policy_{org_id}_{plant_id}",
            plant_id=plant_id,
            name="Core Manufacturing Policy",
            version=1,
            is_active=True,
        )
        payload = {
            "working_hours": default_p.working_hours.__dict__,
            "qualification": default_p.qualification.__dict__,
            "labor_cost": default_p.labor_cost.__dict__,
            "lifecycle": default_p.lifecycle.__dict__,
        }
        row = PlantPolicyORM(
            policy_id=default_p.policy_id,
            organization_id=org_id,
            plant_id=plant_id,
            name=default_p.name,
            version=default_p.version,
            is_active=True,
            policy_json=json.dumps(payload),
        )
        session.add(row)
        await session.commit()
    else:
        payload = json.loads(row.policy_json)

    return PlantPolicyResponse(
        policy_id=row.policy_id,
        plant_id=row.plant_id,
        name=row.name,
        version=row.version,
        is_active=row.is_active,
        working_hours=payload["working_hours"],
        qualification=payload["qualification"],
        labor_cost=payload["labor_cost"],
        lifecycle=payload["lifecycle"],
        created_at=row.updated_at,
    )


@router.put("/policy", response_model=PlantPolicyResponse)
async def update_plant_policy(
    req: PlantPolicyUpdateRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(UserRole.OPERATIONS_MANAGER.value, UserRole.PLANT_PLANNER.value)
    ),
):
    """Update configurable labour-law & plant policy rules for the caller's organization."""
    org_id = current_user["organization_id"]
    plant_id = current_user["plant_id"]
    stmt = select(PlantPolicyORM).where(
        PlantPolicyORM.organization_id == org_id,
        PlantPolicyORM.is_active == True,  # noqa: E712
    )
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()

    if not row:
        default_p = PlantPolicy(
            policy_id=f"policy_{org_id}_{plant_id}",
            plant_id=plant_id,
            name="Core Manufacturing Policy",
            version=1,
            is_active=True,
        )
        payload = {
            "working_hours": default_p.working_hours.__dict__,
            "qualification": default_p.qualification.__dict__,
            "labor_cost": default_p.labor_cost.__dict__,
            "lifecycle": default_p.lifecycle.__dict__,
        }
        row = PlantPolicyORM(
            policy_id=default_p.policy_id,
            organization_id=org_id,
            plant_id=plant_id,
            name=req.name or default_p.name,
            version=1,
            is_active=True,
            policy_json=json.dumps(payload),
        )
        session.add(row)
    else:
        payload = json.loads(row.policy_json)
        if req.name:
            row.name = req.name
        row.version += 1

    if req.working_hours is not None:
        payload["working_hours"] = req.working_hours.model_dump()
    if req.qualification is not None:
        payload["qualification"] = req.qualification.model_dump(mode="json")
    if req.labor_cost is not None:
        payload["labor_cost"] = req.labor_cost.model_dump()
    if req.lifecycle is not None:
        payload["lifecycle"] = req.lifecycle.model_dump()

    row.policy_json = json.dumps(payload)
    await session.commit()
    await session.refresh(row)

    return PlantPolicyResponse(
        policy_id=row.policy_id,
        plant_id=row.plant_id,
        name=row.name,
        version=row.version,
        is_active=row.is_active,
        working_hours=payload["working_hours"],
        qualification=payload["qualification"],
        labor_cost=payload["labor_cost"],
        lifecycle=payload["lifecycle"],
        created_at=row.updated_at,
    )


async def _load_lifecycle_and_audit(
    session: AsyncSession, run_id: str, org_id: str
) -> tuple[ScheduleLifecycleORM, list[dict]]:
    lc = await session.get(ScheduleLifecycleORM, run_id)
    if lc and lc.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Schedule run not found.")
    if not lc:
        lc = ScheduleLifecycleORM(
            run_id=run_id,
            organization_id=org_id,
            scenario_id="scenario_sample",
            version=1,
            lifecycle_status=ScheduleLifecycleStatus.DRAFT.value,
        )
        session.add(lc)
        await session.commit()

    stmt = (
        select(ScheduleAuditLogORM)
        .where(
            ScheduleAuditLogORM.run_id == run_id,
            ScheduleAuditLogORM.organization_id == org_id,
        )
        .order_by(ScheduleAuditLogORM.timestamp.asc())
    )
    res = await session.execute(stmt)
    history = [
        {
            "entry_id": e.entry_id,
            "run_id": e.run_id,
            "from_status": e.from_status,
            "to_status": e.to_status,
            "actor_id": e.actor_id,
            "actor_role": e.actor_role,
            "notes": e.notes,
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
        }
        for e in res.scalars().all()
    ]
    return lc, history


@router.get("/schedules/{run_id}/lifecycle", response_model=ScheduleLifecycleResponse)
async def get_schedule_lifecycle(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    """Retrieve persisted lifecycle status and audit history for a schedule run."""
    lc, history = await _load_lifecycle_and_audit(
        session, run_id, current_user["organization_id"]
    )
    status_enum = ScheduleLifecycleStatus(lc.lifecycle_status)
    return ScheduleLifecycleResponse(
        run_id=lc.run_id,
        version=lc.version,
        lifecycle_status=status_enum,
        approved_by=lc.approved_by,
        published_by=lc.published_by,
        can_publish=(status_enum == ScheduleLifecycleStatus.APPROVED),
        audit_history=history,
    )


@router.post("/schedules/{run_id}/transition", response_model=ScheduleLifecycleResponse)
async def transition_schedule_status(
    run_id: str,
    req: StatusTransitionRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(
            UserRole.PLANT_PLANNER.value,
            UserRole.OPERATIONS_MANAGER.value,
            UserRole.SHIFT_SUPERVISOR.value,
        )
    ),
):
    """Transition schedule lifecycle state with persistent database audit logging and RBAC."""
    org_id = current_user["organization_id"]
    target = req.to_status

    if target in (ScheduleLifecycleStatus.APPROVED, ScheduleLifecycleStatus.PUBLISHED):
        if current_user["role"] not in (
            UserRole.OPERATIONS_MANAGER.value,
            UserRole.PLANT_PLANNER.value,
        ):
            raise HTTPException(
                status_code=403,
                detail="Only Operations Managers or Plant Planners can approve or publish schedules.",
            )

    lc, _ = await _load_lifecycle_and_audit(session, run_id, org_id)
    current_status = ScheduleLifecycleStatus(lc.lifecycle_status)

    if target == ScheduleLifecycleStatus.PUBLISHED and current_status != ScheduleLifecycleStatus.APPROVED:
        raise HTTPException(
            status_code=400,
            detail="Schedule must be APPROVED by Operations Manager before it can be PUBLISHED to the shop floor.",
        )

    audit_entry = ScheduleAuditLogORM(
        entry_id=f"audit_{uuid.uuid4().hex[:10]}",
        organization_id=org_id,
        run_id=run_id,
        from_status=current_status.value,
        to_status=target.value,
        actor_id=current_user["username"],
        actor_role=current_user["role"],
        notes=req.notes,
    )
    session.add(audit_entry)

    lc.lifecycle_status = target.value
    if target == ScheduleLifecycleStatus.APPROVED:
        lc.approved_by = current_user["username"]
    elif target == ScheduleLifecycleStatus.PUBLISHED:
        lc.published_by = current_user["username"]

    await session.commit()

    _, updated_history = await _load_lifecycle_and_audit(session, run_id, org_id)
    return ScheduleLifecycleResponse(
        run_id=lc.run_id,
        version=lc.version,
        lifecycle_status=target,
        approved_by=lc.approved_by,
        published_by=lc.published_by,
        can_publish=(target == ScheduleLifecycleStatus.APPROVED),
        audit_history=updated_history,
    )


@router.get("/shortages/replacements")
async def get_shortage_replacement_candidates(
    scenario_id: str,
    unit_id: str,
    shift_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    """Retrieve ranked replacement candidates for an understaffed shift position."""
    scenario = await get_scenario_domain(
        session, scenario_id, organization_id=current_user["organization_id"]
    )
    candidates = find_replacement_candidates(
        scenario=scenario,
        target_unit_id=unit_id,
        target_shift_id=shift_id,
        currently_assigned_hours={},
        assigned_shifts_by_emp={},
        qualification_policy=QualificationPolicy.LEVEL_AND_CERTIFICATION,
        min_rest_hours=11.0,
    )
    return [c.__dict__ for c in candidates]
