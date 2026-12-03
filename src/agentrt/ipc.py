"""SQLite-backed mailbox with ack and dedupe-key delivery."""

from __future__ import annotations

from typing import Any

from agentrt.database import MailboxMessage, TaskStore


class Mailbox:
    def __init__(self, store: TaskStore) -> None:
        self.store = store

    def send(
        self,
        task_id: str,
        *,
        sender: str,
        kind: str,
        payload: dict[str, Any],
        dedupe_key: str | None = None,
    ) -> int:
        return self.store.send_message(
            task_id,
            sender,
            kind,
            payload,
            dedupe_key=dedupe_key,
        )

    def receive(self, task_id: str, *, limit: int = 50) -> list[MailboxMessage]:
        return self.store.receive_messages(task_id, limit=limit)

    def ack(self, message_id: int) -> None:
        self.store.ack_message(message_id)

    def pending(self, task_id: str) -> int:
        return self.store.mailbox_size(task_id)

    def receive_and_ack(self, task_id: str, *, limit: int = 50) -> list[MailboxMessage]:
        messages = self.receive(task_id, limit=limit)
        for message in messages:
            self.ack(message.message_id)
        return messages
