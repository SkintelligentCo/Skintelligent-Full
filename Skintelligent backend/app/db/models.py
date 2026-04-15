from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UserTable(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    age_range: Mapped[str | None] = mapped_column(String(50), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(50), nullable=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    profile: Mapped[SkinProfileTable | None] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    sessions: Mapped[list[AuthSessionTable]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class SkinProfileTable(Base):
    __tablename__ = "user_skin_profile"

    profile_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), unique=True, index=True)
    skin_type: Mapped[str] = mapped_column(String(32))
    skin_tone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    skin_concerns: Mapped[list[str]] = mapped_column(JSON, default=list)
    skin_sensitivity: Mapped[str] = mapped_column(String(32), default="medium")
    eye_color: Mapped[str | None] = mapped_column(String(50), nullable=True)
    hair_color: Mapped[str | None] = mapped_column(String(50), nullable=True)
    acne_prone: Mapped[bool] = mapped_column(Boolean, default=False)
    fragrance_allergy: Mapped[bool] = mapped_column(Boolean, default=False)
    ingredient_preferences: Mapped[list[str]] = mapped_column(JSON, default=list)
    ingredient_avoid: Mapped[list[str]] = mapped_column(JSON, default=list)
    preferred_product_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    budget_range: Mapped[str] = mapped_column(String(32), default="mid")
    routine_level: Mapped[str] = mapped_column(String(32), default="basic")

    user: Mapped[UserTable] = relationship(back_populates="profile")


class IngredientTable(Base):
    __tablename__ = "ingredients"

    ingredient_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    benefits: Mapped[list[str]] = mapped_column(JSON, default=list)
    caution_flags: Mapped[list[str]] = mapped_column(JSON, default=list)


class ProductTable(Base):
    __tablename__ = "products"

    product_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # Original Sephora product ID (e.g. "P473671") used to cross-reference CSV data
    sephora_product_id: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True, index=True)
    product_name: Mapped[str] = mapped_column(String(255), index=True)
    brand: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    price: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text)
    skin_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    skin_concerns: Mapped[list[str]] = mapped_column(JSON, default=list)
    ingredients: Mapped[list[str]] = mapped_column(JSON, default=list)
    free_from: Mapped[list[str]] = mapped_column(JSON, default=list)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    irritation_risk: Mapped[float] = mapped_column(Float)
    popularity_score: Mapped[float] = mapped_column(Float)
    worth_the_hype_score: Mapped[float] = mapped_column(Float)
    worth_the_hype_label: Mapped[str] = mapped_column(String(64))
    review_sentiment_by_skin_type: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    concern_sentiment: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)

    product_ingredient_links: Mapped[list[ProductIngredientTable]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )
    reviews: Mapped[list[ReviewTable]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )


class SavedProductTable(Base):
    __tablename__ = "saved_products"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_saved_user_product"),)

    saved_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.product_id"), index=True)
    saved_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RecommendationHistoryTable(Base):
    __tablename__ = "recommendation_history"

    rec_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.product_id"), index=True)
    recommendation_score: Mapped[float] = mapped_column(Float)
    reason_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    score_breakdown: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    date_recommended: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class AuthSessionTable(Base):
    __tablename__ = "auth_sessions"

    session_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped[UserTable] = relationship(back_populates="sessions")


class AuthRateLimitTable(Base):
    __tablename__ = "auth_rate_limits"
    __table_args__ = (
        UniqueConstraint("action", "identifier", "source_ip", name="uq_auth_rate_limit_scope"),
    )

    rate_limit_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    identifier: Mapped[str] = mapped_column(String(255), index=True)
    source_ip: Mapped[str] = mapped_column(String(64), index=True)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductIngredientTable(Base):
    """Junction table linking products to their parsed ingredients."""

    __tablename__ = "product_ingredients"
    __table_args__ = (
        UniqueConstraint("product_id", "ingredient_id", name="uq_product_ingredient"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.product_id"), index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.ingredient_id"), index=True)

    product: Mapped[ProductTable] = relationship(back_populates="product_ingredient_links")
    ingredient: Mapped[IngredientTable] = relationship()


class ReviewTable(Base):
    """User reviews sourced from the Sephora Kaggle dataset."""

    __tablename__ = "reviews"

    review_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.product_id"), index=True)
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    is_recommended: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    helpfulness: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_feedback_count: Mapped[int] = mapped_column(Integer, default=0)
    total_neg_feedback_count: Mapped[int] = mapped_column(Integer, default=0)
    total_pos_feedback_count: Mapped[int] = mapped_column(Integer, default=0)
    submission_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    skin_tone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    eye_color: Mapped[str | None] = mapped_column(String(64), nullable=True)
    skin_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hair_color: Mapped[str | None] = mapped_column(String(64), nullable=True)

    product: Mapped[ProductTable] = relationship(back_populates="reviews")
