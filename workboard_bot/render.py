from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from .config import BotConfig
from .models import Issue, IssueFetchFailure

EMBED_TITLE_LIMIT = 256
EMBED_DESCRIPTION_LIMIT = 4096
EMBED_FIELD_NAME_LIMIT = 256
EMBED_FIELD_VALUE_LIMIT = 1024
EMBED_FOOTER_LIMIT = 2048
EMBED_TOTAL_LIMIT = 6000
EMBED_FIELD_LIMIT = 25


@dataclass(frozen=True)
class RenderedField:
    name: str
    value: str
    inline: bool = False


@dataclass(frozen=True)
class RenderedBoard:
    title: str
    description: str
    fields: tuple[RenderedField, ...]
    footer: str


def render_board(
    issues: tuple[Issue, ...],
    config: BotConfig,
    now: datetime | None = None,
    failures: tuple[IssueFetchFailure, ...] = (),
) -> RenderedBoard:
    generated_at = now or datetime.now(timezone.utc)
    statuses = _group_by_status(issues, config)
    repo_counts = Counter(issue.repo for issue in issues)
    status_counts = Counter(_status_for_issue(issue, config) for issue in issues)

    fields: list[RenderedField] = [
        RenderedField("Summary", _summary_value(len(issues), len(repo_counts), status_counts), inline=False)
    ]
    if failures:
        fields.append(RenderedField("GitHub Fetch Errors", _failure_lines(failures), inline=False))

    for status in config.status_order:
        section_issues = statuses.get(status, [])
        if not section_issues:
            continue
        fields.append(
            RenderedField(
                _status_title(status),
                _issue_lines(section_issues, config.max_items_per_section, config),
                inline=False,
            )
        )

    unknown_statuses = sorted(set(statuses) - set(config.status_order))
    for status in unknown_statuses:
        fields.append(
            RenderedField(
                _status_title(status),
                _issue_lines(statuses[status], config.max_items_per_section, config),
                inline=False,
            )
        )

    if repo_counts:
        fields.append(RenderedField("Repos", _repo_lines(repo_counts, statuses), inline=False))

    board = RenderedBoard(
        title=_truncate(config.title, EMBED_TITLE_LIMIT),
        description=(
            f"{len(issues)} open issues across {len(repo_counts)} repos\n"
            f"Generated <t:{int(generated_at.timestamp())}:R>"
        ),
        fields=tuple(fields[:EMBED_FIELD_LIMIT]),
        footer="GitHub labels drive status. Use /workboard refresh after changing labels.",
    )
    return fit_embed_limits(board)


def fit_embed_limits(board: RenderedBoard) -> RenderedBoard:
    fields = tuple(
        RenderedField(
            name=_truncate(field.name, EMBED_FIELD_NAME_LIMIT),
            value=_truncate(field.value, EMBED_FIELD_VALUE_LIMIT),
            inline=field.inline,
        )
        for field in board.fields[:EMBED_FIELD_LIMIT]
    )
    fitted = RenderedBoard(
        title=_truncate(board.title, EMBED_TITLE_LIMIT),
        description=_truncate(board.description, EMBED_DESCRIPTION_LIMIT),
        fields=fields,
        footer=_truncate(board.footer, EMBED_FOOTER_LIMIT),
    )
    while _embed_total_chars(fitted) > EMBED_TOTAL_LIMIT and fitted.fields:
        fitted = RenderedBoard(
            title=fitted.title,
            description=fitted.description,
            fields=fitted.fields[:-1],
            footer=fitted.footer,
        )
    overflow = _embed_total_chars(fitted) - EMBED_TOTAL_LIMIT
    if overflow > 0 and fitted.footer:
        fitted = RenderedBoard(
            title=fitted.title,
            description=fitted.description,
            fields=fitted.fields,
            footer=_truncate(fitted.footer, max(0, len(fitted.footer) - overflow)),
        )
    overflow = _embed_total_chars(fitted) - EMBED_TOTAL_LIMIT
    if overflow > 0 and fitted.description:
        fitted = RenderedBoard(
            title=fitted.title,
            description=_truncate(fitted.description, max(0, len(fitted.description) - overflow)),
            fields=fitted.fields,
            footer=fitted.footer,
        )
    return fitted


