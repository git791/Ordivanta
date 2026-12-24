"""
Excel (.xlsx) and CSV importer for factory staff, units, shifts, and demands.
"""
import csv
import io
import uuid
from datetime import datetime, timezone
import openpyxl
from app.domain.models import Scenario, Employee, ProductionUnit, Shift, Demand, ValidationError
from app.validation.input_validator import validate_scenario
from app.services.scenario_service import ValidationFailedError


def _split_list(val: object) -> list[str]:
    if val is None:
        return []
    text = str(val).strip()
    if not text:
        return []
    sep = ";" if ";" in text else ","
    return [item.strip() for item in text.split(sep) if item.strip()]


def _parse_bool(val: object, default: bool = False) -> bool:
    if val is None or str(val).strip() == "":
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "y")


def build_template_xlsx() -> bytes:
    """Generate a ready-to-fill Excel template with employees, units, shifts, and demands sheets."""
    wb = openpyxl.Workbook()

    ws_emp = wb.active
    ws_emp.title = "employees"
    ws_emp.append([
        "id", "name", "skills", "available_shifts", "max_hours",
        "is_absent", "overtime_opt_in", "regular_hours_limit",
        "max_overtime_hours", "base_hourly_rate", "overtime_hourly_premium",
    ])
    ws_emp.append([
        "E1", "Alice Martin", "welding,assembly", "S_MORNING", 40.0,
        "false", "true", 40.0, 8.0, 28.0, 14.0,
    ])

    ws_unit = wb.create_sheet("units")
    ws_unit.append(["id", "name", "required_skills"])
    ws_unit.append(["U1", "Cell 01 - Assembly", "assembly"])

    ws_shift = wb.create_sheet("shifts")
    ws_shift.append(["id", "name", "start_time", "end_time", "duration_hours"])
    ws_shift.append(["S_MORNING", "Morning Shift", "2026-10-01T06:00:00", "2026-10-01T14:00:00", 8.0])

    ws_dem = wb.create_sheet("demands")
    ws_dem.append(["unit_id", "shift_id", "required_headcount", "is_critical"])
    ws_dem.append(["U1", "S_MORNING", 1, "true"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sheet_to_dicts(ws) -> list[dict[str, object]]:
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(h).strip().lower() if h is not None else "" for h in rows[0]]
    out: list[dict[str, object]] = []
    for row in rows[1:]:
        if all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        out.append({headers[idx]: row[idx] if idx < len(row) else None for idx in range(len(headers)) if headers[idx]})
    return out


def _csv_bytes_to_dicts(raw: bytes) -> list[dict[str, object]]:
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict[str, object]] = []
    for row in reader:
        cleaned = {k.strip().lower(): v for k, v in row.items() if k is not None}
        if any(str(v or "").strip() for v in cleaned.values()):
            rows.append(cleaned)
    return rows


