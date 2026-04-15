from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Lock

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.db.models import AuthRateLimitTable, AuthSessionTable, UserTable
from app.models.schemas import UserRecord
from app.repositories.mappers import to_user_record

_cleanup_lock = Lock()
_last_cleanup_at: datetime | None = None


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class AuthRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create_session(
        self,
        *,
        user_id: int,
        token_hash: str,
        ttl_hours: int,
    ) -> AuthSessionTable:
        now = datetime.now(timezone.utc)
        auth_session = AuthSessionTable(
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(hours=ttl_hours),
            last_seen_at=now,
        )
        self.session.add(auth_session)
        self.session.commit()
        self.session.refresh(auth_session)
        return auth_session

    def get_user_by_session_token_hash(
        self,
        token_hash: str,
        *,
        touch_interval_minutes: int,
    ) -> UserRecord | None:
        now = datetime.now(timezone.utc)
        statement = (
            select(AuthSessionTable, UserTable)
            .join(UserTable, UserTable.user_id == AuthSessionTable.user_id)
            .where(
                AuthSessionTable.token_hash == token_hash,
                AuthSessionTable.expires_at > now,
            )
        )
        result = self.session.execute(statement).first()
        if not result:
            return None
        auth_session, user = result
        touch_threshold = now - timedelta(minutes=touch_interval_minutes)
        if _ensure_utc(auth_session.last_seen_at) <= touch_threshold:
            auth_session.last_seen_at = now
            self.session.commit()
        return to_user_record(user)

    def delete_session_by_token_hash(self, token_hash: str) -> bool:
        result = self.session.execute(
            delete(AuthSessionTable).where(AuthSessionTable.token_hash == token_hash)
        )
        self.session.commit()
        return result.rowcount > 0

    def delete_sessions_by_user_id(self, user_id: int) -> int:
        result = self.session.execute(delete(AuthSessionTable).where(AuthSessionTable.user_id == user_id))
        self.session.commit()
        return result.rowcount or 0

    def get_rate_limit(
        self,
        *,
        action: str,
        identifier: str,
        source_ip: str,
    ) -> AuthRateLimitTable | None:
        statement = select(AuthRateLimitTable).where(
            AuthRateLimitTable.action == action,
            AuthRateLimitTable.identifier == identifier,
            AuthRateLimitTable.source_ip == source_ip,
        )
        return self.session.scalar(statement)

    def upsert_rate_limit_hit(
        self,
        *,
        action: str,
        identifier: str,
        source_ip: str,
        window_minutes: int,
        max_hits: int,
        block_minutes: int,
        block_on_nth_hit: bool = False,
    ) -> AuthRateLimitTable:
        now = datetime.now(timezone.utc)
        record = self.get_rate_limit(action=action, identifier=identifier, source_ip=source_ip)
        reset_window_before = now - timedelta(minutes=window_minutes)

        if record is None:
            record = AuthRateLimitTable(
                action=action,
                identifier=identifier,
                source_ip=source_ip,
                failure_count=0,
                window_started_at=now,
                last_failed_at=now,
                blocked_until=None,
            )
            self.session.add(record)
        elif (
            _ensure_utc(record.window_started_at) <= reset_window_before
            or (
                record.blocked_until is not None
                and _ensure_utc(record.blocked_until) <= now
            )
        ):
            record.failure_count = 0
            record.window_started_at = now
            record.blocked_until = None

        record.failure_count += 1
        record.last_failed_at = now
        limit_reached = record.failure_count >= max_hits if block_on_nth_hit else record.failure_count > max_hits
        if limit_reached:
            record.blocked_until = now + timedelta(minutes=block_minutes)

        self.session.commit()
        self.session.refresh(record)
        return record

    def clear_rate_limit(self, *, action: str, identifier: str, source_ip: str) -> None:
        self.session.execute(
            delete(AuthRateLimitTable).where(
                AuthRateLimitTable.action == action,
                AuthRateLimitTable.identifier == identifier,
                AuthRateLimitTable.source_ip == source_ip,
            )
        )
        self.session.commit()

    def maybe_cleanup_auth_tables(
        self,
        *,
        cleanup_interval_minutes: int,
        failure_window_minutes: int,
    ) -> None:
        global _last_cleanup_at

        now = datetime.now(timezone.utc)
        if _last_cleanup_at is not None and now - _last_cleanup_at < timedelta(
            minutes=cleanup_interval_minutes
        ):
            return

        with _cleanup_lock:
            now = datetime.now(timezone.utc)
            if _last_cleanup_at is not None and now - _last_cleanup_at < timedelta(
                minutes=cleanup_interval_minutes
            ):
                return

            stale_failure_cutoff = now - timedelta(minutes=failure_window_minutes)
            self.session.execute(delete(AuthSessionTable).where(AuthSessionTable.expires_at <= now))
            self.session.execute(
                delete(AuthRateLimitTable).where(
                    or_(
                        AuthRateLimitTable.blocked_until < now,
                        (
                            AuthRateLimitTable.blocked_until.is_(None)
                            & (AuthRateLimitTable.last_failed_at < stale_failure_cutoff)
                        ),
                    )
                )
            )
            self.session.commit()
            _last_cleanup_at = now
