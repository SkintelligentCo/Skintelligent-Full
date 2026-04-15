from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.core.config import Settings
from app.core.request_security import build_retry_after_headers
from app.core.security import generate_session_token, hash_session_token, verify_password
from app.models.schemas import AuthResponse, LoginRequest, RegisterRequest, UserCreate, UserPublic
from app.repositories.auth import AuthRepository
from app.repositories.catalog import CatalogRepository
from app.repositories.users import UserRepository
from app.services.abuse_prevention import AbusePreventionService
from app.services.users import UserService


class AuthService:
    LOGIN_ACTION = "login"
    LOGIN_IP_ACTION = "login_ip"
    REGISTER_ACTION = "register"
    REGISTER_IP_ACTION = "register_ip"
    LOGIN_IP_IDENTIFIER = "login"
    REGISTER_IP_IDENTIFIER = "register"

    def __init__(
        self,
        *,
        auth_repository: AuthRepository,
        user_repository: UserRepository,
        catalog_repository: CatalogRepository,
        settings: Settings,
    ) -> None:
        self.auth_repository = auth_repository
        self.user_repository = user_repository
        self.catalog_repository = catalog_repository
        self.settings = settings
        self.abuse_prevention = AbusePreventionService(settings)

    def register(self, payload: RegisterRequest, *, source_ip: str) -> tuple[AuthResponse, str]:
        self._run_auth_maintenance()
        self._consume_ip_rate_limit(
            action=self.REGISTER_IP_ACTION,
            identifier=self.REGISTER_IP_IDENTIFIER,
            source_ip=source_ip,
            window_minutes=self.settings.register_ip_window_minutes,
            max_hits=self.settings.register_ip_max_attempts,
            block_minutes=self.settings.register_ip_block_minutes,
            detail="Too many signup attempts. Try again later.",
        )
        self._ensure_not_blocked(
            action=self.REGISTER_ACTION,
            identifier=payload.email,
            source_ip=source_ip,
        )
        self.abuse_prevention.validate_registration(payload, source_ip=source_ip)
        user = self.create_user_without_session(payload.to_user_create(), source_ip=source_ip)
        token = self._create_session_token(user.user_id)
        return AuthResponse(user=user, message="Registration successful."), token

    def create_user_without_session(self, payload: UserCreate, *, source_ip: str) -> UserPublic:
        user_service = UserService(
            user_repository=self.user_repository,
            catalog_repository=self.catalog_repository,
        )
        try:
            user = user_service.create_user(payload)
        except HTTPException as exc:
            if exc.status_code == status.HTTP_409_CONFLICT:
                self._record_failure(
                    action=self.REGISTER_ACTION,
                    identifier=payload.email,
                    source_ip=source_ip,
                )
            raise

        self._clear_failures(
            action=self.REGISTER_ACTION,
            identifier=payload.email,
            source_ip=source_ip,
        )
        return user

    def login(self, payload: LoginRequest, *, source_ip: str) -> tuple[AuthResponse, str]:
        self._run_auth_maintenance()
        self._consume_ip_rate_limit(
            action=self.LOGIN_IP_ACTION,
            identifier=self.LOGIN_IP_IDENTIFIER,
            source_ip=source_ip,
            window_minutes=self.settings.login_ip_window_minutes,
            max_hits=self.settings.login_ip_max_attempts,
            block_minutes=self.settings.login_ip_block_minutes,
            detail="Too many sign-in attempts from this IP. Try again later.",
        )
        self.abuse_prevention.validate_login(payload, source_ip=source_ip)
        self._ensure_not_blocked(
            action=self.LOGIN_ACTION,
            identifier=payload.email,
            source_ip=source_ip,
        )
        user = self.user_repository.get_user_by_email(payload.email)
        if not user or not verify_password(payload.password, user.password_hash):
            self._record_failure(
                action=self.LOGIN_ACTION,
                identifier=payload.email,
                source_ip=source_ip,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        self._clear_failures(
            action=self.LOGIN_ACTION,
            identifier=payload.email,
            source_ip=source_ip,
        )
        user_service = UserService(
            user_repository=self.user_repository,
            catalog_repository=self.catalog_repository,
        )
        public_user = user_service.get_user(user.user_id)
        token = self._create_session_token(user.user_id)
        return AuthResponse(user=public_user, message="Login successful."), token

    def get_current_user(self, token: str | None) -> UserPublic:
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        user = self.auth_repository.get_user_by_session_token_hash(
            hash_session_token(token),
            touch_interval_minutes=self.settings.session_touch_interval_minutes,
        )
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session is invalid or expired.",
            )

        user_service = UserService(
            user_repository=self.user_repository,
            catalog_repository=self.catalog_repository,
        )
        return user_service.get_user(user.user_id)

    def logout(self, token: str | None) -> None:
        if not token:
            return
        self.auth_repository.delete_session_by_token_hash(hash_session_token(token))

    def rotate_sessions_after_password_change(self, user_id: int) -> str:
        self._run_auth_maintenance()
        self.auth_repository.delete_sessions_by_user_id(user_id)
        return self._create_session_token(user_id)

    def _create_session_token(self, user_id: int) -> str:
        token = generate_session_token()
        self.auth_repository.create_session(
            user_id=user_id,
            token_hash=hash_session_token(token),
            ttl_hours=self.settings.session_ttl_hours,
        )
        return token

    def _run_auth_maintenance(self) -> None:
        self.auth_repository.maybe_cleanup_auth_tables(
            cleanup_interval_minutes=self.settings.session_cleanup_interval_minutes,
            failure_window_minutes=self.settings.auth_failure_window_minutes,
        )

    def _ensure_not_blocked(self, *, action: str, identifier: str, source_ip: str) -> None:
        record = self.auth_repository.get_rate_limit(
            action=action,
            identifier=identifier,
            source_ip=source_ip,
        )
        now = datetime.now(timezone.utc)
        blocked_until = self._ensure_utc(record.blocked_until) if record else None
        if blocked_until and blocked_until > now:
            self._raise_rate_limit("Too many authentication attempts. Try again later.", blocked_until)

    def _consume_ip_rate_limit(
        self,
        *,
        action: str,
        identifier: str,
        source_ip: str,
        window_minutes: int,
        max_hits: int,
        block_minutes: int,
        detail: str,
    ) -> None:
        if max_hits <= 0:
            return
        self._ensure_not_blocked(action=action, identifier=identifier, source_ip=source_ip)
        record = self.auth_repository.upsert_rate_limit_hit(
            action=action,
            identifier=identifier,
            source_ip=source_ip,
            window_minutes=window_minutes,
            max_hits=max_hits,
            block_minutes=block_minutes,
        )
        blocked_until = self._ensure_utc(record.blocked_until)
        if blocked_until and blocked_until > datetime.now(timezone.utc):
            self._raise_rate_limit(detail, blocked_until)

    def _record_failure(self, *, action: str, identifier: str, source_ip: str) -> None:
        record = self.auth_repository.upsert_rate_limit_hit(
            action=action,
            identifier=identifier,
            source_ip=source_ip,
            window_minutes=self.settings.auth_failure_window_minutes,
            max_hits=self.settings.auth_max_failures,
            block_minutes=self.settings.auth_lockout_minutes,
            block_on_nth_hit=True,
        )
        blocked_until = self._ensure_utc(record.blocked_until)
        if blocked_until and blocked_until > datetime.now(timezone.utc):
            self._raise_rate_limit("Too many authentication attempts. Try again later.", blocked_until)

    def _clear_failures(self, *, action: str, identifier: str, source_ip: str) -> None:
        self.auth_repository.clear_rate_limit(
            action=action,
            identifier=identifier,
            source_ip=source_ip,
        )

    def _raise_rate_limit(self, detail: str, blocked_until: datetime | None) -> None:
        retry_after = None
        if blocked_until is not None:
            retry_after = int(
                max(1, (blocked_until - datetime.now(timezone.utc)).total_seconds())
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers=build_retry_after_headers(retry_after),
        )

    def _ensure_utc(self, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
