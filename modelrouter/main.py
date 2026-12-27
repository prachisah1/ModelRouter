import asyncio
import logging
import math
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from opentelemetry import metrics, trace
from redis.asyncio import Redis
from modelrouter.config import get_settings
from modelrouter.limits import QuotaExceeded, QuotaManager
from modelrouter.providers import ProviderClient
from modelrouter.routing import Router
from modelrouter.schemas import ChatCompletionRequest
from modelrouter.telemetry import configure_telemetry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("modelrouter")
settings = get_settings()
configure_telemetry(settings.otel_service_name, settings.otel_exporter_otlp_endpoint)
tracer = trace.get_tracer("modelrouter.gateway")
meter = metrics.get_meter("modelrouter.gateway")
requests_metric = meter.create_counter("modelrouter.requests")
latency_metric = meter.create_histogram("modelrouter.provider.latency", unit="ms")
tokens_metric = meter.create_counter("modelrouter.tokens")
cost_metric = meter.create_counter("modelrouter.estimated_cost", unit="USD")

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.providers = [ProviderClient(p, settings.request_timeout_seconds,
        settings.circuit_breaker_failures, settings.circuit_breaker_reset_seconds)
        for p in settings.providers()]
    app.state.router = Router(app.state.providers, settings.routing_policy)
    try:
        yield
    finally:
        await asyncio.gather(*(p.close() for p in app.state.providers), return_exceptions=True)
        await app.state.redis.aclose()

app = FastAPI(title="ModelRouter", version="0.1.0", lifespan=lifespan)

async def identify_user(authorization: str | None = Header(default=None)):
    if not settings.modelrouter_api_key:
        return "anonymous"
    if authorization != f"Bearer {settings.modelrouter_api_key}":
        raise HTTPException(401, "Invalid gateway API key")
    return "default-user"

@app.get("/health")
async def health(request: Request):
    return {"status": "ok", "redis": bool(await request.app.state.redis.ping()),
            "providers": request.app.state.router.health()}

@app.get("/ready")
async def ready(request: Request):
    if not any(p["available"] for p in request.app.state.router.health()):
        raise HTTPException(503, "No provider currently available")
    return {"ready": True}

@app.get("/v1/providers")
async def providers(request: Request):
    return {"providers": request.app.state.router.health()}

@app.post("/v1/chat/completions")
async def chat_completions(body: ChatCompletionRequest, request: Request,
                           user_id: str = Depends(identify_user),
                           x_user_id: str | None = Header(default=None)):
    if body.stream:
        raise HTTPException(501, "Streaming is not implemented yet")
    user_id = x_user_id or user_id
    quotas = QuotaManager(request.app.state.redis, settings.rate_limit_per_minute,
                          settings.token_budget_per_day)
    prompt = " ".join(str(m.content) for m in body.messages)
    prompt_tokens = max(1, math.ceil(len(prompt) / 4))
    reserved = prompt_tokens + (body.max_tokens or 1024)
    try:
        await quotas.check_request(user_id)
        await quotas.reserve_tokens(user_id, reserved)
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc)) from exc

    candidates = request.app.state.router.candidates(body.model)
    if not candidates:
        await quotas.reconcile_tokens(user_id, reserved, 0)
        raise HTTPException(503, f"No healthy provider supports model {body.model}")

    errors = []
    payload = body.model_dump(exclude_none=True)
    with tracer.start_as_current_span("modelrouter.route") as span:
        span.set_attribute("llm.model", body.model)
        for attempt in range(settings.max_retries + 1):
            provider = candidates[attempt % len(candidates)]
            try:
                response, latency = await provider.chat(payload)
                usage = response.get("usage", {})
                input_tokens = int(usage.get("prompt_tokens", prompt_tokens))
                output_tokens = int(usage.get("completion_tokens", 0))
                actual = int(usage.get("total_tokens", input_tokens + output_tokens))
                await quotas.reconcile_tokens(user_id, reserved, actual)
                cost = (input_tokens / 1000 * provider.config.input_cost_per_1k
                        + output_tokens / 1000 * provider.config.output_cost_per_1k)
                span.set_attribute("llm.provider", provider.config.name)
                span.set_attribute("llm.tokens.total", actual)
                span.set_attribute("llm.cost.usd", cost)
                latency_metric.record(latency, {"provider": provider.config.name})
                tokens_metric.add(actual, {"provider": provider.config.name})
                cost_metric.add(cost, {"provider": provider.config.name})
                requests_metric.add(1, {"provider": provider.config.name, "status": "success"})
                response.setdefault("model", body.model)
                response["modelrouter"] = {"provider": provider.config.name,
                    "latency_ms": round(latency, 2), "estimated_cost_usd": round(cost, 8)}
                return response
            except Exception as exc:
                logger.warning("Provider %s failed: %s", provider.config.name, exc)
                errors.append(f"{provider.config.name}: {type(exc).__name__}")
                await asyncio.sleep(min(0.2 * 2 ** attempt, 1.0))
    await quotas.reconcile_tokens(user_id, reserved, 0)
    requests_metric.add(1, {"status": "error"})
    raise HTTPException(502, {"message": "All provider attempts failed", "errors": errors})
