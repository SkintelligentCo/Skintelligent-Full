from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_token(value: str) -> str:
    return value.strip().lower()


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    return normalized or None


def _infer_age_range_from_birth_year(birth_year: int | None) -> str | None:
    if birth_year is None:
        return None
    age = datetime.now(timezone.utc).year - birth_year
    if age < 18:
        return "under 18"
    if age <= 24:
        return "18-24"
    if age <= 34:
        return "25-34"
    if age <= 44:
        return "35-44"
    if age <= 54:
        return "45-54"
    return "55+"


class SkinType(StrEnum):
    DRY = "dry"
    COMBINATION = "combination"
    NORMAL = "normal"
    OILY = "oily"
    SENSITIVE = "sensitive"


class SkinSensitivity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very high"


class BudgetRange(StrEnum):
    LOW = "low"
    MID = "mid"
    HIGH = "high"
    LUXURY = "luxury"


class RoutineLevel(StrEnum):
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class UserBase(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str
    age_range: str | None = None
    gender: str | None = None
    birth_year: int | None = None

    @field_validator("email", mode="after")
    @classmethod
    def validate_email(cls, value: str) -> str:
        candidate = value.strip().lower()
        if "@" not in candidate or "." not in candidate.split("@")[-1]:
            raise ValueError("Invalid email address.")
        return candidate

    @field_validator("age_range", "gender", mode="after")
    @classmethod
    def normalize_optional_text_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("birth_year", mode="after")
    @classmethod
    def validate_birth_year(cls, value: int | None) -> int | None:
        if value is None:
            return None
        current_year = datetime.now(timezone.utc).year
        if value < 1900 or value > current_year:
            raise ValueError("Birth year must be between 1900 and the current year.")
        return value

    @model_validator(mode="after")
    def infer_age_range(self):
        if self.age_range is None and self.birth_year is not None:
            self.age_range = _infer_age_range_from_birth_year(self.birth_year)
        return self


class SkinProfileInput(BaseModel):
    skin_type: SkinType
    skin_tone: str | None = None
    skin_concerns: list[str] = Field(default_factory=list)
    skin_sensitivity: SkinSensitivity = SkinSensitivity.MEDIUM
    eye_color: str | None = None
    hair_color: str | None = None
    acne_prone: bool = False
    fragrance_allergy: bool = False
    ingredient_preferences: list[str] = Field(default_factory=list)
    ingredient_avoid: list[str] = Field(default_factory=list)
    preferred_product_types: list[str] = Field(default_factory=list)
    budget_range: BudgetRange = BudgetRange.MID
    routine_level: RoutineLevel = RoutineLevel.BASIC

    @field_validator(
        "skin_concerns",
        "ingredient_preferences",
        "ingredient_avoid",
        "preferred_product_types",
        mode="after",
    )
    @classmethod
    def normalize_lists(cls, values: list[str]) -> list[str]:
        return [_normalize_token(value) for value in values if value.strip()]


class SkinProfile(SkinProfileInput):
    profile_id: int
    user_id: int


class UserCreate(UserBase):
    password: str = Field(min_length=8)
    profile: SkinProfileInput | None = None


class RegisterRequest(UserBase):
    password: str = Field(min_length=8)
    profile: SkinProfileInput | None = None
    captcha_token: str | None = None
    website: str = Field(default="", max_length=255)
    form_started_at: datetime | None = None

    @field_validator("website", mode="after")
    @classmethod
    def normalize_website(cls, value: str) -> str:
        return value.strip()

    def to_user_create(self) -> UserCreate:
        return UserCreate(
            name=self.name,
            email=self.email,
            password=self.password,
            age_range=self.age_range,
            gender=self.gender,
            birth_year=self.birth_year,
            profile=self.profile,
        )


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    age_range: str | None = None
    gender: str | None = None
    birth_year: int | None = None
    password: str | None = Field(default=None, min_length=8)

    @field_validator("age_range", "gender", mode="after")
    @classmethod
    def normalize_optional_text_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("birth_year", mode="after")
    @classmethod
    def validate_birth_year(cls, value: int | None) -> int | None:
        if value is None:
            return None
        current_year = datetime.now(timezone.utc).year
        if value < 1900 or value > current_year:
            raise ValueError("Birth year must be between 1900 and the current year.")
        return value


class UserRecord(UserBase):
    user_id: int
    password_hash: str
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class UserPublic(UserBase):
    user_id: int
    created_at: datetime
    updated_at: datetime
    profile: SkinProfile | None = None


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    captcha_token: str | None = None

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        candidate = value.strip().lower()
        if "@" not in candidate or "." not in candidate.split("@")[-1]:
            raise ValueError("Invalid email address.")
        return candidate


class AuthResponse(BaseModel):
    user: UserPublic
    message: str


class AuthConfigResponse(BaseModel):
    turnstile_required: bool
    turnstile_site_key: str | None = None


class Ingredient(BaseModel):
    ingredient_id: int
    name: str
    benefits: list[str] = Field(default_factory=list)
    caution_flags: list[str] = Field(default_factory=list)

    @field_validator("name", mode="after")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return _normalize_token(value)


class Product(BaseModel):
    product_id: int
    product_name: str
    brand: str
    category: str
    price: float = Field(ge=0)
    description: str
    skin_types: list[str] = Field(default_factory=list)
    skin_concerns: list[str] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)
    free_from: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    irritation_risk: float = Field(ge=0, le=1)
    popularity_score: float = Field(ge=0, le=1)
    worth_the_hype_score: float = Field(ge=0, le=1)
    worth_the_hype_label: str
    review_sentiment_by_skin_type: dict[str, float] = Field(default_factory=dict)
    concern_sentiment: dict[str, float] = Field(default_factory=dict)

    @field_validator(
        "category",
        "skin_types",
        "skin_concerns",
        "ingredients",
        "free_from",
        "tags",
        mode="after",
    )
    @classmethod
    def normalize_fields(cls, value: str | list[str]) -> str | list[str]:
        if isinstance(value, str):
            return _normalize_token(value)
        return [_normalize_token(item) for item in value if item.strip()]


