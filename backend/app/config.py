import json
from pydantic_settings import BaseSettings
from pydantic import field_validator


_INSECURE_DEFAULT_SECRET = "dev-insecure-secret-change-in-production"
_INSECURE_DEFAULT_PASSWORD = "ordivanta-pilot-2026"


class Settings(BaseSettings):
    environment: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    allowed_origins: list[str] | str = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
    ]
    allowed_origin_regex: str | None = None
    database_url: str = "sqlite+aiosqlite:///./ordivanta.db"
    solver_name: str = "HiGHS"
    solver_time_limit: int = 60
    auth_secret_key: str = _INSECURE_DEFAULT_SECRET
    auth_token_ttl_seconds: int = 86400
    auth_admin_username: str = "planner"
    auth_admin_password: str = _INSECURE_DEFAULT_PASSWORD

    def validate_production_security(self) -> None:
        if self.environment.strip().lower() == "production":
            if not self.auth_secret_key or self.auth_secret_key == _INSECURE_DEFAULT_SECRET:
                raise RuntimeError(
                    "AUTH_SECRET_KEY must be set to a strong non-default value when ENVIRONMENT=production."
                )
            if not self.auth_admin_password or self.auth_admin_password == _INSECURE_DEFAULT_PASSWORD:
                raise RuntimeError(
                    "AUTH_ADMIN_PASSWORD must be set to a strong non-default value when ENVIRONMENT=production."
                )
    sso_enabled: bool = False
    sso_provider_name: str = "OIDC"
    sso_issuer: str = ""
    sso_audience: str = "ordivanta"
    sso_shared_secret: str = ""

    @field_validator("allowed_origins")
    @classmethod
    def parse_allowed_origins(cls, v):
        if isinstance(v, str):
            if v.strip() == "*":
                return ["*"]
            if v.startswith("[") and v.endswith("]"):
                try:
                    parsed = json.loads(v)
                    if isinstance(parsed, list):
                        return parsed
                except Exception:
                    pass
            return [x.strip() for x in v.split(",") if x.strip()]
        return v

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