def parse_scenario_from_rows(
    scenario_name: str,
    employee_rows: list[dict[str, object]],
    unit_rows: list[dict[str, object]],
    shift_rows: list[dict[str, object]],
    demand_rows: list[dict[str, object]],
    scenario_id: str | None = None,
) -> Scenario:
    errors: list[ValidationError] = []

    employees: list[Employee] = []
    for idx, row in enumerate(employee_rows, start=2):
        emp_id = str(row.get("id") or "").strip()
        name = str(row.get("name") or "").strip()
        if not emp_id or not name:
            errors.append(ValidationError(
                code="IMPORT_ROW_ERROR",
                message=f"employees row {idx}: 'id' and 'name' are required.",
                field="employees",
                entity_id=emp_id or f"row_{idx}",
            ))
            continue
        try:
            max_hours = float(row.get("max_hours") or 40.0)
            reg_limit = (
                float(row["regular_hours_limit"])
                if row.get("regular_hours_limit") not in (None, "")
                else None
            )
            max_ot = float(row.get("max_overtime_hours") or 0.0)
            base_rate = float(row.get("base_hourly_rate") or 0.0)
            ot_prem = float(row.get("overtime_hourly_premium") or 0.0)
        except (TypeError, ValueError) as exc:
            errors.append(ValidationError(
                code="IMPORT_NUMERIC_ERROR",
                message=f"employees row {idx} ({emp_id}): invalid numeric field ({exc}).",
                field="employees",
                entity_id=emp_id,
            ))
            continue

        employees.append(Employee(
            id=emp_id,
            name=name,
            skills=_split_list(row.get("skills")),
            available_shifts=_split_list(row.get("available_shifts")),
            max_hours=max_hours,
            is_absent=_parse_bool(row.get("is_absent"), False),
            overtime_opt_in=_parse_bool(row.get("overtime_opt_in"), False),
            regular_hours_limit=reg_limit,
            max_overtime_hours=max_ot,
            base_hourly_rate=base_rate,
            overtime_hourly_premium=ot_prem,
        ))

    units: list[ProductionUnit] = []
    for idx, row in enumerate(unit_rows, start=2):
        unit_id = str(row.get("id") or "").strip()
        name = str(row.get("name") or "").strip()
        if not unit_id or not name:
            errors.append(ValidationError(
                code="IMPORT_ROW_ERROR",
                message=f"units row {idx}: 'id' and 'name' are required.",
                field="units",
                entity_id=unit_id or f"row_{idx}",
            ))
            continue
        units.append(ProductionUnit(
            id=unit_id,
            name=name,
            required_skills=_split_list(row.get("required_skills")),
        ))

    shifts: list[Shift] = []
    for idx, row in enumerate(shift_rows, start=2):
        shift_id = str(row.get("id") or "").strip()
        name = str(row.get("name") or "").strip()
        start_time = str(row.get("start_time") or "").strip()
        end_time = str(row.get("end_time") or "").strip()
        if not shift_id or not name or not start_time or not end_time:
            errors.append(ValidationError(
                code="IMPORT_ROW_ERROR",
                message=f"shifts row {idx}: 'id', 'name', 'start_time', and 'end_time' are required.",
                field="shifts",
                entity_id=shift_id or f"row_{idx}",
            ))
            continue
        try:
            duration = float(row.get("duration_hours") or 8.0)
        except (TypeError, ValueError) as exc:
            errors.append(ValidationError(
                code="IMPORT_NUMERIC_ERROR",
                message=f"shifts row {idx} ({shift_id}): invalid duration_hours ({exc}).",
                field="shifts",
                entity_id=shift_id,
            ))
            continue
        shifts.append(Shift(
            id=shift_id,
            name=name,
            start_time=start_time,
            end_time=end_time,
            duration_hours=duration,
        ))

    demands: list[Demand] = []
    for idx, row in enumerate(demand_rows, start=2):
        unit_id = str(row.get("unit_id") or "").strip()
        shift_id = str(row.get("shift_id") or "").strip()
        if not unit_id or not shift_id:
            errors.append(ValidationError(
                code="IMPORT_ROW_ERROR",
                message=f"demands row {idx}: 'unit_id' and 'shift_id' are required.",
                field="demands",
                entity_id=f"row_{idx}",
            ))
            continue
        try:
            req = int(float(row.get("required_headcount") or 0))
        except (TypeError, ValueError) as exc:
            errors.append(ValidationError(
                code="IMPORT_NUMERIC_ERROR",
                message=f"demands row {idx}: invalid required_headcount ({exc}).",
                field="demands",
                entity_id=f"{unit_id}:{shift_id}",
            ))
            continue
        demands.append(Demand(
            unit_id=unit_id,
            shift_id=shift_id,
            required_headcount=req,
            is_critical=_parse_bool(row.get("is_critical"), False),
        ))

    if errors:
        raise ValidationFailedError("Imported workbook contains row-level errors.", errors=errors)

    scenario = Scenario(
        id=scenario_id or f"imp_{uuid.uuid4().hex[:10]}",
        name=scenario_name.strip() or "Imported Plant Scenario",
        employees=employees,
        units=units,
        shifts=shifts,
        demands=demands,
        created_at=datetime.now(timezone.utc),
    )
    val = validate_scenario(scenario)
    if not val.is_valid:
        raise ValidationFailedError("Imported scenario failed domain validation.", errors=val.errors)
    return scenario


def parse_xlsx_scenario(raw_bytes: bytes, scenario_name: str, scenario_id: str | None = None) -> Scenario:
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
    sheet_map = {name.strip().lower(): wb[name] for name in wb.sheetnames}
    required_sheets = ["employees", "units", "shifts", "demands"]
    missing = [s for s in required_sheets if s not in sheet_map]
    if missing:
        raise ValidationFailedError(
            f"Workbook is missing required sheets: {', '.join(missing)}",
            errors=[
                ValidationError(
                    code="MISSING_WORKBOOK_SHEETS",
                    message=f"Required worksheet(s) missing: {', '.join(missing)}. Expected: employees, units, shifts, demands.",
                    field="file",
                )
            ],
        )
    return parse_scenario_from_rows(
        scenario_name=scenario_name,
        employee_rows=_sheet_to_dicts(sheet_map["employees"]),
        unit_rows=_sheet_to_dicts(sheet_map["units"]),
        shift_rows=_sheet_to_dicts(sheet_map["shifts"]),
        demand_rows=_sheet_to_dicts(sheet_map["demands"]),
        scenario_id=scenario_id,
    )


def parse_csv_bundle_scenario(
    scenario_name: str,
    employees_csv: bytes,
    units_csv: bytes,
    shifts_csv: bytes,
    demands_csv: bytes,
    scenario_id: str | None = None,
) -> Scenario:
    return parse_scenario_from_rows(
        scenario_name=scenario_name,
        employee_rows=_csv_bytes_to_dicts(employees_csv),
        unit_rows=_csv_bytes_to_dicts(units_csv),
        shift_rows=_csv_bytes_to_dicts(shifts_csv),
        demand_rows=_csv_bytes_to_dicts(demands_csv),
        scenario_id=scenario_id,
    )