class SavedProduct(BaseModel):
    saved_id: int
    user_id: int
    product_id: int
    saved_date: datetime = Field(default_factory=utc_now)


class SaveProductRequest(BaseModel):
    product_id: int


class ScoreBreakdown(BaseModel):
    ingredient_match: float = Field(ge=0, le=1)
    skin_type_match: float = Field(ge=0, le=1)
    review_sentiment: float = Field(ge=0, le=1)
    popularity: float = Field(ge=0, le=1)
    worth_the_hype: float = Field(ge=0, le=1)


class RecommendationItem(BaseModel):
    product_id: int
    product_name: str
    rank: int
    final_score: float = Field(ge=0, le=1)
    score_breakdown: ScoreBreakdown
    reason_codes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    worth_the_hype: dict[str, str | float]


class RecommendationResponse(BaseModel):
    user_id: int
    generated_at: datetime = Field(default_factory=utc_now)
    recommendations: list[RecommendationItem] = Field(default_factory=list)


class RecommendationHistoryRecord(BaseModel):
    rec_id: int
    user_id: int
    product_id: int
    recommendation_score: float = Field(ge=0, le=1)
    reason_codes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    score_breakdown: ScoreBreakdown
    date_recommended: datetime = Field(default_factory=utc_now)


class ProductExplanation(BaseModel):
    user_id: int
    product_id: int
    product_name: str
    summary: str
    ingredient_match_explanation: str
    sentiment_summary: str
    skin_type_insight: str
    reason_codes: list[str]
    warnings: list[str]
    score_breakdown: ScoreBreakdown
    worth_the_hype: dict[str, str | float]


class PersonalizedProductSummary(BaseModel):
    product_id: int
    product_name: str
    brand: str
    category: str
    price: float = Field(ge=0)
    description: str
    ingredients: list[str] = Field(default_factory=list)
    final_score: float = Field(ge=0, le=1)
    reason_codes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    worth_the_hype: dict[str, str | float]
    saved: bool = False


class PersonalizedProductAnalysis(BaseModel):
    product: Product
    final_score: float = Field(ge=0, le=1)
    score_breakdown: ScoreBreakdown
    reason_codes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    worth_the_hype: dict[str, str | float]
    summary: str
    ingredient_match_explanation: str
    sentiment_summary: str
    skin_type_insight: str
    saved: bool = False
