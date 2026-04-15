from __future__ import annotations

import json
import io
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session
from urllib.error import HTTPError

import app.repositories.auth as auth_repository_module
import app.services.abuse_prevention as abuse_prevention_module
from app.core.config import get_settings
from app.core.security import hash_session_token
from app.db.base import Base
from app.db.models import (
    AuthRateLimitTable,
    AuthSessionTable,
    IngredientTable,
    ProductTable,
    RecommendationHistoryTable,
    SavedProductTable,
    SkinProfileTable,
    UserTable,
)
from app.db.session import get_engine, get_session_factory
from app.main import app
from app.repositories.mappers import to_product


def clear_caches() -> None:
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    auth_repository_module._last_cleanup_at = None


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def registration_started_at(*, seconds_ago: int = 10) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def build_registration_payload(
    *,
    name: str,
    email: str,
    password: str = "SecurePass1!",
    include_profile: bool = False,
    seconds_ago: int = 10,
    website: str = "",
) -> dict:
    payload = {
        "name": name,
        "email": email,
        "password": password,
        "website": website,
        "form_started_at": registration_started_at(seconds_ago=seconds_ago),
    }
    if include_profile:
        payload["profile"] = {
            "skin_type": "combination",
            "skin_concerns": ["acne", "dark spots"],
            "skin_sensitivity": "medium",
            "acne_prone": True,
            "fragrance_allergy": False,
            "ingredient_preferences": ["niacinamide"],
            "ingredient_avoid": ["fragrance"],
            "preferred_product_types": ["serum", "cleanser"],
            "budget_range": "mid",
            "routine_level": "basic",
        }
    return payload


class FakeTurnstileResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def load_seed_payload(name: str) -> list[dict]:
    path = Path(__file__).resolve().parents[1] / "app" / "data" / name
    return json.loads(path.read_text(encoding="utf-8"))


def seed_database(session: Session) -> None:
    session.add_all(IngredientTable(**record) for record in load_seed_payload("ingredients.json"))
    session.add_all(ProductTable(**record) for record in load_seed_payload("products.json"))

    users = []
    for record in load_seed_payload("users.json"):
        users.append(
            UserTable(
                user_id=record["user_id"],
                name=record["name"],
                email=record["email"],
                password_hash=record["password_hash"],
                age_range=record["age_range"],
                gender=record["gender"],
                birth_year=record.get("birth_year"),
                created_at=parse_datetime(record["created_at"]),
                updated_at=parse_datetime(record["updated_at"]),
            )
        )
    session.add_all(users)

    profiles = []
    for record in load_seed_payload("profiles.json"):
        profiles.append(
            SkinProfileTable(
                profile_id=record["profile_id"],
                user_id=record["user_id"],
                skin_type=record["skin_type"],
                skin_tone=record["skin_tone"],
                skin_concerns=record["skin_concerns"],
                skin_sensitivity=record["skin_sensitivity"],
                eye_color=record["eye_color"],
                hair_color=record["hair_color"],
                acne_prone=record["acne_prone"],
                fragrance_allergy=record["fragrance_allergy"],
                ingredient_preferences=record["ingredient_preferences"],
                ingredient_avoid=record["ingredient_avoid"],
                preferred_product_types=record["preferred_product_types"],
                budget_range=record["budget_range"],
                routine_level=record["routine_level"],
            )
        )
    session.add_all(profiles)

    saved_products = []
    for record in load_seed_payload("saved_products.json"):
        saved_products.append(
            SavedProductTable(
                saved_id=record["saved_id"],
                user_id=record["user_id"],
                product_id=record["product_id"],
                saved_date=parse_datetime(record["saved_date"]),
            )
        )
    session.add_all(saved_products)

    history_records = []
    for record in load_seed_payload("recommendation_history.json"):
        history_records.append(
            RecommendationHistoryTable(
                rec_id=record["rec_id"],
                user_id=record["user_id"],
                product_id=record["product_id"],
                recommendation_score=record["recommendation_score"],
                reason_codes=record["reason_codes"],
                warnings=record["warnings"],
                score_breakdown=record["score_breakdown"],
                date_recommended=parse_datetime(record["date_recommended"]),
            )
        )
    session.add_all(history_records)
    session.commit()


