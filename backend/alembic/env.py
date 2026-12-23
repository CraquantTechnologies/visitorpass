from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.models import Base
from app.settings import get_settings

config = context.config
if config.config_file_name is not None:
    # Keep the app's loggers on: the tests migrate and then run the app in one process.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str:
    """Migrations run as the schema owner, never as the restricted app role.

    The test setup passes its own URL in config.attributes; otherwise the URL comes from
    MIGRATION_DATABASE_URL, never from alembic.ini.
    """
    url = config.attributes.get("database_url")
    if isinstance(url, str):
        return url
    migration_url = get_settings().migration_database_url
    if migration_url is None:
        raise RuntimeError("MIGRATION_DATABASE_URL is not set; see .env.example")
    return migration_url.get_secret_value()


database_url = _database_url()


def run_migrations_offline() -> None:
    """Print the SQL instead of running it (alembic upgrade head --sql)."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
