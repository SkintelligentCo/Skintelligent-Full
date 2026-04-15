from __future__ import annotations

from ipaddress import ip_address, ip_network

from fastapi import Request

from app.core.config import Settings, get_settings


def _parse_ip(candidate: str | None):
    if not candidate:
        return None
    try:
        return ip_address(candidate.strip())
    except ValueError:
        return None


def resolve_client_ip(
    direct_host: str | None,
    forwarded_for: str | None,
    trusted_proxy_cidrs: tuple[str, ...],
) -> str:
    direct_ip = _parse_ip(direct_host)
    if direct_ip is None:
        return direct_host or "unknown"

    trusted_networks = tuple(ip_network(value, strict=False) for value in trusted_proxy_cidrs)
    if not trusted_networks or not any(direct_ip in network for network in trusted_networks):
        return direct_ip.compressed

    forwarded_chain = [value.strip() for value in (forwarded_for or "").split(",") if value.strip()]
    for candidate in forwarded_chain:
        forwarded_ip = _parse_ip(candidate)
        if forwarded_ip is not None:
            return forwarded_ip.compressed

    return direct_ip.compressed


def get_client_ip(request: Request, settings: Settings | None = None) -> str:
    active_settings = settings or get_settings()
    direct_host = request.client.host if request.client else None
    forwarded_for = request.headers.get(active_settings.forwarded_for_header)
    return resolve_client_ip(
        direct_host,
        forwarded_for,
        active_settings.trusted_proxy_cidrs_list,
    )


def build_retry_after_headers(retry_after_seconds: int | None) -> dict[str, str] | None:
    if retry_after_seconds is None:
        return None
    return {"Retry-After": str(max(1, retry_after_seconds))}
