"""READY-queue ordering: critical path, prefix affinity, priority, arrival."""

from __future__ import annotations

from typing import Iterable

from agentrt.models import Task


def order_ready(
    tasks: Iterable[Task],
    ranks: dict[str, int],
    *,
    current_prefix: str | None = None,
) -> list[Task]:
    """Return READY tasks in the four-level order from the task book."""

    def key(task: Task) -> tuple[int, int, int, str, str]:
        prefix_rank = 0 if task.prefix_key and task.prefix_key == current_prefix else 1
        return (
            -ranks.get(task.task_id, 1),
            prefix_rank,
            -task.priority,
            task.created_at,
            task.task_id,
        )

    return sorted(tasks, key=key)


def choose_next(
    tasks: Iterable[Task],
    ranks: dict[str, int],
    *,
    current_prefix: str | None = None,
) -> Task | None:
    ordered = order_ready(tasks, ranks, current_prefix=current_prefix)
    return ordered[0] if ordered else None
