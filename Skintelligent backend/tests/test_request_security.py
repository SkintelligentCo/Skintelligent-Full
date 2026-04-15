from app.core.request_security import resolve_client_ip


def test_resolve_client_ip_ignores_forwarded_for_from_untrusted_proxy() -> None:
    resolved = resolve_client_ip(
        "198.51.100.10",
        "203.0.113.7, 198.51.100.20",
        ("127.0.0.1/32",),
    )

    assert resolved == "198.51.100.10"


def test_resolve_client_ip_uses_forwarded_for_from_trusted_proxy() -> None:
    resolved = resolve_client_ip(
        "127.0.0.1",
        "203.0.113.7, 198.51.100.20",
        ("127.0.0.1/32",),
    )

    assert resolved == "203.0.113.7"
