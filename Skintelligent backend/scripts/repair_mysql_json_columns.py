#!/usr/bin/env python3
"""
Repair double-encoded JSON values in MySQL JSON columns.

This is a one-off migration helper for databases seeded before the JSON
serialization fix in seed_db.py. It rewrites JSON-string values like "[]"
or "{\"dry\": 0.7}" into real JSON arrays/objects so the current backend
can read them as Python list/dict values.

Run from the project root:
    python scripts/repair_mysql_json_columns.py
    python scripts/repair_mysql_json_columns.py --dry-run

Requires SKINTELLIGENT_DATABASE_URL in environment or a .env file.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_env_file = ROOT / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _, _val = _line.partition("=")
            os.environ.setdefault(_key.strip(), _val.strip().strip('"').strip("'"))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import IngredientTable, ProductTable
from app.db.session import get_engine


ProductNormalizer = Callable[[Any], list[str] | dict[str, float]]
IngredientNormalizer = Callable[[Any], list[str]]


def log(message: str) -> None:
    print(message, flush=True)


def _decode_json_string(value: Any) -> Any:
    current = value
    while isinstance(current, str):
        candidate = current.strip()
        if not candidate:
            break
        try:
            current = json.loads(candidate)
        except json.JSONDecodeError:
            break
    return current


def _normalize_list(value: Any) -> list[str]:
    decoded = _decode_json_string(value)
    if decoded in (None, ""):
        return []
    if isinstance(decoded, list):
        return [str(item) for item in decoded]
    raise ValueError(f"Expected list-compatible JSON value, got {type(decoded).__name__}: {decoded!r}")


def _normalize_dict(value: Any) -> dict[str, float]:
    decoded = _decode_json_string(value)
    if decoded in (None, ""):
        return {}
    if isinstance(decoded, dict):
        normalized: dict[str, float] = {}
        for key, raw in decoded.items():
            normalized[str(key)] = float(raw)
        return normalized
    raise ValueError(f"Expected dict-compatible JSON value, got {type(decoded).__name__}: {decoded!r}")


def _repair_products(session: Session) -> tuple[int, int]:
    products = session.scalars(select(ProductTable)).all()
    changed = 0
    inspected = len(products)

    for product in products:
        updates: dict[str, Any] = {}
        for field in ("skin_types", "skin_concerns", "ingredients", "free_from", "tags"):
            normalized = _normalize_list(getattr(product, field))
            if getattr(product, field) != normalized:
                updates[field] = normalized

        for field in ("review_sentiment_by_skin_type", "concern_sentiment"):
            normalized = _normalize_dict(getattr(product, field))
            if getattr(product, field) != normalized:
                updates[field] = normalized

        if updates:
            for field, value in updates.items():
                setattr(product, field, value)
            changed += 1

    return inspected, changed


def _repair_ingredients(session: Session) -> tuple[int, int]:
    ingredients = session.scalars(select(IngredientTable)).all()
    changed = 0
    inspected = len(ingredients)

    for ingredient in ingredients:
        updates: dict[str, Any] = {}
        for field in ("benefits", "caution_flags"):
            normalized = _normalize_list(getattr(ingredient, field))
            if getattr(ingredient, field) != normalized:
                updates[field] = normalized

        if updates:
            for field, value in updates.items():
                setattr(ingredient, field, value)
            changed += 1

    return inspected, changed


def main() -> None:
    parser = argparse.ArgumentParser(description="Repair double-encoded MySQL JSON columns.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and report changes without committing them.",
    )
    args = parser.parse_args()

    engine = get_engine()
    log("=== Skintelligent JSON Repair ===")
    log(f"Database  : {engine.url}")
    log(f"Mode      : {'dry-run' if args.dry_run else 'write'}")

    with Session(engine, autoflush=False, autocommit=False, expire_on_commit=False) as session:
        try:
            product_inspected, product_changed = _repair_products(session)
            ingredient_inspected, ingredient_changed = _repair_ingredients(session)

            log(f"Products  : {product_changed:,} changed / {product_inspected:,} inspected")
            log(f"Ingredients: {ingredient_changed:,} changed / {ingredient_inspected:,} inspected")

            if args.dry_run:
                session.rollback()
                log("Dry run complete. No changes committed.")
            else:
                session.commit()
                log("Repair complete. Changes committed.")
        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    main()
