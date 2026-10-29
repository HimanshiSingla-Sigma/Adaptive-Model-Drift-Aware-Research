"""Write-through / fetch-on-miss file storage.

AMDA keeps working with ordinary local files (models, preprocessors, registry metadata, uploaded CSVs). With the
Supabase backend every file is also uploaded to a private bucket after it is written, and a file that is missing
locally (for example on a freshly deployed server) is downloaded before it is read. Integrity is unchanged: model
artifacts are still verified against their recorded SHA-256 after download.

Files are addressed by a storage key relative to one of two roots:
    artifacts/<path under AMDA_ARTIFACTS_ROOT>   models, preprocessors, metadata.json, registry manifest, retrain data
    uploads/<path under data/uploads>            uploaded datasets

Paths recorded on another machine (absolute paths containing /artifacts/ or /data/uploads/) are translated to the
same key, so existing database records keep working after a move.

Backend selection: AMDA_STORAGE_BACKEND = "local" (default; nothing leaves the disk) or "supabase"
(bucket AMDA_STORAGE_BUCKET, default "amda-files", using SUPABASE_URL and the secret SUPABASE_SERVICE_ROLE_KEY).
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Dict, Optional, Tuple, Union

logger = logging.getLogger("amda.storage")

PathLike = Union[str, Path]


class StorageError(RuntimeError):
    """A file could not be stored durably (the caller must not report success)."""


# ------------------------------------------------------------------------------------------------------------------
# Roots and keys
# ------------------------------------------------------------------------------------------------------------------

def _roots() -> Tuple[Tuple[str, Path], ...]:
    """(key prefix, local root) pairs; uploads first so an upload path is never mistaken for an artifact."""
    return (
        ("uploads/", Path("data/uploads").resolve()),
        ("artifacts/", Path(os.getenv("AMDA_ARTIFACTS_ROOT", "artifacts")).resolve()),
    )


# Markers used to translate paths recorded on another machine
_LEGACY_MARKERS = (("/data/uploads/", "uploads/"), ("/artifacts/", "artifacts/"))


def _safe_relative(rest: str) -> Optional[str]:
    parts = PurePosixPath(rest).parts
    if not parts or any(p in ("..", "") for p in parts) or PurePosixPath(rest).is_absolute():
        return None
    return "/".join(parts)


def storage_key(path: PathLike) -> Optional[str]:
    """Storage key for a local or legacy path, or None when the path is outside AMDA's storage roots."""
    if path is None or not str(path).strip():
        return None
    raw = str(path)
    resolved = Path(raw).resolve()
    for prefix, root in _roots():
        if resolved.is_relative_to(root):
            rel = _safe_relative(resolved.relative_to(root).as_posix())
            return prefix + rel if rel else None
    posix = raw.replace("\\", "/")
    for marker, prefix in _LEGACY_MARKERS:
        idx = posix.rfind(marker)
        if idx != -1:
            rel = _safe_relative(posix[idx + len(marker):])
            if rel:
                return prefix + rel
    return None


def local_path_for(path: PathLike) -> Path:
    """Where a (possibly legacy) path lives on this machine; paths outside the roots are returned resolved as-is."""
    key = storage_key(path)
    if key is None:
        return Path(str(path)).resolve()
    for prefix, root in _roots():
        if key.startswith(prefix):
            return root / key[len(prefix):]
    return Path(str(path)).resolve()


# ------------------------------------------------------------------------------------------------------------------
# Stores
# ------------------------------------------------------------------------------------------------------------------

class BlobStore:
    """Interface: remote stores upload and download by key; the local store does neither."""

    remote = False

    def upload(self, key: str, local_path: Path) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def download(self, key: str) -> Optional[bytes]:  # pragma: no cover - interface
        raise NotImplementedError


class LocalBlobStore(BlobStore):
    """Files stay on the local disk only (development, tests, single-machine installs)."""

    remote = False

    def upload(self, key: str, local_path: Path) -> None:
        return None

    def download(self, key: str) -> Optional[bytes]:
        return None


