import json
from pydantic_settings import BaseSettings
from pydantic import field_validator


class Settings(BaseSettings):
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
    auth_secret_key: str = "dev-insecure-secret-change-in-production"
    auth_token_ttl_seconds: int = 86400
    auth_admin_username: str = "planner"
    auth_admin_password: str = "ordivanta-pilot-2026"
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
