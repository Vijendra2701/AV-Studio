"""Storage abstraction supporting ephemeral/local object storage and S3-compatible persistence (R2/Supabase/MinIO)."""

from __future__ import annotations

import hashlib
import logging
import shutil
from pathlib import Path

from av_backend.config import get_settings
from av_backend.security.validation import safe_join_under_root, sanitize_filename

logger = logging.getLogger(__name__)


class StorageService:
    """Manages immutable source files, project versions, exports, and S3 remote hydration after cold restarts."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.root = self.settings.storage_root_path

    def _s3_enabled(self) -> bool:
        return (
            self.settings.av_storage_backend == "s3"
            and bool(self.settings.av_s3_endpoint_url)
            and bool(self.settings.av_s3_access_key)
            and bool(self.settings.av_s3_secret_key)
        )

    def _s3_client(self):
        import boto3

        return boto3.client(
            "s3",
            endpoint_url=self.settings.av_s3_endpoint_url or None,
            aws_access_key_id=self.settings.av_s3_access_key,
            aws_secret_access_key=self.settings.av_s3_secret_key,
        )

    def resolve_key(self, storage_key: str, hydrate_from_remote: bool = True) -> Path:
        """
        Resolve storage key safely inside configured root.
        When S3 object storage is enabled and the local container disk is cold/ephemeral,
        transparently fetch the object from S3 on cache miss.
        """
        local_path = safe_join_under_root(self.root, *Path(storage_key).parts)
        if hydrate_from_remote and not local_path.is_file() and self._s3_enabled():
            try:
                local_path.parent.mkdir(parents=True, exist_ok=True)
                self._s3_client().download_file(self.settings.av_s3_bucket, storage_key, str(local_path))
            except Exception as exc:
                logger.warning("Remote S3 hydration failed for %s: %s", storage_key, exc)
        return local_path

    def sync_output_to_remote(self, storage_key: str) -> None:
        """Persist generated render, thumbnail, subtitle, or export file to S3 if configured."""
        if not self._s3_enabled():
            return
        local_path = safe_join_under_root(self.root, *Path(storage_key).parts)
        if local_path.is_file():
            self._s3_client().upload_file(str(local_path), self.settings.av_s3_bucket, storage_key)

    def create_temp_upload_path(self, user_id: str, upload_id: str, filename: str) -> Path:
        safe_name = sanitize_filename(filename)
        temp_dir = safe_join_under_root(self.root, "tmp_uploads", user_id, upload_id)
        temp_dir.mkdir(parents=True, exist_ok=True)
        return safe_join_under_root(temp_dir, safe_name)

    def store_verified_file(
        self,
        source_path: Path,
        user_id: str,
        category: str,
        filename: str,
        asset_id: str,
    ) -> tuple[str, str, int]:
        """Copy verified upload to permanent immutable user-scoped object path and mirror to S3."""
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key, hydrate_from_remote=False)
        dest.parent.mkdir(parents=True, exist_ok=True)

        sha = hashlib.sha256()
        total = 0
        with source_path.open("rb") as src, dest.open("wb") as dst:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                sha.update(chunk)
                dst.write(chunk)
                total += len(chunk)

        self.sync_output_to_remote(rel_key)
        return rel_key, sha.hexdigest(), total

    def store_bytes(self, data: bytes, user_id: str, category: str, filename: str, asset_id: str) -> tuple[str, str, int]:
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key, hydrate_from_remote=False)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        self.sync_output_to_remote(rel_key)
        digest = hashlib.sha256(data).hexdigest()
        return rel_key, digest, len(data)

    def make_output_path(self, user_id: str, category: str, asset_id: str, filename: str) -> tuple[str, Path]:
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key, hydrate_from_remote=False)
        dest.parent.mkdir(parents=True, exist_ok=True)
        return rel_key, dest

    def compute_sha256(self, file_path: Path) -> str:
        sha = hashlib.sha256()
        with file_path.open("rb") as fh:
            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    break
                sha.update(chunk)
        return sha.hexdigest()

    def delete_key(self, storage_key: str | None) -> None:
        if not storage_key:
            return
        try:
            path = self.resolve_key(storage_key, hydrate_from_remote=False)
            if path.is_file():
                path.unlink(missing_ok=True)
            if self._s3_enabled():
                self._s3_client().delete_object(Bucket=self.settings.av_s3_bucket, Key=storage_key)
        except Exception:
            pass

    def delete_user_tree(self, user_id: str) -> None:
        for base in ("users", "tmp_uploads"):
            try:
                user_dir = safe_join_under_root(self.root, base, user_id)
                if user_dir.exists():
                    shutil.rmtree(user_dir, ignore_errors=True)
            except ValueError:
                pass
