from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

from config import settings
from models import Base

engine = create_async_engine(settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

# create_all() only creates missing *tables*; it never adds columns to a table
# that already exists. These are the columns added after the first release, so
# an existing database file keeps working without being deleted.
_ADDED_COLUMNS = {
    "bookings": {
        "doctor_id": "VARCHAR",
        "patient_user_id": "VARCHAR",
        "reminder_sent": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "users": {
        "name": "VARCHAR",
    },
}


def _add_missing_columns(sync_conn):
    inspector = inspect(sync_conn)
    for table, columns in _ADDED_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)


async def get_session():
    async with AsyncSessionLocal() as session:
        yield session
