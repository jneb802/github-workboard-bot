from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .models import TrackedRepo


DEFAULT_STATUS_ORDER = (
    "doing",
    "blocked",
    "review",
    "next",
    "waiting",
    "triage",
    "backlog",
)


@dataclass(frozen=True)
class BotConfig:
    discord_bot_token: str
    discord_guild_id: int | None
    workboard_channel_id: int | None
    github_token: str
    github_api_version: str
    repos: tuple[TrackedRepo, ...]
    include_pull_requests: bool
    title: str
    refresh_minutes: int
    state_db_path: Path
    max_items_per_section: int
    status_order: tuple[str, ...]
    status_label_prefix: str
    priority_label_prefix: str
    area_label_prefix: str


def load_config() -> BotConfig:
    load_dotenv()
    return BotConfig(
        discord_bot_token=_required("DISCORD_BOT_TOKEN"),
        discord_guild_id=_optional_int("DISCORD_GUILD_ID"),
        workboard_channel_id=_optional_int("DISCORD_WORKBOARD_CHANNEL_ID"),
        github_token=_required("GITHUB_TOKEN"),
        github_api_version=os.getenv("GITHUB_API_VERSION", "2026-03-10"),
        repos=_parse_repos(_required("GITHUB_REPOS")),
        include_pull_requests=_parse_bool(os.getenv("GITHUB_INCLUDE_PULL_REQUESTS", "false")),
        title=os.getenv("WORKBOARD_TITLE", "Open Work"),
        refresh_minutes=max(0, _parse_int(os.getenv("WORKBOARD_REFRESH_MINUTES", "15"))),
        state_db_path=Path(os.getenv("WORKBOARD_STATE_DB", "workboard.sqlite3")),
        max_items_per_section=max(1, _parse_int(os.getenv("WORKBOARD_MAX_ITEMS_PER_SECTION", "8"))),
        status_order=_parse_csv(os.getenv("WORKBOARD_STATUS_ORDER", ",".join(DEFAULT_STATUS_ORDER))),
        status_label_prefix=os.getenv("WORKBOARD_STATUS_LABEL_PREFIX", "status/"),
        priority_label_prefix=os.getenv("WORKBOARD_PRIORITY_LABEL_PREFIX", "priority/"),
        area_label_prefix=os.getenv("WORKBOARD_AREA_LABEL_PREFIX", "area/"),
    )


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _optional_int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    return _parse_int(value)


def _parse_int(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Expected integer value, got '{value}'.") from exc


def _parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"Expected boolean value, got '{value}'.")


def _parse_csv(value: str) -> tuple[str, ...]:
    items = tuple(item.strip() for item in value.split(",") if item.strip())
    if not items:
        raise ValueError("Expected at least one comma-separated value.")
    return items


def _parse_repos(value: str) -> tuple[TrackedRepo, ...]:
    return tuple(TrackedRepo.parse(item) for item in _parse_csv(value))

