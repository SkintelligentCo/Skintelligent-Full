from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException, status

from app.core.config import Settings
from app.models.schemas import LoginRequest, RegisterRequest


class AbusePreventionService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate_registration(self, payload: RegisterRequest, *, source_ip: str) -> None:
        self._ensure_honeypot_is_empty(payload)
        self._ensure_submission_was_not_automated(payload)
        self._ensure_email_domain_is_allowed(payload)
        self._verify_turnstile_if_configured(
            payload.captcha_token,
            source_ip=source_ip,
            required_detail="Signup verification is required.",
            failed_detail="Signup verification failed.",
            unavailable_detail="Signup verification is temporarily unavailable.",
        )

    def validate_login(self, payload: LoginRequest, *, source_ip: str) -> None:
        self._verify_turnstile_if_configured(
            payload.captcha_token,
            source_ip=source_ip,
            required_detail="Sign-in verification is required.",
            failed_detail="Sign-in verification failed.",
            unavailable_detail="Sign-in verification is temporarily unavailable.",
        )

    def _ensure_honeypot_is_empty(self, payload: RegisterRequest) -> None:
        if payload.website.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signup request rejected.",
            )

    def _ensure_submission_was_not_automated(self, payload: RegisterRequest) -> None:
        if self.settings.signup_min_submit_seconds <= 0:
            return
        if payload.form_started_at is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signup request rejected.",
            )

        started_at = payload.form_started_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)

        elapsed_seconds = (datetime.now(timezone.utc) - started_at.astimezone(timezone.utc)).total_seconds()
        if elapsed_seconds < self.settings.signup_min_submit_seconds:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signup request rejected.",
            )

    def _ensure_email_domain_is_allowed(self, payload: RegisterRequest) -> None:
        blocked_domains = set(self.settings.signup_disposable_email_domain_list)
        if not blocked_domains:
            return

        email_domain = payload.email.rsplit("@", maxsplit=1)[-1].lower()
        if email_domain in blocked_domains:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please use a permanent email address.",
            )

    def _verify_turnstile_if_configured(
        self,
        captcha_token: str | None,
        *,
        source_ip: str,
        required_detail: str,
        failed_detail: str,
        unavailable_detail: str,
    ) -> None:
        secret_key = self.settings.signup_turnstile_secret_key
        if not secret_key:
            return
        if not captcha_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=required_detail,
            )

        form_data = urlencode(
            {
                "secret": secret_key,
                "response": captcha_token,
                "remoteip": source_ip,
            }
        ).encode("utf-8")
        request = Request(
            self.settings.signup_turnstile_verify_url,
            data=form_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=5) as response:
                payload_data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            payload_data = self._parse_error_response(exc)
            error_codes = payload_data.get("error-codes", [])
            if any(code in {"missing-input-secret", "invalid-input-secret"} for code in error_codes):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Turnstile is misconfigured on the backend.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=failed_detail,
            ) from exc
        except (TimeoutError, URLError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=unavailable_detail,
            ) from exc

        if not payload_data.get("success"):
            error_codes = payload_data.get("error-codes", [])
            if any(code in {"missing-input-secret", "invalid-input-secret"} for code in error_codes):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Turnstile is misconfigured on the backend.",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=failed_detail,
            )

    def _parse_error_response(self, exc: HTTPError) -> dict:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
