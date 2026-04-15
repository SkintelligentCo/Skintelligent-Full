from fastapi import APIRouter, Depends, Query

from app.dependencies import get_recommendation_service, require_matching_user
from app.models.schemas import ProductExplanation, UserPublic
from app.services.recommendations import RecommendationService

router = APIRouter(prefix="/explanations", tags=["explanations"])


@router.get("", response_model=ProductExplanation)
def get_product_explanation(
    user_id: int = Query(..., ge=1),
    product_id: int = Query(..., ge=1),
    current_user: UserPublic = Depends(require_matching_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> ProductExplanation:
    return service.explain_product(
        user_id,
        product_id,
        profile=current_user.profile,
    )
