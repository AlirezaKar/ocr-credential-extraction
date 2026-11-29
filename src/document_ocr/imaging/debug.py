"""Opt-in diagnostic artifacts. Never use real data in source-controlled fixtures."""

import math
import os
import re
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

_MARKER = b"document-ocr-debug-v1\n"


def _private_dir(path: Path) -> None:
    if path.is_symlink():
        raise OSError("debug directory must not be a symlink")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Windows chmod does not set directory ACLs. Those must be managed separately.
    if os.name != "nt":
        os.chmod(path, 0o700)


def prune_debug(root: Path, retention_days: float) -> int:
    """Delete only our marked UUID directories, without following symlinks."""
    if not math.isfinite(retention_days) or retention_days < 0:
        raise ValueError("retention_days must be finite and nonnegative")
    if not root.exists():
        return 0
    if root.is_symlink() or not root.is_dir():
        raise OSError("invalid debug root")
    cutoff = time.time() - retention_days * 86400
    count = 0
    for path in root.iterdir():
        if (
            not re.fullmatch(r"dococr-[0-9a-f]{32}", path.name)
            or path.is_symlink()
            or not path.is_dir()
        ):
            continue
        marker = path / ".dococr-debug"
        try:
            if (
                marker.is_symlink()
                or not marker.is_file()
                or marker.stat().st_size != len(_MARKER)
                or marker.read_bytes() != _MARKER
                or path.stat().st_mtime > cutoff
            ):
                continue
            shutil.rmtree(path)
            count += 1
        except FileNotFoundError:
            continue
    return count


class DebugWriter:
    def __init__(self, root: Path, document_id: str):
        if not re.fullmatch(r"[0-9a-f]{32}", document_id):
            raise ValueError("invalid debug document id")
        _private_dir(root)
        self.directory = root / f"dococr-{document_id}"
        self.directory.mkdir(mode=0o700, exist_ok=False)
        self._write(".dococr-debug", _MARKER)

    def _write(self, name: str, data: bytes) -> None:
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        fd = os.open(self.directory / name, flags, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)

    def image(self, name: str, image: np.ndarray) -> None:
        if not re.fullmatch(r"[a-z0-9_]+", name):
            raise ValueError("unsafe debug image name")
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise OSError("debug image encoding failed")
        self._write(name + ".png", encoded.tobytes())
