"""core candidate schema

Revision ID: core_0001
Revises: base
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "core_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("username", sa.String(length=64), nullable=False, comment="用户名"),
        sa.Column("account", sa.String(length=64), nullable=False, comment="账号"),
        sa.Column("phone", sa.String(length=11), nullable=False, comment="手机号"),
        sa.Column(
            "password_hash",
            sa.String(length=255),
            nullable=True,
            comment="密码哈希",
        ),
        sa.Column("id", sa.Uuid(), autoincrement=False, nullable=False),
        sa.Column("creator_id", sa.Uuid(), nullable=True),
        sa.Column("creator_type", sa.String(length=32), nullable=False),
        sa.Column("updater_id", sa.Uuid(), nullable=True),
        sa.Column("updater_type", sa.String(length=32), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("user")
