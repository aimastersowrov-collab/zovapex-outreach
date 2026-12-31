from alembic import context
from sqlalchemy import create_engine

from zovapex.core.config import get_settings
from zovapex.models import Base

url = get_settings().migration_database_url
if not url:
    raise SystemExit("Set ZOVAPEX_MIGRATION_DATABASE_URL to the table owner's connection URL.")

with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
