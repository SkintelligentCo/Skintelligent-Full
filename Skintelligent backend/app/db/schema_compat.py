from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.db.base import Base
from app.db import models as _models  # noqa: F401

logger = logging.getLogger(__name__)


_USER_COLUMN_DEFINITIONS = {
    "age_range": "VARCHAR(50) NULL",
    "gender": "VARCHAR(50) NULL",
    "birth_year": "INTEGER NULL",
}


def ensure_database_schema(engine: Engine) -> None:
    """Create missing tables and additive nullable user columns."""
    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    if not inspector.has_table("users"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("users")}
    missing_columns = [
        column_name
        for column_name in _USER_COLUMN_DEFINITIONS
        if column_name not in existing_columns
    ]

    if not missing_columns:
        return

    with engine.begin() as connection:
        for column_name in missing_columns:
            definition = _USER_COLUMN_DEFINITIONS[column_name]
            connection.execute(text(f"ALTER TABLE users ADD COLUMN {column_name} {definition}"))
            logger.warning("Added missing users.%s column to match the current schema.", column_name)
