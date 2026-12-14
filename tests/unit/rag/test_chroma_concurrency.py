"""Two agents of an orchestrated review open the same ChromaDB folder at the same moment."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from marl_agents.rag.chunking import Chunk
from marl_agents.rag.store import ChromaVectorStore


def test_parallel_clients_on_one_path_do_not_race(tmp_path: Path) -> None:
    pytest.importorskip("chromadb")
    from chromadb.api.shared_system_client import SharedSystemClient

    for round_ in range(5):
        SharedSystemClient.clear_system_cache()  # each round starts cold, like a new review
        path = tmp_path / f"chroma{round_}"
        barrier = threading.Barrier(2, timeout=10)
        errors: list[BaseException] = []

        def open_and_use(
            name: str,
            path: Path = path,
            barrier: threading.Barrier = barrier,
            errors: list[BaseException] = errors,
        ) -> None:
            try:
                barrier.wait()
                store = ChromaVectorStore(path)
                chunk = Chunk(id=f"{name}-1", repo_id="r", file="a.py", symbol=name,
                              kind="function", start_line=1, end_line=2, language="python",
                              source_type="code", text=f"def {name}(): pass")  # fmt: skip
                store.add(name, [chunk], [[1.0, 0.0, 0.0]])
                assert store.query(name, [1.0, 0.0, 0.0], 1)[0][0].symbol == name
            except BaseException as exc:  # collected and re-raised in the main thread
                errors.append(exc)

        threads = [
            threading.Thread(target=open_and_use, args=(n,)) for n in ("agent_cr", "agent_bd")
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, errors
