from __future__ import annotations

from abc import ABC, abstractmethod

from hunt.jobs.models import RawJob


class JobSource(ABC):
    name: str = "base"

    @abstractmethod
    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        ...
