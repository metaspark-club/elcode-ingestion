"""Database schema and engine for durable operation records."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ingestion.settings import Settings

metadata = MetaData()
operations = Table(
    "operations",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=True),
    Column("operation_id", Text, nullable=False, unique=True),
    Column("request_id", Text, nullable=False, unique=True),
    Column("input_hash", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("cancel_requested", Boolean, nullable=False),
    Column("request", JSONB, nullable=False),
    Column("result", JSONB, nullable=True),
    Column("error", JSONB, nullable=True),
    Column("claimed_at", DateTime(timezone=True), nullable=True),
    Column("stage", String(64), nullable=True),
    Column("progress_percent", Integer, nullable=True),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)


def build_engine(settings: Settings) -> AsyncEngine:
    if not settings.database_url:
        raise ValueError("database_url is required for the postgres store")
    url = settings.database_url
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_async_engine(url)


async def create_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.execute(
            text("ALTER TABLE operations ADD COLUMN IF NOT EXISTS stage varchar(64)")
        )
        await connection.execute(
            text("ALTER TABLE operations ADD COLUMN IF NOT EXISTS progress_percent integer")
        )
        await connection.execute(
            text("ALTER TABLE operations ADD COLUMN IF NOT EXISTS claimed_at timestamptz")
        )
        await connection.execute(
            text(
                "ALTER TABLE operations ADD COLUMN IF NOT EXISTS "
                "attempts integer NOT NULL DEFAULT 0"
            )
        )
        await connection.execute(
            text(
                "UPDATE operations SET claimed_at = created_at, attempts = 1 "
                "WHERE status = 'running' AND claimed_at IS NULL"
            )
        )
