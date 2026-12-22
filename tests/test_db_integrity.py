"""Direct DB writes and populated migrations; no hosted models or real user data.

SQLite always runs. Set TEST_POSTGRESQL_URL to an isolated test server to run
the same cases on PostgreSQL, each in a new temporary schema removed on exit.
"""

import os
from dataclasses import dataclass
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command, op
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database import make_database
from app.errors import AppError
from app.models import AuthSession, Feedback, GenerationRequest, Suggestion, User, utc_now
from app.schemas import FeedbackInput
from app.services.feedback import save_feedback

BACKENDS = ["sqlite"] + (["postgresql"] if os.environ.get("TEST_POSTGRESQL_URL") else [])
TABLES = (
    User.__table__,
    AuthSession.__table__,
    GenerationRequest.__table__,
    Suggestion.__table__,
    Feedback.__table__,
)


@dataclass
class Database:
    engine: sa.Engine
    config: Config


@pytest.fixture(params=BACKENDS)
def database(request, tmp_path, monkeypatch):
    admin = None
    schema = None
    if request.param == "sqlite":
        url = "sqlite:///" + (tmp_path / "integrity.db").as_posix()
    else:
        raw_url = os.environ["TEST_POSTGRESQL_URL"]
        if raw_url.startswith("postgresql://"):
            raw_url = raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
        admin, _ = make_database(raw_url)
        schema = "integrity_test_" + uuid4().hex
        with admin.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        url = make_url(raw_url).update_query_dict({"options": "-csearch_path=" + schema})
        url = url.render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    engine, _ = make_database(url)
    config = Config("alembic.ini")
    try:
        command.upgrade(config, "0003")
        yield Database(engine, config)
    finally:
        engine.dispose()
        if admin is not None:
            try:
                with admin.begin() as connection:
                    connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
            finally:
                admin.dispose()


def seed(database):
    keys = {name: str(uuid4()) for name in ("user", "a", "b", "s0", "s1", "other")}
    now = utc_now()
    with database.engine.begin() as connection:
        connection.execute(
            User.__table__.insert(),
            {
                "id": keys["user"],
                "email": "synthetic@example.test",
                "password_hash": "test-only",
                "is_active": True,
                "created_at": now,
            },
        )
        connection.execute(
            AuthSession.__table__.insert(),
            {
                "token_hash": "a" * 64,
                "user_id": keys["user"],
                "csrf_token": "b" * 64,
                "created_at": now,
                "last_seen_at": now,
                "expires_at": now,
            },
        )
        for name, owner, parent in (("a", keys["user"], None), ("b", None, keys["a"])):
            connection.execute(
                GenerationRequest.__table__.insert(),
                {
                    "id": keys[name],
                    "user_id": owner,
                    "created_at": now,
                    "scene_hint": "Synthetic cafe",
                    "intent_text": "Synthetic intention",
                    "selected_symbols": ["water", "water"],
                    "language": "en",
                    "image_supplied": False,
                    "provider": "mock",
                    "latency_ms": 4,
                    "ai_model": "test-model",
                    "prompt_version": "test-prompt",
                    "parent_request_id": parent,
                },
            )
        connection.execute(
            Suggestion.__table__.insert(),
            [
                {"id": keys["s0"], "request_id": keys["a"], "text": "Water.", "position": 0},
                {"id": keys["s1"], "request_id": keys["a"], "text": "Water please.", "position": 1},
                {"id": keys["other"], "request_id": keys["b"], "text": "Coffee.", "position": 0},
            ],
        )
        connection.execute(
            Feedback.__table__.insert(),
            [
                {
                    "request_id": keys["a"],
                    "action": "accepted",
                    "suggestion_id": keys["s0"],
                    "updated_at": now,
                },
                {
                    "request_id": keys["b"],
                    "action": "rejected",
                    "suggestion_id": None,
                    "updated_at": now,
                },
            ],
        )
    return keys


def snapshot(database):
    with database.engine.connect() as connection:
        return [
            connection.execute(sa.select(table).order_by(*table.primary_key.columns)).all()
            for table in TABLES
        ]


