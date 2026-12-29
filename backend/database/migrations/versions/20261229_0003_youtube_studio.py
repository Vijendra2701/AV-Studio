"""youtube_studio_tables

Revision ID: a7c3e91f4d08
Revises: 9e4b7d2a1c03
Create Date: 2026-12-29 09:30:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "a7c3e91f4d08"
down_revision = "9e4b7d2a1c03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "youtube_content_packages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("titles_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("seo_keywords_json", sa.JSON(), nullable=False),
        sa.Column("hashtags_json", sa.JSON(), nullable=False),
        sa.Column("chapters_json", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("transcript_text", sa.Text(), nullable=False),
        sa.Column("pinned_comment", sa.Text(), nullable=False),
        sa.Column("thumbnail_text", sa.String(length=120), nullable=False),
        sa.Column("thumbnail_suggestions_json", sa.JSON(), nullable=False),
        sa.Column("thumbnail_storage_key", sa.String(length=512), nullable=True),
        sa.Column("shorts_suggestions_json", sa.JSON(), nullable=False),
        sa.Column("social_captions_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_youtube_content_packages_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_youtube_content_packages_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["project_versions.id"], name=op.f("fk_youtube_content_packages_version_id_project_versions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_youtube_content_packages")),
    )
    with op.batch_alter_table("youtube_content_packages", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_youtube_content_packages_project_id"), ["project_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_youtube_content_packages_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_youtube_content_packages_version_id"), ["version_id"], unique=False)

    op.create_table(
        "project_revision_cursors",
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("undo_stack_json", sa.JSON(), nullable=False),
        sa.Column("redo_stack_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_project_revision_cursors_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_project_revision_cursors_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", name=op.f("pk_project_revision_cursors")),
    )
    with op.batch_alter_table("project_revision_cursors", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_project_revision_cursors_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_table("project_revision_cursors")
    op.drop_table("youtube_content_packages")