@contextmanager
def make_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    secure_cookie: bool | None = False,
    seed: bool = True,
    base_url: str = "http://testserver",
    extra_env: dict[str, str] | None = None,
):
    temp_db = tmp_path / "skintelligent_test.db"
    monkeypatch.setenv("SKINTELLIGENT_DATABASE_URL", f"sqlite:///{temp_db}")
    if secure_cookie is None:
        monkeypatch.delenv("SKINTELLIGENT_SESSION_COOKIE_SECURE", raising=False)
    else:
        monkeypatch.setenv(
            "SKINTELLIGENT_SESSION_COOKIE_SECURE",
            "true" if secure_cookie else "false",
        )

    for key, value in (extra_env or {}).items():
        monkeypatch.setenv(key, value)

    clear_caches()
    engine = get_engine()
    Base.metadata.create_all(engine)
    if seed:
        with Session(engine) as session:
            seed_database(session)

    with TestClient(app, base_url=base_url) as test_client:
        yield test_client

    clear_caches()


@contextmanager
def count_queries():
    engine = get_engine()
    statements: list[str] = []

    def before_cursor_execute(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    with make_client(tmp_path, monkeypatch, secure_cookie=False) as test_client:
        yield test_client


def test_list_products_filters_by_skin_type(client: TestClient) -> None:
    response = client.get("/products", params={"skin_type": "oily"})

    assert response.status_code == 200
    payload = response.json()
    product_ids = {item["product_id"] for item in payload}
    assert 501 in product_ids
    assert 505 in product_ids
    assert 502 not in product_ids


def test_product_mapper_parses_mysql_json_strings() -> None:
    product = ProductTable(
        product_id=999,
        product_name="Test Serum",
        brand="Test Brand",
        category="serum",
        price=12.5,
        description="Test product",
        skin_types='["oily", "combination"]',
        skin_concerns='["acne"]',
        ingredients='["niacinamide", "zinc"]',
        free_from='["fragrance"]',
        tags='["lightweight"]',
        irritation_risk=0.1,
        popularity_score=0.4,
        worth_the_hype_score=0.7,
        worth_the_hype_label="average",
        review_sentiment_by_skin_type='{"oily": 0.8}',
        concern_sentiment='{"acne": 0.75}',
    )

    mapped = to_product(product)

    assert mapped.skin_types == ["oily", "combination"]
    assert mapped.ingredients == ["niacinamide", "zinc"]
    assert mapped.review_sentiment_by_skin_type == {"oily": 0.8}
    assert mapped.concern_sentiment == {"acne": 0.75}


def test_auth_register_sets_session_and_returns_current_user(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        json={
            **build_registration_payload(
                name="Avery Holt",
                email="avery@example.com",
                include_profile=True,
            ),
            "gender": "female",
            "birth_year": 1998,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["user"]["user_id"] == 103
    assert payload["user"]["profile"]["skin_type"] == "combination"
    assert payload["user"]["birth_year"] == 1998
    assert payload["user"]["age_range"] == "25-34"
    assert "skintelligent_session" in response.cookies

    me = client.get("/me")
    assert me.status_code == 200
    assert me.json()["email"] == "avery@example.com"


def test_auth_config_reports_turnstile_state(client: TestClient) -> None:
    response = client.get("/auth/config")

    assert response.status_code == 200
    assert response.json() == {
        "turnstile_required": False,
        "turnstile_site_key": None,
    }


def test_auth_config_includes_turnstile_site_key_when_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={
            "cloudflare_sk": "turnstile-secret",
            "cloudflare_pk": "turnstile-site-key",
        },
    ) as configured_client:
        response = configured_client.get("/auth/config")

    assert response.status_code == 200
    assert response.json() == {
        "turnstile_required": True,
        "turnstile_site_key": "turnstile-site-key",
    }


def test_auth_cookie_is_secure_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with make_client(tmp_path, monkeypatch, secure_cookie=None) as secure_client:
        response = secure_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )

    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]


def test_auth_cookie_secure_can_be_disabled_explicitly(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )

    assert response.status_code == 200
    assert "Secure" not in response.headers["set-cookie"]


