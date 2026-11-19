"""Track worker claims for crash recovery."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operations", sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "operations", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0")
    )
    op.execute(
        "UPDATE operations SET claimed_at = created_at, attempts = 1 WHERE status = 'running'"
    )


def downgrade() -> None:
    op.drop_column("operations", "attempts")
    op.drop_column("operations", "claimed_at")
