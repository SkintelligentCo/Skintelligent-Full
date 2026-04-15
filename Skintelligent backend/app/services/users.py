from __future__ import annotations

from fastapi import HTTPException, status

from app.core.security import hash_password
from app.models.schemas import (
    Product,
    RecommendationHistoryRecord,
    SavedProduct,
    SkinProfile,
    SkinProfileInput,
    UserCreate,
    UserPublic,
    UserRecord,
    UserUpdate,
)
from app.repositories.catalog import CatalogRepository
from app.repositories.users import UserRepository


class UserService:
    def __init__(self, user_repository: UserRepository, catalog_repository: CatalogRepository) -> None:
        self.user_repository = user_repository
        self.catalog_repository = catalog_repository

    def list_users(self) -> list[UserPublic]:
        return [self._to_public(user) for user in self.user_repository.list_users()]

    def get_user(self, user_id: int) -> UserPublic:
        user = self.user_repository.get_user(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return self._to_public(user)

    def create_user(self, payload: UserCreate) -> UserPublic:
        if self.user_repository.get_user_by_email(payload.email):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already exists.",
            )

        user = self.user_repository.create_user(
            name=payload.name,
            email=payload.email,
            password_hash=hash_password(payload.password),
            age_range=payload.age_range,
            gender=payload.gender,
            birth_year=payload.birth_year,
        )

        if payload.profile:
            self.upsert_profile(user.user_id, payload.profile)

        return self._to_public(user)

    def update_user(self, user_id: int, payload: UserUpdate) -> UserPublic:
        updated = self.user_repository.update_user(
            user_id,
            payload,
            password_hash=hash_password(payload.password) if payload.password else None,
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return self._to_public(updated)

    def get_profile(self, user_id: int) -> SkinProfile:
        self._ensure_user_exists(user_id)
        profile = self.user_repository.get_profile_by_user_id(user_id)
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Skin profile not found.",
            )
        return profile

    def upsert_profile(self, user_id: int, payload: SkinProfileInput) -> SkinProfile:
        self._ensure_user_exists(user_id)
        return self.user_repository.upsert_profile(user_id, payload)

    def list_saved_products(self, user_id: int) -> list[Product]:
        self._ensure_user_exists(user_id)
        saved = self.user_repository.list_saved_products(user_id)
        product_order = [record.product_id for record in saved]
        products_by_id = {
            product.product_id: product
            for product in self.catalog_repository.list_products_by_ids(product_order)
        }
        return [products_by_id[product_id] for product_id in product_order if product_id in products_by_id]

    def save_product(self, user_id: int, product_id: int) -> SavedProduct:
        self._ensure_user_exists(user_id)
        product = self.catalog_repository.get_product(product_id)
        if not product:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
        return self.user_repository.save_saved_product(user_id=user_id, product_id=product_id)

    def remove_saved_product(self, user_id: int, product_id: int) -> None:
        self._ensure_user_exists(user_id)
        removed = self.user_repository.remove_saved_product(user_id, product_id)
        if not removed:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved product not found.",
            )

    def list_recommendation_history(self, user_id: int) -> list[RecommendationHistoryRecord]:
        self._ensure_user_exists(user_id)
        return self.user_repository.list_recommendation_history(user_id)

    def _ensure_user_exists(self, user_id: int) -> UserRecord:
        user = self.user_repository.get_user(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return user

    def _to_public(self, user: UserRecord) -> UserPublic:
        return UserPublic(
            user_id=user.user_id,
            name=user.name,
            email=user.email,
            age_range=user.age_range,
            gender=user.gender,
            birth_year=user.birth_year,
            created_at=user.created_at,
            updated_at=user.updated_at,
            profile=self.user_repository.get_profile_by_user_id(user.user_id),
        )