def schema_signature(database):
    with database.engine.connect() as connection:
        inspector = sa.inspect(connection)
        return {
            table: (
                inspector.get_check_constraints(table),
                inspector.get_unique_constraints(table),
                inspector.get_foreign_keys(table),
            )
            for table in ("suggestions", "feedback")
        }


def assert_revision(database, expected):
    with database.engine.connect() as connection:
        assert (
            connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
            == expected
        )
        assert not any(
            name.startswith("_0004_") for name in sa.inspect(connection).get_table_names()
        )
        if connection.dialect.name == "sqlite":
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_populated_upgrade_downgrade_preserves_all_five_tables(database):
    seed(database)
    before = snapshot(database)
    command.upgrade(database.config, "head")
    assert_revision(database, "0004")
    assert snapshot(database) == before
    command.check(database.config)
    command.downgrade(database.config, "0003")
    assert_revision(database, "0003")
    assert snapshot(database) == before
    command.upgrade(database.config, "head")
    assert_revision(database, "0004")
    assert snapshot(database) == before
    command.check(database.config)


def test_migrated_schema_has_named_constraints_and_composite_foreign_key(database):
    command.upgrade(database.config, "head")
    with database.engine.connect() as connection:
        inspector = sa.inspect(connection)
        assert {c["name"] for c in inspector.get_check_constraints("suggestions")} == {
            "ck_suggestions_position"
        }
        assert {c["name"] for c in inspector.get_check_constraints("feedback")} == {
            "ck_feedback_action",
            "ck_feedback_selection",
        }
        assert {
            tuple(c["column_names"]) for c in inspector.get_unique_constraints("suggestions")
        } == {("id", "request_id"), ("request_id", "position")}
        composite = next(
            c
            for c in inspector.get_foreign_keys("feedback")
            if c["name"] == "fk_feedback_suggestion_request"
        )
        assert composite["constrained_columns"] == ["suggestion_id", "request_id"]
        assert composite["referred_columns"] == ["id", "request_id"]
        assert composite["referred_table"] == "suggestions"


def bad_write(connection, keys, case):
    if case in ("negative_position", "fourth_position"):
        position = -1 if case == "negative_position" else 3
        connection.execute(
            Suggestion.__table__.update()
            .where(Suggestion.id == keys["s0"])
            .values(position=position)
        )
    elif case == "duplicate_position":
        connection.execute(
            Suggestion.__table__.insert(),
            {
                "request_id": keys["a"],
                "text": "Duplicate slot.",
                "position": 0,
            },
        )
    elif case == "duplicate_position_update":
        connection.execute(
            Suggestion.__table__.update().where(Suggestion.id == keys["s1"]).values(position=0)
        )
    else:
        values = {
            "unknown_action": {"action": "pending"},
            "accepted_without_selection": {"suggestion_id": None},
            "rejected_with_selection": {"action": "rejected"},
            "foreign_selection": {"suggestion_id": keys["other"]},
            "missing_selection": {"suggestion_id": str(uuid4())},
        }[case]
        connection.execute(
            Feedback.__table__.update().where(Feedback.request_id == keys["a"]).values(**values)
        )


CASES = [
    "negative_position",
    "fourth_position",
    "duplicate_position",
    "duplicate_position_update",
    "unknown_action",
    "accepted_without_selection",
    "rejected_with_selection",
    "foreign_selection",
    "missing_selection",
]


@pytest.mark.parametrize("case", CASES)
def test_direct_writes_are_rejected_and_transaction_rolls_back(database, case):
    keys = seed(database)
    command.upgrade(database.config, "head")
    before = snapshot(database)
    with pytest.raises(IntegrityError), database.engine.begin() as connection:
        bad_write(connection, keys, case)
    assert snapshot(database) == before
    assert_revision(database, "0004")


