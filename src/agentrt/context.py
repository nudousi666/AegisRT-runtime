"""Content-addressed context blocks with zlib compression and cheap forks."""

from __future__ import annotations

import hashlib
import uuid
import zlib
from typing import Iterable

from agentrt.database import TaskStore


class ContextStore:
    def __init__(self, store: TaskStore, *, compress_threshold: int = 256) -> None:
        self.store = store
        self.compress_threshold = compress_threshold

    @staticmethod
    def _block_id(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    def put(self, content: bytes | str) -> str:
        if isinstance(content, str):
            content = content.encode("utf-8")
        if not isinstance(content, bytes):
            raise TypeError("context content must be bytes or str")
        block_id = self._block_id(content)
        existing = self.store.get_block(block_id)
        if existing is not None:
            return block_id
        codec = "raw"
        stored = content
        if len(content) >= self.compress_threshold:
            compressed = zlib.compress(content, level=6)
            if len(compressed) < len(content):
                codec = "zlib"
                stored = compressed
        self.store.put_block(
            block_id,
            codec=codec,
            raw_size=len(content),
            stored_size=len(stored),
            content=stored,
        )
        return block_id

    def create(self, blocks: Iterable[bytes | str]) -> str:
        context_id = f"ctx-{uuid.uuid4().hex}"
        block_ids = [self.put(block) for block in blocks]
        self.store.add_context_refs(context_id, block_ids)
        return context_id

    def fork(self, parent_context_id: str, extra: Iterable[bytes | str] = ()) -> str:
        parent_blocks = [
            block["block_id"]
            for block in self.store.list_context_blocks(parent_context_id)
        ]
        extra_ids = [self.put(block) for block in extra]
        context_id = f"ctx-{uuid.uuid4().hex}"
        self.store.add_context_refs(context_id, [*parent_blocks, *extra_ids])
        return context_id

    def read(self, context_id: str) -> list[bytes]:
        result: list[bytes] = []
        for block in self.store.list_context_blocks(context_id):
            content = block["content"]
            if block["codec"] == "zlib":
                content = zlib.decompress(content)
            elif block["codec"] != "raw":
                raise ValueError(f"unsupported context codec: {block['codec']}")
            result.append(content)
        return result

    def block_ids(self, context_id: str) -> list[str]:
        return [block["block_id"] for block in self.store.list_context_blocks(context_id)]

    def stats(self) -> dict[str, object]:
        return self.store.context_stats()
