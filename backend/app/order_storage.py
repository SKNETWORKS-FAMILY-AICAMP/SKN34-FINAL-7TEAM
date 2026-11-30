import json
import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.pool import NullPool

metadata = sa.MetaData()
orders = sa.Table(
    "orders", metadata,
    sa.Column("request_id", sa.Text, primary_key=True, nullable=False),
    sa.Column("payload", sa.Text, nullable=False),
    sa.Column("result", sa.Text, nullable=False),
)
order_numbers = sa.Table(
    "order_numbers", metadata,
    sa.Column("number", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.Identity(), primary_key=True),
    sa.Column("request_id", sa.Text, nullable=False, unique=True),
    sqlite_autoincrement=True,
)


class OrderConflict(Exception):
    """An existing request ID has already been used for a different order."""


def legacy_order_path() -> Path:
    default = Path(__file__).resolve().parents[2] / "data" / "orders" / "caife.sqlite3"
    return Path(os.environ.get("CAIFE_ORDER_DB_FILE", str(default))).resolve()


def database_url() -> URL:
    configured = (os.environ.get("CAIFE_DATABASE_URL") or os.environ.get("CAIFE_ORDER_DATABASE_URL"))
    if configured:
        url = make_url(configured)
        if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
            return url.set(drivername="postgresql+psycopg")
        raise sa.exc.ArgumentError("CAIFE_ORDER_DATABASE_URL requires PostgreSQL")

    path = legacy_order_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return URL.create("sqlite", database=str(path))


@lru_cache(maxsize=4)
def order_engine(url: URL) -> Engine:
    if url.get_backend_name() == "sqlite":
        return sa.create_engine(url, connect_args={"timeout": 10}, poolclass=NullPool)
    return sa.create_engine(url, pool_pre_ping=True, isolation_level="READ COMMITTED")


def store_order(
    request_id: str,
    payload: dict,
    payment_status: str,
    build_result: Callable[[], dict],
) -> dict:
    fingerprint = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    engine = order_engine(database_url())
    insert = sqlite_insert if engine.dialect.name == "sqlite" else postgres_insert

    with engine.begin() as connection:
        # The request ID is claimed before validation. The placeholder is never
        # committed and failed validation releases the claim on rollback.
        claim = (
            insert(orders)
            .values(request_id=request_id, payload=fingerprint, result="")
            .on_conflict_do_nothing(index_elements=[orders.c.request_id])
            .returning(orders.c.request_id)
        )
        if connection.execute(claim).scalar_one_or_none() is None:
            existing = connection.execute(
                sa.select(orders.c.payload, orders.c.result).where(orders.c.request_id == request_id)
            ).one()
            result = json.loads(existing.result)
            if existing.payload != fingerprint or result["payment_status"] != payment_status:
                raise OrderConflict
            return result

        result = build_result()
        if payment_status == "simulated":
            number = connection.execute(
                order_numbers.insert().values(request_id=request_id).returning(order_numbers.c.number)
            ).scalar_one()
            result["order_number"] = f"{number:03d}"

        connection.execute(
            orders.update().where(orders.c.request_id == request_id)
            .values(result=json.dumps(result, ensure_ascii=False))
        )
        return result
