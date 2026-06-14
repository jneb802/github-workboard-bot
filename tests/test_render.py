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


def test_issue_section_does_not_truncate_markdown_links() -> None:
    issues = tuple(
        _issue(
            labels=(),
            number=number,
            title="Add stable error codes and clearer error categories for command failures",
            repo="mod-manager-cli",
            url=f"https://github.com/jneb802/mod-manager-cli/issues/{number}",
        )
        for number in range(1, 20)
    )

    board = render_board(issues, _config())
    triage = next(field for field in board.fields if field.name == "Triage")

    assert len(triage.value) <= EMBED_FIELD_VALUE_LIMIT
    assert "https:/..." not in triage.value
    assert triage.value.splitlines()[-1].startswith("- and ")


def test_repos_field_lists_tracked_repos_without_open_issues() -> None:
    config = _config(
        repos=(
            TrackedRepo("owner", "repo"),
            TrackedRepo("owner", "empty-repo"),
        )
    )

    board = render_board((_issue(labels=()),), config)
    repos = next(field for field in board.fields if field.name == "Repos")

    assert "repo: 1 open" in repos.value
    assert "empty-repo: 0 open" in repos.value


def _config(repos: tuple[TrackedRepo, ...] = (TrackedRepo("owner", "repo"),)) -> BotConfig:
    return BotConfig(
        discord_bot_token="discord-token",
        discord_guild_id=None,
        workboard_channel_id=None,
        github_token="github-token",
        github_api_version="2026-03-10",
        repos=repos,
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


def _issue(
    labels: tuple[str, ...],
    number: int = 1,
    title: str = "Fix the dashboard",
    repo: str = "repo",
    url: str = "https://github.com/owner/repo/issues/1",
) -> Issue:
    now = datetime(2026, 6, 14, tzinfo=timezone.utc)
    return Issue(
        repo=repo,
        number=number,
        title=title,
        url=url,
        labels=labels,
        assignees=("ben",),
        created_at=now,
        updated_at=now,
    )
