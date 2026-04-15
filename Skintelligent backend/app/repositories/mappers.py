from __future__ import annotations

import json
from datetime import datetime, timezone

from app.db.models import (
    IngredientTable,
    ProductTable,
    RecommendationHistoryTable,
    SavedProductTable,
    SkinProfileTable,
    UserTable,
)
from app.models.schemas import (
    Ingredient,
    Product,
    RecommendationHistoryRecord,
    SavedProduct,
    ScoreBreakdown,
    SkinProfile,
    UserRecord,
)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_json_field(value, fallback):
    if value is None:
        return fallback
    if isinstance(value, type(fallback)):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return fallback
        return parsed if isinstance(parsed, type(fallback)) else fallback
    return fallback


def to_user_record(user: UserTable) -> UserRecord:
    return UserRecord(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        password_hash=user.password_hash,
        age_range=user.age_range,
        gender=user.gender,
        birth_year=user.birth_year,
        created_at=ensure_utc(user.created_at),
        updated_at=ensure_utc(user.updated_at),
    )


def to_skin_profile(profile: SkinProfileTable) -> SkinProfile:
    return SkinProfile(
        profile_id=profile.profile_id,
        user_id=profile.user_id,
        skin_type=profile.skin_type,
        skin_tone=profile.skin_tone,
        skin_concerns=parse_json_field(profile.skin_concerns, []),
        skin_sensitivity=profile.skin_sensitivity,
        eye_color=profile.eye_color,
        hair_color=profile.hair_color,
        acne_prone=profile.acne_prone,
        fragrance_allergy=profile.fragrance_allergy,
        ingredient_preferences=parse_json_field(profile.ingredient_preferences, []),
        ingredient_avoid=parse_json_field(profile.ingredient_avoid, []),
        preferred_product_types=parse_json_field(profile.preferred_product_types, []),
        budget_range=profile.budget_range,
        routine_level=profile.routine_level,
    )


def to_ingredient(ingredient: IngredientTable) -> Ingredient:
    return Ingredient(
        ingredient_id=ingredient.ingredient_id,
        name=ingredient.name,
        benefits=parse_json_field(ingredient.benefits, []),
        caution_flags=parse_json_field(ingredient.caution_flags, []),
    )


def to_product(product: ProductTable) -> Product:
    return Product(
        product_id=product.product_id,
        product_name=product.product_name,
        brand=product.brand,
        category=product.category,
        price=product.price,
        description=product.description,
        skin_types=parse_json_field(product.skin_types, []),
        skin_concerns=parse_json_field(product.skin_concerns, []),
        ingredients=parse_json_field(product.ingredients, []),
        free_from=parse_json_field(product.free_from, []),
        tags=parse_json_field(product.tags, []),
        irritation_risk=product.irritation_risk,
        popularity_score=product.popularity_score,
        worth_the_hype_score=product.worth_the_hype_score,
        worth_the_hype_label=product.worth_the_hype_label,
        review_sentiment_by_skin_type=parse_json_field(product.review_sentiment_by_skin_type, {}),
        concern_sentiment=parse_json_field(product.concern_sentiment, {}),
    )


def to_saved_product(record: SavedProductTable) -> SavedProduct:
    return SavedProduct(
        saved_id=record.saved_id,
        user_id=record.user_id,
        product_id=record.product_id,
        saved_date=ensure_utc(record.saved_date),
    )


def to_recommendation_history(record: RecommendationHistoryTable) -> RecommendationHistoryRecord:
    return RecommendationHistoryRecord(
        rec_id=record.rec_id,
        user_id=record.user_id,
        product_id=record.product_id,
        recommendation_score=record.recommendation_score,
        reason_codes=parse_json_field(record.reason_codes, []),
        warnings=parse_json_field(record.warnings, []),
        score_breakdown=ScoreBreakdown.model_validate(parse_json_field(record.score_breakdown, {})),
        date_recommended=ensure_utc(record.date_recommended),
    )
