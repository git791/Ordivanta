import hmac
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.config import settings
from app.domain.enums import UserRole
from app.persistence.database import get_session
from app.persistence.repository import UserORM

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class UserInfo(BaseModel):
    username: str
    role: str
    organization_id: str
    plant_id: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserInfo


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: UserRole = UserRole.SHIFT_SUPERVISOR
    plant_id: str = "plant_mfg_01"


class SsoConfigResponse(BaseModel):
    enabled: bool
    provider_name: str
    issuer: str
    audience: str


class SsoExchangeRequest(BaseModel):
    username: str
    organization_id: str = "org_default"
    plant_id: str = "plant_mfg_01"
    groups: list[str] = []
    assertion_signature: str


def _map_sso_role(groups: list[str]) -> UserRole:
    normalized = {g.strip().lower() for g in groups}
    if "operations_manager" in normalized or "ops_managers" in normalized:
        return UserRole.OPERATIONS_MANAGER
    if "plant_planner" in normalized or "planners" in normalized:
        return UserRole.PLANT_PLANNER
    if "compliance_auditor" in normalized or "auditors" in normalized:
        return UserRole.COMPLIANCE_AUDITOR
    return UserRole.SHIFT_SUPERVISOR


@router.get("/auth/sso/config", response_model=SsoConfigResponse)
async def sso_config():
    return SsoConfigResponse(
        enabled=settings.sso_enabled,
        provider_name=settings.sso_provider_name,
        issuer=settings.sso_issuer,
        audience=settings.sso_audience,
    )


@router.post("/auth/sso/exchange", response_model=LoginResponse)
async def sso_exchange(
    payload: SsoExchangeRequest,
    session: AsyncSession = Depends(get_session),
):
    if not settings.sso_enabled or not settings.sso_shared_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"errors": [{"code": "SSO_NOT_CONFIGURED", "message": "Enterprise SSO is not enabled."}]},
        )

    import hashlib
    expected_sig = hmac.new(
        settings.sso_shared_secret.encode("utf-8"),
        f"{payload.username}:{payload.organization_id}:{payload.plant_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected_sig, payload.assertion_signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"errors": [{"code": "INVALID_SSO_ASSERTION", "message": "SSO assertion signature verification failed."}]},
        )

    mapped_role = _map_sso_role(payload.groups)
    res = await session.execute(select(UserORM).where(UserORM.username == payload.username))
    db_user = res.scalar_one_or_none()
    if not db_user:
        db_user = UserORM(
            id=f"usr_{uuid.uuid4().hex[:10]}",
            username=payload.username,
            password_hash=hash_password(uuid.uuid4().hex),
            role=mapped_role.value,
            organization_id=payload.organization_id,
            plant_id=payload.plant_id,
            is_active=True,
        )
        session.add(db_user)
    else:
        db_user.role = mapped_role.value
        db_user.organization_id = payload.organization_id
        db_user.plant_id = payload.plant_id
    await session.commit()

    token = create_access_token(
        subject=db_user.username,
        role=db_user.role,
        organization_id=db_user.organization_id,
        plant_id=db_user.plant_id,
    )
    return LoginResponse(
        access_token=token,
        user=UserInfo(
            username=db_user.username,
            role=db_user.role,
            organization_id=db_user.organization_id,
            plant_id=db_user.plant_id,
        ),
    )


@router.post("/auth/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_session),
):
    stmt = select(UserORM).where(UserORM.username == payload.username)
    res = await session.execute(stmt)
    db_user = res.scalar_one_or_none()

    if db_user is not None:
        if not db_user.is_active or not verify_password(payload.password, db_user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"errors": [{"code": "INVALID_CREDENTIALS", "message": "Invalid username or password."}]},
            )
        token = create_access_token(
            subject=db_user.username,
            role=db_user.role,
            organization_id=db_user.organization_id,
            plant_id=db_user.plant_id,
        )
        return LoginResponse(
            access_token=token,
            user=UserInfo(
                username=db_user.username,
                role=db_user.role,
                organization_id=db_user.organization_id,
                plant_id=db_user.plant_id,
            ),
        )

    # Fallback to configured bootstrap planner account
    user_ok = hmac.compare_digest(payload.username, settings.auth_admin_username)
    pass_ok = hmac.compare_digest(payload.password, settings.auth_admin_password)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "errors": [
                    {
                        "code": "INVALID_CREDENTIALS",
                        "message": "Invalid username or password.",
                    }
                ]
            },
        )
    token = create_access_token(
        subject=payload.username,
        role=UserRole.PLANT_PLANNER.value,
        organization_id="org_default",
        plant_id="plant_mfg_01",
    )
    return LoginResponse(
        access_token=token,
        user=UserInfo(
            username=payload.username,
            role=UserRole.PLANT_PLANNER.value,
            organization_id="org_default",
            plant_id="plant_mfg_01",
        ),
    )


@router.get("/auth/me", response_model=UserInfo)
async def me(current_user: dict = Depends(get_current_user)):
    return UserInfo(
        username=current_user["username"],
        role=current_user["role"],
        organization_id=current_user["organization_id"],
        plant_id=current_user["plant_id"],
    )


@router.post("/auth/users", response_model=UserInfo, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: CreateUserRequest,
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(UserRole.PLANT_PLANNER.value, UserRole.OPERATIONS_MANAGER.value)
    ),
):
    existing = await session.execute(select(UserORM).where(UserORM.username == payload.username))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"errors": [{"code": "USER_EXISTS", "message": f"User '{payload.username}' already exists."}]},
        )

    user_obj = UserORM(
        id=f"usr_{uuid.uuid4().hex[:10]}",
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        organization_id=current_user["organization_id"],
        plant_id=payload.plant_id,
        is_active=True,
    )
    session.add(user_obj)
    await session.commit()
    return UserInfo(
        username=user_obj.username,
        role=user_obj.role,
        organization_id=user_obj.organization_id,
        plant_id=user_obj.plant_id,
    )


@router.get("/auth/users", response_model=list[UserInfo])
async def list_org_users(
    session: AsyncSession = Depends(get_session),
    current_user: dict = Depends(
        require_roles(
            UserRole.PLANT_PLANNER.value,
            UserRole.OPERATIONS_MANAGER.value,
            UserRole.COMPLIANCE_AUDITOR.value,
        )
    ),
):
    stmt = select(UserORM).where(UserORM.organization_id == current_user["organization_id"])
    res = await session.execute(stmt)
    return [
        UserInfo(
            username=u.username,
            role=u.role,
            organization_id=u.organization_id,
            plant_id=u.plant_id,
        )
        for u in res.scalars().all()
    ]
