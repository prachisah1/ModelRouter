from datetime import datetime, timezone
from redis.asyncio import Redis

class QuotaExceeded(Exception):
    pass

class QuotaManager:
    def __init__(self, redis: Redis, requests_per_minute: int, daily_token_budget: int):
        self.redis = redis
        self.requests_per_minute = requests_per_minute
        self.daily_token_budget = daily_token_budget

    async def check_request(self, user_id: str) -> None:
        minute = int(datetime.now(timezone.utc).timestamp()) // 60
        key = f"quota:req:{user_id}:{minute}"
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, 70)
        if count > self.requests_per_minute:
            raise QuotaExceeded("Per-user request rate limit exceeded")

    async def reserve_tokens(self, user_id: str, amount: int) -> None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"quota:tokens:{user_id}:{day}"
        total = await self.redis.incrby(key, amount)
        if total == amount:
            await self.redis.expire(key, 86400)
        if total > self.daily_token_budget:
            await self.redis.decrby(key, amount)
            raise QuotaExceeded("Daily token budget exceeded")

    async def reconcile_tokens(self, user_id: str, reserved: int, actual: int) -> None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        await self.redis.incrby(f"quota:tokens:{user_id}:{day}", actual - reserved)
