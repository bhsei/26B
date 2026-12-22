import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.manage_data import main
from app.models import AuthSession, Feedback, GenerationRequest, Suggestion, User, utc_now
from app.services.auth import create_user
from app.services.history import prune_history


def add_history(db, owner, *, created=None, parent=None, feedback=True):
    request = GenerationRequest(
        id=str(uuid4()),
        user_id=owner,
        created_at=created or utc_now(),
        scene_hint="Synthetic cafe",
        intent_text="Synthetic water request",
        selected_symbols=["water"],
        language="en",
        image_supplied=False,
        provider="mock",
        latency_ms=0,
        parent_request_id=parent,
    )
    db.add(request)
    db.flush()
    suggestion = Suggestion(
        id=str(uuid4()), request_id=request.id, text="Water, please.", position=0
    )
    db.add(suggestion)
    db.flush()
    if feedback:
        db.add(Feedback(request_id=request.id, action="accepted", suggestion_id=suggestion.id))
        db.flush()
    return request.id, suggestion.id


def sizes(sessions):
    with sessions() as db:
        return tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (GenerationRequest, Suggestion, Feedback)
        )


def test_clear_history_is_owner_scoped_atomic_and_repeat_safe(client, application):
    sessions = application.state.sessions
    other = create_user("other@example.test", "Other-password-123!", sessions)
    with sessions.begin() as db:
        first, _ = add_history(db, application.state.test_user_id)
        add_history(db, application.state.test_user_id, parent=first)
        foreign, _ = add_history(db, other.id)
        legacy, _ = add_history(db, None)
    response = client.delete("/api/history")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "deleted_requests": 2,
        "deleted_suggestions": 2,
        "deleted_feedback": 2,
    }
    assert response.headers["cache-control"] == "no-store"
    with sessions() as db:
        assert set(db.scalars(select(GenerationRequest.id))) == {foreign, legacy}
        assert db.get(User, other.id) is not None
        assert db.get(User, application.state.test_user_id) is not None
        assert db.scalar(select(func.count()).select_from(AuthSession)) > 0
    assert client.get("/api/auth/me").status_code == 200
    assert client.delete("/api/history").json() == {
        "deleted_requests": 0,
        "deleted_suggestions": 0,
        "deleted_feedback": 0,
    }


def test_history_requires_login_and_csrf(client, application):
    with application.state.sessions.begin() as db:
        add_history(db, application.state.test_user_id)
    with TestClient(application) as anonymous:
        assert anonymous.delete("/api/history").status_code == 401
    csrf = client.headers.pop("X-CSRF-Token")
    try:
        assert client.delete("/api/history").status_code == 403
    finally:
        client.headers["X-CSRF-Token"] = csrf
    response = client.delete("/api/history", headers={"Origin": "https://untrusted.invalid"})
    assert response.status_code == 403
    assert sizes(application.state.sessions) == (1, 1, 1)


@pytest.mark.parametrize("reference", ["child", "feedback"])
def test_foreign_references_fail_without_deleting_other_data(client, application, reference):
    if reference == "feedback":
        # This corruption is now impossible on 0004. Exercise the defensive
        # erasure check on a legacy 0003 database instead of disabling FKs.
        command.downgrade(Config("alembic.ini"), "0003")
    sessions = application.state.sessions
    other = create_user("other@example.test", "Other-password-123!", sessions)
    with sessions.begin() as db:
        own, suggestion = add_history(db, application.state.test_user_id)
        foreign, _ = add_history(
            db, other.id, parent=own if reference == "child" else None, feedback=False
        )
        if reference == "feedback":
            db.add(Feedback(request_id=foreign, action="accepted", suggestion_id=suggestion))
    before = sizes(sessions)
    response = client.delete("/api/history")
    assert response.status_code == 409
    assert response.json()["error_code"] == "HISTORY_DELETE_CONFLICT"
    assert own not in response.text and foreign not in response.text
    assert sizes(sessions) == before


