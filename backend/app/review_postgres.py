import os
from decimal import Decimal

import psycopg


def postgres_url():
    url = os.environ.get("CAIFE_DATABASE_URL", "").strip()
    if url.startswith("postgresql+psycopg://"):
        return url.replace("postgresql+psycopg://", "postgresql://", 1)
    return url


class ReviewRow(tuple):
    """Support the review code's positional and named column access."""

    def __new__(cls, columns, values):
        row = super().__new__(cls, (int(v) if isinstance(v, Decimal) else v for v in values))
        row.columns = columns
        return row

    def __getitem__(self, key):
        return super().__getitem__(self.columns.index(key) if isinstance(key, str) else key)

    def keys(self):
        return self.columns


def review_row(cursor):
    columns = tuple(column.name for column in (cursor.description or ()))
    return lambda values: ReviewRow(columns, values)


def connect_postgres():
    return psycopg.connect(postgres_url(), connect_timeout=5, row_factory=review_row)


class PostgresReview:
    """Run the existing review queries against PostgreSQL using positional bindings."""

    postgres = True

    def __init__(self):
        self.connection = connect_postgres()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind is None:
            self.connection.commit()
        else:
            self.connection.rollback()

    def execute(self, sql, args=()):
        if sql == "BEGIN IMMEDIATE":
            # Review publishing and automatic jobs share the writer transaction lock.
            return self.connection.execute("SELECT pg_advisory_xact_lock(67605352)")
        if sql == "BEGIN":
            return self.connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if args:
            return self.connection.execute(sql.replace("?", "%s"), args)
        return self.connection.execute(sql)

    def executemany(self, sql, args):
        with self.connection.cursor() as cursor:
            cursor.executemany(sql.replace("?", "%s"), args)

    def close(self):
        self.connection.close()

    def commit(self):
        self.connection.commit()
