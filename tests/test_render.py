from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from workboard_bot.config import BotConfig, DEFAULT_STATUS_ORDER
from workboard_bot.models import Issue, IssueFetchFailure, TrackedRepo
from workboard_bot.render import (
    EMBED_FIELD_LIMIT,
    EMBED_FIELD_VALUE_LIMIT,
    EMBED_TOTAL_LIMIT,
    RenderedBoard,
    RenderedField,
    fit_embed_limits,
    render_board,
)


def test_unlabeled_issue_goes_to_triage() -> None:
    board = render_board((_issue(labels=()),), _config())

    triage = next(field for field in board.fields if field.name == "Triage")

    assert "repo#1" in triage.value


def test_status_and_priority_labels_are_rendered() -> None:
    board = render_board((_issue(labels=("status/doing", "priority/p1")),), _config())

    doing = next(field for field in board.fields if field.name == "Doing")

    assert "P1" in doing.value
    assert "repo#1" in doing.value


def test_embed_limits_are_enforced() -> None:
    fields = tuple(
        RenderedField(f"field-{index}", "x" * 2000)
        for index in range(40)
    )
    board = RenderedBoard(
        title="title",
        description="description",
        fields=fields,
        footer="footer",
    )

    fitted = fit_embed_limits(board)

    total = len(fitted.title) + len(fitted.description) + len(fitted.footer)
    total += sum(len(field.name) + len(field.value) for field in fitted.fields)
    assert len(fitted.fields) <= EMBED_FIELD_LIMIT
    assert all(len(field.value) <= EMBED_FIELD_VALUE_LIMIT for field in fitted.fields)
    assert total <= EMBED_TOTAL_LIMIT


def test_fetch_failures_are_rendered_without_raw_api_message() -> None:
    board = render_board(
        (_issue(labels=("status/doing",)),),
        _config(),
        failures=(IssueFetchFailure("owner/private-repo", "GitHub API error 404: Not Found"),),
    )

    errors = next(field for field in board.fields if field.name == "GitHub Fetch Errors")

    assert "owner/private-repo" in errors.value
    assert "token lacks repository access" in errors.value
    assert "GitHub API error 404: Not Found" not in errors.value


def _config() -> BotConfig:
    return BotConfig(
        discord_bot_token="discord-token",
        discord_guild_id=None,
        workboard_channel_id=None,
        github_token="github-token",
        github_api_version="2026-03-10",
        repos=(TrackedRepo("owner", "repo"),),
        include_pull_requests=False,
        title="Open Work",
        refresh_minutes=15,
        state_db_path=Path(":memory:"),
        max_items_per_section=8,
        status_order=DEFAULT_STATUS_ORDER,
        status_label_prefix="status/",
        priority_label_prefix="priority/",
        area_label_prefix="area/",
    )


def _issue(labels: tuple[str, ...]) -> Issue:
    now = datetime(2026, 6, 14, tzinfo=timezone.utc)
    return Issue(
        repo="repo",
        number=1,
        title="Fix the dashboard",
        url="https://github.com/owner/repo/issues/1",
        labels=labels,
        assignees=("ben",),
        created_at=now,
        updated_at=now,
    )
