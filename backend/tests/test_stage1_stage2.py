import io
import openpyxl
import pytest
from httpx import AsyncClient
from app.auth import create_access_token
from app.domain.enums import Algorithm, ObjectivePrimary, SolverStatus
from app.domain.models import Demand, Employee, ProductionUnit, Scenario, Shift
from app.optimization.milp_scheduler import MILPScheduler
from app.schemas.schedule import ObjectiveConfig


@pytest.mark.asyncio
async def test_xlsx_template_and_import_roundtrip(async_client: AsyncClient):
    res_tpl = await async_client.get("/api/scenarios/import/template")
    assert res_tpl.status_code == 200
    assert "spreadsheetml" in res_tpl.headers["content-type"]

    res_imp = await async_client.post(
        "/api/scenarios/import",
        data={"scenario_name": "Plant Alpha Workbook"},
        files={
            "file": (
                "plant.xlsx",
                res_tpl.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res_imp.status_code == 201
    data = res_imp.json()
    assert data["name"] == "Plant Alpha Workbook"
    assert len(data["employees"]) == 1
    assert data["employees"][0]["base_hourly_rate"] == 28.0


@pytest.mark.asyncio
async def test_xlsx_import_missing_sheets_returns_422(async_client: AsyncClient):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "only_one"
    buf = io.BytesIO()
    wb.save(buf)

    res = await async_client.post(
        "/api/scenarios/import",
        data={"scenario_name": "Bad Workbook"},
        files={
            "file": (
                "bad.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 422
    assert res.json()["errors"][0]["code"] == "MISSING_WORKBOOK_SHEETS"


@pytest.mark.asyncio
async def test_plain_language_shortage_explanations(async_client: AsyncClient):
    scn = {
        "id": "scn_shortage_explain",
        "name": "Shortage Explanation Test",
        "employees": [
            {
                "id": "E1",
                "name": "Absent Welder",
                "skills": ["welding"],
                "available_shifts": ["S1"],
                "max_hours": 8.0,
            }
        ],
        "units": [{"id": "U1", "name": "Cell 03 Welding", "required_skills": ["welding"]}],
        "shifts": [
            {
                "id": "S1",
                "name": "Afternoon Shift",
                "start_time": "2026-10-01T14:00:00",
                "end_time": "2026-10-01T22:00:00",
                "duration_hours": 8.0,
            }
        ],
        "demands": [{"unit_id": "U1", "shift_id": "S1", "required_headcount": 1}],
    }
    res_create = await async_client.post("/api/scenarios", json=scn)
    assert res_create.status_code == 201

    res_solve = await async_client.post(
        "/api/schedules/solve",
        json={
            "scenario_id": "scn_shortage_explain",
            "algorithm": "milp",
            "objective": {"recovery_mode": True},
            "absent_employee_ids": ["E1"],
        },
    )
    assert res_solve.status_code == 200
    body = res_solve.json()
    assert body["metrics"]["unfilled_positions"] == 1
    assert len(body["explanations"]) >= 1
    assert "Cell 03 Welding" in body["explanations"][0]
    assert "marked absent" in body["explanations"][0]


@pytest.mark.asyncio
async def test_multi_tenant_isolation_and_rbac(unauth_client: AsyncClient):
    token_org_a = create_access_token("mgr_a", role="operations_manager", organization_id="org_alpha")
    token_org_b = create_access_token("sup_b", role="shift_supervisor", organization_id="org_beta")

    scn_payload = {
        "id": "scn_alpha_only",
        "name": "Alpha Private Scenario",
        "employees": [{"id": "E1", "name": "Worker A", "skills": ["assembly"], "available_shifts": ["S1"], "max_hours": 8.0}],
        "units": [{"id": "U1", "name": "Unit A", "required_skills": ["assembly"]}],
        "shifts": [{"id": "S1", "name": "Day", "start_time": "08:00", "end_time": "16:00", "duration_hours": 8.0}],
        "demands": [{"unit_id": "U1", "shift_id": "S1", "required_headcount": 1}],
    }

    res_a = await unauth_client.post(
        "/api/scenarios",
        json=scn_payload,
        headers={"Authorization": f"Bearer {token_org_a}"},
    )
    assert res_a.status_code == 201

    # Org Beta cannot read Org Alpha's scenario
    res_b_get = await unauth_client.get(
        "/api/scenarios/scn_alpha_only",
        headers={"Authorization": f"Bearer {token_org_b}"},
    )
    assert res_b_get.status_code == 404

    # Shift Supervisor cannot delete scenarios (403 RBAC)
    res_b_del = await unauth_client.delete(
        "/api/scenarios/scn_alpha_only",
        headers={"Authorization": f"Bearer {token_org_b}"},
    )
    assert res_b_del.status_code == 403

    # Operations Manager can approve and persist audit log
    res_trans_sup = await unauth_client.post(
        "/api/manufacturing/schedules/run_rbac_1/transition",
        json={"to_status": "APPROVED", "actor_id": "sup_b", "actor_role": "shift_supervisor"},
        headers={"Authorization": f"Bearer {token_org_b}"},
    )
    assert res_trans_sup.status_code == 403

    res_trans_mgr = await unauth_client.post(
        "/api/manufacturing/schedules/run_rbac_1/transition",
        json={"to_status": "APPROVED", "actor_id": "mgr_a", "actor_role": "operations_manager", "notes": "Verified"},
        headers={"Authorization": f"Bearer {token_org_a}"},
    )
    assert res_trans_mgr.status_code == 200
    assert res_trans_mgr.json()["lifecycle_status"] == "APPROVED"
    assert len(res_trans_mgr.json()["audit_history"]) == 1


def test_monetary_wage_cost_optimization():
    unit = ProductionUnit(id="U1", name="Assembly", required_skills=["assembly"])
    shift = Shift(id="S1", name="Day", start_time="2026-10-01T08:00:00", end_time="2026-10-01T16:00:00", duration_hours=8.0)
    emp_low = Employee(id="E_LOW", name="Low Rate", skills=["assembly"], available_shifts=["S1"], max_hours=8.0, base_hourly_rate=20.0)
    emp_high = Employee(id="E_HIGH", name="High Rate", skills=["assembly"], available_shifts=["S1"], max_hours=8.0, base_hourly_rate=50.0)
    scn = Scenario(
        id="wage_test",
        name="Wage Cost Test",
        employees=[emp_low, emp_high],
        units=[unit],
        shifts=[shift],
        demands=[Demand(unit_id="U1", shift_id="S1", required_headcount=1)],
    )

    cfg = ObjectiveConfig(primary=ObjectivePrimary.COST, include_assignment_cost=True, two_stage=True)
    outcome = MILPScheduler().solve(scn, cfg)
    assert outcome.status == SolverStatus.OPTIMAL
    assert len(outcome.assignments) == 1
    assert outcome.assignments[0].employee_id == "E_LOW"
