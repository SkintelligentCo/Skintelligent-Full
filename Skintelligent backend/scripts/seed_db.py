#!/usr/bin/env python3
"""
Seed the Skintelligent database from Sephora Kaggle CSV files.

Run from the project root:
    python scripts/seed_db.py
    python scripts/seed_db.py --data-dir ~/Desktop/sephora-data
    python scripts/seed_db.py --reset   # truncate tables and reseed

Requires SKINTELLIGENT_DATABASE_URL in environment or a .env file.
"""
from __future__ import annotations

import argparse
import ast
import csv
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

# ── make sure the project root is on the path ────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# load .env before importing app (pydantic-settings picks it up automatically,
# but dotenv is not installed; we do a minimal manual parse)
_env_file = ROOT / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _, _val = _line.partition("=")
            os.environ.setdefault(_key.strip(), _val.strip().strip('"').strip("'"))

from sqlalchemy import text, update
from sqlalchemy.dialects.mysql import insert as mysql_insert

from app.db.base import Base
from app.db.models import (
    IngredientTable,
    ProductIngredientTable,
    ProductTable,
    ReviewTable,
)
from app.db.session import get_engine

# ── constants ─────────────────────────────────────────────────────────────────

DEFAULT_DATA_DIR = Path.home() / "Desktop" / "sephora-data"

REVIEW_FILES = [
    "reviews_0-250.csv",
    "reviews_250-500.csv",
    "reviews_500-750.csv",
    "reviews_750-1250.csv",
    "reviews_1250-end.csv",
]

# Highlights substrings → canonical skin type tokens
SKIN_TYPE_HINTS: list[tuple[str, list[str]]] = [
    ("best for dry, combo, normal skin", ["dry", "combination", "normal"]),
    ("best for oily, combo, normal skin", ["oily", "combination", "normal"]),
    ("best for dry skin",                 ["dry"]),
    ("best for oily skin",                ["oily"]),
    ("best for combination skin",         ["combination"]),
    ("best for sensitive skin",           ["sensitive"]),
    ("best for normal skin",              ["normal"]),
    ("for all skin types",                ["dry", "combination", "normal", "oily", "sensitive"]),
]

# Highlights substrings → skin concern tokens
CONCERN_HINTS: dict[str, str] = {
    "good for: acne":           "acne",
    "good for: blemish":        "blemishes",
    "good for: anti-aging":     "anti-aging",
    "good for: aging":          "anti-aging",
    "good for: wrinkle":        "wrinkles",
    "good for: dark spot":      "dark spots",
    "good for: dryness":        "dryness",
    "good for: pore":           "pores",
    "good for: redness":        "redness",
    "good for: uneven texture": "uneven texture",
    "good for: brightening":    "brightening",
    "good for: damage":         "damage",
}

# Highlights substrings → free-from tokens
FREE_FROM_HINTS: dict[str, str] = {
    "fragrance free":   "fragrance",
    "fragrance-free":   "fragrance",
    "alcohol free":     "alcohol",
    "alcohol-free":     "alcohol",
    "gluten free":      "gluten",
    "gluten-free":      "gluten",
    "oil free":         "oil",
    "oil-free":         "oil",
    "paraben free":     "parabens",
    "paraben-free":     "parabens",
    "sulfate free":     "sulfates",
    "sulfate-free":     "sulfates",
    "cruelty-free":     "cruelty-free",
}

# Ingredient substrings known to be common irritants (lowercase)
IRRITANT_TOKENS = frozenset(
    [
        "alcohol denat",
        "sd alcohol",
        "parfum",
        "fragrance",
        "limonene",
        "linalool",
        "citronellol",
        "geraniol",
        "eugenol",
        "citral",
        "coumarin",
        "benzyl alcohol",
        "benzyl benzoate",
        "benzyl salicylate",
        "cinnamal",
        "isoeugenol",
        "farnesol",
        "sodium lauryl sulfate",
        "methylisothiazolinone",
        "methylchloroisothiazolinone",
        "formaldehyde",
        "dmdm hydantoin",
        "imidazolidinyl urea",
    ]
)

