import json
import os
from functools import lru_cache
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class ProviderConfig(BaseModel):
    name: str
    base_url: str
    api_key: str = ""
    models: list[str] = Field(default_factory=list)
    input_cost_per_1k: float = 0.0
    output_cost_per_1k: float = 0.0

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    modelrouter_api_key: str = ""
    modelrouter_providers: str = "[]"
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_per_minute: int = 60
    token_budget_per_day: int = 100000
    request_timeout_seconds: float = 30
    max_retries: int = 2
    circuit_breaker_failures: int = 3
    circuit_breaker_reset_seconds: int = 30
    routing_policy: str = "round_robin"
    otel_service_name: str = "modelrouter"
    otel_exporter_otlp_endpoint: str = ""

    def providers(self) -> list[ProviderConfig]:
        configs = []
        for item in json.loads(self.modelrouter_providers):
            key = item.get("api_key", "")
            if key.startswith("${") and key.endswith("}"):
                key = os.getenv(key[2:-1], "")
            item["api_key"] = key
            configs.append(ProviderConfig(**item))
        return configs

@lru_cache
def get_settings() -> Settings:
    return Settings()
