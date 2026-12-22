"""Database integrity for suggestions and feedback (SAD Finding 16).

Existing valid rows are preserved. Invalid legacy rows stop the migration with
aggregate counts only; no history is repaired, renumbered or erased implicitly.
Run online, with application writes stopped and a verified database backup.
"""

import sqlalchemy as sa
from alembic import context, op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

ACTION_CHECK = "action IN ('accepted', 'rejected')"
SELECTION_CHECK = (
    "(action = 'accepted' AND suggestion_id IS NOT NULL) OR "
    "(action = 'rejected' AND suggestion_id IS NULL)"
)
POSITION_CHECK = "position IN (0, 1, 2)"


def _lock_tables(bind):
    if context.is_offline_mode():
        raise RuntimeError("Migration 0004 requires an online connection for its data checks.")
    if bind.dialect.name == "sqlite":
        # Python's legacy sqlite3 transaction mode does not begin a transaction
        # for SELECT/DDL. Explicit BEGIN makes the table swap and data copy atomic.
        # A previous migration in this same upgrade may already have begun one.
        if not bind.connection.driver_connection.in_transaction:
            bind.exec_driver_sql("BEGIN IMMEDIATE")
    elif bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE suggestions, feedback IN ACCESS EXCLUSIVE MODE")
    else:
        raise RuntimeError("Migration 0004 supports SQLite and PostgreSQL only.")


def _check_existing_data(bind):
    checks = {
        "invalid_positions": "SELECT COUNT(*) FROM suggestions WHERE NOT (" + POSITION_CHECK + ")",
        "duplicate_positions": (
            "SELECT COUNT(*) FROM (SELECT request_id, position FROM suggestions "
            "GROUP BY request_id, position HAVING COUNT(*) > 1) AS duplicates"
        ),
        "invalid_actions": "SELECT COUNT(*) FROM feedback WHERE NOT (" + ACTION_CHECK + ")",
        "invalid_selections": "SELECT COUNT(*) FROM feedback WHERE NOT (" + SELECTION_CHECK + ")",
        "mismatched_suggestions": (
            "SELECT COUNT(*) FROM feedback AS f LEFT JOIN suggestions AS s "
            "ON s.id = f.suggestion_id AND s.request_id = f.request_id "
            "WHERE f.suggestion_id IS NOT NULL AND s.id IS NULL"
        ),
    }
    failures = {name: bind.execute(sa.text(sql)).scalar_one() for name, sql in checks.items()}
    # Also refuse existing orphaned rows from legacy/import tools that disabled
    # SQLite foreign keys. Do not copy a broken database into the new tables.
    if bind.dialect.name == "sqlite":
        failures["foreign_key_violations"] = len(
            bind.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        )
    failures = {name: count for name, count in failures.items() if count}
    if failures:
        counts = ", ".join(f"{name}={count}" for name, count in failures.items())
        raise RuntimeError(
            "Migration 0004 stopped: existing data violates integrity rules ("
            + counts
            + "). No automatic data repair was performed. Keep the backup, review "
            "legacy data locally and resolve it explicitly before retrying."
        )


