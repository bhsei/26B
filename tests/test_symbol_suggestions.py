import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.main import create_app
from app.models import Base, Feedback, GenerationRequest, Suggestion
from app.services.auth import create_user
from app.services.symbol_suggestions import HISTORY_LIMIT, order_symbols, rank_symbols
from app.symbol_suggestion_schemas import SymbolSuggestionInput

ENDPOINT = "/api/suggestions/symbols"
CAFE = ["water", "coffee", "sugar", "milk", "hot", "cold", "take_away", "eat_in"]
COLD_START = [("water", False), ("coffee", False), ("sugar", False), ("milk", False)]
BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
DAY = 24 * 60  # minutes, the unit of age


@pytest.fixture
def seed(application):
    """Store one answered request; age 0 is the newest."""

    def add(symbols, *, age=0, action="accepted", **request_values):
        values = {
            "scene_hint": "A café",
            "intent_text": "",
            "selected_symbols": symbols,
            "language": "en",
            "image_supplied": False,
            "provider": "test",
            "user_id": application.state.test_user_id,
            "latency_ms": 1,
        }
        values.update(request_values)
        with application.state.sessions.begin() as db:
            request = GenerationRequest(**values)
            db.add(request)
            db.flush()
            suggestion = Suggestion(
                id=str(uuid4()), request_id=request.id, text="Please.", position=0
            )
            db.add(suggestion)
            db.flush()
            if action is not None:
                db.add(
                    Feedback(
                        request_id=request.id,
                        action=action,
                        suggestion_id=suggestion.id if action == "accepted" else None,
                        updated_at=BASE_TIME - timedelta(minutes=age),
                    )
                )
            return request.id

    return add


def ask(client, symbols=CAFE):
    response = client.post(ENDPOINT, json={"symbols": symbols})
    assert response.status_code == 200, response.text
    return [(item["symbol"], item["accepted_before"]) for item in response.json()["symbols"]]


def test_cold_start_keeps_the_order_of_the_request(client):
    assert client.post(ENDPOINT, json={"symbols": CAFE}).json() == {
        "symbols": [{"symbol": symbol, "accepted_before": False} for symbol, _ in COLD_START]
    }


def test_most_accepted_then_most_recent_come_first(client, seed):
    seed(["milk", "hot"], age=3)
    seed(["take_away"], age=2)
    seed(["coffee"], age=1)
    seed(["coffee", "milk"], age=0)
    assert ask(client) == [("coffee", True), ("milk", True), ("take_away", True), ("water", False)]


def test_recent_choices_beat_a_larger_old_count(client, seed):
    for _ in range(20):
        seed(["coffee"], age=120 * DAY)
    for day in range(5):
        seed(["milk"], age=day * DAY)
    assert ask(client)[:2] == [("milk", True), ("coffee", True)]


def test_one_recent_choice_does_not_beat_a_habit(client, seed):
    for day in range(1, 6):
        seed(["coffee"], age=day * DAY)
    seed(["milk"], age=0)
    assert ask(client)[:2] == [("coffee", True), ("milk", True)]


@pytest.mark.parametrize(
    "days, first", [(29, "coffee"), (31, "milk")], ids=["before-30-days", "after-30-days"]
)
def test_a_choice_counts_half_after_thirty_days(client, seed, days, first):
    # Two old choices against one new choice: equal after exactly one half-life.
    seed(["coffee"], age=days * DAY)
    seed(["coffee"], age=days * DAY)
    seed(["milk"], age=0)
    assert ask(client)[0] == (first, True)


def test_very_old_choices_still_count_as_chosen_before(client, seed):
    seed(["eat_in"], age=200 * 365 * DAY)
    seed(["coffee"], age=0)
    assert ask(client)[:2] == [("coffee", True), ("eat_in", True)]


def test_a_long_break_does_not_change_the_order():
    def rows(shift):
        ages = [(["milk"], 0), (["coffee"], 3), (["coffee"], 5)]
        return [(symbols, BASE_TIME - timedelta(days=shift + age)) for symbols, age in ages]

    assert order_symbols(CAFE, rows(0)) == order_symbols(CAFE, rows(365))


def test_one_place_stays_open_for_a_new_symbol(client, seed):
    seed(["coffee", "sugar", "milk", "hot", "cold"])
    assert ask(client) == [("coffee", True), ("sugar", True), ("milk", True), ("water", False)]


def test_everything_accepted_fills_all_places(client, seed):
    seed(CAFE)
    assert ask(client) == [("water", True), ("coffee", True), ("sugar", True), ("milk", True)]


def test_short_board_returns_every_symbol_once(client, seed):
    seed(["letter"])
    assert ask(client, ["parcel", "letter"]) == [("letter", True), ("parcel", False)]
    assert ask(client, ["letter"]) == [("letter", True)]


def test_other_users_and_unowned_history_are_ignored(client, application, seed):
    other = create_user("other@example.test", "Other-password-123!", application.state.sessions)
    seed(["eat_in"], user_id=other.id)
    seed(["cold"], user_id=None)
    assert ask(client) == COLD_START


@pytest.mark.parametrize("action", [None, "rejected"], ids=["no-feedback", "rejected"])
def test_only_accepted_requests_count(client, seed, action):
    seed(["eat_in"], action=action)
    assert ask(client) == COLD_START


def test_later_rejection_removes_the_symbol(client):
    body = {"scene_hint": "A café", "selected_symbols": ["coffee"], "language": "en"}
    generated = client.post("/api/suggestions", json=body).json()
    url = f"/api/requests/{generated['request_id']}/feedback"
    accepted = {"action": "accepted", "suggestion_id": generated["suggestions"][0]["id"]}
    assert client.put(url, json=accepted).status_code == 200
    assert ask(client)[0] == ("coffee", True)
    assert client.put(url, json={"action": "rejected"}).status_code == 200
    assert ask(client) == COLD_START


