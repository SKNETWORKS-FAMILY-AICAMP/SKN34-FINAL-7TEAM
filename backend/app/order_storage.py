import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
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
    sa.Column("business_date", sa.Text, nullable=True),
    sa.Column("daily_number", sa.Integer, nullable=True),
    sqlite_autoincrement=True,
)
# 영업일마다 손님에게 보여 주는 주문번호(001부터)를 매기는 카운터. 행 하나가 영업일 하나다.
order_daily_counters = sa.Table(
    "order_daily_counters", metadata,
    sa.Column("business_date", sa.Text, primary_key=True),
    sa.Column("last_number", sa.Integer, nullable=False),
)

# 매장 시간대와 마감 시각. 마감(기본 21시) 이후 주문은 다음 영업일로 보고 001부터 다시 센다.
# 한국은 서머타임이 없어 고정 오프셋을 쓴다(슬림 이미지에 시간대 데이터가 없어도 동작).
BUSINESS_TZ = timezone(timedelta(hours=float(os.environ.get("CAIFE_BUSINESS_UTC_OFFSET", "9"))))
RESET_HOUR = int(os.environ.get("CAIFE_ORDER_RESET_HOUR", "21"))


def now() -> datetime:
    return datetime.now(BUSINESS_TZ)


def business_date(moment: datetime | None = None) -> str:
    local = (moment or now()).astimezone(BUSINESS_TZ)
    day = local.date() + timedelta(days=1) if local.hour >= RESET_HOUR else local.date()
    return day.isoformat()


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
            # 서버 재시작과 상관없이 주문 시각으로 영업일을 정하고, 그 영업일 카운터를 원자적으로 올린다.
            day = business_date()
            daily = connection.execute(
                insert(order_daily_counters).values(business_date=day, last_number=1)
                .on_conflict_do_update(index_elements=[order_daily_counters.c.business_date],
                                       set_={"last_number": order_daily_counters.c.last_number + 1})
                .returning(order_daily_counters.c.last_number)
            ).scalar_one()
            connection.execute(order_numbers.insert().values(request_id=request_id, business_date=day, daily_number=daily))
            result["order_number"] = f"{daily:03d}"
            result["business_date"] = day

        connection.execute(
            orders.update().where(orders.c.request_id == request_id)
            .values(result=json.dumps(result, ensure_ascii=False))
        )
        return result
