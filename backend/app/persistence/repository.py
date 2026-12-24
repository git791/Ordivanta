import json
from datetime import datetime, timezone
from sqlalchemy import String, Float, DateTime, Text, Integer, Boolean, select
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession
from .database import Base
from app.domain.models import Scenario, Employee, ProductionUnit, Shift, Demand
from app.schemas.scenario import ScenarioSummary
from app.schemas.schedule import SolveResponse, RunSummary
from app.schemas.employee import EmployeeCreate, EmployeeResponse
from app.schemas.scenario import UnitCreate, UnitResponse, ShiftCreate, ShiftResponse


DEFAULT_ORG_ID = "org_default"
DEFAULT_PLANT_ID = "plant_mfg_01"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserORM(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False, default="plant_planner")
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ScenarioORM(Base):
    __tablename__ = "scenarios"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    input_json: Mapped[str] = mapped_column(Text, nullable=False)


class ScheduleRunORM(Base):
    __tablename__ = "schedule_runs"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    scenario_id: Mapped[str] = mapped_column(String, nullable=False)
    algorithm: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    runtime_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    coverage_rate: Mapped[float] = mapped_column(Float, default=0.0)
    hard_constraint_violations: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)


class EmployeeORM(Base):
    __tablename__ = "employees"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    name: Mapped[str] = mapped_column(String, nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]")
    available_shifts_json: Mapped[str] = mapped_column(Text, default="[]")
    max_hours: Mapped[float] = mapped_column(Float, nullable=False)
    base_hourly_rate: Mapped[float] = mapped_column(Float, default=0.0)
    overtime_hourly_premium: Mapped[float] = mapped_column(Float, default=0.0)


class UnitORM(Base):
    __tablename__ = "units"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    name: Mapped[str] = mapped_column(String, nullable=False)
    required_skills_json: Mapped[str] = mapped_column(Text, default="[]")


class ShiftORM(Base):
    __tablename__ = "shifts"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    name: Mapped[str] = mapped_column(String, nullable=False)
    start_time: Mapped[str] = mapped_column(String, nullable=False)
    end_time: Mapped[str] = mapped_column(String, nullable=False)
    duration_hours: Mapped[float] = mapped_column(Float, nullable=False)