@pytest.mark.parametrize(
    "error_type,status,code",
    [
        (OperationalError, 503, "STORAGE_UNAVAILABLE"),
        (IntegrityError, 409, "HISTORY_DELETE_CONFLICT"),
    ],
)
def test_failed_delete_rolls_back_feedback_and_parent_links(
    client,
    application,
    error_type,
    status,
    code,
):
    sessions = application.state.sessions
    with sessions.begin() as db:
        parent, _ = add_history(db, application.state.test_user_id)
        child, _ = add_history(db, application.state.test_user_id, parent=parent)

    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("DELETE FROM SUGGESTIONS"):
            raise error_type(statement, parameters, RuntimeError("private database detail"))

    event.listen(application.state.engine, "before_cursor_execute", fail)
    try:
        response = client.delete("/api/history")
    finally:
        event.remove(application.state.engine, "before_cursor_execute", fail)
    assert response.status_code == status
    assert response.json()["error_code"] == code
    assert "private database detail" not in response.text
    assert sizes(sessions) == (2, 2, 2)
    with sessions() as db:
        assert db.get(GenerationRequest, child).parent_request_id == parent
    assert client.delete("/api/history").status_code == 200


def test_delete_spans_parameter_chunks_and_handles_internal_cycles(client, application):
    with application.state.sessions.begin() as db:
        previous = first = None
        for _ in range(205):
            previous, _ = add_history(db, application.state.test_user_id, parent=previous)
            first = first or previous
        db.get(GenerationRequest, first).parent_request_id = previous
    assert client.delete("/api/history").json()["deleted_requests"] == 205
    assert sizes(application.state.sessions) == (0, 0, 0)


def test_retention_keeps_complete_fresh_chains_and_cutoff_boundary(application):
    sessions = application.state.sessions
    now = datetime(2026, 12, 23, tzinfo=UTC)
    old = now - timedelta(days=60)
    fresh = now - timedelta(days=1)
    with sessions.begin() as db:
        old_parent, _ = add_history(db, application.state.test_user_id, created=old)
        add_history(db, application.state.test_user_id, created=old, parent=old_parent)
        kept_parent, _ = add_history(db, application.state.test_user_id, created=old)
        kept_child, _ = add_history(
            db, application.state.test_user_id, created=fresh, parent=kept_parent
        )
        boundary, _ = add_history(db, None, created=now - timedelta(days=30))
        add_history(db, None, created=old)
    preview = prune_history(sessions, days=30, now=now)
    assert preview.deleted_requests == preview.deleted_feedback == preview.deleted_suggestions == 3
    assert sizes(sessions) == (6, 6, 6)
    assert prune_history(sessions, days=30, now=now, apply=True) == preview
    with sessions() as db:
        assert set(db.scalars(select(GenerationRequest.id))) == {kept_parent, kept_child, boundary}
        assert db.get(GenerationRequest, kept_child).parent_request_id == kept_parent
    assert prune_history(sessions, days=30, now=now, apply=True).deleted_requests == 0


def test_retention_cli_previews_before_apply_and_prints_no_user_content(
    application, monkeypatch, capsys
):
    monkeypatch.setenv("DATA_RETENTION_DAYS", "30")
    with application.state.sessions.begin() as db:
        add_history(db, application.state.test_user_id, created=utc_now() - timedelta(days=60))
    main(["prune"])
    output = capsys.readouterr().out
    assert json.loads(output)["mode"] == "preview"
    assert "Synthetic" not in output and "@example" not in output
    assert sizes(application.state.sessions) == (1, 1, 1)
    main(["prune", "--apply"])
    assert json.loads(capsys.readouterr().out)["mode"] == "applied"
    assert sizes(application.state.sessions) == (0, 0, 0)


def test_retention_is_disabled_by_default(application, monkeypatch):
    monkeypatch.setenv("DATA_RETENTION_DAYS", "0")
    with pytest.raises(SystemExit) as exc:
        main(["prune", "--apply"])
    assert exc.value.code == 2
    with pytest.raises(ValueError, match="disabled"):
        prune_history(application.state.sessions, days=0, apply=True)
