"""
Plain-language shortage & infeasibility diagnostics for plant planners.
Explains *why* a workstation shift could not be staffed using original input data.
"""
from app.domain.models import Assignment, Scenario
from app.domain.enums import QualificationPolicy, SolverStatus
from app.domain.qualification import is_qualified
from app.domain.temporal import shifts_conflict


def explain_unfilled_positions(
    scenario: Scenario,
    assignments: list[Assignment],
    status: SolverStatus,
    min_rest_hours: float = 11.0,
    qualification_policy: QualificationPolicy = QualificationPolicy.ANY,
) -> list[str]:
    """
    Generate plain-language explanations for any unfilled demand positions or
    infeasible runs so planners understand the exact bottleneck without reading math.
    """
    explanations: list[str] = []
    unit_map = {u.id: u for u in scenario.units}
    shift_map = {s.id: s for s in scenario.shifts}

    # Precompute assigned shifts & hours per employee from extracted assignments
    filled_per_cell: dict[tuple[str, str], int] = {}
    emp_hours: dict[str, float] = {}
    emp_shifts: dict[str, set[str]] = {}

    for a in assignments:
        key = (a.unit_id, a.shift_id)
        filled_per_cell[key] = filled_per_cell.get(key, 0) + 1
        emp_hours[a.employee_id] = emp_hours.get(a.employee_id, 0.0) + a.hours
        emp_shifts.setdefault(a.employee_id, set()).add(a.shift_id)

    for d in scenario.demands:
        filled = filled_per_cell.get((d.unit_id, d.shift_id), 0)
        shortage = max(0, d.required_headcount - filled)
        if shortage == 0:
            continue

        unit = unit_map.get(d.unit_id)
        shift = shift_map.get(d.shift_id)
        unit_label = unit.name if unit else d.unit_id
        shift_label = shift.name if shift else d.shift_id
        shift_dur = shift.duration_hours if shift else 0.0

        if not unit or not shift:
            continue

        qualified_emps = [e for e in scenario.employees if is_qualified(e, unit, qualification_policy)]
        absent_count = sum(1 for e in qualified_emps if e.is_absent)
        active_qualified = [e for e in qualified_emps if not e.is_absent]
        unavailable_count = sum(1 for e in active_qualified if shift.id not in e.available_shifts)

        rest_blocked = 0
        hours_capped = 0
        already_assigned = 0

        for e in active_qualified:
            if shift.id not in e.available_shifts:
                continue
            assigned_s_ids = emp_shifts.get(e.id, set())
            if shift.id in assigned_s_ids:
                already_assigned += 1
                continue
            if min_rest_hours > 0.0 and any(
                shifts_conflict(shift, shift_map[other_id], min_rest_hours=min_rest_hours)[0]
                for other_id in assigned_s_ids
                if other_id in shift_map
            ):
                rest_blocked += 1
                continue
            if emp_hours.get(e.id, 0.0) + shift_dur > e.effective_max_hours() + 1e-6:
                hours_capped += 1

        reasons: list[str] = []
        if not qualified_emps:
            req_skills = ", ".join(unit.required_skills) if unit.required_skills else "none"
            reasons.append(f"0 employees hold the required skills ({req_skills})")
        else:
            if absent_count > 0:
                reasons.append(f"{absent_count} qualified worker(s) marked absent")
            if unavailable_count > 0:
                reasons.append(f"{unavailable_count} unavailable for {shift_label}")
            if rest_blocked > 0:
                reasons.append(f"{rest_blocked} blocked by the {min_rest_hours:.1f}h mandatory rest rule")
            if hours_capped > 0:
                reasons.append(f"{hours_capped} at maximum weekly/shift hour limit")
            if already_assigned > 0:
                reasons.append(f"{already_assigned} already assigned to another unit on this shift")

        reason_text = "; ".join(reasons) if reasons else "insufficient remaining qualified capacity"
        explanations.append(
            f"{unit_label} ({shift_label}) is short {shortage} of {d.required_headcount} position(s): {reason_text}."
        )

    if status == SolverStatus.INFEASIBLE and not explanations:
        explanations.append(
            "No feasible roster satisfies all hard coverage, skill, rest-period, and hour-cap constraints simultaneously. Try enabling Recovery Mode to prioritize critical units and inspect exact bottlenecks."
        )

    return explanations
