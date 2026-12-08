"""
File Storage Module with pluggable storage backend abstraction.

Why this file exists:
- Separating storage behind `StorageBackend` lets you run locally on disk now
  and swap in S3, Azure Blob Storage, or MinIO in the future without touching
  the upload or OCR services.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import uuid

from app.core.exceptions import BadRequestException


@dataclass(frozen=True)
class StoredFileMetadata:
    """Details returned after safely persisting an uploaded file."""

    stored_filename: str
    relative_storage_path: str
    absolute_path: Path


class StorageBackend(ABC):
    """Abstract interface for invoice document storage backends."""

    @abstractmethod
    def save_bytes(
        self,
        *,
        organization_id: int,
        extension: str,
        content: bytes,
    ) -> StoredFileMetadata:
        """Persist bytes and return storage location details."""

    @abstractmethod
    def resolve_path(self, relative_storage_path: str) -> Path:
        """Resolve a stored relative path safely within the storage root."""

    @abstractmethod
    def delete_file(self, relative_storage_path: str) -> bool:
        """Delete a file by relative storage path, returning True if deleted."""


class LocalFileStorageBackend(StorageBackend):
    """Stores invoice files locally under `uploads/org_{id}/{YYYY}/{MM}/{uuid}{ext}`."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_bytes(
        self,
        *,
        organization_id: int,
        extension: str,
        content: bytes,
    ) -> StoredFileMetadata:
        now = datetime.now(timezone.utc)
        sub_dir = Path(f"org_{organization_id}") / f"{now:%Y}" / f"{now:%m}"
        target_dir = (self.base_dir / sub_dir).resolve()
        if not target_dir.is_relative_to(self.base_dir):
            raise BadRequestException("Invalid storage path.")
        target_dir.mkdir(parents=True, exist_ok=True)

        stored_filename = f"{uuid.uuid4().hex}{extension}"
        target_file = (target_dir / stored_filename).resolve()
        if not target_file.is_relative_to(self.base_dir):
            raise BadRequestException("Resolved file path escaped storage root.")

        target_file.write_bytes(content)
        relative_path = (sub_dir / stored_filename).as_posix()
        return StoredFileMetadata(
            stored_filename=stored_filename,
            relative_storage_path=relative_path,
            absolute_path=target_file,
        )

    def resolve_path(self, relative_storage_path: str) -> Path:
        candidate = (self.base_dir / relative_storage_path).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise BadRequestException("Access outside storage root is prohibited.")
        return candidate

    def delete_file(self, relative_storage_path: str) -> bool:
        target = self.resolve_path(relative_storage_path)
        if target.exists() and target.is_file():
            target.unlink()
            return True
        return False