class InMemoryBlobStore(BlobStore):
    """Remote store kept in memory; used by tests to exercise upload and fetch-on-miss without a network."""

    remote = True

    def __init__(self) -> None:
        self.objects: Dict[str, bytes] = {}

    def upload(self, key: str, local_path: Path) -> None:
        self.objects[key] = Path(local_path).read_bytes()

    def download(self, key: str) -> Optional[bytes]:
        return self.objects.get(key)


class SupabaseBlobStore(BlobStore):
    """Private Supabase Storage bucket, accessed only by the backend with the secret key."""

    remote = True

    def __init__(self, url: str, secret_key: str, bucket: str) -> None:
        from supabase import create_client

        self.bucket = bucket
        self._client = create_client(url, secret_key)
        self._bucket_checked = False
        self._lock = threading.Lock()

    def _ensure_bucket(self) -> None:
        if self._bucket_checked:
            return
        with self._lock:
            if self._bucket_checked:
                return
            names = {getattr(b, "name", None) or getattr(b, "id", None) for b in self._client.storage.list_buckets()}
            if self.bucket not in names:
                self._client.storage.create_bucket(self.bucket, options={"public": False})
                logger.info("Created private storage bucket '%s'.", self.bucket)
            self._bucket_checked = True

    def upload(self, key: str, local_path: Path) -> None:
        self._ensure_bucket()
        self._client.storage.from_(self.bucket).upload(
            key, Path(local_path).read_bytes(),
            file_options={"content-type": "application/octet-stream", "upsert": "true"},
        )

    def download(self, key: str) -> Optional[bytes]:
        self._ensure_bucket()
        try:
            return self._client.storage.from_(self.bucket).download(key)
        except Exception as exc:  # storage3 raises on 404 as well as on errors
            if "not found" in str(exc).lower() or "404" in str(exc):
                return None
            raise


_STORE: Optional[BlobStore] = None
_STORE_LOCK = threading.Lock()


def get_store() -> BlobStore:
    """The configured store (created once per process)."""
    global _STORE
    if _STORE is not None:
        return _STORE
    with _STORE_LOCK:
        if _STORE is None:
            backend = (os.getenv("AMDA_STORAGE_BACKEND") or "local").strip().lower()
            if backend == "supabase":
                url = (os.getenv("SUPABASE_URL") or "").strip()
                key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
                if not url or not key:
                    raise StorageError("AMDA_STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
                _STORE = SupabaseBlobStore(url, key, os.getenv("AMDA_STORAGE_BUCKET", "amda-files"))
                logger.info("File storage: Supabase bucket '%s'.", _STORE.bucket)
            elif backend == "local":
                _STORE = LocalBlobStore()
            else:
                raise StorageError(f"Unknown AMDA_STORAGE_BACKEND '{backend}' (use 'local' or 'supabase').")
    return _STORE


def set_store(store: Optional[BlobStore]) -> None:
    """Overrides the store (tests); None re-reads the environment on next use."""
    global _STORE
    with _STORE_LOCK:
        _STORE = store


# ------------------------------------------------------------------------------------------------------------------
# Operations used by the rest of the backend
# ------------------------------------------------------------------------------------------------------------------

def persist(path: PathLike, attempts: int = 3) -> Optional[str]:
    """Uploads a freshly written file to the remote store (no-op locally). Raises StorageError if it cannot."""
    store = get_store()
    key = storage_key(path)
    if not store.remote:
        return key
    if key is None:
        raise StorageError(f"Refusing to store a file outside AMDA's storage roots: '{path}'.")
    last: Optional[Exception] = None
    for attempt in range(attempts):
        try:
            store.upload(key, Path(str(path)))
            return key
        except Exception as exc:
            last = exc
            time.sleep(0.5 * (attempt + 1))
    raise StorageError(f"Could not store '{key}' after {attempts} attempts: {last}")


def ensure_local(path: PathLike) -> Path:
    """Local path of a stored file, downloading it first when it is missing here. The file may still not exist."""
    local = local_path_for(path)
    if local.is_file():
        return local
    store = get_store()
    key = storage_key(path)
    if not store.remote or key is None:
        return local
    data = store.download(key)
    if data is None:
        return local
    local.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(local.parent), prefix=".fetch_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, local)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    logger.info("Fetched '%s' from remote storage.", key)
    return local