def test_three_slots_are_allowed_but_a_fourth_is_not(database):
    keys = seed(database)
    command.upgrade(database.config, "head")
    with database.engine.begin() as connection:
        connection.execute(
            Suggestion.__table__.insert(),
            {
                "request_id": keys["a"],
                "text": "Third slot.",
                "position": 2,
            },
        )
    for position in (0, 1, 2, 3):
        with pytest.raises(IntegrityError), database.engine.begin() as connection:
            connection.execute(
                Suggestion.__table__.insert(),
                {
                    "request_id": keys["a"],
                    "text": "Fourth suggestion.",
                    "position": position,
                },
            )


def test_fractional_input_cannot_create_a_fourth_slot(database):
    keys = seed(database)
    command.upgrade(database.config, "head")
    with database.engine.begin() as connection:
        connection.execute(
            Suggestion.__table__.insert(),
            {
                "request_id": keys["a"],
                "text": "Third slot.",
                "position": 2,
            },
        )
    # SQLite's IN check rejects 1.5. PostgreSQL's integer column converts it
    # to an already occupied integer slot, so UNIQUE prevents a fourth row.
    with pytest.raises(IntegrityError), database.engine.begin() as connection:
        connection.execute(
            Suggestion.__table__.insert(),
            {
                "request_id": keys["a"],
                "text": "Fractional slot.",
                "position": 1.5,
            },
        )


def test_valid_feedback_can_change_selection_and_be_rejected(database):
    keys = seed(database)
    command.upgrade(database.config, "head")
    with database.engine.begin() as connection:
        for values in (
            {"suggestion_id": keys["s1"]},
            {"action": "rejected", "suggestion_id": None},
            {"action": "accepted", "suggestion_id": keys["s0"]},
        ):
            connection.execute(
                Feedback.__table__.update().where(Feedback.request_id == keys["a"]).values(**values)
            )
    assert_revision(database, "0004")


def test_feedback_service_keeps_atomic_upserts_and_friendly_validation(database):
    from uuid import UUID

    keys = seed(database)
    command.upgrade(database.config, "head")
    sessions = sessionmaker(bind=database.engine, expire_on_commit=False)
    for action, selection in (
        ("accepted", keys["s1"]),
        ("accepted", keys["s1"]),
        ("rejected", None),
        ("accepted", keys["s0"]),
    ):
        result = save_feedback(
            UUID(keys["a"]),
            FeedbackInput(action=action, suggestion_id=selection),
            sessions,
            user_id=keys["user"],
        )
        assert result["action"] == action and result["suggestion_id"] == selection
    before = snapshot(database)
    with pytest.raises(AppError) as error:
        save_feedback(
            UUID(keys["a"]),
            FeedbackInput(action="accepted", suggestion_id=keys["other"]),
            sessions,
            user_id=keys["user"],
        )
    assert error.value.error_code == "SUGGESTION_MISMATCH"
    assert snapshot(database) == before


@pytest.mark.parametrize("case", [c for c in CASES if c != "missing_selection"])
def test_invalid_legacy_data_stops_upgrade_without_repair_or_schema_changes(database, case):
    keys = seed(database)
    with database.engine.begin() as connection:
        bad_write(connection, keys, case)
    before = snapshot(database)
    before_schema = schema_signature(database)
    with pytest.raises(RuntimeError, match="existing data violates integrity rules") as error:
        command.upgrade(database.config, "head")
    message = str(error.value)
    assert all(value not in message for value in keys.values())
    assert "Synthetic" not in message and "@example" not in message
    assert snapshot(database) == before
    assert schema_signature(database) == before_schema
    assert_revision(database, "0003")


def test_failure_after_schema_writes_rolls_back_everything(database, monkeypatch):
    seed(database)
    before = snapshot(database)
    before_schema = schema_signature(database)
    operation = "rename_table" if database.engine.dialect.name == "sqlite" else "create_foreign_key"

    def fail(*args, **kwargs):
        raise RuntimeError("Injected DDL failure")

    monkeypatch.setattr(op, operation, fail)
    with pytest.raises(RuntimeError, match="Injected DDL failure"):
        command.upgrade(database.config, "head")
    assert snapshot(database) == before
    assert schema_signature(database) == before_schema
    assert_revision(database, "0003")
