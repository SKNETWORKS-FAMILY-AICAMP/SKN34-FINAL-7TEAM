from alembic import context

from app.order_storage import database_url, metadata, order_engine


def include_name(name, object_type, parent_names):
    # Review tables use explicit migrations. Autogenerate owns the order tables only.
    return object_type != "table" or name in metadata.tables


def run_migrations():
    url = database_url()
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    with order_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=metadata, include_name=include_name)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
