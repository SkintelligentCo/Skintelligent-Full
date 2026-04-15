from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db_session
from app.models.schemas import UserPublic
from app.repositories.auth import AuthRepository
from app.repositories.catalog import CatalogRepository
from app.repositories.users import UserRepository
from app.services.auth import AuthService
from app.services.recommendations import RecommendationService
from app.services.users import UserService


def get_auth_repository(session: Session = Depends(get_db_session)) -> AuthRepository:
    return AuthRepository(session)


def get_catalog_repository(session: Session = Depends(get_db_session)) -> CatalogRepository:
    return CatalogRepository(session)


def get_user_repository(session: Session = Depends(get_db_session)) -> UserRepository:
    return UserRepository(session)


def get_user_service(
    user_repository: UserRepository = Depends(get_user_repository),
    catalog_repository: CatalogRepository = Depends(get_catalog_repository),
) -> UserService:
    return UserService(
        user_repository=user_repository,
        catalog_repository=catalog_repository,
    )


def get_recommendation_service(
    user_repository: UserRepository = Depends(get_user_repository),
    catalog_repository: CatalogRepository = Depends(get_catalog_repository),
) -> RecommendationService:
    return RecommendationService(
        user_repository=user_repository,
        catalog_repository=catalog_repository,
    )


def get_auth_service(
    auth_repository: AuthRepository = Depends(get_auth_repository),
    user_repository: UserRepository = Depends(get_user_repository),
    catalog_repository: CatalogRepository = Depends(get_catalog_repository),
) -> AuthService:
    return AuthService(
        auth_repository=auth_repository,
        user_repository=user_repository,
        catalog_repository=catalog_repository,
        settings=get_settings(),
    )


def get_current_user(
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    session_token = request.cookies.get(get_settings().session_cookie_name)
    return auth_service.get_current_user(session_token)


def require_matching_user(
    user_id: int,
    current_user: UserPublic = Depends(get_current_user),
) -> UserPublic:
    if current_user.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this user resource.",
        )
    return current_user
