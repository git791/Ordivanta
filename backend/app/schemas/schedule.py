from pydantic import BaseModel
from datetime import datetime
from app.domain.enums import SolverStatus, Algorithm, ObjectivePrimary, QualificationPolicy


class ObjectiveConfig(BaseModel):
    primary: ObjectivePrimary = ObjectivePrimary.FEASIBILITY
    include_assignment_cost: bool = False
    fairness_weight: float = 0.0
    two_stage: bool = True
    two_stage_tolerance: float = 0.0
    proportional_fairness: bool = False
    min_rest_hours: float = 11.0

    # --- Phase 3: Qualification policy ---
    # Controls how employee skills are matched against unit requirements.
    # ANY (default) preserves original disjunctive behaviour.
    qualification_policy: QualificationPolicy = QualificationPolicy.ANY

    # --- Phase 5: Recovery mode ---
    # When True, use the recovery MILP with explicit shortage variables.
    # When False (default), use the original hard-coverage MILP.
    recovery_mode: bool = False


class SolveRequest(BaseModel):
    scenario_id: str
    algorithm: Algorithm = Algorithm.MILP
    objective: ObjectiveConfig = ObjectiveConfig()
    time_limit_seconds: int = 60
    absent_employee_ids: list[str] | None = None
    absenteeism_rate: float | None = None
    demand_multiplier: float | None = None
    overtime_enabled: bool | None = None


class AssignmentResponse(BaseModel):
    employee_id: str
    unit_id: str
    shift_id: str
    hours: float


class ViolationResponse(BaseModel):
    code: str
    message: str
    severity: str
    employee_id: str | None = None
    unit_id: str | None = None
    shift_id: str | None = None


class MetricsResponse(BaseModel):
    coverage_rate: float
    unfilled_positions: int
    hard_constraint_violations: int
    employee_hours: dict[str, float]
    workload_spread: float | None
    runtime_seconds: float
    objective_value: float | None
    total_required_positions: int
    total_filled_positions: int
    total_labor_cost: float | None = None


class SolveResponse(BaseModel):
    run_id: str
    scenario_id: str
    algorithm: Algorithm
    status: SolverStatus
    runtime_seconds: float
    objective_value: float | None
    assignments: list[AssignmentResponse]
    metrics: MetricsResponse
    violations: list[ViolationResponse]
    warnings: list[str] = []
    explanations: list[str] = []
    created_at: datetime


class RunSummary(BaseModel):
    run_id: str
    scenario_id: str
    algorithm: Algorithm
    status: SolverStatus
    runtime_seconds: float
    coverage_rate: float
    hard_constraint_violations: int
    created_at: datetime
