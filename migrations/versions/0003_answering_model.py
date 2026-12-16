"""Answering AI model and prompt version per generation request (REQ-ML-006, INC-04)."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    # Nullable columns: SQLite adds them in place and old rows keep NULL.
    op.add_column("generation_requests", sa.Column("ai_model", sa.String(100), nullable=True))
    op.add_column(
        "generation_requests", sa.Column("prompt_version", sa.String(16), nullable=True)
    )


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        # Native DROP COLUMN (SQLite >= 3.35): a batch rebuild would break the foreign
        # keys that point to generation_requests.
        op.execute("ALTER TABLE generation_requests DROP COLUMN prompt_version")
        op.execute("ALTER TABLE generation_requests DROP COLUMN ai_model")
    else:
        op.drop_column("generation_requests", "prompt_version")
        op.drop_column("generation_requests", "ai_model")