def test_login_requires_turnstile_when_secret_is_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={"cloudflare_sk": "turnstile-secret"},
    ) as guarded_client:
        response = guarded_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "Sign-in verification is required."


def test_login_accepts_valid_turnstile_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        abuse_prevention_module,
        "urlopen",
        lambda request, timeout=5: FakeTurnstileResponse({"success": True}),
    )
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={"cloudflare_sk": "turnstile-secret"},
    ) as guarded_client:
        response = guarded_client.post(
            "/auth/login",
            json={
                "email": "maya@example.com",
                "password": "Password123!",
                "captcha_token": "token-from-turnstile",
            },
        )

    assert response.status_code == 200


def test_login_reports_backend_turnstile_misconfiguration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_invalid_secret(request, timeout=5):
        raise HTTPError(
            url=request.full_url,
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=io.BytesIO(
                json.dumps(
                    {
                        "success": False,
                        "error-codes": ["invalid-input-secret"],
                    }
                ).encode("utf-8")
            ),
        )

    monkeypatch.setattr(
        abuse_prevention_module,
        "urlopen",
        raise_invalid_secret,
    )
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={"cloudflare_sk": "turnstile-secret"},
    ) as guarded_client:
        response = guarded_client.post(
            "/auth/login",
            json={
                "email": "maya@example.com",
                "password": "Password123!",
                "captcha_token": "token-from-turnstile",
            },
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Turnstile is misconfigured on the backend."


def test_unauthenticated_requests_are_rejected_for_private_routes(client: TestClient) -> None:
    response = client.get("/me")

    assert response.status_code == 401


def test_malformed_password_hash_returns_unauthorized(client: TestClient) -> None:
    engine = get_engine()
    with Session(engine) as session:
        user = session.get(UserTable, 101)
        user.password_hash = "not-a-valid-hash"
        session.commit()

    response = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )

    assert response.status_code == 401


def test_login_rate_limit_blocks_after_repeated_failures(client: TestClient) -> None:
    for _ in range(4):
        response = client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "WrongPass1!"},
        )
        assert response.status_code == 401

    blocked = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "WrongPass1!"},
    )

    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1


def test_login_ip_rate_limit_blocks_many_attempts_from_one_ip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={
            "SKINTELLIGENT_LOGIN_IP_MAX_ATTEMPTS": "2",
            "SKINTELLIGENT_LOGIN_IP_WINDOW_MINUTES": "15",
            "SKINTELLIGENT_LOGIN_IP_BLOCK_MINUTES": "15",
        },
    ) as rate_limited_client:
        first = rate_limited_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )
        second = rate_limited_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )
        blocked = rate_limited_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1


def test_successful_login_clears_rate_limit_bucket(client: TestClient) -> None:
    for _ in range(4):
        response = client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "WrongPass1!"},
        )
        assert response.status_code == 401

    success = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert success.status_code == 200

    for _ in range(4):
        response = client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "WrongPass1!"},
        )
        assert response.status_code == 401


def test_successful_registrations_are_rate_limited_by_ip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        seed=False,
        extra_env={
            "SKINTELLIGENT_REGISTER_IP_MAX_ATTEMPTS": "2",
            "SKINTELLIGENT_REGISTER_IP_WINDOW_MINUTES": "60",
            "SKINTELLIGENT_REGISTER_IP_BLOCK_MINUTES": "30",
        },
    ) as rate_limited_client:
        first = rate_limited_client.post(
            "/auth/register",
            json=build_registration_payload(name="User One", email="user-one@example.com"),
        )
        second = rate_limited_client.post(
            "/auth/register",
            json=build_registration_payload(name="User Two", email="user-two@example.com"),
        )
        blocked = rate_limited_client.post(
            "/auth/register",
            json=build_registration_payload(name="User Three", email="user-three@example.com"),
        )

    assert first.status_code == 201
    assert second.status_code == 201
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1


