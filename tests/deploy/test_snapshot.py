from __future__ import annotations

import io
import sqlite3
import tarfile
from contextlib import closing

from core.state_snapshot import snapshot


def test_online_backup_restores_committed_wal_and_index(tmp_path):
    source = tmp_path / "state"
    index = source / "finrod"
    index.mkdir(parents=True)
    (index / "docstore.json").write_text('{"sample":"synthetic"}')
    db = source / "checkpoints.sqlite"
    stream = io.BytesIO()
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("pragma journal_mode=wal")
        writer.execute("create table threads(id)")
        writer.execute("insert into threads values ('visitor')")
        writer.commit()
        snapshot(source, db, stream)
    stream.seek(0)
    target = tmp_path / "restored"
    with tarfile.open(fileobj=stream) as archive:
        assert sorted(archive.getnames()) == ["checkpoints.sqlite", "finrod/docstore.json"]
        archive.extractall(target, filter="data")
    with closing(sqlite3.connect(target / db.name)) as reader:
        assert reader.execute("select id from threads").fetchone() == ("visitor",)
    assert (target / "finrod/docstore.json").read_bytes() == (index / "docstore.json").read_bytes()
