"""Copy the retained SQLite databases into an empty PostgreSQL schema once."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from psycopg import sql

from .order_storage import legacy_order_path
from .review_postgres import connect_postgres, postgres_url

SEQUENCES = {
    "order_numbers": "number", "review_history": "id", "run_models": "id",
    "supervisor_reviews": "id", "kiosk_runs": "rowid", "paired_evaluations": "rowid",
    "auto_jobs": "rowid",
}
ORDER_TABLES = ("orders", "order_numbers")
REVIEW_TABLES = (
    "reviews", "review_history", "kiosk_runs", "run_approvals", "run_models", "triage_log",
    "supervisor_reviews", "review_gpt_usage", "review_gpt_prices", "paired_evaluations",
    "review_training_keys", "pending_model_updates", "auto_jobs", "auto_samples",
)


def copy_table(source, target, table):
    # Names come from the migration's fixed table list. SQLite identifiers are
    # included for entries backed by implicit rowids in the old schema.
    sequence = SEQUENCES.get(table)
    projection = "rowid, *" if sequence == "rowid" else "*"
    order = f" ORDER BY {sequence}" if sequence else ""
    rows = source.execute(f'SELECT {projection} FROM "{table}"{order}')
    columns = [entry[0] for entry in rows.description]
    identifier = sql.Identifier(table)
    fields = sql.SQL(", ").join(map(sql.Identifier, columns))
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(identifier, fields)
    count = 0
    with target.cursor().copy(statement) as output:
        for row in rows:
            output.write_row(row)
            count += 1

    saved_count = target.execute(sql.SQL("SELECT count(*) FROM {}").format(identifier)).fetchone()[0]
    if saved_count != count:
        raise RuntimeError(f"Legacy table row count mismatch: {table}")
    if sequence:
        maximum = target.execute(
            sql.SQL("SELECT max({}) FROM {}").format(sql.Identifier(sequence), identifier)
        ).fetchone()[0] or 0
        if "sqlite_sequence" in table_names(source):
            old = source.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
            if old:
                maximum = max(maximum, old[0])
        # Keep the high-water mark even if SQLite's last issued number was deleted.
        target.execute("SELECT setval(pg_get_serial_sequence(%s, %s), %s, %s)",
                       (table, sequence, max(1, maximum), bool(maximum)))
    return count


def table_names(source):
    return {name for name, in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def import_source(target, label, path, tables):
    if target.execute("SELECT 1 FROM caife_imports WHERE source=%s", (label,)).fetchone():
        return {}
    if not path.is_file():
        return {}

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        names = table_names(source)
        for table in tables:
            if target.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(table))).fetchone():
                raise RuntimeError(f"Legacy {label} import requires an empty PostgreSQL target: {table}")
        if "review_gpt_usage_legacy" in names:
            missing = source.execute("""SELECT 1 FROM review_gpt_usage_legacy AS old
                WHERE NOT EXISTS (SELECT 1 FROM review_gpt_usage AS active WHERE active.response_id=old.response_id)
                LIMIT 1""").fetchone()
            if missing:
                raise RuntimeError("Historical usage contains records missing from the current usage table")
        copied = {table: copy_table(source, target, table) for table in tables if table in names}
    target.execute("INSERT INTO caife_imports(source) VALUES (%s)", (label,))
    return copied


def main():
    if not postgres_url():
        return
    default_review = Path(__file__).resolve().parents[2] / "review_data" / "reviews.sqlite3"
    review_path = Path(os.environ.get("CAIFE_REVIEW_DB", default_review))
    with connect_postgres() as target:
        target.execute("SELECT pg_advisory_xact_lock(67605353)")
        counts = {
            "orders": import_source(target, "orders", legacy_order_path(), ORDER_TABLES),
            "reviews": import_source(target, "reviews", review_path, REVIEW_TABLES),
        }
    for label, tables in counts.items():
        if tables:
            print(f"Legacy {label} migration: {', '.join(f'{name}={n}' for name, n in tables.items())}")


if __name__ == "__main__":
    main()
