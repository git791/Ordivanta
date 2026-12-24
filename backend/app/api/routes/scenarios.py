import io
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import get_current_user, require_roles
from app.domain.enums import UserRole
from app.persistence import repository
from app.persistence.database import get_session
from app.schemas.scenario import (
    ScenarioCreate,
    ScenarioResponse,
    ScenarioSummary,
    ValidationResponse,
)
from app.services import scenario_service
from app.services.import_service import (
    build_template_xlsx,
    parse_csv_bundle_scenario,
    parse_xlsx_scenario,
)

router = APIRouter()


@router.get("/scenarios", response_model=list[ScenarioSummary])
async def list_scenarios(
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await scenario_service.list_scenarios(
        session, organization_id=current_user["organization_id"]
    )


@router.post(
    "/scenarios",
    response_model=ScenarioResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_scenario(
    data: ScenarioCreate,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(
            UserRole.PLANT_PLANNER.value,
            UserRole.OPERATIONS_MANAGER.value,
            UserRole.SHIFT_SUPERVISOR.value,
        )
    ),
):
    return await scenario_service.create_scenario(
        session,
        data,
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )


@router.post("/scenarios/sample", response_model=ScenarioResponse)
async def load_sample(
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await scenario_service.load_sample_scenario(
        session,
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )


@router.get("/scenarios/import/template")
async def download_import_template(
    current_user: dict = Depends(get_current_user),
):
    xlsx_bytes = build_template_xlsx()
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=ordivanta_import_template.xlsx"},
    )


@router.post(
    "/scenarios/import",
    response_model=ScenarioResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_scenario(
    scenario_name: str = Form("Imported Plant Scenario"),
    file: UploadFile | None = File(None),
    employees_csv: UploadFile | None = File(None),
    units_csv: UploadFile | None = File(None),
    shifts_csv: UploadFile | None = File(None),
    demands_csv: UploadFile | None = File(None),
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(
            UserRole.PLANT_PLANNER.value,
            UserRole.OPERATIONS_MANAGER.value,
            UserRole.SHIFT_SUPERVISOR.value,
        )
    ),
):
    if file is not None:
        raw = await file.read()
        scenario = parse_xlsx_scenario(raw, scenario_name=scenario_name)
    elif employees_csv and units_csv and shifts_csv and demands_csv:
        scenario = parse_csv_bundle_scenario(
            scenario_name=scenario_name,
            employees_csv=await employees_csv.read(),
            units_csv=await units_csv.read(),
            shifts_csv=await shifts_csv.read(),
            demands_csv=await demands_csv.read(),
        )
    else:
        raise HTTPException(
            status_code=422,
            detail={
                "errors": [
                    {
                        "code": "INVALID_IMPORT_REQUEST",
                        "message": "Upload either an .xlsx workbook ('file') or all four CSV files (employees_csv, units_csv, shifts_csv, demands_csv).",
                    }
                ]
            },
        )

    await repository.save_scenario(
        session,
        scenario,
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )
    return scenario_service.domain_to_response(scenario)


@router.get("/scenarios/{id}", response_model=ScenarioResponse)
async def get_scenario(
    id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await scenario_service.get_scenario(
        session, id, organization_id=current_user["organization_id"]
    )


@router.post("/scenarios/{id}/validate", response_model=ValidationResponse)
async def validate_scenario(
    id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(get_current_user),
):
    return await scenario_service.validate_scenario_by_id(
        session, id, organization_id=current_user["organization_id"]
    )


@router.delete("/scenarios/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scenario(
    id: str,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(UserRole.PLANT_PLANNER.value, UserRole.OPERATIONS_MANAGER.value)
    ),
):
    await scenario_service.delete_scenario(
        session, id, organization_id=current_user["organization_id"]
    )
    return None