# Ingredient substrings with beneficial associations (lowercase)
BENEFICIAL_TOKENS: dict[str, list[str]] = {
    "hyaluronic acid":   ["hydration", "plumping"],
    "niacinamide":       ["brightening", "pore-minimizing", "oil control"],
    "retinol":           ["anti-aging", "cell turnover"],
    "vitamin c":         ["brightening", "antioxidant"],
    "ascorbic acid":     ["brightening", "antioxidant"],
    "salicylic acid":    ["acne", "exfoliation"],
    "glycolic acid":     ["exfoliation", "brightening"],
    "lactic acid":       ["exfoliation", "hydration"],
    "ceramide":          ["barrier repair", "hydration"],
    "peptide":           ["anti-aging", "firming"],
    "squalane":          ["hydration", "barrier support"],
    "zinc oxide":        ["sun protection", "soothing"],
    "titanium dioxide":  ["sun protection"],
    "centella asiatica": ["soothing", "healing"],
    "green tea":         ["antioxidant", "soothing"],
    "vitamin e":         ["antioxidant", "moisturizing"],
    "tocopherol":        ["antioxidant", "moisturizing"],
    "collagen":          ["anti-aging", "firming"],
    "allantoin":         ["soothing", "healing"],
    "panthenol":         ["hydration", "soothing"],
}

BATCH_SIZE = 500

# ── helpers ───────────────────────────────────────────────────────────────────

def log(msg: str) -> None:
    print(msg, flush=True)


def parse_python_list(raw: str) -> list[str]:
    """Parse a Python list literal string (as stored in the CSV)."""
    if not raw or raw.strip() in ("", "nan", "[]"):
        return []
    try:
        result = ast.literal_eval(raw.strip())
        if isinstance(result, list):
            return [str(item).strip() for item in result if str(item).strip()]
    except Exception:
        pass
    return []


def parse_ingredient_names(raw: str) -> list[str]:
    """
    Parse the ingredients field from product_info.csv.

    The field is a Python list where each element is either:
    - A "Product Name:" section header  → skip
    - A comma-separated string of ingredient names  → split and collect

    Returns a deduplicated, ordered list of clean ingredient names.
    """
    entries = parse_python_list(raw)
    seen: set[str] = set()
    result: list[str] = []
    for entry in entries:
        if entry.endswith(":"):        # section header — skip
            continue
        for part in entry.split(","):
            name = part.strip()
            if not name:
                continue
            key = name.lower()
            if key not in seen:
                seen.add(key)
                result.append(name)
    return result


