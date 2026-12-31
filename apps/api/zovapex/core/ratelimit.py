import hashlib
from functools import lru_cache

import structlog
from fastapi import Request
from redis import Redis
from redis.exceptions import RedisError

from zovapex.core.config import get_settings
from zovapex.core.errors import ApiError

log = structlog.get_logger()


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(
        get_settings().redis_url, socket_timeout=1, socket_connect_timeout=1, decode_responses=True
    )


def client_ip(request: Request) -> str:
    """Address of the client, honouring only the proxies we were told to trust."""
    hops = get_settings().trusted_proxy_hops
    if hops:
        forwarded = [
            part.strip()
            for header in request.headers.getlist("x-forwarded-for")
            for part in header.split(",")
        ]
        if len(forwarded) >= hops:
            return forwarded[-hops][:64]
    return request.client.host if request.client else "unknown"


def enforce(scope: str, subject: str, *, limit: int, window_seconds: int) -> None:
    """Fixed-window limit. Fails open when Redis is unavailable (see docs/SECURITY.md)."""
    if not get_settings().rate_limit_enabled:
        return
    digest = hashlib.sha256(subject.encode()).hexdigest()[:32]
    key = f"rl:{scope}:{digest}"
    try:
        with get_redis().pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=window_seconds, nx=True)
            pipe.incr(key)
            count = int(pipe.execute()[1])
    except RedisError:
        log.error("rate_limit_unavailable", scope=scope, exc_info=True)
        return
    if count > limit:
        raise ApiError(429, "rate_limited", "Too many attempts. Wait a few minutes and try again.")
