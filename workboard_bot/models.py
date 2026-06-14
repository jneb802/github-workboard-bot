from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TrackedRepo:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def short_name(self) -> str:
        return self.name

    @classmethod
    def parse(cls, value: str) -> "TrackedRepo":
        parts = value.strip().split("/")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise ValueError(f"Invalid repository '{value}'. Expected owner/repo.")
        return cls(owner=parts[0], name=parts[1])


@dataclass(frozen=True)
class Issue:
    repo: str
    number: int
    title: str
    url: str
    labels: tuple[str, ...]
    assignees: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    is_pull_request: bool = False


@dataclass(frozen=True)
class IssueFetchFailure:
    repo: str
    message: str


@dataclass(frozen=True)
class IssueFetchResult:
    issues: tuple[Issue, ...]
    failures: tuple[IssueFetchFailure, ...]
