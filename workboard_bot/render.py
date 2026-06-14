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
        RenderedField(
            "Summary",
            _summary_value(
                issue_count=len(issues),
                tracked_repo_count=len(config.repos),
                active_repo_count=len(repo_counts),
                status_counts=status_counts,
                failure_count=len(failures),
            ),
            inline=False,
        )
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

    if config.repos:
        fields.append(RenderedField("Repos", _repo_lines(repo_counts, statuses, config, failures), inline=False))

    board = RenderedBoard(
        title=_truncate(config.title, EMBED_TITLE_LIMIT),
        description=(
            f"{len(issues)} open issues across {len(repo_counts)} repos with open issues\n"
            f"{len(config.repos)} tracked repos\n"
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


def _summary_value(
    issue_count: int,
    tracked_repo_count: int,
    active_repo_count: int,
    status_counts: Counter[str],
    failure_count: int,
) -> str:
    if issue_count == 0:
        return f"No open issues found across {tracked_repo_count} tracked repos."
    priority_statuses = ("doing", "blocked", "review", "next", "triage")
    parts = [f"{_status_title(status)}: {status_counts[status]}" for status in priority_statuses if status_counts[status]]
    repo_text = f"{issue_count} open issues across {active_repo_count} repos with open issues"
    tracked_text = f"{tracked_repo_count} tracked repos"
    if failure_count:
        tracked_text += f" | {failure_count} unavailable"
    status_text = " | ".join(parts)
    if not status_text:
        return f"{repo_text}\n{tracked_text}"
    return f"{repo_text}\n{tracked_text}\n{status_text}"


def _issue_lines(issues: list[Issue], max_items: int, config: BotConfig) -> str:
    lines: list[str] = []
    hidden_count = 0
    for index, issue in enumerate(issues):
        if index >= max_items:
            hidden_count = len(issues) - index
            break
        line = _issue_line(issue, config)
        remaining_after_line = len(issues) - index - 1
        more_line = _more_line(remaining_after_line) if remaining_after_line > 0 else ""
        candidate = "\n".join(lines + [line] + ([more_line] if more_line else []))
        if len(candidate) > EMBED_FIELD_VALUE_LIMIT:
            hidden_count = len(issues) - index
            break
        lines.append(line)

    if hidden_count > 0:
        lines = _append_more_line(lines, hidden_count)
    return "\n".join(lines)


def _issue_line(issue: Issue, config: BotConfig) -> str:
    priority = _priority_for_issue(issue, config).upper()
    assignees = ", ".join(issue.assignees) if issue.assignees else "unassigned"
    updated_at = int(issue.updated_at.timestamp())
    title = _truncate(issue.title.replace("\n", " "), 58)
    return f"- [{issue.repo}#{issue.number}]({issue.url}) {priority} {title} ({assignees}, <t:{updated_at}:R>)"


def _append_more_line(lines: list[str], hidden_count: int) -> list[str]:
    result = list(lines)
    while result:
        candidate = "\n".join(result + [_more_line(hidden_count)])
        if len(candidate) <= EMBED_FIELD_VALUE_LIMIT:
            return result + [_more_line(hidden_count)]
        result.pop()
        hidden_count += 1
    return [_more_line(hidden_count)]


def _more_line(hidden_count: int) -> str:
    return f"- and {hidden_count} more"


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
    config: BotConfig,
    failures: tuple[IssueFetchFailure, ...],
) -> str:
    status_by_repo: dict[str, Counter[str]] = defaultdict(Counter)
    for status, issues in statuses.items():
        for issue in issues:
            status_by_repo[issue.repo][status] += 1

    failed_repos = {failure.repo for failure in failures}
    lines: list[str] = []
    for tracked_repo in sorted(config.repos, key=lambda repo: repo.full_name.lower()):
        repo = tracked_repo.short_name
        if tracked_repo.full_name in failed_repos:
            lines.append(f"- {repo}: unavailable")
            continue
        count = repo_counts.get(repo, 0)
        if count == 0:
            lines.append(f"- {repo}: 0 open")
            continue
        status_bits = ", ".join(
            f"{_status_title(status)} {total}"
            for status, total in status_by_repo[repo].most_common(3)
        )
        lines.append(f"- {repo}: {count} open ({status_bits})")
    return _fit_lines(lines, EMBED_FIELD_VALUE_LIMIT)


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


def _fit_lines(lines: list[str], limit: int) -> str:
    fitted: list[str] = []
    for index, line in enumerate(lines):
        hidden_count = len(lines) - index
        candidate = "\n".join(fitted + [line])
        if len(candidate) <= limit:
            fitted.append(line)
            continue
        more_line = _more_line(hidden_count)
        while fitted and len("\n".join(fitted + [more_line])) > limit:
            fitted.pop()
            hidden_count += 1
            more_line = _more_line(hidden_count)
        if not fitted:
            return more_line
        return "\n".join(fitted + [more_line])
    return "\n".join(fitted)
