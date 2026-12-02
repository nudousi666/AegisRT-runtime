"""Deterministic local LLM substitute for the first runtime slice."""

from __future__ import annotations

import time


class MockLLM:
    """Echo a prompt after a configurable fixed delay.

    The empty prompt maps to ``hello`` so that the documented smoke test has one
    stable expected result without depending on network access.
    """

    def __init__(self, *, delay_seconds: float = 0.05) -> None:
        if (
            isinstance(delay_seconds, bool)
            or not isinstance(delay_seconds, (int, float))
            or delay_seconds < 0
        ):
            raise ValueError("delay_seconds must be a non-negative number")
        self.delay_seconds = float(delay_seconds)

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str):
            raise TypeError("prompt must be a string")
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        return prompt if prompt else "hello"
