"""Add youtube_thumbnail_variants table for multi-style YouTube thumbnails.

Revision ID: b4f8a21e9c10
Revises: a7c3e91f4d08
Create Date: 2026-12-29 15:10:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "b4f8a21e9c10"
down_revision: Union[str, None] = "a7c3e91f4d08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "youtube_thumbnail_variants",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("package_id", sa.String(length=36), sa.ForeignKey("youtube_content_packages.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("style", sa.String(length=48), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("youtube_thumbnail_variants")
