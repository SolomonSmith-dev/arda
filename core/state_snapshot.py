"""Stream a private state-volume backup on Linux. Use SQLite's online backup API."""

from __future__ import annotations

import os
import sqlite3
import sys
import tarfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO


@contextmanager
def index_lock(directory: Path, *, exclusive: bool) -> Iterator[None]:
    import fcntl

    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        os.close(fd)


def snapshot(root: Path, database: Path, stream: BinaryIO) -> None:
    database = database.resolve()
    database.relative_to(root.resolve())
    sidecars = {Path(str(database) + suffix) for suffix in ("-wal", "-shm", "-journal")}
    with TemporaryDirectory() as tmp, tarfile.open(fileobj=stream, mode="w|gz") as archive:
        for directory, _, _ in os.walk(root):
            parent = Path(directory)
            with index_lock(parent, exclusive=False):
                for file in sorted(parent.iterdir()):
                    if file.is_symlink():
                        raise ValueError("Unexpected link in private state")
                    if not file.is_file() or file.resolve() in sidecars:
                        continue
                    source = file
                    if file.resolve() == database:
                        source = Path(tmp) / "checkpoint.sqlite"
                        with (
                            closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db,
                            closing(sqlite3.connect(source)) as copy,
                        ):
                            db.backup(copy)
                    archive.add(source, arcname=str(file.relative_to(root)), recursive=False)


if __name__ == "__main__":
    from core.config import settings

    snapshot(Path("/app/.arda"), Path(settings.checkpointer_db_path), sys.stdout.buffer)
