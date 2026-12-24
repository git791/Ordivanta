"""Enable PostgreSQL Row-Level Security (RLS) on tenant-scoped tables

Revision ID: 0002_postgres_rls
Revises: 0001_stage2_initial
Create Date: 2026-12-24
"""
from typing import Sequence, Union
from alembic import op

revision: str = "0002_postgres_rls"
down_revision: Union[str, Sequence[str], None] = "0001_stage2_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = [
    "scenarios",
    "schedule_runs",
    "employees",
    "units",
    "shifts",
    "plant_policies",
    "schedule_lifecycles",
    "schedule_audit_logs",
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON {table} "
            f"USING (organization_id = current_setting('app.current_org_id', true));"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table};")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
