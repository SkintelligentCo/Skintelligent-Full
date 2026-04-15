from fastapi import APIRouter, Depends, Query

from app.dependencies import get_recommendation_service, require_matching_user
from app.models.schemas import RecommendationResponse, UserPublic
from app.services.recommendations import RecommendationService

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("", response_model=RecommendationResponse)
def get_recommendations(
    user_id: int = Query(..., ge=1),
    limit: int = Query(default=5, ge=1, le=20),
    use_cached: bool = Query(default=True),
    current_user: UserPublic = Depends(require_matching_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationResponse:
    return service.get_recommendations(
        user_id,
        limit=limit,
        use_cached=use_cached,
        profile=current_user.profile,
    )


@router.post("/users/{user_id}/generate", response_model=RecommendationResponse)
def generate_recommendations(
    user_id: int,
    limit: int = Query(default=5, ge=1, le=20),
    current_user: UserPublic = Depends(require_matching_user),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationResponse:
    return service.generate_and_persist(
        user_id,
        limit=limit,
        profile=current_user.profile,
    )