class PlantPolicyORM(Base):
    __tablename__ = "plant_policies"
    policy_id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    plant_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_PLANT_ID)
    name: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    policy_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ScheduleLifecycleORM(Base):
    __tablename__ = "schedule_lifecycles"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    scenario_id: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    lifecycle_status: Mapped[str] = mapped_column(String, nullable=False, default="DRAFT")
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    published_by: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ScheduleAuditLogORM(Base):
    __tablename__ = "schedule_audit_logs"
    entry_id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(String, nullable=False, default=DEFAULT_ORG_ID, index=True)
    run_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    from_status: Mapped[str] = mapped_column(String, nullable=False)
    to_status: Mapped[str] = mapped_column(String, nullable=False)
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    actor_role: Mapped[str] = mapped_column(String, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


def scenario_to_json(s: Scenario) -> str:
    d = {
        "id": s.id,
        "name": s.name,
        "employees": [
            {
                "id": e.id,
                "name": e.name,
                "skills": e.skills,
                "available_shifts": e.available_shifts,
                "max_hours": e.max_hours,
                "is_absent": e.is_absent,
                "overtime_opt_in": e.overtime_opt_in,
                "regular_hours_limit": e.regular_hours_limit,
                "max_overtime_hours": e.max_overtime_hours,
                "base_hourly_rate": e.base_hourly_rate,
                "overtime_hourly_premium": e.overtime_hourly_premium,
            }
            for e in s.employees
        ],
        "units": [
            {
                "id": u.id,
                "name": u.name,
                "required_skills": u.required_skills,
            }
            for u in s.units
        ],
        "shifts": [
            {
                "id": sh.id,
                "name": sh.name,
                "start_time": sh.start_time,
                "end_time": sh.end_time,
                "duration_hours": sh.duration_hours,
            }
            for sh in s.shifts
        ],
        "demands": [
            {
                "unit_id": dm.unit_id,
                "shift_id": dm.shift_id,
                "required_headcount": dm.required_headcount,
                "is_critical": dm.is_critical,
            }
            for dm in s.demands
        ],
        "created_at": s.created_at.isoformat() if s.created_at else _utcnow().isoformat(),
    }
    return json.dumps(d)


def json_to_scenario(json_str: str) -> Scenario:
    d = json.loads(json_str)
    created_at = _utcnow()
    if "created_at" in d and d["created_at"]:
        try:
            created_at = datetime.fromisoformat(d["created_at"])
        except ValueError:
            pass

    return Scenario(
        id=d["id"],
        name=d["name"],
        employees=[
            Employee(
                id=e["id"],
                name=e["name"],
                skills=e.get("skills", []),
                available_shifts=e.get("available_shifts", []),
                max_hours=float(e["max_hours"]),
                is_absent=bool(e.get("is_absent", False)),
                overtime_opt_in=bool(e.get("overtime_opt_in", False)),
                regular_hours_limit=e.get("regular_hours_limit"),
                max_overtime_hours=float(e.get("max_overtime_hours", 0.0)),
                base_hourly_rate=float(e.get("base_hourly_rate", 0.0)),
                overtime_hourly_premium=float(e.get("overtime_hourly_premium", 0.0)),
            )
            for e in d.get("employees", [])
        ],
        units=[
            ProductionUnit(
                id=u["id"],
                name=u["name"],
                required_skills=u.get("required_skills", []),
            )
            for u in d.get("units", [])
        ],
        shifts=[
            Shift(
                id=sh["id"],
                name=sh["name"],
                start_time=sh["start_time"],
                end_time=sh["end_time"],
                duration_hours=float(sh["duration_hours"]),
            )
            for sh in d.get("shifts", [])
        ],
        demands=[
            Demand(
                unit_id=dm["unit_id"],
                shift_id=dm["shift_id"],
                required_headcount=int(dm["required_headcount"]),
                is_critical=bool(dm.get("is_critical", False)),
            )
            for dm in d.get("demands", [])
        ],
        created_at=created_at,
    )


# Scenario CRUD (tenant-scoped)
async def save_scenario(
    session: AsyncSession,
    scenario: Scenario,
    organization_id: str = DEFAULT_ORG_ID,
    plant_id: str = DEFAULT_PLANT_ID,
) -> str:
    input_json = scenario_to_json(scenario)
    obj = await session.get(ScenarioORM, scenario.id)
    if obj:
        if obj.organization_id != organization_id:
            raise PermissionError("Scenario belongs to a different organization.")
        obj.name = scenario.name
        obj.input_json = input_json
    else:
        obj = ScenarioORM(
            id=scenario.id,
            organization_id=organization_id,
            plant_id=plant_id,
            name=scenario.name,
            created_at=scenario.created_at.replace(tzinfo=None) if scenario.created_at else _utcnow(),
            input_json=input_json,
        )
        session.add(obj)
    await session.commit()
    return scenario.id


async def get_scenario(
    session: AsyncSession,
    id: str,
    organization_id: str | None = None,
) -> Scenario | None:
    obj = await session.get(ScenarioORM, id)
    if not obj:
        return None
    if organization_id and obj.organization_id != organization_id:
        return None
    return json_to_scenario(obj.input_json)


async def delete_scenario(
    session: AsyncSession,
    id: str,
    organization_id: str | None = None,
) -> bool:
    obj = await session.get(ScenarioORM, id)
    if not obj:
        return False
    if organization_id and obj.organization_id != organization_id:
        return False
    await session.delete(obj)
    await session.commit()
    return True


async def list_scenarios(
    session: AsyncSession,
    organization_id: str | None = None,
) -> list[ScenarioSummary]:
    stmt = select(ScenarioORM)
    if organization_id:
        stmt = stmt.where(ScenarioORM.organization_id == organization_id)
    stmt = stmt.order_by(ScenarioORM.created_at.desc())
    res = await session.execute(stmt)
    records = res.scalars().all()
    summaries = []
    for r in records:
        try:
            d = json.loads(r.input_json)
            summaries.append(
                ScenarioSummary(
                    id=r.id,
                    name=r.name,
                    employee_count=len(d.get("employees", [])),
                    unit_count=len(d.get("units", [])),
                    shift_count=len(d.get("shifts", [])),
                    demand_count=len(d.get("demands", [])),
                    created_at=r.created_at,
                )
            )
        except Exception:
            summaries.append(
                ScenarioSummary(
                    id=r.id,
                    name=r.name,
                    employee_count=0,
                    unit_count=0,
                    shift_count=0,
                    demand_count=0,
                    created_at=r.created_at,
                )
            )
    return summaries


# Schedule Run CRUD (tenant-scoped)
async def save_run(
    session: AsyncSession,
    run_data: SolveResponse,
    organization_id: str = DEFAULT_ORG_ID,
    plant_id: str = DEFAULT_PLANT_ID,
) -> str:
    result_json = run_data.model_dump_json()
    obj = await session.get(ScheduleRunORM, run_data.run_id)
    if obj:
        obj.result_json = result_json
        obj.status = run_data.status.value
        obj.runtime_seconds = run_data.runtime_seconds
        obj.objective_value = run_data.objective_value
        obj.coverage_rate = run_data.metrics.coverage_rate
        obj.hard_constraint_violations = run_data.metrics.hard_constraint_violations
    else:
        obj = ScheduleRunORM(
            run_id=run_data.run_id,
            organization_id=organization_id,
            plant_id=plant_id,
            scenario_id=run_data.scenario_id,
            algorithm=run_data.algorithm.value,
            status=run_data.status.value,
            runtime_seconds=run_data.runtime_seconds,
            objective_value=run_data.objective_value,
            coverage_rate=run_data.metrics.coverage_rate,
            hard_constraint_violations=run_data.metrics.hard_constraint_violations,
            created_at=run_data.created_at.replace(tzinfo=None) if run_data.created_at else _utcnow(),
            result_json=result_json,
        )
        session.add(obj)
    await session.commit()
    return run_data.run_id


async def get_run(
    session: AsyncSession,
    run_id: str,
    organization_id: str | None = None,
) -> SolveResponse | None:
    obj = await session.get(ScheduleRunORM, run_id)
    if not obj:
        return None
    if organization_id and obj.organization_id != organization_id:
        return None
    return SolveResponse.model_validate_json(obj.result_json)


async def list_runs(
    session: AsyncSession,
    scenario_id: str | None = None,
    organization_id: str | None = None,
) -> list[RunSummary]:
    stmt = select(ScheduleRunORM)
    if organization_id:
        stmt = stmt.where(ScheduleRunORM.organization_id == organization_id)
    if scenario_id:
        stmt = stmt.where(ScheduleRunORM.scenario_id == scenario_id)
    stmt = stmt.order_by(ScheduleRunORM.created_at.desc())
    res = await session.execute(stmt)
    records = res.scalars().all()
    return [
        RunSummary(
            run_id=r.run_id,
            scenario_id=r.scenario_id,
            algorithm=r.algorithm,
            status=r.status,
            runtime_seconds=r.runtime_seconds,
            coverage_rate=r.coverage_rate,
            hard_constraint_violations=r.hard_constraint_violations,
            created_at=r.created_at,
        )
        for r in records
    ]


# Standalone Workforce CRUD (tenant-scoped)
async def save_employee(
    session: AsyncSession,
    emp: EmployeeCreate,
    organization_id: str = DEFAULT_ORG_ID,
    plant_id: str = DEFAULT_PLANT_ID,
) -> EmployeeResponse:
    obj = await session.get(EmployeeORM, emp.id)
    if obj:
        obj.name = emp.name
        obj.skills_json = json.dumps(emp.skills)
        obj.available_shifts_json = json.dumps(emp.available_shifts)
        obj.max_hours = emp.max_hours
        obj.base_hourly_rate = emp.base_hourly_rate
        obj.overtime_hourly_premium = emp.overtime_hourly_premium
    else:
        obj = EmployeeORM(
            id=emp.id,
            organization_id=organization_id,
            plant_id=plant_id,
            name=emp.name,
            skills_json=json.dumps(emp.skills),
            available_shifts_json=json.dumps(emp.available_shifts),
            max_hours=emp.max_hours,
            base_hourly_rate=emp.base_hourly_rate,
            overtime_hourly_premium=emp.overtime_hourly_premium,
        )
        session.add(obj)
    await session.commit()
    return EmployeeResponse(
        id=obj.id,
        name=obj.name,
        skills=json.loads(obj.skills_json),
        available_shifts=json.loads(obj.available_shifts_json),
        max_hours=obj.max_hours,
        base_hourly_rate=obj.base_hourly_rate,
        overtime_hourly_premium=obj.overtime_hourly_premium,
    )


async def list_employees(
    session: AsyncSession,
    organization_id: str | None = None,
) -> list[EmployeeResponse]:
    employees_by_id: dict[str, EmployeeResponse] = {}

    stmt = select(EmployeeORM)
    if organization_id:
        stmt = stmt.where(EmployeeORM.organization_id == organization_id)
    res = await session.execute(stmt)
    for obj in res.scalars().all():
        employees_by_id[obj.id] = EmployeeResponse(
            id=obj.id,
            name=obj.name,
            skills=json.loads(obj.skills_json),
            available_shifts=json.loads(obj.available_shifts_json),
            max_hours=obj.max_hours,
            base_hourly_rate=obj.base_hourly_rate,
            overtime_hourly_premium=obj.overtime_hourly_premium,
        )

    stmt_scn = select(ScenarioORM)
    if organization_id:
        stmt_scn = stmt_scn.where(ScenarioORM.organization_id == organization_id)
    res_scenarios = await session.execute(stmt_scn)
    for scn in res_scenarios.scalars().all():
        try:
            d = json.loads(scn.input_json)
            for e in d.get("employees", []):
                if e["id"] not in employees_by_id:
                    employees_by_id[e["id"]] = EmployeeResponse(
                        id=e["id"],
                        name=e["name"],
                        skills=e.get("skills", []),
                        available_shifts=e.get("available_shifts", []),
                        max_hours=float(e["max_hours"]),
                        base_hourly_rate=float(e.get("base_hourly_rate", 0.0)),
                        overtime_hourly_premium=float(e.get("overtime_hourly_premium", 0.0)),
                    )
        except Exception:
            continue

    return list(employees_by_id.values())


async def save_unit(
    session: AsyncSession,
    unit: UnitCreate,
    organization_id: str = DEFAULT_ORG_ID,
    plant_id: str = DEFAULT_PLANT_ID,
) -> UnitResponse:
    obj = await session.get(UnitORM, unit.id)
    if obj:
        obj.name = unit.name
        obj.required_skills_json = json.dumps(unit.required_skills)
    else:
        obj = UnitORM(
            id=unit.id,
            organization_id=organization_id,
            plant_id=plant_id,
            name=unit.name,
            required_skills_json=json.dumps(unit.required_skills),
        )
        session.add(obj)
    await session.commit()
    return UnitResponse(
        id=obj.id,
        name=obj.name,
        required_skills=json.loads(obj.required_skills_json),
    )


async def list_units(
    session: AsyncSession,
    organization_id: str | None = None,
) -> list[UnitResponse]:
    units_by_id: dict[str, UnitResponse] = {}

    stmt = select(UnitORM)
    if organization_id:
        stmt = stmt.where(UnitORM.organization_id == organization_id)
    res = await session.execute(stmt)
    for obj in res.scalars().all():
        units_by_id[obj.id] = UnitResponse(
            id=obj.id,
            name=obj.name,
            required_skills=json.loads(obj.required_skills_json),
        )

    stmt_scn = select(ScenarioORM)
    if organization_id:
        stmt_scn = stmt_scn.where(ScenarioORM.organization_id == organization_id)
    res_scenarios = await session.execute(stmt_scn)
    for scn in res_scenarios.scalars().all():
        try:
            d = json.loads(scn.input_json)
            for u in d.get("units", []):
                if u["id"] not in units_by_id:
                    units_by_id[u["id"]] = UnitResponse(
                        id=u["id"],
                        name=u["name"],
                        required_skills=u.get("required_skills", []),
                    )
        except Exception:
            continue

    return list(units_by_id.values())


async def save_shift(
    session: AsyncSession,
    shift: ShiftCreate,
    organization_id: str = DEFAULT_ORG_ID,
    plant_id: str = DEFAULT_PLANT_ID,
) -> ShiftResponse:
    obj = await session.get(ShiftORM, shift.id)
    if obj:
        obj.name = shift.name
        obj.start_time = shift.start_time
        obj.end_time = shift.end_time
        obj.duration_hours = shift.duration_hours
    else:
        obj = ShiftORM(
            id=shift.id,
            organization_id=organization_id,
            plant_id=plant_id,
            name=shift.name,
            start_time=shift.start_time,
            end_time=shift.end_time,
            duration_hours=shift.duration_hours,
        )
        session.add(obj)
    await session.commit()
    return ShiftResponse(
        id=obj.id,
        name=obj.name,
        start_time=obj.start_time,
        end_time=obj.end_time,
        duration_hours=obj.duration_hours,
    )


async def list_shifts(
    session: AsyncSession,
    organization_id: str | None = None,
) -> list[ShiftResponse]:
    shifts_by_id: dict[str, ShiftResponse] = {}

    stmt = select(ShiftORM)
    if organization_id:
        stmt = stmt.where(ShiftORM.organization_id == organization_id)
    res = await session.execute(stmt)
    for obj in res.scalars().all():
        shifts_by_id[obj.id] = ShiftResponse(
            id=obj.id,
            name=obj.name,
            start_time=obj.start_time,
            end_time=obj.end_time,
            duration_hours=obj.duration_hours,
        )

    stmt_scn = select(ScenarioORM)
    if organization_id:
        stmt_scn = stmt_scn.where(ScenarioORM.organization_id == organization_id)
    res_scenarios = await session.execute(stmt_scn)
    for scn in res_scenarios.scalars().all():
        try:
            d = json.loads(scn.input_json)
            for s in d.get("shifts", []):
                if s["id"] not in shifts_by_id:
                    shifts_by_id[s["id"]] = ShiftResponse(
                        id=s["id"],
                        name=s["name"],
                        start_time=s["start_time"],
                        end_time=s["end_time"],
                        duration_hours=float(s["duration_hours"]),
                    )
        except Exception:
            continue

    return list(shifts_by_id.values())