def test_register_rejects_honeypot_field(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        json=build_registration_payload(
            name="Spam Bot",
            email="spambot@example.com",
            website="https://bad.example",
        ),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Signup request rejected."


def test_register_rejects_fast_submission(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        json=build_registration_payload(
            name="Fast Bot",
            email="fastbot@example.com",
            seconds_ago=0,
        ),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Signup request rejected."


def test_rate_limit_state_survives_a_fresh_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with make_client(tmp_path, monkeypatch, secure_cookie=False) as first_client:
        for _ in range(5):
            first_client.post(
                "/auth/login",
                json={"email": "maya@example.com", "password": "WrongPass1!"},
            )

    with make_client(tmp_path, monkeypatch, secure_cookie=False, seed=False) as second_client:
        blocked = second_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )

    assert blocked.status_code == 429


def test_legacy_users_post_route_is_not_exposed(client: TestClient) -> None:
    response = client.post(
        "/users",
        json=build_registration_payload(
            name="Legacy User",
            email="legacy@example.com",
        ),
    )

    assert response.status_code == 405


def test_password_change_rotates_session_and_invalidates_old_token(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    old_token = client.cookies["skintelligent_session"]
    update = client.patch("/me", json={"password": "NewPassword123!"})

    assert update.status_code == 200
    new_token = update.cookies["skintelligent_session"]
    assert new_token != old_token

    client.cookies.set("skintelligent_session", old_token)
    assert client.get("/me").status_code == 401

    client.cookies.set("skintelligent_session", new_token)
    me = client.get("/me")
    assert me.status_code == 200
    assert me.json()["email"] == "maya@example.com"

    old_password_login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert old_password_login.status_code == 401

    new_password_login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "NewPassword123!"},
    )
    assert new_password_login.status_code == 200


