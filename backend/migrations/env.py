from logging.config import fileConfig

from alembic import context
from flask import current_app
from sqlalchemy import event

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name, disable_existing_loggers=False)
database = current_app.extensions["migrate"].db


def run_migrations():
    if context.is_offline_mode():
        context.configure(
            url=database.engine.url.render_as_string(hide_password=False),
            target_metadata=database.metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
        return
    with database.engine.connect() as connection:
        # Python's sqlite3 may otherwise apply DDL before the first DML opens a
        # transaction. Keep the schema and Alembic revision together, even when
        # an older migration rejects a downgrade several steps into the run.
        @event.listens_for(connection, "begin")
        def begin_sqlite_transaction(conn):
            # The historical users-table rebuild owns its explicit transaction.
            if conn.get_execution_options().get("isolation_level") == "AUTOCOMMIT":
                return
            if not conn.connection.driver_connection.in_transaction:
                conn.exec_driver_sql("BEGIN")

        context.configure(
            connection=connection,
            target_metadata=database.metadata,
            render_as_batch=True,
            compare_type=True,
            transactional_ddl=True,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
