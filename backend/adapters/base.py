from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Awaitable


DraftFn = Callable[[str], Awaitable[str]]


class ApplicationAdapter(ABC):
    ats: str

    @abstractmethod
    async def fill(
        self,
        job: dict[str, Any],
        profile: dict[str, Any],
        draft_answer: DraftFn,
    ) -> dict[str, Any]:
        """Open the job, fill fields, draft free-text answers, and pause for review."""
