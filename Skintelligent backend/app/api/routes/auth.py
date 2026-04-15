from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import get_settings
from app.core.request_security import get_client_ip
from app.dependencies import get_auth_service, get_current_user
from app.models.schemas import AuthConfigResponse, AuthResponse, LoginRequest, RegisterRequest, UserPublic
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


@router.get("/config", response_model=AuthConfigResponse)
def get_auth_config() -> AuthConfigResponse:
    settings = get_settings()
    return AuthConfigResponse(
        turnstile_required=bool(settings.signup_turnstile_secret_key),
        turnstile_site_key=settings.signup_turnstile_site_key,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    auth_response, token = service.register(payload, source_ip=get_client_ip(request))
    _set_session_cookie(response, token)
    return auth_response


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    auth_response, token = service.login(payload, source_ip=get_client_ip(request))
    _set_session_cookie(response, token)
    return auth_response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    _: UserPublic = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    response.status_code = status.HTTP_204_NO_CONTENT
    service.logout(request.cookies.get(get_settings().session_cookie_name))
    response.delete_cookie(key=get_settings().session_cookie_name, path="/")
    return response


@router.get("/me", response_model=UserPublic)
def get_authenticated_user(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    return current_user
