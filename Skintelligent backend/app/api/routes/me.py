from fastapi import APIRouter, Depends, Query, Response, status

from app.api.routes.auth import _set_session_cookie
from app.dependencies import (
    get_auth_service,
    get_current_user,
    get_recommendation_service,
    get_user_service,
)
from app.models.schemas import (
    PersonalizedProductAnalysis,
    PersonalizedProductSummary,
    Product,
    ProductExplanation,
    RecommendationHistoryRecord,
    RecommendationResponse,
    SaveProductRequest,
    SavedProduct,
    SkinProfile,
    SkinProfileInput,
    UserPublic,
    UserUpdate,
)
from app.services.auth import AuthService
from app.services.recommendations import RecommendationService
from app.services.users import UserService

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserPublic)
def get_me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    return current_user


@router.patch("", response_model=UserPublic)
def update_me(
    payload: UserUpdate,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    updated_user = service.update_user(current_user.user_id, payload)
    if payload.password:
        _set_session_cookie(
            response,
            auth_service.rotate_sessions_after_password_change(current_user.user_id),
        )
    return updated_user


@router.get("/profile", response_model=SkinProfile)
def get_my_profile(
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> SkinProfile:
    return service.get_profile(current_user.user_id)


@router.put("/profile", response_model=SkinProfile)
def upsert_my_profile(
    payload: SkinProfileInput,
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> SkinProfile:
    return service.upsert_profile(current_user.user_id, payload)


@router.get("/saved-products", response_model=list[Product])
def list_my_saved_products(
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> list[Product]:
    return service.list_saved_products(current_user.user_id)


@router.post("/saved-products", response_model=SavedProduct, status_code=status.HTTP_201_CREATED)
def save_my_product(
    payload: SaveProductRequest,
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> SavedProduct:
    return service.save_product(current_user.user_id, payload.product_id)


@router.delete("/saved-products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_saved_product(
    product_id: int,
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> Response:
    service.remove_saved_product(current_user.user_id, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/recommendation-history", response_model=list[RecommendationHistoryRecord])
def list_my_recommendation_history(
    current_user: UserPublic = Depends(get_current_user),
    service: UserService = Depends(get_user_service),
) -> list[RecommendationHistoryRecord]:
    return service.list_recommendation_history(current_user.user_id)


@router.get("/recommendations", response_model=RecommendationResponse)
def get_my_recommendations(
    limit: int = Query(default=5, ge=1, le=20),
    use_cached: bool = Query(default=True),
    current_user: UserPublic = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationResponse:
    return service.get_recommendations(
        current_user.user_id,
        limit=limit,
        use_cached=use_cached,
        profile=current_user.profile,
    )


@router.post("/recommendations/generate", response_model=RecommendationResponse)
def generate_my_recommendations(
    limit: int = Query(default=5, ge=1, le=20),
    current_user: UserPublic = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationResponse:
    return service.generate_and_persist(
        current_user.user_id,
        limit=limit,
        profile=current_user.profile,
    )


@router.get("/explanations", response_model=ProductExplanation)
def get_my_product_explanation(
    product_id: int = Query(..., ge=1),
    current_user: UserPublic = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> ProductExplanation:
    return service.explain_product(
        current_user.user_id,
        product_id,
        profile=current_user.profile,
    )


@router.get("/products", response_model=list[PersonalizedProductSummary])
def list_my_personalized_products(
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    skin_type: str | None = Query(default=None),
    concern: str | None = Query(default=None),
    limit: int = Query(default=12, ge=1, le=50),
    current_user: UserPublic = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> list[PersonalizedProductSummary]:
    return service.list_personalized_products(
        current_user.user_id,
        search=search,
        category=category,
        skin_type=skin_type,
        concern=concern,
        limit=limit,
        profile=current_user.profile,
    )


@router.get("/products/{product_id}/analysis", response_model=PersonalizedProductAnalysis)
def get_my_product_analysis(
    product_id: int,
    current_user: UserPublic = Depends(get_current_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> PersonalizedProductAnalysis:
    return service.analyze_product(
        current_user.user_id,
        product_id,
        profile=current_user.profile,
    )
