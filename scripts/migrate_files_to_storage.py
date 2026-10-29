"""One-time upload of existing local AMDA files to durable storage (Supabase Storage bucket).

Uploads model and preprocessor artifacts, per-version metadata, the model registry index, MLflow run receipts and
uploaded datasets, under the same keys the backend uses, so records created on this machine keep working on a
deployed server. Local files are only read, never changed or deleted.

Usage (from the repository root, with SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the environment or .env):
    python scripts/migrate_files_to_storage.py              # dry run: lists what would be uploaded
    python scripts/migrate_files_to_storage.py --apply      # uploads
    python scripts/migrate_files_to_storage.py --apply --include-mlflow-archive
        # also keeps a copy of the old local MLflow history (artifacts/mlflow.db and mlruns/) in the bucket

By default only files of projects that exist in the Supabase database are uploaded (folders named by a project id),
plus files that belong to no project; the test suite leaves many throwaway project folders locally. --all uploads
everything.
"""

from __future__ import annotations
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from amda.storage import StorageError, SupabaseBlobStore, storage_key  # noqa: E402

SKIP_NAMES = {".DS_Store"}
UUID_DIR = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def load_dotenv(path: Path) -> None:
    """Fills missing environment variables from .env without printing them."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def supabase_project_ids(url: str, key: str) -> set[str]:
    """Ids of the projects stored in the Supabase database (read-only)."""
    ids: set[str] = set()
    offset = 0
    while True:
        req = urllib.request.Request(
            f"{url}/rest/v1/projects?select=id&limit=1000&offset={offset}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
        rows = json.loads(urllib.request.urlopen(req, timeout=30).read())
        ids.update(str(r["id"]) for r in rows)
        if len(rows) < 1000:
            return ids
        offset += 1000


def belongs_to_kept_project(path: Path, keep: set[str]) -> bool:
    """True unless the path sits under a project-id folder of a project that is not in the database."""
    for part in path.parts:
        if UUID_DIR.match(part):
            return part in keep
        stem = part.split("_", 1)[0]  # preprocessors are named <project-id>_preprocessor.joblib
        if UUID_DIR.match(stem):
            return stem in keep
    return True


def candidate_files(include_mlflow_archive: bool) -> list[tuple[str, Path]]:
    artifacts_root = Path(os.getenv("AMDA_ARTIFACTS_ROOT", "artifacts"))
    roots = [artifacts_root / "models", artifacts_root / "preprocessors", artifacts_root / "mlflow_local", Path("data/uploads")]
    files: list[tuple[str, Path]] = []
    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.name not in SKIP_NAMES and not p.name.startswith(".manifest_"):
                key = storage_key(p)
                if key:
                    files.append((key, p))
    if include_mlflow_archive:
        archive = [artifacts_root / "mlflow.db"] + sorted(p for p in Path("mlruns").rglob("*") if p.is_file())
        for p in archive:
            if p.is_file():
                files.append(("archive/local-mlflow/" + p.as_posix(), p))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="upload (default is a dry run)")
    parser.add_argument("--include-mlflow-archive", action="store_true", help="also upload the old local MLflow history")
    parser.add_argument("--all", action="store_true", help="upload every local file, including throwaway test projects")
    args = parser.parse_args()

    load_dotenv(Path(".env"))
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    files = candidate_files(args.include_mlflow_archive)
    if not args.all:
        if not url or not key:
            print("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required to find your projects (or pass --all).", file=sys.stderr)
            return 2
        keep = supabase_project_ids(url, key)
        before = len(files)
        files = [(k, p) for k, p in files if belongs_to_kept_project(p, keep)]
        print(f"{len(keep)} projects in Supabase; skipping {before - len(files)} files of projects that are not there.")
    total = sum(p.stat().st_size for _, p in files)
    print(f"{len(files)} files, {total / 1e6:.1f} MB")
    if not args.apply:
        for key, _ in files[:20]:
            print("  would upload", key)
        if len(files) > 20:
            print(f"  ... and {len(files) - 20} more. Run with --apply to upload.")
        return 0

    if not url or not key:
        print("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.", file=sys.stderr)
        return 2
    store = SupabaseBlobStore(url, key, os.getenv("AMDA_STORAGE_BUCKET", "amda-files"))
    failed = 0
    for i, (storage_k, path) in enumerate(files, 1):
        try:
            store.upload(storage_k, path)
        except Exception as exc:  # report and continue; rerunning is safe (uploads overwrite)
            failed += 1
            print(f"  FAILED {storage_k}: {exc}", file=sys.stderr)
        if i % 100 == 0:
            print(f"  {i}/{len(files)} uploaded")
    print(f"Done: {len(files) - failed} uploaded, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StorageError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
