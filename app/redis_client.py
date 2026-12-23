# redis_client.py (#13)
# ONE connection to Redis for the whole app, made the first time it is needed.
# decode_responses=True = Redis gives back normal text (str) instead of bytes.

import redis

from app.config import settings

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        # socket timeouts: if Redis is not running, fail after 2 seconds instead of hanging
        _client = redis.Redis.from_url(settings.redis_url, decode_responses=True,
                                       socket_connect_timeout=2, socket_timeout=2)
    return _client
