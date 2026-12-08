import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError

from app.models import Feedback, GenerationRequest, Suggestion

PAYLOAD = {"scene_hint": "A café", "selected_symbols": ["water"], "language": "en"}


def fail_insert_into(table):
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(f"INSERT INTO {table.upper()}"):
            raise OperationalError(statement, parameters, RuntimeError("private storage detail"))

    return fail


@pytest.mark.parametrize("table", ["generation_requests", "suggestions"])
def test_generation_storage_failure_rolls_back(client, application, table):
    engine = application.state.engine
    fail = fail_insert_into(table)

    event.listen(engine, "before_cursor_execute", fail)
    try:
        response = client.post("/api/suggestions", json=PAYLOAD)
    finally:
        event.remove(engine, "before_cursor_execute", fail)

    assert response.status_code == 503
    assert response.json()["error_code"] == "STORAGE_UNAVAILABLE"
    assert "private storage detail" not in response.text

    with application.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(GenerationRequest)) == 0
        assert db.scalar(select(func.count()).select_from(Suggestion)) == 0

    assert client.post("/api/suggestions", json=PAYLOAD).status_code == 201


def test_feedback_storage_failure_can_be_retried(client, application):
    generation = client.post("/api/suggestions", json=PAYLOAD)
    assert generation.status_code == 201, generation.text

    data = generation.json()
    url = f"/api/requests/{data['request_id']}/feedback"
    body = {
        "action": "accepted",
        "suggestion_id": data["suggestions"][0]["id"],
    }

    engine = application.state.engine
    fail = fail_insert_into("feedback")

    event.listen(engine, "before_cursor_execute", fail)
    try:
        response = client.put(url, json=body)
    finally:
        event.remove(engine, "before_cursor_execute", fail)

    assert response.status_code == 503
    assert response.json()["error_code"] == "STORAGE_UNAVAILABLE"
    assert "private storage detail" not in response.text

    with application.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Feedback)) == 0

    for _ in range(2):
        assert client.put(url, json=body).status_code == 200

    with application.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Feedback)) == 1