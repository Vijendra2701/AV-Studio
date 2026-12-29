"""Add source_media_id column to upload_sessions for idempotent completion & lost-response recovery.

Revision ID: c9e1d40f7a22
Revises: b4f8a21e9c10
Create Date: 2026-12-29 17:45:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "c9e1d40f7a22"
down_revision: Union[str, None] = "b4f8a21e9c10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("upload_sessions") as batch_op:
        batch_op.add_column(sa.Column("source_media_id", sa.String(length=36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("upload_sessions") as batch_op:
        batch_op.drop_column("source_media_id")
