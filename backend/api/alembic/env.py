from logging.config import fileConfig
from pathlib import Path
import sys

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# Ensure Alembic resolves the app-local modules before any installed package
# or namespace package named "models".
APP_DIR = Path(__file__).resolve().parents[1]
APP_DIR_STR = str(APP_DIR)
if APP_DIR_STR not in sys.path:
    sys.path.insert(0, APP_DIR_STR)

from config import settings
from models.base import Base

# Import ORM modules explicitly so their tables are registered on Base.metadata.
from models import department  # noqa: F401
from models import department_manager  # noqa: F401
from models import department_policy  # noqa: F401
from models import drawing  # noqa: F401
from models import drawing_access_grant  # noqa: F401
from models import notification  # noqa: F401
from models import user  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Alembic은 sync 엔진을 쓰므로 async 드라이버 URL을 sync 드라이버로 치환.
# 런타임(FastAPI)은 asyncpg, Alembic은 psycopg.
sync_url = settings.DATABASE_URL.replace("+asyncpg", "+psycopg")
config.set_main_option("sqlalchemy.url", sync_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
