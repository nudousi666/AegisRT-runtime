"""Directed-acyclic-graph validation and readiness rules."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from agentrt.models import AgentState, Task


class DagError(ValueError):
    """Raised when a task set cannot form a valid DAG."""


class Dag:
    """Immutable view over a task set; no task state is mutated here."""

    def __init__(self, tasks: Iterable[Task]) -> None:
        items = list(tasks)
        self.tasks = {task.task_id: task for task in items}
        if len(self.tasks) != len(items):
            raise DagError("duplicate task IDs in DAG")
        self.children: dict[str, list[str]] = defaultdict(list)
        for task in self.tasks.values():
            for dep in task.deps:
                self.children[dep].append(task.task_id)
        self.validate()

    def validate(self) -> None:
        for task in self.tasks.values():
            for dep in task.deps:
                if dep not in self.tasks:
                    raise DagError(
                        f"task {task.task_id} depends on missing task {dep}"
                    )
                if dep == task.task_id:
                    raise DagError(f"task {task.task_id} depends on itself")
        self._check_cycles()

    def _check_cycles(self) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            if task_id in visiting:
                raise DagError(f"cycle detected at task {task_id}")
            visiting.add(task_id)
            for child in self.children.get(task_id, ()):
                visit(child)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in self.tasks:
            visit(task_id)

    def critical_ranks(self) -> dict[str, int]:
        """Longest downstream chain length, including the task itself."""

        memo: dict[str, int] = {}

        def rank(task_id: str) -> int:
            if task_id in memo:
                return memo[task_id]
            child_ranks = [rank(child) for child in self.children.get(task_id, ())]
            memo[task_id] = 1 + (max(child_ranks) if child_ranks else 0)
            return memo[task_id]

        for task_id in self.tasks:
            rank(task_id)
        return memo

    def ready_tasks(self) -> list[Task]:
        ready: list[Task] = []
        for task in self.tasks.values():
            if task.state not in {AgentState.PENDING, AgentState.BLOCKED}:
                continue
            states = [self.tasks[dep].state for dep in task.deps]
            if all(state == AgentState.SUCCEEDED for state in states):
                ready.append(task)
        return ready

    def blocked_tasks(self) -> list[Task]:
        blocked: list[Task] = []
        for task in self.tasks.values():
            if task.state not in {AgentState.PENDING, AgentState.BLOCKED}:
                continue
            if any(
                self.tasks[dep].state
                in {AgentState.FAILED, AgentState.CANCELLED, AgentState.BLOCKED}
                for dep in task.deps
            ):
                blocked.append(task)
        return blocked

    def descendants(self, task_id: str) -> list[str]:
        seen: set[str] = set()
        stack = list(self.children.get(task_id, ()))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(self.children.get(current, ()))
        return list(seen)

    def topological_order(self) -> list[str]:
        indegree = {task_id: len(task.deps) for task_id, task in self.tasks.items()}
        queue = [task_id for task_id, degree in indegree.items() if degree == 0]
        result: list[str] = []
        while queue:
            queue.sort()
            task_id = queue.pop(0)
            result.append(task_id)
            for child in self.children.get(task_id, ()):
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(result) != len(self.tasks):
            raise DagError("cycle detected during topological sort")
        return result
