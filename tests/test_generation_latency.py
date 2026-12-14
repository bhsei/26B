"""T-03: verify the stored provider timing without sleeping or calling an AI."""

from app.models import GenerationRequest


def test_latency_is_stored_for_initial_and_regenerated_requests(client, application, monkeypatch):
    ticks = iter([100.0, 100.125, 200.0, 200.375])
    monkeypatch.setattr("app.services.suggestions.perf_counter", lambda: next(ticks))
    payload = {"scene_hint": "A cafe", "selected_symbols": ["water"], "language": "en"}
    first = client.post("/api/suggestions", json=payload)
    assert first.status_code == 201, first.text
    second = client.post("/api/suggestions", json=payload | {
        "parent_request_id": first.json()["request_id"]})
    assert second.status_code == 201, second.text
    with application.state.sessions() as db:
        for response, expected in [(first, 125), (second, 375)]:
            row = db.get(GenerationRequest, response.json()["request_id"])
            assert row.latency_ms == expected
            assert isinstance(row.latency_ms, int)


def test_sub_millisecond_provider_time_is_stored_as_zero(client, application, monkeypatch):
    ticks = iter([100.0, 100.00025])
    monkeypatch.setattr("app.services.suggestions.perf_counter", lambda: next(ticks))
    response = client.post("/api/suggestions", json={"intent_text": "I want coffee"})
    assert response.status_code == 201, response.text
    with application.state.sessions() as db:
        assert db.get(GenerationRequest, response.json()["request_id"]).latency_ms == 0