def _sqlite_rebuild(bind, *, constrained):
    # Rebuild both ends of the FK together, keeping PRAGMA foreign_keys ON.
    # Dropping/rebuilding only suggestions would fail on populated feedback.
    suggestions_name = "_0004_suggestions"
    feedback_name = "_0004_feedback"
    if {suggestions_name, feedback_name} & set(sa.inspect(bind).get_table_names()):
        raise RuntimeError("Migration 0004 staging tables already exist; inspect the backup first.")
    suggestion_constraints = [
        sa.ForeignKeyConstraint(["request_id"], ["generation_requests.id"]),
    ]
    feedback_constraints = [
        sa.ForeignKeyConstraint(["request_id"], ["generation_requests.id"]),
    ]
    if constrained:
        suggestion_constraints.extend(
            [
                sa.CheckConstraint(POSITION_CHECK, name="ck_suggestions_position"),
                sa.UniqueConstraint(
                    "request_id", "position", name="uq_suggestions_request_position"
                ),
                sa.UniqueConstraint("id", "request_id", name="uq_suggestions_id_request"),
            ]
        )
        feedback_constraints.extend(
            [
                sa.CheckConstraint(ACTION_CHECK, name="ck_feedback_action"),
                sa.CheckConstraint(SELECTION_CHECK, name="ck_feedback_selection"),
                sa.ForeignKeyConstraint(
                    ["suggestion_id", "request_id"],
                    [f"{suggestions_name}.id", f"{suggestions_name}.request_id"],
                    name="fk_feedback_suggestion_request",
                ),
            ]
        )
    else:
        feedback_constraints.append(
            sa.ForeignKeyConstraint(["suggestion_id"], [f"{suggestions_name}.id"])
        )

    op.create_table(
        suggestions_name,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *suggestion_constraints,
    )
    op.create_table(
        feedback_name,
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("suggestion_id", sa.String(36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        *feedback_constraints,
    )
    op.execute(
        f"INSERT INTO {suggestions_name} (id, request_id, text, position) "
        "SELECT id, request_id, text, position FROM suggestions"
    )
    op.execute(
        f"INSERT INTO {feedback_name} (request_id, action, suggestion_id, updated_at) "
        "SELECT request_id, action, suggestion_id, updated_at FROM feedback"
    )
    op.drop_table("feedback")
    op.drop_table("suggestions")
    # Modern SQLite rewrites the new feedback FK when its parent is renamed.
    op.rename_table(suggestions_name, "suggestions")
    op.rename_table(feedback_name, "feedback")
    op.create_index("ix_suggestions_request_id", "suggestions", ["request_id"])
    if bind.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
        raise RuntimeError(
            "Migration 0004 foreign-key verification failed; transaction rolled back."
        )


def upgrade():
    bind = op.get_bind()
    _lock_tables(bind)
    _check_existing_data(bind)
    if bind.dialect.name == "sqlite":
        _sqlite_rebuild(bind, constrained=True)
        return

    op.create_check_constraint("ck_suggestions_position", "suggestions", POSITION_CHECK)
    op.create_unique_constraint(
        "uq_suggestions_request_position", "suggestions", ["request_id", "position"]
    )
    op.create_unique_constraint("uq_suggestions_id_request", "suggestions", ["id", "request_id"])
    op.create_check_constraint("ck_feedback_action", "feedback", ACTION_CHECK)
    op.create_check_constraint("ck_feedback_selection", "feedback", SELECTION_CHECK)
    op.create_foreign_key(
        "fk_feedback_suggestion_request",
        "feedback",
        "suggestions",
        ["suggestion_id", "request_id"],
        ["id", "request_id"],
    )
    for foreign_key in sa.inspect(bind).get_foreign_keys("feedback"):
        if foreign_key["constrained_columns"] == ["suggestion_id"]:
            op.drop_constraint(foreign_key["name"], "feedback", type_="foreignkey")


def downgrade():
    bind = op.get_bind()
    _lock_tables(bind)
    if bind.dialect.name == "sqlite":
        _sqlite_rebuild(bind, constrained=False)
        return

    op.create_foreign_key(
        "feedback_suggestion_id_fkey", "feedback", "suggestions", ["suggestion_id"], ["id"]
    )
    op.drop_constraint("fk_feedback_suggestion_request", "feedback", type_="foreignkey")
    op.drop_constraint("ck_feedback_selection", "feedback", type_="check")
    op.drop_constraint("ck_feedback_action", "feedback", type_="check")
    op.drop_constraint("uq_suggestions_id_request", "suggestions", type_="unique")
    op.drop_constraint("uq_suggestions_request_position", "suggestions", type_="unique")
    op.drop_constraint("ck_suggestions_position", "suggestions", type_="check")
