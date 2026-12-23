from __future__ import annotations

import asyncio
import io
import sqlite3
import sys
import tarfile
from contextlib import closing
from pathlib import Path

from core.state_snapshot import snapshot


async def rehearsal_state(root: Path, action: str) -> None:
    from langgraph.checkpoint.base import empty_checkpoint
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from agents.finrod.agent import Finrod
    from core.models import AgentTask, TaskStatus

    thread = {"configurable": {"thread_id": "recovery-rehearsal", "checkpoint_ns": ""}}
    async with AsyncSqliteSaver.from_conn_string(str(root / "checkpoints.sqlite")) as saver:
        if action == "seed":
            checkpoint = empty_checkpoint()
            checkpoint["channel_values"] = {"message": "rehearsal"}
            await saver.aput(thread, checkpoint, {}, {})
        else:
            saved = await saver.aget_tuple(thread)
            assert saved and saved.checkpoint["channel_values"]["message"] == "rehearsal"
    finrod = Finrod(persist_dir=root / "finrod" / "rehearsal")
    payload = (
        {"action": "ingest", "doc_id": "recovery", "text": "The synthetic backup contains violets."}
        if action == "seed" else {"action": "query", "question": "What does the backup contain?"}
    )
    result = await finrod.run(AgentTask(agent="finrod", type=action, payload=payload))
    assert result.status == TaskStatus.COMPLETED
    if action == "verify":
        assert result.result["sources"][0]["metadata"]["doc_id"] == "recovery"


def test_restored_services_read_their_state(tmp_path):
    source = tmp_path / "original"
    source.mkdir()
    asyncio.run(rehearsal_state(source, "seed"))
    stream = io.BytesIO()
    snapshot(source, source / "checkpoints.sqlite", stream)
    stream.seek(0)
    restored = tmp_path / "restored"
    with tarfile.open(fileobj=stream) as archive:
        archive.extractall(restored, filter="data")
    asyncio.run(rehearsal_state(restored, "verify"))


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


if __name__ == "__main__":
    action = sys.argv[1]
    assert action in {"seed", "verify"}
    asyncio.run(rehearsal_state(Path("/app/.arda"), action))
