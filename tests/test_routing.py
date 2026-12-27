from modelrouter.routing import Router

class FakeProvider:
    def __init__(self, name, models, latency=10):
        self.name, self.models, self.avg_latency_ms = name, models, latency
        self.available = True
    def supports(self, model):
        return model in self.models
    def health_snapshot(self):
        return {"name": self.name, "available": self.available}

def test_model_filtering():
    router = Router([FakeProvider("a", ["m1"]), FakeProvider("b", ["m2"])])
    assert [p.name for p in router.candidates("m1")] == ["a"]
    assert router.candidates("missing") == []

def test_lowest_latency():
    router = Router([FakeProvider("slow", ["m"], 80), FakeProvider("fast", ["m"], 10)],
                    policy="lowest_latency")
    assert [p.name for p in router.candidates("m")] == ["fast", "slow"]
