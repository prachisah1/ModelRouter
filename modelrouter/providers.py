import time
from collections import deque
import httpx
from modelrouter.config import ProviderConfig

class CircuitBreaker:
    def __init__(self, threshold: int, reset_seconds: int):
        self.threshold, self.reset_seconds = threshold, reset_seconds
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.reset_seconds:
            self.opened_at, self.failures = None, 0
            return False
        return True

    def success(self):
        self.failures, self.opened_at = 0, None

    def failure(self):
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()

class ProviderClient:
    def __init__(self, config: ProviderConfig, timeout: float, threshold: int, reset_seconds: int):
        self.config = config
        self.client = httpx.AsyncClient(
            base_url=config.base_url.rstrip("/") + "/",
            timeout=timeout,
            headers={"Authorization": f"Bearer {config.api_key}"} if config.api_key else {},
        )
        self.breaker = CircuitBreaker(threshold, reset_seconds)
        self.latencies = deque(maxlen=50)
        self.last_error = None
        self.last_success = None

    def supports(self, model: str) -> bool:
        return not self.config.models or model in self.config.models

    @property
    def available(self) -> bool:
        return not self.breaker.is_open

    @property
    def avg_latency_ms(self) -> float:
        return sum(self.latencies) / len(self.latencies) if self.latencies else float("inf")

    async def chat(self, payload: dict):
        if not self.available:
            raise RuntimeError(f"Circuit open: {self.config.name}")
        started = time.perf_counter()
        try:
            response = await self.client.post("chat/completions", json=payload)
            response.raise_for_status()
            latency = (time.perf_counter() - started) * 1000
            self.latencies.append(latency)
            self.last_success, self.last_error = time.time(), None
            self.breaker.success()
            return response.json(), latency
        except Exception as exc:
            self.last_error = str(exc)
            self.breaker.failure()
            raise

    def health_snapshot(self):
        return {"name": self.config.name, "available": self.available,
                "avg_latency_ms": round(self.avg_latency_ms, 2) if self.latencies else None,
                "last_success": self.last_success, "last_error": self.last_error}

    async def close(self):
        await self.client.aclose()
