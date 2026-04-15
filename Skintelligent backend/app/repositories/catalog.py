from __future__ import annotations

import json

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.db.models import IngredientTable, ProductTable
from app.models.schemas import Ingredient, Product
from app.repositories.mappers import to_ingredient, to_product


class CatalogRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _json_array_contains(self, column, value: str):
        dialect_name = self.session.bind.dialect.name if self.session.bind else ""
        if dialect_name == "sqlite":
            json_each = func.json_each(column).table_valued("key", "value").alias()
            return exists(select(1).select_from(json_each).where(json_each.c.value == value))
        if dialect_name in {"mysql", "mariadb"}:
            return func.json_contains(column, json.dumps(value)) == 1
        return column.contains([value])

    def list_products(
        self,
        *,
        search: str | None = None,
        category: str | None = None,
        skin_type: str | None = None,
        concern: str | None = None,
    ) -> list[Product]:
        query = select(ProductTable)
        if search:
            search_term = f"%{search.strip()}%"
            query = query.where(
                ProductTable.product_name.ilike(search_term)
                | ProductTable.brand.ilike(search_term)
                | ProductTable.description.ilike(search_term)
            )
        if category:
            query = query.where(ProductTable.category == category.strip().lower())
        if skin_type:
            query = query.where(
                self._json_array_contains(ProductTable.skin_types, skin_type.strip().lower())
            )
        if concern:
            query = query.where(
                self._json_array_contains(ProductTable.skin_concerns, concern.strip().lower())
            )
        return [to_product(product) for product in self.session.scalars(query).all()]

    def get_product(self, product_id: int) -> Product | None:
        product = self.session.get(ProductTable, product_id)
        return to_product(product) if product else None

    def list_products_by_ids(self, product_ids: list[int]) -> list[Product]:
        if not product_ids:
            return []
        statement = select(ProductTable).where(ProductTable.product_id.in_(product_ids))
        return [to_product(product) for product in self.session.scalars(statement).all()]

    def list_ingredients(self) -> list[Ingredient]:
        ingredients = self.session.scalars(select(IngredientTable)).all()
        return [to_ingredient(ingredient) for ingredient in ingredients]
