import asyncio
import hashlib
import hmac
import pytest
from httpx import AsyncClient
from app.config import settings
from app.services.job_queue import solve_job_queue


@pytest.mark.asyncio
async def test_configurable_labour_law_policy_update(async_client: AsyncClient):
    res_get = await async_client.get("/api/manufacturing/policy")
    assert res_get.status_code == 200
    assert res_get.json()["working_hours"]["min_rest_hours_between_shifts"] == 11.0

    res_put = await async_client.put(
        "/api/manufacturing/policy",
        json={
            "name": "EU Plant Labour Policy 2026",
            "working_hours": {
                "regular_hours_limit": 38.0,
                "max_overtime_hours": 8.0,
                "require_overtime_consent": True,
                "min_rest_hours_between_shifts": 12.0,
                "max_consecutive_days": 5,
            },
        },
    )
    assert res_put.status_code == 200
    data = res_put.json()
    assert data["version"] == 2
    assert data["working_hours"]["min_rest_hours_between_shifts"] == 12.0
    assert data["working_hours"]["regular_hours_limit"] == 38.0


@pytest.mark.asyncio
async def test_background_solve_job_queue_and_cancel(async_client: AsyncClient):
    res_sample = await async_client.post("/api/scenarios/sample")
    assert res_sample.status_code == 200
    scenario_id = res_sample.json()["id"]

    res_job = await async_client.post(
        "/api/schedules/jobs",
        json={
            "scenario_id": scenario_id,
            "algorithm": "milp",
            "objective": {"min_rest_hours": 0.0},
        },
    )
    assert res_job.status_code == 202
    job_id = res_job.json()["job_id"]
    assert res_job.json()["status"] in ("QUEUED", "RUNNING", "COMPLETED")

    res_cancel = await async_client.post(f"/api/schedules/jobs/{job_id}/cancel")
    assert res_cancel.status_code == 200

    res_status = await async_client.get(f"/api/schedules/jobs/{job_id}")
    assert res_status.status_code == 200
    assert res_status.json()["job_id"] == job_id


@pytest.mark.asyncio
async def test_enterprise_sso_exchange(unauth_client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "sso_enabled", True)
    monkeypatch.setattr(settings, "sso_shared_secret", "test-sso-secret")
    monkeypatch.setattr(settings, "sso_issuer", "https://idp.example.com")

    res_cfg = await unauth_client.get("/api/auth/sso/config")
    assert res_cfg.status_code == 200
    assert res_cfg.json()["enabled"] is True

    sig = hmac.new(
        b"test-sso-secret",
        b"alice.ops:org_enterprise:plant_02",
        hashlib.sha256,
    ).hexdigest()

    res_ex = await unauth_client.post(
        "/api/auth/sso/exchange",
        json={
            "username": "alice.ops",
            "organization_id": "org_enterprise",
            "plant_id": "plant_02",
            "groups": ["ops_managers"],
            "assertion_signature": sig,
        },
    )
    assert res_ex.status_code == 200
    body = res_ex.json()
    assert body["user"]["role"] == "operations_manager"
    assert body["user"]["organization_id"] == "org_enterprise"
    assert "access_token" in body


@pytest.mark.asyncio
async def test_hr_attendance_and_payroll_integrations(async_client: AsyncClient):
    # 1. HR Sync
    res_hr = await async_client.post(
        "/api/integrations/hr/sync-employees",
        json={
            "source_system": "Workday",
            "employees": [
                {
                    "id": "HR_E1",
                    "name": "Sarah Connor",
                    "skills": ["welding"],
                    "available_shifts": ["S1"],
                    "max_hours": 40.0,
                    "base_hourly_rate": 32.0,
                    "overtime_hourly_premium": 16.0,
                }
            ],
        },
    )
    assert res_hr.status_code == 200
    assert res_hr.json()["synced_count"] == 1

    # 2. Create scenario & trigger attendance webhook auto-recovery
    scn = {
        "id": "scn_integ_1",
        "name": "Integration Scenario",
        "employees": [
            {"id": "E1", "name": "Worker 1", "skills": ["welding"], "available_shifts": ["S1"], "max_hours": 8.0, "base_hourly_rate": 30.0},
            {"id": "E2", "name": "Worker 2", "skills": ["welding"], "available_shifts": ["S1"], "max_hours": 8.0, "base_hourly_rate": 35.0},
        ],
        "units": [{"id": "U1", "name": "Welding Cell", "required_skills": ["welding"]}],
        "shifts": [{"id": "S1", "name": "Morning", "start_time": "2026-10-01T08:00:00", "end_time": "2026-10-01T16:00:00", "duration_hours": 8.0}],
        "demands": [{"unit_id": "U1", "shift_id": "S1", "required_headcount": 1}],
    }
    assert (await async_client.post("/api/scenarios", json=scn)).status_code == 201

    res_wh = await async_client.post(
        "/api/integrations/attendance/webhook",
        json={
            "employee_id": "E1",
            "event_type": "UNPLANNED_ABSENCE",
            "scenario_id": "scn_integ_1",
            "auto_recover": True,
        },
    )
    assert res_wh.status_code == 200
    run_id = res_wh.json()["recovery_run"]["run_id"]
    assert res_wh.json()["recovery_run"]["assignments"][0]["employee_id"] == "E2"

    # 3. Payroll export blocked while DRAFT, allowed once APPROVED
    res_pay_draft = await async_client.get(f"/api/integrations/payroll/export/{run_id}")
    assert res_pay_draft.status_code == 409

    res_app = await async_client.post(
        f"/api/manufacturing/schedules/{run_id}/transition",
        json={"to_status": "APPROVED", "actor_id": "test_planner", "actor_role": "plant_planner"},
    )
    assert res_app.status_code == 200

    res_pay_ok = await async_client.get(f"/api/integrations/payroll/export/{run_id}")
    assert res_pay_ok.status_code == 200
    pay = res_pay_ok.json()
    assert pay["total_labor_cost"] == 280.0
    assert pay["items"][0]["employee_id"] == "E2"


@pytest.mark.asyncio
async def test_prometheus_metrics_and_request_id(unauth_client: AsyncClient):
    res = await unauth_client.get("/api/health")
    assert res.status_code == 200
    assert "X-Request-ID" in res.headers

    res_m = await unauth_client.get("/api/metrics")
    assert res_m.status_code == 200
    assert "ordivanta_http_requests_total" in res_m.text
    assert "ordivanta_active_solve_jobs" in res_m.text


def test_production_security_guard_rejects_defaults(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
        settings.validate_production_security()

    monkeypatch.setattr(settings, "auth_secret_key", "strong-prod-secret-xyz")
    with pytest.raises(RuntimeError, match="AUTH_ADMIN_PASSWORD"):
        settings.validate_production_security()

    monkeypatch.setattr(settings, "auth_admin_password", "strong-prod-pass-xyz")
    settings.validate_production_security()
