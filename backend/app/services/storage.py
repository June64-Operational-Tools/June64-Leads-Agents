"""Local file storage for generated documents (PDFs, exports) served under `/files/...`."""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import tempfile
from functools import lru_cache
from pathlib import Path

from ..config import BACKEND_DIR, get_settings
from ..utils.text import slug

log = logging.getLogger("services.storage")

_SUBDIR_OK = set("abcdefghijklmnopqrstuvwxyz0123456789_-/")


@lru_cache(maxsize=1)
def storage_dir() -> Path:
    """Root directory for stored files (`STORAGE_DIR` env, default `<backend>/storage`).

    Falls back to a temp directory when the configured path cannot be created or written to, so a host
    without a persistent disk (e.g. Render's free plan) still serves proposals for the life of the instance.
    """
    for candidate in (Path(os.environ.get("STORAGE_DIR") or (BACKEND_DIR / "storage")),
                      Path(tempfile.gettempdir()) / "june64-storage"):
        path = candidate.resolve()
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".write-test"
            probe.write_text("")
            probe.unlink()
            return path
        except OSError as exc:
            log.warning("storage dir %s unusable (%s); falling back", path, exc)
    raise RuntimeError("no writable storage directory")


def safe_filename(filename: str, *, add_suffix: bool = True) -> str:
    """Slugify a filename keeping its extension; optionally append a short random suffix."""
    stem, dot, ext = filename.rpartition(".")
    if not dot:
        stem, ext = filename, ""
    stem_slug = slug(stem) or "file"
    ext_slug = slug(ext)[:10]
    if add_suffix:
        stem_slug = f"{stem_slug}-{secrets.token_hex(3)}"
    return f"{stem_slug}.{ext_slug}" if ext_slug else stem_slug


def resolve_path(subdir: str, filename: str) -> Path:
    """Absolute path inside the storage root; raises `ValueError` on traversal attempts."""
    sub = (subdir or "").strip().strip("/").lower()
    if sub and (set(sub) - _SUBDIR_OK or ".." in sub.split("/") or "//" in sub):
        raise ValueError(f"invalid subdir: {subdir!r}")
    name = (filename or "").strip()
    if not name or "/" in name or "\\" in name or name in (".", "..") or name.startswith("."):
        raise ValueError(f"invalid filename: {filename!r}")
    root = storage_dir()
    path = (root / sub / name).resolve() if sub else (root / name).resolve()
    if path != root and root not in path.parents:
        raise ValueError("path escapes storage root")
    return path


def public_url(subdir: str, filename: str) -> str:
    base = get_settings().public_base_url.rstrip("/")
    sub = (subdir or "").strip("/")
    return f"{base}/files/{sub}/{filename}" if sub else f"{base}/files/{filename}"


async def save_bytes(data: bytes, filename: str, subdir: str = "docs") -> str:
    """Persist `data` under `<storage>/<subdir>/<slugified-name>-<rand>.<ext>` and return its public URL."""
    name = safe_filename(filename)
    path = resolve_path(subdir, name)

    def _write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    await asyncio.to_thread(_write)
    url = public_url(subdir, name)
    log.info("stored %d bytes at %s -> %s", len(data), path, url)
    return url
