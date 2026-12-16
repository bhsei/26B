import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import httpx
import pytest
from alembic import command
from alembic.config import Config
from conftest import sign_in
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from app.models import GenerationRequest
from app.providers.base import ProviderUnavailable
from app.providers.chain import ChainProvider
from app.schemas import SuggestionInput
from app.services.auth import create_user
from src.ai.chain import DEFAULT_ORDER, Entry, ProviderChain, UsageStore
from src.ai.gemini_common import PROMPT_VERSION
from src.ai.providers import GeminiProvider

FIRST = "gemini-3.5-flash-lite"
SECOND = "gemini-3.1-flash-lite"
ORDER = f"gemini:{FIRST},gemini:{SECOND}"
THREE = ["Water, please.", "Could I have some water?", "I would like water, please."]
DAILY_429 = json.dumps(
    {
        "error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [
                        {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}
                    ],
                },
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "40s"},
            ],
        }
    }
)


def gemini_answer(sentences):
    text = json.dumps({"sentences": sentences})
    return {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 150, "candidatesTokenCount": 30},
    }


def text_answer(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}


class Model:
    """Fake Gemini API: keeps every request and answers with handler(request, number)."""

    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return self.handler(request, len(self.requests))

    def parts(self, index=-1):
        return json.loads(self.requests[index].content)["contents"][0]["parts"]

    def user_data(self, index=-1):
        return json.loads(self.parts(index)[0]["text"])


def answers(sentences):
    return Model(lambda request, number: httpx.Response(200, json=gemini_answer(sentences)))


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def fake_key(monkeypatch):
    # The registry also reads the developer's .env file; the tests must not.
    monkeypatch.setattr("src.ai.registry.env_value", lambda name: os.environ.get(name, ""))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")


