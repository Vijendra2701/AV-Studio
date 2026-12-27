"""Storage abstraction supporting local object storage and S3/MinIO with SHA-256 verification."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import BinaryIO

from av_backend.config import get_settings
from av_backend.security.validation import safe_join_under_root, sanitize_filename


class StorageService:
    """Manages immutable source files, project versions, exports, and chunked temp files."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.root = self.settings.storage_root_path

    def resolve_key(self, storage_key: str) -> Path:
        """Resolve storage key safely inside configured root."""
        return safe_join_under_root(self.root, *Path(storage_key).parts)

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
        """Move or copy verified upload to permanent immutable user-scoped object path."""
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key)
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

        if self.settings.av_storage_backend == "s3" and self.settings.av_s3_endpoint_url:
            self._upload_to_s3(dest, rel_key)

        return rel_key, sha.hexdigest(), total

    def store_bytes(self, data: bytes, user_id: str, category: str, filename: str, asset_id: str) -> tuple[str, str, int]:
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        return rel_key, digest, len(data)

    def make_output_path(self, user_id: str, category: str, asset_id: str, filename: str) -> tuple[str, Path]:
        safe_name = sanitize_filename(filename)
        rel_key = f"users/{user_id}/{category}/{asset_id}_{safe_name}"
        dest = self.resolve_key(rel_key)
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
            path = self.resolve_key(storage_key)
            if path.is_file():
                path.unlink(missing_ok=True)
        except ValueError:
            pass

    def delete_user_tree(self, user_id: str) -> None:
        for base in ("users", "tmp_uploads"):
            try:
                user_dir = safe_join_under_root(self.root, base, user_id)
                if user_dir.exists():
                    shutil.rmtree(user_dir, ignore_errors=True)
            except ValueError:
                pass

    def _upload_to_s3(self, local_path: Path, key: str) -> None:
        import boto3

        client = boto3.client(
            "s3",
            endpoint_url=self.settings.av_s3_endpoint_url or None,
            aws_access_key_id=self.settings.av_s3_access_key,
            aws_secret_access_key=self.settings.av_s3_secret_key,
        )
        client.upload_file(str(local_path), self.settings.av_s3_bucket, key)