def _group_by_status(issues: tuple[Issue, ...], config: BotConfig) -> dict[str, list[Issue]]:
    grouped: dict[str, list[Issue]] = defaultdict(list)
    for issue in issues:
        grouped[_status_for_issue(issue, config)].append(issue)
    for status in grouped:
        grouped[status].sort(
            key=lambda issue: (_priority_rank(issue, config), -issue.updated_at.timestamp())
        )
    return dict(grouped)


def _summary_value(issue_count: int, repo_count: int, status_counts: Counter[str]) -> str:
    if issue_count == 0:
        return "No open issues found."
    priority_statuses = ("doing", "blocked", "review", "next", "triage")
    parts = [f"{_status_title(status)}: {status_counts[status]}" for status in priority_statuses if status_counts[status]]
    return f"{issue_count} open issues across {repo_count} repos\n" + " | ".join(parts)


def _issue_lines(issues: list[Issue], max_items: int, config: BotConfig) -> str:
    visible = issues[:max_items]
    lines = [_issue_line(issue, config) for issue in visible]
    hidden_count = len(issues) - len(visible)
    if hidden_count > 0:
        lines.append(f"- and {hidden_count} more")
    return "\n".join(lines)


def _issue_line(issue: Issue, config: BotConfig) -> str:
    priority = _priority_for_issue(issue, config).upper()
    assignees = ", ".join(issue.assignees) if issue.assignees else "unassigned"
    updated_at = int(issue.updated_at.timestamp())
    title = _truncate(issue.title.replace("\n", " "), 72)
    return f"- [{issue.repo}#{issue.number}]({issue.url}) {priority} {title} ({assignees}, <t:{updated_at}:R>)"


def _failure_lines(failures: tuple[IssueFetchFailure, ...]) -> str:
    return "\n".join(f"- {failure.repo}: {_public_error_message(failure.message)}" for failure in failures)


def _public_error_message(message: str) -> str:
    if "404" in message:
        return "not found or token lacks repository access"
    if "401" in message:
        return "GitHub token was rejected"
    if "403" in message:
        return "GitHub access denied or rate limited"
    return _truncate(message, 160)


def _repo_lines(
    repo_counts: Counter[str],
    statuses: dict[str, list[Issue]],
) -> str:
    status_by_repo: dict[str, Counter[str]] = defaultdict(Counter)
    for status, issues in statuses.items():
        for issue in issues:
            status_by_repo[issue.repo][status] += 1

    lines: list[str] = []
    for repo, count in sorted(repo_counts.items()):
        status_bits = ", ".join(
            f"{_status_title(status)} {total}"
            for status, total in status_by_repo[repo].most_common(3)
        )
        lines.append(f"- {repo}: {count} open ({status_bits})")
    return "\n".join(lines)


def _status_for_issue(issue: Issue, config: BotConfig) -> str:
    labels = [label.lower() for label in issue.labels]
    for status in config.status_order:
        if f"{config.status_label_prefix}{status}".lower() in labels:
            return status
    for label in labels:
        if label.startswith(config.status_label_prefix.lower()):
            return label.removeprefix(config.status_label_prefix.lower())
    return "triage"


def _priority_for_issue(issue: Issue, config: BotConfig) -> str:
    labels = [label.lower() for label in issue.labels]
    for priority in ("p0", "p1", "p2", "p3"):
        if f"{config.priority_label_prefix}{priority}".lower() in labels:
            return priority
    return "p?"


def _priority_rank(issue: Issue, config: BotConfig) -> int:
    priority = _priority_for_issue(issue, config)
    if priority == "p0":
        return 0
    if priority == "p1":
        return 1
    if priority == "p2":
        return 2
    if priority == "p3":
        return 3
    return 4


def _status_title(value: str) -> str:
    return value.replace("-", " ").replace("_", " ").title()


def _embed_total_chars(board: RenderedBoard) -> int:
    return (
        len(board.title)
        + len(board.description)
        + len(board.footer)
        + sum(len(field.name) + len(field.value) for field in board.fields)
    )


def _truncate(value: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(value) <= limit:
        return value
    if limit <= 3:
        return value[:limit]
    return value[: limit - 3].rstrip() + "..."