@pytest.fixture
def start(tmp_path, monkeypatch, fake_key):
    """start(model) -> (client, provider): the real app with a chain over the fake API."""
    url = "sqlite:///" + (tmp_path / "test.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    clients = []

    def make(model=None, provider=None, daily_cap=16):
        provider = provider or ChainProvider.from_order(
            ORDER, daily_cap, tmp_path / "usage.json", transport=httpx.MockTransport(model)
        )
        app = create_app(Settings(database_url=url, _env_file=None), provider)
        # /api/suggestions needs a signed-in user since the auth change on main.
        email = f"owner{len(clients)}@example.test"
        create_user(email, "Owner-password-123!", app.state.sessions)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        sign_in(client, email)
        return client, provider

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def photo(size=(800, 600)):
    output = BytesIO()
    Image.new("RGB", size, (200, 180, 150)).save(output, format="JPEG")
    return output.getvalue()


def test_text_request_returns_three_sentences_from_the_chain(start):
    model = answers(THREE)
    client, provider = start(model)
    response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
    assert response.status_code == 201
    body = response.json()
    assert [s["text"] for s in body["suggestions"]] == THREE
    assert body["provider"] == "chain" and body["image_analyzed"] is False
    assert len(model.parts()) == 1  # no photo part
    assert provider.last["provider"] == f"gemini:{FIRST}"
    assert provider.last["attempts"] == [{"provider": f"gemini:{FIRST}", "outcome": "ok"}]
    assert provider.last["deadline_reached"] is False


def test_photo_reaches_the_model_as_small_jpeg(start):
    model = answers(THREE)
    client, _ = start(model)
    response = client.post(
        "/api/suggestions/image",
        data={"payload": json.dumps({"selected_symbols": ["water"]})},
        files={"image": ("photo.jpg", photo(), "image/jpeg")},
    )
    assert response.status_code == 201
    assert response.json()["image_analyzed"] is True
    assert len(response.json()["suggestions"]) == 3
    inline = model.parts()[1]["inline_data"]
    assert inline["mime_type"] == "image/jpeg"
    with Image.open(BytesIO(base64.b64decode(inline["data"]))) as sent:
        assert sent.format == "JPEG" and max(sent.size) == 384


def test_user_input_is_json_data_and_parent_sentences_are_avoided(start):
    second = ["Some water, please.", "May I have water?", "Please bring me water."]
    model = Model(
        lambda request, number: httpx.Response(200, json=gemini_answer([THREE, second][number - 1]))
    )
    client, _ = start(model)
    payload = {
        "selected_symbols": ["water", "cold"],
        "intent_text": "I am thirsty",
        "scene_hint": "A café",
    }
    first = client.post("/api/suggestions", json=payload).json()
    assert model.user_data() == {
        "symbols": ["water", "cold"],
        "intention": "I am thirsty",
        "scene_hint": "A café",
        "avoid": [],
    }
    system = json.loads(model.requests[0].content)["systemInstruction"]["parts"][0]["text"]
    assert "thirsty" not in system and "café" not in system
    again = client.post(
        "/api/suggestions", json={**payload, "parent_request_id": first["request_id"]}
    )
    assert again.status_code == 201
    assert sorted(model.user_data()["avoid"]) == sorted(THREE)
    assert [s["text"] for s in again.json()["suggestions"]] == second


def test_quota_error_on_first_model_falls_back_to_second(start):
    def handler(request, number):
        if FIRST in request.url.path:
            return httpx.Response(429, text=DAILY_429)
        return httpx.Response(200, json=gemini_answer(THREE))

    model = Model(handler)
    client, provider = start(model)
    response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
    assert response.status_code == 201 and len(response.json()["suggestions"]) == 3
    assert len(model.requests) == 2
    assert provider.last["provider"] == f"gemini:{SECOND}"
    assert "daily quota" in provider.last["attempts"][0]["outcome"]


def test_timeout_on_every_model_is_503_without_model_names(start):
    def handler(request, number):
        raise httpx.ReadTimeout("slow", request=request)

    model = Model(handler)
    client, provider = start(model)
    response = client.post(
        "/api/suggestions", json={"selected_symbols": ["water"], "intent_text": "secret wish"}
    )
    assert response.status_code == 503
    assert response.json()["error_code"] == "PROVIDER_UNAVAILABLE"
    assert len(model.requests) == 2
    for word in ("gemini", FIRST, SECOND, "timed out", "fake-key"):
        assert word not in response.text
    assert provider.last["provider"] is None
    assert [a["outcome"] for a in provider.last["attempts"]] == [
        f"gemini:{FIRST}: timed out",
        f"gemini:{SECOND}: timed out",
    ]
    assert "secret wish" not in json.dumps(provider.last) and "water" not in json.dumps(
        provider.last
    )


def test_all_models_over_the_local_daily_cap_is_503(start):
    model = answers(THREE)
    client, provider = start(model, daily_cap=1)
    payload = {"selected_symbols": ["water"]}
    assert client.post("/api/suggestions", json=payload).status_code == 201
    assert client.post("/api/suggestions", json=payload).status_code == 201
    response = client.post("/api/suggestions", json=payload)
    assert response.status_code == 503
    assert response.json()["error_code"] == "PROVIDER_UNAVAILABLE"
    assert len(model.requests) == 2  # one per model, the third request calls nobody
    assert all("daily cap" in a["outcome"] for a in provider.last["attempts"])
    assert provider.last["deadline_reached"] is False


def test_deadline_reached_is_503_and_logged(start):
    clock = Clock()

    def handler(request, number):
        clock.now += 25  # the failed attempt uses up the 20 s budget
        return httpx.Response(500)

    model = Model(handler)
    transport = httpx.MockTransport(model)
    entries = [
        Entry(GeminiProvider(name, "fake-key", transport=transport)) for name in (FIRST, SECOND)
    ]
    provider = ChainProvider(ProviderChain(entries, UsageStore(None), clock=clock))
    client, _ = start(provider=provider)
    response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
    assert response.status_code == 503
    assert response.json()["error_code"] == "PROVIDER_UNAVAILABLE"
    assert len(model.requests) == 1
    assert provider.last["deadline_reached"] is True and provider.last["provider"] is None


def test_answer_that_is_not_json_gives_empty_list(start):
    model = Model(
        lambda request, number: httpx.Response(200, json=text_answer("Sorry, I cannot help."))
    )
    client, provider = start(model)
    response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
    assert response.status_code == 201
    assert response.json()["suggestions"] == []
    assert len(model.requests) == 1  # an empty answer does not use the next model
    # INC-05: the mock hint must not show when a real model answered.
    notice = response.json()["notice"]
    assert "mock" not in notice.lower() and "No new suggestions" in notice


def test_negative_wish_drops_sentence_without_negation(start):
    model = answers(
        ["Coffee with sugar, please.", "Coffee without sugar, please.", "No sugar, please."]
    )
    client, _ = start(model)
    response = client.post(
        "/api/suggestions",
        json={"selected_symbols": ["coffee"], "intent_text": "I do not want sugar"},
    )
    assert response.status_code == 201
    assert [s["text"] for s in response.json()["suggestions"]] == [
        "Coffee without sugar, please.",
        "No sugar, please.",
    ]


def test_photo_that_cannot_be_resized_is_left_out(fake_key):
    model = answers(THREE)
    provider = ChainProvider.from_order(ORDER, 16, None, transport=httpx.MockTransport(model))
    result = provider.generate(SuggestionInput(selected_symbols=["water"]), b"not a jpeg", [])
    assert result.sentences == THREE and result.image_analyzed is False
    assert len(model.parts()) == 1


def test_from_order_without_usable_entry_raises(fake_key, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError) as error:
        ChainProvider.from_order(ORDER, 16, None)
    assert "fake-key" not in str(error.value)
    with pytest.raises(ValueError):
        ChainProvider.from_order("", 16, None)


def test_from_order_keeps_entries_with_a_key_and_notes_the_missing_one(fake_key, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    order = f"groq:some-model,gemini:{FIRST},ollama:qwen3-vl:2b"
    provider = ChainProvider.from_order(order, 7, None, deadline_s=12.0, attempt_s=6.0)
    entries = provider.chain.entries
    assert [e.name for e in entries] == [f"gemini:{FIRST}", "ollama:qwen3-vl:2b"]
    assert [e.daily_cap for e in entries] == [7, None]
    assert provider.chain.budget_s == 12.0 and provider.chain.attempt_s == 6.0
    assert len(provider.notes) == 1 and "GROQ_API_KEY" in provider.notes[0]
    assert "fake-key" not in provider.notes[0]


def test_parallel_requests_cannot_pass_the_daily_cap(fake_key, tmp_path):
    model = answers(THREE)
    provider = ChainProvider.from_order(
        f"gemini:{FIRST}", 5, tmp_path / "usage.json", transport=httpx.MockTransport(model)
    )

    def call(_):
        payload = SuggestionInput(selected_symbols=["water"])
        try:
            return len(provider.generate(payload, None, []).sentences)
        except ProviderUnavailable:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(call, range(8)))
    assert len(model.requests) == 5
    assert results.count(3) == 5 and results.count(None) == 3


def stored_request(client, request_id):
    with client.app.state.sessions() as db:
        return db.get(GenerationRequest, request_id)


def test_answering_model_and_prompt_version_are_stored(start):
    # REQ-ML-006 / INC-04: each request records which model and prompt wrote it.
    model = Model(
        lambda request, number: (
            httpx.Response(429, text=DAILY_429)
            if FIRST in str(request.url)
            else httpx.Response(200, json=gemini_answer(THREE))
        )
    )
    client, _ = start(model)
    response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
    assert response.status_code == 201
    row = stored_request(client, response.json()["request_id"])
    assert row.provider == "chain"
    assert row.ai_model == f"gemini:{SECOND}"
    assert row.prompt_version == PROMPT_VERSION


def test_mock_requests_store_no_model(tmp_path, monkeypatch):
    url = "sqlite:///" + (tmp_path / "mock.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    app = create_app(Settings(database_url=url, _env_file=None))
    create_user("mock@example.test", "Owner-password-123!", app.state.sessions)
    with TestClient(app) as client:
        sign_in(client, "mock@example.test")
        response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
        row = stored_request(client, response.json()["request_id"])
    assert row.provider == "mock" and row.ai_model is None and row.prompt_version is None


def test_operator_log_has_model_and_outcome_but_no_user_input_or_key(start, caplog):
    # REQ-OBS-001: no photo, intention, symbols or secrets in the log.
    caplog.set_level("INFO", logger="app.ai")
    model = answers(THREE)
    client, _ = start(model)
    payload = {
        "selected_symbols": ["zebracrossing"],
        "intent_text": "private-wish-4711",
        "scene_hint": "hidden-scene-0815",
    }
    response = client.post(
        "/api/suggestions/image",
        data={"payload": json.dumps(payload)},
        files={"image": ("table.jpg", photo(), "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    text = caplog.text
    assert f"AI answer from gemini:{FIRST}" in text and "ok" in text
    for secret in ("zebracrossing", "private-wish-4711", "hidden-scene-0815", "fake-key"):
        assert secret not in text
    assert all(record.levelname == "INFO" for record in caplog.records if record.name == "app.ai")


def test_operator_log_warns_when_no_model_answers(start, caplog):
    caplog.set_level("INFO", logger="app.ai")
    client, _ = start(Model(lambda request, number: httpx.Response(503)))
    response = client.post(
        "/api/suggestions", json={"selected_symbols": ["water"], "intent_text": "private-wish"}
    )
    assert response.status_code == 503
    warnings = [r for r in caplog.records if r.name == "app.ai" and r.levelname == "WARNING"]
    assert len(warnings) == 1 and "AI unavailable" in warnings[0].getMessage()
    assert "private-wish" not in caplog.text and "fake-key" not in caplog.text


def test_retired_model_is_not_called_again_through_the_api(start):
    # INC-37 end to end: the first model answers 404 once and is then left out.
    model = Model(
        lambda request, number: (
            httpx.Response(404, json={"error": {"code": 404, "status": "NOT_FOUND"}})
            if FIRST in str(request.url)
            else httpx.Response(200, json=gemini_answer(THREE))
        )
    )
    client, provider = start(model)
    for _ in range(3):
        response = client.post("/api/suggestions", json={"selected_symbols": ["water"]})
        assert response.status_code == 201
    assert sum(FIRST in str(r.url) for r in model.requests) == 1
    assert provider.last["attempts"][0]["outcome"] == "skipped: model retired (HTTP 404)"


def chain_settings(tmp_path, **values):
    url = "sqlite:///" + (tmp_path / "switch.db").as_posix()
    usage = (tmp_path / "usage.json").as_posix()
    return Settings(database_url=url, ai_usage_file=usage, _env_file=None, **values)


def test_mock_is_the_default_provider(tmp_path):
    settings = chain_settings(tmp_path)
    assert settings.ai_provider == "mock"
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json()["provider"] == "mock"


def test_ai_provider_chain_selects_the_chain_with_the_default_order(
    tmp_path, fake_key, monkeypatch
):
    monkeypatch.setenv("NVIDIA_API_KEY", "fake-key")  # the default order has an NVIDIA entry
    app = create_app(chain_settings(tmp_path, ai_provider="chain"))
    with TestClient(app) as client:
        assert client.get("/health").json()["provider"] == "chain"
    # The default order is used when AI_PROVIDER_ORDER is empty.
    chain = app.state.provider.chain
    assert [e.name for e in chain.entries] == DEFAULT_ORDER.split(",")
    assert len({e.name.split(":")[0] for e in chain.entries[:2]}) == 2  # two vendors first
    assert all(e.daily_cap == 16 for e in chain.entries)


def test_ai_provider_chain_reads_order_and_cap_from_settings(tmp_path, fake_key):
    settings = chain_settings(
        tmp_path, ai_provider="chain", ai_provider_order=f"gemini:{SECOND}", ai_daily_cap=5
    )
    chain = create_app(settings).state.provider.chain
    assert [(e.name, e.daily_cap) for e in chain.entries] == [(f"gemini:{SECOND}", 5)]


def test_ai_provider_chain_without_a_key_stops_the_start(tmp_path, monkeypatch):
    monkeypatch.setattr("src.ai.registry.env_value", lambda name: "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="No usable AI provider"):
        create_app(chain_settings(tmp_path, ai_provider="chain"))


def test_unknown_ai_provider_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        chain_settings(tmp_path, ai_provider="gpt")