def parse_highlights(raw: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """
    Parse the highlights field into (skin_types, skin_concerns, free_from, tags).
    """
    items = parse_python_list(raw)
    skin_types: list[str] = []
    skin_concerns: list[str] = []
    free_from: list[str] = []
    tags: list[str] = []

    for item in items:
        lower = item.lower()
        matched = False

        for hint, types in SKIN_TYPE_HINTS:
            if hint in lower:
                for t in types:
                    if t not in skin_types:
                        skin_types.append(t)
                matched = True
                break

        if not matched:
            for hint, concern in CONCERN_HINTS.items():
                if hint in lower:
                    if concern not in skin_concerns:
                        skin_concerns.append(concern)
                    matched = True
                    break

        if not matched:
            for hint, token in FREE_FROM_HINTS.items():
                if hint in lower:
                    if token not in free_from:
                        free_from.append(token)
                    matched = True
                    break

        if not matched:
            tags.append(item.lower())

    return skin_types, skin_concerns, free_from, tags


def compute_irritation_risk(ingredient_names: list[str]) -> float:
    """Simple irritation-risk score: fraction of ingredients matching known irritants."""
    if not ingredient_names:
        return 0.0
    count = sum(
        1
        for name in ingredient_names
        if any(token in name.lower() for token in IRRITANT_TOKENS)
    )
    return round(min(count / len(ingredient_names), 1.0), 4)


def ingredient_benefits_and_flags(name: str) -> tuple[list[str], list[str]]:
    """Return (benefits, caution_flags) for a single ingredient name."""
    lower = name.lower()
    benefits: list[str] = []
    for token, benefit_list in BENEFICIAL_TOKENS.items():
        if token in lower:
            benefits = benefit_list
            break
    caution_flags: list[str] = []
    for token in IRRITANT_TOKENS:
        if token in lower:
            caution_flags = ["potential irritant"]
            break
    return benefits, caution_flags


def compute_worth_the_hype(
    popularity_score: float, rating: float
) -> tuple[float, str]:
    """
    Return (worth_the_hype_score, worth_the_hype_label).

    Labels:
    - "lives up to hype"  — high popularity AND high rating
    - "overhyped"         — high popularity BUT low rating
    - "hidden gem"        — low popularity BUT high rating
    - "average"           — everything else
    """
    wth_score = round(rating / 5.0, 4)
    if popularity_score >= 0.5 and rating >= 4.0:
        label = "lives up to hype"
    elif popularity_score >= 0.5 and rating < 3.5:
        label = "overhyped"
    elif popularity_score < 0.3 and rating >= 4.0:
        label = "hidden gem"
    else:
        label = "average"
    return wth_score, label


def _safe_float(value: str, default: float = 0.0) -> float:
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _safe_int(value: str, default: int = 0) -> int:
    try:
        v = float(value)
        return int(v)
    except (ValueError, TypeError):
        return default


def _safe_bool(value: str) -> bool | None:
    if value in ("", "nan", None):
        return None
    try:
        return bool(int(float(value)))
    except (ValueError, TypeError):
        return None


def _safe_date(value: str) -> datetime | None:
    if not value or value.strip() in ("", "nan"):
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    return None


# ── seeding steps ─────────────────────────────────────────────────────────────

def seed_products(
    conn,
    data_dir: Path,
) -> tuple[dict[str, int], dict[int, list[str]]]:
    """
    Insert all products from product_info.csv.

    Returns:
        sephora_id_map  – {sephora_product_id: db_product_id}
        product_ings    – {db_product_id: [ingredient_name, ...]}
    """
    csv_path = data_dir / "product_info.csv"
    log(f"  Reading {csv_path} …")

    rows: list[dict] = []
    with open(csv_path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    log(f"  Found {len(rows):,} products. Computing scores …")

    # Normalise loves_count for popularity score
    loves_counts = [_safe_float(r.get("loves_count", "0")) for r in rows]
    max_loves = max(loves_counts) if loves_counts else 1.0

    product_rows: list[dict] = []
    product_ingredients_raw: list[tuple[str, list[str]]] = []  # (sephora_id, [names])

    for i, row in enumerate(rows):
        sephora_id = row["product_id"].strip()
        ingredient_names = parse_ingredient_names(row.get("ingredients", ""))
        skin_types, skin_concerns, free_from, tags = parse_highlights(
            row.get("highlights", "")
        )
        rating = _safe_float(row.get("rating", "0"), 0.0)
        loves = _safe_float(row.get("loves_count", "0"), 0.0)
        popularity = round(loves / max_loves, 4) if max_loves else 0.0
        irritation = compute_irritation_risk(ingredient_names)
        wth_score, wth_label = compute_worth_the_hype(popularity, rating)

        # Synthesise description from available fields
        desc_parts = [
            row.get("brand_name", "").strip(),
            row.get("product_name", "").strip(),
        ]
        for field in ("size", "secondary_category", "tertiary_category", "variation_desc"):
            part = row.get(field, "").strip()
            if part:
                desc_parts.append(part)
        description = " · ".join(p for p in desc_parts if p) or "No description available."

        category = (row.get("primary_category") or "uncategorized").strip().lower()

        product_rows.append(
            {
                "sephora_product_id": sephora_id,
                "product_name": (row.get("product_name") or "").strip()[:255],
                "brand": (row.get("brand_name") or "").strip()[:120],
                "category": category[:64],
                "price": _safe_float(row.get("price_usd", "0"), 0.0),
                "description": description,
                "skin_types": skin_types,
                "skin_concerns": skin_concerns,
                "ingredients": [n[:120] for n in ingredient_names],
                "free_from": free_from,
                "tags": tags,
                "irritation_risk": irritation,
                "popularity_score": popularity,
                "worth_the_hype_score": wth_score,
                "worth_the_hype_label": wth_label,
                "review_sentiment_by_skin_type": {},
                "concern_sentiment": {},
            }
        )
        product_ingredients_raw.append((sephora_id, ingredient_names))

    log(f"  Inserting {len(product_rows):,} products in batches …")
    for start in range(0, len(product_rows), BATCH_SIZE):
        batch = product_rows[start : start + BATCH_SIZE]
        stmt = mysql_insert(ProductTable).values(batch)
        stmt = stmt.on_duplicate_key_update(
            product_name=stmt.inserted.product_name,
            brand=stmt.inserted.brand,
            price=stmt.inserted.price,
        )
        conn.execute(stmt)
    conn.commit()

    # Fetch back the sephora_id → db_id mapping
    result = conn.execute(
        text("SELECT product_id, sephora_product_id FROM products WHERE sephora_product_id IS NOT NULL")
    )
    sephora_id_map: dict[str, int] = {row[1]: row[0] for row in result}
    log(f"  Mapped {len(sephora_id_map):,} products.")

    # Translate ingredient list to use db product_ids
    product_ings: dict[int, list[str]] = {}
    for sephora_id, names in product_ingredients_raw:
        db_id = sephora_id_map.get(sephora_id)
        if db_id is not None:
            product_ings[db_id] = names

    return sephora_id_map, product_ings


def seed_ingredients(conn, product_ings: dict[int, list[str]]) -> None:
    """
    Populate ingredients and product_ingredients tables.

    product_ings: {db_product_id: [ingredient_name, ...]}
    """
    # Collect all unique ingredient names
    all_names: dict[str, tuple[list[str], list[str]]] = {}  # name → (benefits, flags)
    for names in product_ings.values():
        for name in names:
            key = name.strip()[:120]
            if key and key not in all_names:
                benefits, flags = ingredient_benefits_and_flags(key)
                all_names[key] = (benefits, flags)

    log(f"  Inserting {len(all_names):,} unique ingredients …")
    ing_rows = [
        {
            "name": name,
            "benefits": benefits,
            "caution_flags": flags,
        }
        for name, (benefits, flags) in all_names.items()
    ]
    for start in range(0, len(ing_rows), BATCH_SIZE):
        batch = ing_rows[start : start + BATCH_SIZE]
        stmt = mysql_insert(IngredientTable).values(batch)
        stmt = stmt.on_duplicate_key_update(name=stmt.inserted.name)  # no-op on dup
        conn.execute(stmt)
    conn.commit()

    # Fetch name → ingredient_id map
    result = conn.execute(text("SELECT ingredient_id, name FROM ingredients"))
    name_to_id: dict[str, int] = {row[1]: row[0] for row in result}
    log(f"  Loaded {len(name_to_id):,} ingredient IDs.")

    # Build junction rows
    junction_rows: list[dict] = []
    for db_product_id, names in product_ings.items():
        for name in names:
            ing_id = name_to_id.get(name.strip()[:120])
            if ing_id is not None:
                junction_rows.append(
                    {"product_id": db_product_id, "ingredient_id": ing_id}
                )

    log(f"  Inserting {len(junction_rows):,} product–ingredient links …")
    for start in range(0, len(junction_rows), BATCH_SIZE):
        batch = junction_rows[start : start + BATCH_SIZE]
        stmt = mysql_insert(ProductIngredientTable).values(batch)
        stmt = stmt.on_duplicate_key_update(product_id=stmt.inserted.product_id)
        conn.execute(stmt)
    conn.commit()


def seed_reviews(
    conn,
    data_dir: Path,
    sephora_id_map: dict[str, int],
) -> None:
    """Load all review CSV files into the reviews table."""
    total = 0
    skipped = 0

    for filename in REVIEW_FILES:
        csv_path = data_dir / filename
        if not csv_path.exists():
            log(f"  WARNING: {csv_path} not found — skipping.")
            continue

        log(f"  Reading {csv_path} …")
        review_rows: list[dict] = []

        with open(csv_path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                sephora_id = (row.get("product_id") or "").strip()
                db_product_id = sephora_id_map.get(sephora_id)
                if db_product_id is None:
                    skipped += 1
                    continue

                title = (row.get("review_title") or "").strip()
                review_rows.append(
                    {
                        "product_id": db_product_id,
                        "author_id": str(row.get("author_id", "")).strip()[:64],
                        "rating": _safe_int(row.get("rating", "0"), 0),
                        "is_recommended": _safe_bool(row.get("is_recommended", "")),
                        "helpfulness": _safe_float(row.get("helpfulness", "")) or None,
                        "total_feedback_count": _safe_int(
                            row.get("total_feedback_count", "0"), 0
                        ),
                        "total_neg_feedback_count": _safe_int(
                            row.get("total_neg_feedback_count", "0"), 0
                        ),
                        "total_pos_feedback_count": _safe_int(
                            row.get("total_pos_feedback_count", "0"), 0
                        ),
                        "submission_time": _safe_date(row.get("submission_time", "")),
                        "review_text": row.get("review_text") or None,
                        "review_title": title[:255] if title else None,
                        "skin_tone": (row.get("skin_tone") or "").strip()[:64] or None,
                        "eye_color": (row.get("eye_color") or "").strip()[:64] or None,
                        "skin_type": (row.get("skin_type") or "").strip()[:64] or None,
                        "hair_color": (row.get("hair_color") or "").strip()[:64] or None,
                    }
                )

        log(f"    {len(review_rows):,} reviews to insert …")
        for start in range(0, len(review_rows), BATCH_SIZE):
            batch = review_rows[start : start + BATCH_SIZE]
            conn.execute(mysql_insert(ReviewTable).values(batch))
        conn.commit()
        total += len(review_rows)

    log(f"  Reviews total: {total:,} inserted, {skipped:,} skipped (unknown product).")


def update_product_sentiments(conn) -> None:
    """
    Compute review_sentiment_by_skin_type per product from the reviews table
    and write it back to products.

    sentiment = avg(rating) / 5 per skin_type, rounded to 4 dp.
    """
    log("  Computing review sentiment by skin type …")
    result = conn.execute(
        text(
            """
            SELECT product_id, skin_type, AVG(rating) AS avg_rating
            FROM reviews
            WHERE skin_type IS NOT NULL AND skin_type != ''
            GROUP BY product_id, skin_type
            """
        )
    )
    sentiments: dict[int, dict[str, float]] = defaultdict(dict)
    for product_id, skin_type, avg_rating in result:
        sentiments[product_id][skin_type.lower()] = round(float(avg_rating) / 5.0, 4)

    log(f"  Updating {len(sentiments):,} products with sentiment data …")
    for product_id, sentiment_map in sentiments.items():
        conn.execute(
            update(ProductTable)
            .where(ProductTable.product_id == product_id)
            .values(review_sentiment_by_skin_type=sentiment_map)
        )
    conn.commit()


def reset_tables(conn) -> None:
    """Truncate all seeded tables in FK-safe order."""
    log("  Resetting tables …")
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
    for table in ("reviews", "product_ingredients", "products", "ingredients"):
        conn.execute(text(f"TRUNCATE TABLE `{table}`"))
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    conn.commit()


# ── entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the Skintelligent database.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Directory containing Sephora CSV files (default: {DEFAULT_DATA_DIR})",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate all seeded tables before loading (idempotent re-seed).",
    )
    args = parser.parse_args()

    data_dir: Path = args.data_dir.expanduser().resolve()
    if not data_dir.exists():
        sys.exit(f"ERROR: Data directory not found: {data_dir}")

    log("=== Skintelligent DB Seed ===")
    log(f"Data dir  : {data_dir}")

    engine = get_engine()
    log(f"Database  : {engine.url}")

    # Create all tables (no-op if they already exist)
    log("\n[1/6] Creating tables …")
    Base.metadata.create_all(engine)
    log("  Done.")

    with engine.connect() as conn:
        if args.reset:
            log("\n[--reset] Truncating seeded tables …")
            reset_tables(conn)

        log("\n[2/6] Seeding products …")
        sephora_id_map, product_ings = seed_products(conn, data_dir)

        log("\n[3/6] Seeding ingredients + product_ingredients …")
        seed_ingredients(conn, product_ings)

        log("\n[4/6] Seeding reviews …")
        seed_reviews(conn, data_dir, sephora_id_map)

        log("\n[5/6] Back-filling product sentiment scores from reviews …")
        update_product_sentiments(conn)

    log("\n[6/6] All done.")


if __name__ == "__main__":
    main()
