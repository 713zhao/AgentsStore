"""
Redis cache client for rate limiting and session storage
"""
import redis.asyncio as aioredis
from .config import settings
from .logging_config import logger

redis_client = None


async def init_redis():
    """Initialize Redis connection (call during app startup)"""
    global redis_client
    try:
        redis_client = aioredis.from_url(
            settings.redis_url,
            encoding="utf8",
            decode_responses=True,
        )
        await redis_client.ping()
        logger.info("Redis connection established", url=settings.redis_url)
    except Exception as e:
        logger.error("Failed to connect to Redis", error=str(e))
        # Don't raise - allow app to run without Redis (useful for testing)
        redis_client = None


async def close_redis():
    """Close Redis connection"""
    global redis_client
    if redis_client:
        try:
            await redis_client.close()
            logger.info("Redis connection closed")
        except Exception as e:
            logger.error("Error closing Redis connection", error=str(e))


async def get_redis():
    """Get Redis client for dependency injection"""
    if redis_client is None:
        raise RuntimeError("Redis not initialized or connection failed")
    return redis_client


class RateLimiter:
    """Token bucket rate limiter using Redis"""
    
    def __init__(self, redis, key_prefix: str = "ratelimit"):
        self.redis = redis
        self.key_prefix = key_prefix
    
    async def is_allowed(self, client_id: str, limit: int = 100, window: int = 3600) -> bool:
        """
        Check if client is within rate limit
        
        Args:
            client_id: Unique identifier (IP, user_id, etc.)
            limit: Max requests per window
            window: Time window in seconds
        
        Returns:
            True if within limit, False otherwise
        """
        if self.redis is None:
            return True  # Allow all if Redis is not available
            
        key = f"{self.key_prefix}:{client_id}"
        current = await self.redis.get(key)
        
        if current is None:
            await self.redis.setex(key, window, 1)
            return True
        
        count = int(current)
        if count < limit:
            await self.redis.incr(key)
            return True
        
        return False
