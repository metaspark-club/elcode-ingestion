"""Track the shared operation stage and progress."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operations", sa.Column("stage", sa.String(64), nullable=True))
    op.add_column("operations", sa.Column("progress_percent", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("operations", "progress_percent")
    op.drop_column("operations", "stage")
