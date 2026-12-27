# ModelRouter

A centralized, fault-tolerant gateway for routing LLM requests across multiple providers.

## Features
- FastAPI chat-completions gateway with an OpenAI-compatible request shape.
- Configurable provider selection: round-robin and lowest-observed-latency.
- Provider health tracking, retries, timeouts, and circuit breakers.
- Redis-backed per-user request limits and daily token budgets.
- OpenTelemetry traces and metrics for latency, token usage, errors, and estimated cost.
- Docker Compose development environment.

## Architecture
```text
Client -> FastAPI Gateway -> Auth / Quotas (Redis) -> Routing Policy
                                                |-> Provider A
                                                |-> Provider B
                                                |-> Provider C
                         OpenTelemetry -> OTLP Collector
```

## Quick start
Requires Python 3.11+ or Docker.

```bash
cp .env.example .env
# Add your provider key and configure MODELROUTER_PROVIDERS in .env
docker compose up --build
```

API docs: http://localhost:8000/docs

## Example request
```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer dev-token" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Hello"}]}'
```

## Provider configuration
Set `MODELROUTER_PROVIDERS` to a JSON array in `.env`:
```dotenv
MODELROUTER_PROVIDERS=[{"name":"openai","base_url":"https://api.openai.com/v1","api_key":"${OPENAI_API_KEY}","models":["gpt-4o-mini"],"input_cost_per_1k":0.00015,"output_cost_per_1k":0.0006}]
```
Provider endpoints must implement the OpenAI-compatible `/chat/completions` endpoint.

## Development
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn modelrouter.main:app --reload
pytest
```

## Configuration
See `.env.example` for all supported environment variables. Cost is an estimate based on configured per-token rates; it is not a provider invoice. Token reservation is estimated before dispatch and reconciled against provider usage when returned.

## Security
Set a strong `MODELROUTER_API_KEY` before exposing the gateway. The included development token is not production-safe. Use a secret manager, proper tenant authentication, and network controls in production. Never commit real API keys.

## Roadmap
- [ ] Streaming responses
- [ ] Provider-specific adapters
- [ ] Persistent distributed circuit-breaker state
- [ ] Tenant-level routing policies and admin API
- [ ] Dashboards and load testing

## License
MIT
