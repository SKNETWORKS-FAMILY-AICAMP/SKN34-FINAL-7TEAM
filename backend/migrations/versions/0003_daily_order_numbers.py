"""Number completed orders from 001 again every business day."""

import sqlalchemy as sa
from alembic import context, op

revision = "0003_daily_order_numbers"
down_revision = "0002_review_postgres"
branch_labels = None
depends_on = None


def upgrade():
    inspector = None if context.is_offline_mode() else sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names()) if inspector else set()
    if "order_daily_counters" not in tables:
        op.create_table(
            "order_daily_counters",
            sa.Column("business_date", sa.Text(), primary_key=True),
            sa.Column("last_number", sa.Integer(), nullable=False),
        )
    columns = {c["name"] for c in inspector.get_columns("order_numbers")} if inspector else set()
    # 기존 주문번호 기록은 그대로 두고, 영업일과 그날 번호를 담을 칸만 더한다.
    if "business_date" not in columns:
        op.add_column("order_numbers", sa.Column("business_date", sa.Text(), nullable=True))
    if "daily_number" not in columns:
        op.add_column("order_numbers", sa.Column("daily_number", sa.Integer(), nullable=True))
    indexes = {i["name"] for i in inspector.get_indexes("order_numbers")} if inspector else set()
    if "ix_order_numbers_business_day" not in indexes:
        op.create_index("ix_order_numbers_business_day", "order_numbers", ["business_date", "daily_number"], unique=True)


def downgrade():
    op.drop_index("ix_order_numbers_business_day", table_name="order_numbers")
    op.drop_table("order_daily_counters")
