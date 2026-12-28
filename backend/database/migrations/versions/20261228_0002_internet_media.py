"""internet_media_tables

Revision ID: 9e4b7d2a1c03
Revises: da7c5cf31bcb
Create Date: 2026-12-28 12:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "9e4b7d2a1c03"
down_revision = "da7c5cf31bcb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_media_assets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=256), nullable=False),
        sa.Column("title", sa.String(length=320), nullable=False),
        sa.Column("media_type", sa.String(length=32), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=True),
        sa.Column("source_url", sa.String(length=1024), nullable=False),
        sa.Column("download_url", sa.String(length=1024), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("download_status", sa.String(length=32), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_external_media_assets_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_media_assets")),
    )
    with op.batch_alter_table("external_media_assets", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_external_media_assets_sha256_checksum"), ["sha256_checksum"], unique=False)
        batch_op.create_index(batch_op.f("ix_external_media_assets_user_id"), ["user_id"], unique=False)
        batch_op.create_index("ix_external_media_user_provider_ext", ["user_id", "provider_name", "external_id"], unique=False)

    op.create_table(
        "internet_search_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("query_text", sa.String(length=512), nullable=False),
        sa.Column("media_category", sa.String(length=32), nullable=False),
        sa.Column("providers_queried_json", sa.JSON(), nullable=False),
        sa.Column("strict_cc0_only", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("results_count", sa.Integer(), nullable=False),
        sa.Column("selected_asset_id", sa.String(length=36), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_internet_search_requests_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_internet_search_requests_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_internet_search_requests")),
    )
    with op.batch_alter_table("internet_search_requests", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_internet_search_requests_project_id"), ["project_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_internet_search_requests_user_id"), ["user_id"], unique=False)

    op.create_table(
        "media_licence_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("external_asset_id", sa.String(length=36), nullable=True),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("asset_name", sa.String(length=320), nullable=False),
        sa.Column("creator", sa.String(length=240), nullable=False),
        sa.Column("original_url", sa.String(length=1024), nullable=False),
        sa.Column("download_source", sa.String(length=120), nullable=False),
        sa.Column("licence_url", sa.String(length=1024), nullable=False),
        sa.Column("licence_type", sa.String(length=64), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("verification_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("file_checksum", sa.String(length=64), nullable=True),
        sa.Column("usage_permissions_json", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["external_asset_id"], ["external_media_assets.id"], name=op.f("fk_media_licence_records_external_asset_id_external_media_assets"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_media_licence_records_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_media_licence_records_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_licence_records")),
    )
    with op.batch_alter_table("media_licence_records", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_media_licence_records_external_asset_id"), ["external_asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_media_licence_records_project_id"), ["project_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_media_licence_records_user_id"), ["user_id"], unique=False)

    op.create_table(
        "project_asset_usages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("external_asset_id", sa.String(length=36), nullable=False),
        sa.Column("licence_record_id", sa.String(length=36), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("locked_for_project", sa.Boolean(), nullable=False),
        sa.Column("version_id", sa.String(length=36), nullable=True),
        sa.Column("timestamp_start", sa.Float(), nullable=True),
        sa.Column("timestamp_end", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["external_asset_id"], ["external_media_assets.id"], name=op.f("fk_project_asset_usages_external_asset_id_external_media_assets"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["licence_record_id"], ["media_licence_records.id"], name=op.f("fk_project_asset_usages_licence_record_id_media_licence_records"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_project_asset_usages_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_project_asset_usages_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["project_versions.id"], name=op.f("fk_project_asset_usages_version_id_project_versions"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_asset_usages")),
    )
    with op.batch_alter_table("project_asset_usages", schema=None) as batch_op:
        batch_op.create_index("ix_project_asset_usages_proj_role", ["project_id", "role"], unique=False)
        batch_op.create_index(batch_op.f("ix_project_asset_usages_external_asset_id"), ["external_asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_project_asset_usages_project_id"), ["project_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_project_asset_usages_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_table("project_asset_usages")
    op.drop_table("media_licence_records")
    op.drop_table("internet_search_requests")
    op.drop_table("external_media_assets")