def test_erasing_history_restores_the_cold_start(client, seed):
    seed(["eat_in"])
    assert ask(client)[0] == ("eat_in", True)
    assert client.delete("/api/history").status_code == 200
    assert ask(client) == COLD_START


def test_ties_in_one_request_follow_the_order_of_the_page(client, seed):
    seed(["milk", "coffee"])
    assert ask(client)[:2] == [("coffee", True), ("milk", True)]
    assert ask(client, ["milk", "water", "coffee"])[:2] == [("milk", True), ("coffee", True)]


def test_ties_in_time_follow_the_request_id(client, seed):
    seed(["coffee"], id="00000000-0000-4000-8000-000000000002")
    seed(["milk"], id="00000000-0000-4000-8000-000000000001")
    assert ask(client)[:2] == [("milk", True), ("coffee", True)]


def test_repeated_symbol_in_one_request_counts_once(client, seed):
    seed(["milk", "milk", "milk"], age=2)
    seed(["coffee"], age=1)
    seed(["coffee"], age=0)
    assert ask(client)[:2] == [("coffee", True), ("milk", True)]


def test_duplicates_in_the_request_are_dropped(client):
    assert ask(client, ["water", "coffee", "water", " coffee ", "milk"]) == [
        ("water", False),
        ("coffee", False),
        ("milk", False),
    ]


@pytest.mark.parametrize(
    "stored",
    ["coffee", None, 7, {"coffee": 1}, [], [["coffee"], None, 3, "Coffee", " coffee"]],
    ids=["string", "null", "number", "object", "empty", "odd-items"],
)
def test_odd_legacy_symbols_are_ignored(client, seed, stored):
    seed(stored)
    assert ask(client) == COLD_START


def test_photo_requests_count(client, seed):
    seed(["eat_in"], image_supplied=True)
    assert ask(client)[0] == ("eat_in", True)


def test_only_the_newest_rows_are_read(client, seed):
    seed(["eat_in"], age=HISTORY_LIMIT)
    for age in range(HISTORY_LIMIT):
        seed(["coffee"], age=age)
    assert ask(client) == [("coffee", True), ("water", False), ("sugar", False), ("milk", False)]


def test_login_and_csrf_are_required(client, application):
    with TestClient(application) as anonymous:
        assert anonymous.post(ENDPOINT, json={"symbols": CAFE}).status_code == 401
    del client.headers["X-CSRF-Token"]
    assert client.post(ENDPOINT, json={"symbols": CAFE}).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"symbols": []},
        {"symbols": [f"symbol-{i}" for i in range(41)]},
        {"symbols": ["x" * 81]},
        {"symbols": [" "]},
        {"symbols": CAFE, "unexpected": "field"},
        {"symbols": CAFE, "user_id": str(uuid4())},
    ],
    ids=["missing", "empty", "too-many", "long-symbol", "blank", "unknown-field", "user-id"],
)
def test_invalid_input_uses_existing_error_handler(client, body):
    response = client.post(ENDPOINT, json=body)
    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_ERROR"


def test_forty_symbols_are_accepted(client):
    assert len(ask(client, [f"symbol-{i}" for i in range(40)])) == 4


def test_database_failure_uses_existing_error_handler(client, application):
    def fail(conn, cursor, statement, parameters, context, executemany):
        if "selected_symbols" in statement:
            raise OperationalError(statement, parameters, RuntimeError("private database detail"))

    event.listen(application.state.engine, "before_cursor_execute", fail)
    try:
        response = client.post(ENDPOINT, json={"symbols": CAFE})
    finally:
        event.remove(application.state.engine, "before_cursor_execute", fail)
    assert response.status_code == 503
    assert response.json()["error_code"] == "STORAGE_UNAVAILABLE"
    assert "private database detail" not in response.text


def test_no_provider_call_and_all_tables_unchanged(application, seed):
    seed(["coffee"])

    class ProviderMustNotRun:
        name = "test"
        calls = 0

        def generate(self, *args):
            self.calls += 1
            raise AssertionError("Ordering symbols must not generate sentences.")

    def snapshot():
        with application.state.sessions() as db:
            return {
                table.name: db.execute(select(table).order_by(*table.primary_key)).all()
                for table in Base.metadata.sorted_tables
            }

    provider = ProviderMustNotRun()
    app = create_app(
        Settings(database_url=str(application.state.engine.url), _env_file=None), provider
    )
    with TestClient(app) as client:
        sign_in(client)
        before = snapshot()
        assert ask(client)[0] == ("coffee", True)
        assert snapshot() == before
    assert provider.calls == 0


def test_service_and_ordering_work_without_http(application, seed):
    seed(["coffee"])
    result = rank_symbols(
        SymbolSuggestionInput(symbols=CAFE),
        application.state.sessions,
        user_id=application.state.test_user_id,
    )
    assert result.symbols == order_symbols(CAFE, [(["coffee"], BASE_TIME)])


def test_every_symbol_belongs_to_one_place():
    # History is not filtered by place, so a shared ID would mix two places.
    script = Path("app/static/app.js").read_text(encoding="utf-8")
    rules = re.search(r"const contextRules = \[\n(.*?)\n\];", script, re.DOTALL).group(1)
    places = [
        re.findall(r"""\bsymbol:\s*["']([^"']+)["']""", place)
        for place in re.split(r"\bkeywords:", rules)[1:]
    ]
    assert len(places) >= 5 and all(places)
    symbols = [symbol for place in places for symbol in place]
    assert len(symbols) == rules.count("symbol:")
    assert len(symbols) == len(set(symbols))
