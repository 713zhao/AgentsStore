"""
Rate limiting service using token bucket algorithm with Redis
"""
import time
from typing import Optional
from ..logging_config import logger


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded."""
    
    def __init__(self, limit: int, window: int, retry_after: int):
        self.limit = limit
        self.window = window
        self.retry_after = retry_after
        super().__init__(f"Rate limit exceeded: {limit} requests per {window}s")


class RateLimiterService:
    """
    Token bucket rate limiter backed by Redis.
    
    Enforces per-operation limits:
      - Search: 1000 requests/hour
      - Install: 100 requests/hour  
      - Upload: 20 requests/day
      - Default: 500 requests/hour
    """

    # Operation-specific limits (requests, window_seconds)
    LIMITS = {
        "search": (1000, 3600),
        "install": (100, 3600),
        "upload": (20, 86400),
        "default": (500, 3600),
    }

    def __init__(self, redis_client):
        self.redis = redis_client

    def _key(self, client_id: str, operation: str) -> str:
        return f"ratelimit:{operation}:{client_id}"

    async def check(self, client_id: str, operation: str = "default") -> dict:
        """
        Check rate limit for a client+operation pair.
        
        Args:
            client_id: Unique identifier (user_id, IP address)
            operation: Operation type (search, install, upload, default)
        
        Returns:
            Dict with remaining, limit, reset_at
        
        Raises:
            RateLimitExceeded: If limit is exceeded
        """
        limit, window = self.LIMITS.get(operation, self.LIMITS["default"])
        key = self._key(client_id, operation)

        current_time = int(time.time())
        window_start = current_time - window

        # Use sliding window log approach
        pipe = self.redis.pipeline()
        # Remove old entries outside window
        pipe.zremrangebyscore(key, 0, window_start)
        # Count current requests in window
        pipe.zcard(key)
        # Add current request timestamp
        pipe.zadd(key, {str(current_time): current_time})
        # Set expiry
        pipe.expire(key, window)
        results = await pipe.execute()

        current_count = results[1]  # Count before adding new request

        if current_count >= limit:
            # Find oldest entry to calculate retry_after
            oldest = await self.redis.zrange(key, 0, 0, withscores=True)
            if oldest:
                retry_after = int(oldest[0][1]) + window - current_time
            else:
                retry_after = window

            raise RateLimitExceeded(limit=limit, window=window, retry_after=max(0, retry_after))

        remaining = limit - current_count - 1
        reset_at = current_time + window

        return {
            "limit": limit,
            "remaining": remaining,
            "reset_at": reset_at,
        }

    async def is_allowed(
        self, client_id: str, operation: str = "default"
    ) -> tuple[bool, Optional[dict]]:
        """
        Check if request is allowed without raising exception.
        
        Returns:
            Tuple of (is_allowed, rate_limit_info)
        """
        try:
            info = await self.check(client_id, operation)
            return True, info
        except RateLimitExceeded as e:
            return False, {"retry_after": e.retry_after, "limit": e.limit, "window": e.window}
