"""约束有效密码账号的用户名和有效用户的非空手机号。"""

import sqlalchemy as sa
from alembic import op

revision = "core_0002"
down_revision = "core_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 禁止扫描后到建索引之间发生并发写入。重复数据需由业务方核对，不输出具体值。
    op.execute('LOCK TABLE "user" IN SHARE MODE')
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM "user"
                WHERE deleted_at IS NULL AND password_hash IS NOT NULL
                GROUP BY username HAVING count(*) > 1
            ) THEN
                RAISE EXCEPTION 'Duplicate active local usernames';
            END IF;
            IF EXISTS (
                SELECT 1 FROM "user"
                WHERE deleted_at IS NULL AND phone <> ''
                GROUP BY phone HAVING count(*) > 1
            ) THEN
                RAISE EXCEPTION 'Duplicate active phone numbers';
            END IF;
        END $$;
    """)
    op.create_index(
        "uq_user_active_local_username",
        "user",
        ["username"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND password_hash IS NOT NULL"),
    )
    op.create_index(
        "uq_user_active_phone",
        "user",
        ["phone"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND phone <> ''"),
    )


def downgrade() -> None:
    op.drop_index("uq_user_active_phone", table_name="user")
    op.drop_index("uq_user_active_local_username", table_name="user")