def test_generate_recommendations_requires_session_and_persists_history(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    generated = client.post("/me/recommendations/generate", params={"limit": 3})

    assert generated.status_code == 200
    generated_payload = generated.json()
    assert len(generated_payload["recommendations"]) == 3
    assert generated_payload["recommendations"][0]["product_id"] == 501

    history = client.get("/me/recommendation-history")
    assert history.status_code == 200
    assert len(history.json()) == 4

    cached = client.get("/me/recommendations", params={"limit": 3})
    assert cached.status_code == 200
    cached_payload = cached.json()
    assert cached_payload["generated_at"] == generated_payload["generated_at"]
    assert cached_payload["recommendations"][0]["product_id"] == 501

    forbidden = client.get("/users/102")
    assert forbidden.status_code == 403


def test_recommendation_generation_query_count_is_bounded(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    with count_queries() as statements:
        response = client.post("/me/recommendations/generate", params={"limit": 3})

    assert response.status_code == 200
    assert len(statements) <= 9


def test_session_last_seen_is_not_rewritten_on_every_request(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    session_token = client.cookies["skintelligent_session"]
    token_hash = hash_session_token(session_token)
    engine = get_engine()
    with Session(engine) as session:
        auth_session = session.query(AuthSessionTable).filter_by(token_hash=token_hash).one()
        original_last_seen = auth_session.last_seen_at

    me = client.get("/me")
    assert me.status_code == 200

    with Session(engine) as session:
        auth_session = session.query(AuthSessionTable).filter_by(token_hash=token_hash).one()
        assert auth_session.last_seen_at == original_last_seen


def test_auth_maintenance_cleans_expired_sessions_and_stale_rate_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with make_client(
        tmp_path,
        monkeypatch,
        secure_cookie=False,
        extra_env={"SKINTELLIGENT_SESSION_CLEANUP_INTERVAL_MINUTES": "0"},
    ) as maintenance_client:
        engine = get_engine()
        now = datetime.now(timezone.utc)
        with Session(engine) as session:
            session.add(
                AuthSessionTable(
                    user_id=101,
                    token_hash="expired-session-hash",
                    created_at=now - timedelta(days=2),
                    expires_at=now - timedelta(hours=1),
                    last_seen_at=now - timedelta(days=1),
                )
            )
            session.add(
                AuthRateLimitTable(
                    action="login",
                    identifier="stale@example.com",
                    source_ip="testclient",
                    failure_count=2,
                    window_started_at=now - timedelta(hours=1),
                    last_failed_at=now - timedelta(hours=1),
                    blocked_until=None,
                )
            )
            session.commit()

        response = maintenance_client.post(
            "/auth/login",
            json={"email": "maya@example.com", "password": "Password123!"},
        )

        assert response.status_code == 200

        with Session(engine) as session:
            expired_session = (
                session.query(AuthSessionTable)
                .filter_by(token_hash="expired-session-hash")
                .one_or_none()
            )
            stale_rate_limit = (
                session.query(AuthRateLimitTable)
                .filter_by(action="login", identifier="stale@example.com", source_ip="testclient")
                .one_or_none()
            )

        assert expired_session is None
        assert stale_rate_limit is None


def test_me_explanations_endpoint_returns_reason_codes(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    response = client.get("/me/explanations", params={"product_id": 501})

    assert response.status_code == 200
    payload = response.json()
    assert payload["product_name"] == "Niacinamide Balance Serum"
    assert any("Matches oily skin" == reason for reason in payload["reason_codes"])
    assert "ingredient fit" in payload["summary"].lower()


def test_me_products_returns_personalized_summaries(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    response = client.get("/me/products", params={"search": "serum", "limit": 3})

    assert response.status_code == 200
    payload = response.json()
    assert payload
    assert len(payload) <= 3
    assert payload[0]["product_id"] == 501
    saved_ids = {item["product_id"] for item in payload if item["saved"]}
    assert 508 in saved_ids
    assert "final_score" in payload[0]
    assert payload[0]["worth_the_hype"]["label"]


def test_me_product_analysis_returns_composed_payload(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    response = client.get("/me/products/508/analysis")

    assert response.status_code == 200
    payload = response.json()
    assert payload["product"]["product_id"] == 508
    assert payload["saved"] is True
    assert payload["final_score"] > 0
    assert "ingredient fit" in payload["summary"].lower()


def test_me_product_analysis_returns_not_found_for_missing_product(client: TestClient) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    response = client.get("/me/products/999999/analysis")

    assert response.status_code == 404


def test_me_products_require_authentication(client: TestClient) -> None:
    assert client.get("/me/products").status_code == 401
    assert client.get("/me/products/501/analysis").status_code == 401


def test_me_products_require_existing_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with make_client(tmp_path, monkeypatch, secure_cookie=False, seed=False) as empty_client:
        register = empty_client.post(
            "/auth/register",
            json=build_registration_payload(
                name="Avery Holt",
                email="avery@example.com",
            ),
        )
        assert register.status_code == 201

        list_response = empty_client.get("/me/products")
        analysis_response = empty_client.get("/me/products/501/analysis")

    assert list_response.status_code == 400
    assert analysis_response.status_code == 400


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("GET", "/users", {}),
        ("GET", "/users/101", {}),
        ("GET", "/users/101/profile", {}),
        ("PUT", "/users/101/profile", {"json": {"skin_type": "oily"}}),
        ("GET", "/users/101/saved-products", {}),
        ("POST", "/users/101/saved-products", {"json": {"product_id": 501}}),
        ("DELETE", "/users/101/saved-products/501", {}),
        ("GET", "/users/101/recommendation-history", {}),
        ("GET", "/recommendations", {"params": {"user_id": 101}}),
        ("POST", "/recommendations/users/101/generate", {}),
        ("GET", "/explanations", {"params": {"user_id": 101, "product_id": 501}}),
    ],
)
def test_private_legacy_routes_require_authentication(
    client: TestClient,
    method: str,
    path: str,
    kwargs: dict,
) -> None:
    response = client.request(method, path, **kwargs)

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("GET", "/users/102", {}),
        ("GET", "/users/102/profile", {}),
        ("PUT", "/users/102/profile", {"json": {"skin_type": "oily"}}),
        ("GET", "/users/102/saved-products", {}),
        ("POST", "/users/102/saved-products", {"json": {"product_id": 501}}),
        ("DELETE", "/users/102/saved-products/501", {}),
        ("GET", "/users/102/recommendation-history", {}),
        ("GET", "/recommendations", {"params": {"user_id": 102}}),
        ("POST", "/recommendations/users/102/generate", {}),
        ("GET", "/explanations", {"params": {"user_id": 102, "product_id": 501}}),
    ],
)
def test_private_legacy_routes_reject_cross_user_access(
    client: TestClient,
    method: str,
    path: str,
    kwargs: dict,
) -> None:
    login = client.post(
        "/auth/login",
        json={"email": "maya@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    response = client.request(method, path, **kwargs)

    assert response.status_code == 403
