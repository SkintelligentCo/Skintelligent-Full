from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies import get_catalog_repository
from app.models.schemas import Product
from app.repositories.catalog import CatalogRepository

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[Product])
def list_products(
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    skin_type: str | None = Query(default=None),
    concern: str | None = Query(default=None),
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> list[Product]:
    return repository.list_products(
        search=search,
        category=category,
        skin_type=skin_type,
        concern=concern,
    )


@router.get("/{product_id}", response_model=Product)
def get_product(
    product_id: int,
    repository: CatalogRepository = Depends(get_catalog_repository),
) -> Product:
    product = repository.get_product(product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return product

