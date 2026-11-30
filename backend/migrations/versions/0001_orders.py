"""Manage the existing order schema with Alembic."""

import sqlalchemy as sa
from alembic import context, op

revision = "0001_orders"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Existing SQLite files may contain only orders if all records are unpaid.
    # Adopt the tables in place so existing receipts and sequences survive.
    existing = set() if context.is_offline_mode() else set(sa.inspect(op.get_bind()).get_table_names())
    if "orders" not in existing:
        op.create_table(
            "orders",
            sa.Column("request_id", sa.Text(), primary_key=True, nullable=False),
            sa.Column("payload", sa.Text(), nullable=False),
            sa.Column("result", sa.Text(), nullable=False),
        )
    if "order_numbers" not in existing:
        op.create_table(
            "order_numbers",
            sa.Column("number", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.Identity(), primary_key=True),
            sa.Column("request_id", sa.Text(), nullable=False, unique=True),
            sqlite_autoincrement=True,
        )


def downgrade():
    raise RuntimeError("This migration may adopt existing order data and cannot be downgraded safely.")
