from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, desc, insert, select
from sqlalchemy.orm import Session

from app.db.models import RecommendationHistoryTable, SavedProductTable, SkinProfileTable, UserTable
from app.models.schemas import RecommendationHistoryRecord, SavedProduct, SkinProfile, SkinProfileInput, UserRecord, UserUpdate
from app.repositories.mappers import to_recommendation_history, to_saved_product, to_skin_profile, to_user_record


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_users(self) -> list[UserRecord]:
        users = self.session.scalars(select(UserTable).order_by(UserTable.user_id)).all()
        return [to_user_record(user) for user in users]

    def get_user(self, user_id: int) -> UserRecord | None:
        user = self.session.get(UserTable, user_id)
        return to_user_record(user) if user else None

    def get_user_by_email(self, email: str) -> UserRecord | None:
        statement = select(UserTable).where(UserTable.email == email.strip().lower())
        user = self.session.scalar(statement)
        return to_user_record(user) if user else None

    def create_user(
        self,
        *,
        name: str,
        email: str,
        password_hash: str,
        age_range: str | None,
        gender: str | None,
        birth_year: int | None,
    ) -> UserRecord:
        now = datetime.now(timezone.utc)
        user = UserTable(
            name=name,
            email=email,
            password_hash=password_hash,
            age_range=age_range,
            gender=gender,
            birth_year=birth_year,
            created_at=now,
            updated_at=now,
        )
        self.session.add(user)
        self.session.commit()
        self.session.refresh(user)
        return to_user_record(user)

    def update_user(self, user_id: int, payload: UserUpdate, *, password_hash: str | None = None) -> UserRecord | None:
        user = self.session.get(UserTable, user_id)
        if not user:
            return None
        updates = payload.model_dump(exclude_none=True)
        if password_hash:
            user.password_hash = password_hash
        for field, value in updates.items():
            if field != "password":
                setattr(user, field, value)
        user.updated_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(user)
        return to_user_record(user)

    def get_profile_by_user_id(self, user_id: int) -> SkinProfile | None:
        statement = select(SkinProfileTable).where(SkinProfileTable.user_id == user_id)
        profile = self.session.scalar(statement)
        return to_skin_profile(profile) if profile else None

    def upsert_profile(self, user_id: int, payload: SkinProfileInput) -> SkinProfile:
        statement = select(SkinProfileTable).where(SkinProfileTable.user_id == user_id)
        profile = self.session.scalar(statement)
        data = payload.model_dump()
        if profile:
            for field, value in data.items():
                setattr(profile, field, value)
        else:
            profile = SkinProfileTable(user_id=user_id, **data)
            self.session.add(profile)
        self.session.commit()
        self.session.refresh(profile)
        return to_skin_profile(profile)

    def list_saved_products(self, user_id: int) -> list[SavedProduct]:
        statement = select(SavedProductTable).where(SavedProductTable.user_id == user_id)
        records = self.session.scalars(statement).all()
        return [to_saved_product(record) for record in records]

    def get_saved_product_ids(self, user_id: int) -> set[int]:
        statement = select(SavedProductTable.product_id).where(SavedProductTable.user_id == user_id)
        return set(self.session.scalars(statement).all())

    def save_saved_product(self, *, user_id: int, product_id: int) -> SavedProduct:
        statement = select(SavedProductTable).where(
            SavedProductTable.user_id == user_id,
            SavedProductTable.product_id == product_id,
        )
        existing = self.session.scalar(statement)
        if existing:
            return to_saved_product(existing)
        record = SavedProductTable(user_id=user_id, product_id=product_id)
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return to_saved_product(record)

    def remove_saved_product(self, user_id: int, product_id: int) -> bool:
        statement = delete(SavedProductTable).where(
            SavedProductTable.user_id == user_id,
            SavedProductTable.product_id == product_id,
        )
        result = self.session.execute(statement)
        self.session.commit()
        return result.rowcount > 0

    def list_recommendation_history(self, user_id: int) -> list[RecommendationHistoryRecord]:
        statement = (
            select(RecommendationHistoryTable)
            .where(RecommendationHistoryTable.user_id == user_id)
            .order_by(
                desc(RecommendationHistoryTable.date_recommended),
                desc(RecommendationHistoryTable.recommendation_score),
            )
        )
        history = self.session.scalars(statement).all()
        return [to_recommendation_history(record) for record in history]

    def get_recent_recommended_product_ids(self, user_id: int, *, limit: int = 10) -> set[int]:
        statement = (
            select(RecommendationHistoryTable.product_id)
            .where(RecommendationHistoryTable.user_id == user_id)
            .order_by(
                desc(RecommendationHistoryTable.date_recommended),
                desc(RecommendationHistoryTable.recommendation_score),
            )
            .limit(limit)
        )
        return set(self.session.scalars(statement).all())

    def add_recommendation_history(
        self,
        records_to_add: list[RecommendationHistoryRecord],
    ) -> list[RecommendationHistoryRecord]:
        payload = [
            {
                "user_id": record.user_id,
                "product_id": record.product_id,
                "recommendation_score": record.recommendation_score,
                "reason_codes": record.reason_codes,
                "warnings": record.warnings,
                "score_breakdown": record.score_breakdown.model_dump(),
                "date_recommended": record.date_recommended,
            }
            for record in records_to_add
        ]
        self.session.execute(insert(RecommendationHistoryTable), payload)
        self.session.commit()
        return records_to_add

    def get_latest_recommendation_batch(self, user_id: int) -> list[RecommendationHistoryRecord]:
        latest_timestamp = self.session.scalar(
            select(RecommendationHistoryTable.date_recommended)
            .where(RecommendationHistoryTable.user_id == user_id)
            .order_by(desc(RecommendationHistoryTable.date_recommended))
            .limit(1)
        )
        if latest_timestamp is None:
            return []
        statement = (
            select(RecommendationHistoryTable)
            .where(
                RecommendationHistoryTable.user_id == user_id,
                RecommendationHistoryTable.date_recommended == latest_timestamp,
            )
            .order_by(desc(RecommendationHistoryTable.recommendation_score))
        )
        records = self.session.scalars(statement).all()
        return [to_recommendation_history(record) for record in records]
