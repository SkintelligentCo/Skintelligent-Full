from __future__ import annotations

from sqlalchemy import create_engine, inspect, text

from app.db.schema_compat import ensure_database_schema


def test_ensure_database_schema_adds_missing_user_columns_and_tables() -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE users (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name VARCHAR(100) NOT NULL,
                    email VARCHAR(255) NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )

    ensure_database_schema(engine)

    inspector = inspect(engine)
    user_columns = {column["name"] for column in inspector.get_columns("users")}

    assert {"age_range", "gender", "birth_year"}.issubset(user_columns)
    assert inspector.has_table("auth_sessions")
    assert inspector.has_table("auth_rate_limits")


def test_ensure_database_schema_is_safe_when_columns_already_exist() -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE users (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name VARCHAR(100) NOT NULL,
                    email VARCHAR(255) NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    age_range VARCHAR(50) NULL,
                    gender VARCHAR(50) NULL,
                    birth_year INTEGER NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )

    ensure_database_schema(engine)

    inspector = inspect(engine)
    user_columns = [column["name"] for column in inspector.get_columns("users")]

    assert user_columns.count("birth_year") == 1
