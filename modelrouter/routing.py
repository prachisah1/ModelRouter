import itertools

class Router:
    def __init__(self, providers, policy="round_robin"):
        self.providers = providers
        self.policy = policy
        self._cycle = itertools.cycle(providers)

    def candidates(self, model: str):
        eligible = [p for p in self.providers if p.supports(model) and p.available]
        if self.policy == "lowest_latency":
            return sorted(eligible, key=lambda p: p.avg_latency_ms)
        if not eligible:
            return []
        start = next(self._cycle)
        return [p for p in eligible if p is not start] + ([start] if start in eligible else [])

    def health(self):
        return [p.health_snapshot() for p in self.providers]
