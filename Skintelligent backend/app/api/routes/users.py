from fastapi import APIRouter, Depends, Response, status

from app.api.routes.auth import _set_session_cookie
from app.dependencies import (
    get_auth_service,
    get_current_user,
    get_user_service,
    require_matching_user,
)
from app.models.schemas import (
    Product,
    RecommendationHistoryRecord,
    SaveProductRequest,
    SavedProduct,
    SkinProfile,
    SkinProfileInput,
    UserPublic,
    UserUpdate,
)
from app.services.auth import AuthService
from app.services.users import UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublic])
def list_users(current_user: UserPublic = Depends(get_current_user)) -> list[UserPublic]:
    return [current_user]


@router.get("/{user_id}", response_model=UserPublic)
def get_user(
    user_id: int,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> UserPublic:
    return service.get_user(user_id)


@router.patch("/{user_id}", response_model=UserPublic)
def update_user(
    user_id: int,
    payload: UserUpdate,
    response: Response,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    updated_user = service.update_user(user_id, payload)
    if payload.password:
        _set_session_cookie(
            response,
            auth_service.rotate_sessions_after_password_change(user_id),
        )
    return updated_user


@router.get("/{user_id}/profile", response_model=SkinProfile)
def get_profile(
    user_id: int,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> SkinProfile:
    return service.get_profile(user_id)


@router.put("/{user_id}/profile", response_model=SkinProfile)
def upsert_profile(
    user_id: int,
    payload: SkinProfileInput,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> SkinProfile:
    return service.upsert_profile(user_id, payload)


@router.get("/{user_id}/saved-products", response_model=list[Product])
def list_saved_products(
    user_id: int,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> list[Product]:
    return service.list_saved_products(user_id)


@router.post(
    "/{user_id}/saved-products",
    response_model=SavedProduct,
    status_code=status.HTTP_201_CREATED,
)
def save_product(
    user_id: int,
    payload: SaveProductRequest,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> SavedProduct:
    return service.save_product(user_id, payload.product_id)


@router.delete("/{user_id}/saved-products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_product(
    user_id: int,
    product_id: int,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> Response:
    service.remove_saved_product(user_id, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{user_id}/recommendation-history", response_model=list[RecommendationHistoryRecord])
def list_recommendation_history(
    user_id: int,
    _: UserPublic = Depends(require_matching_user),
    service: UserService = Depends(get_user_service),
) -> list[RecommendationHistoryRecord]:
    return service.list_recommendation_history(user_id)
