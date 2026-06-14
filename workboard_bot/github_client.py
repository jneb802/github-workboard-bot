from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

import aiohttp

from .models import Issue, IssueFetchFailure, IssueFetchResult, TrackedRepo


class GitHubAPIError(RuntimeError):
    pass


class GitHubIssueClient:
    def __init__(self, token: str, api_version: str) -> None:
        self._token = token
        self._api_version = api_version
        self._session: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def fetch_open_issues(
        self,
        repos: tuple[TrackedRepo, ...],
        include_pull_requests: bool,
    ) -> tuple[Issue, ...]:
        result = await self.fetch_open_issue_result(repos, include_pull_requests)
        if result.failures:
            failure_list = ", ".join(f"{failure.repo}: {failure.message}" for failure in result.failures)
            raise GitHubAPIError(failure_list)
        return result.issues

    async def fetch_open_issue_result(
        self,
        repos: tuple[TrackedRepo, ...],
        include_pull_requests: bool,
    ) -> IssueFetchResult:
        issues: list[Issue] = []
        failures: list[IssueFetchFailure] = []
        for repo in repos:
            try:
                issues.extend(await self._fetch_repo_open_issues(repo, include_pull_requests))
            except GitHubAPIError as exc:
                failures.append(IssueFetchFailure(repo=repo.full_name, message=str(exc)))
        return IssueFetchResult(
            issues=tuple(sorted(issues, key=lambda issue: issue.updated_at, reverse=True)),
            failures=tuple(failures),
        )

    async def _fetch_repo_open_issues(
        self,
        repo: TrackedRepo,
        include_pull_requests: bool,
    ) -> list[Issue]:
        page = 1
        issues: list[Issue] = []
        while True:
            data = await self._request_json(
                f"https://api.github.com/repos/{repo.full_name}/issues",
                params={"state": "open", "per_page": "100", "page": str(page)},
            )
            if not isinstance(data, list):
                raise GitHubAPIError(f"Unexpected GitHub response for {repo.full_name}.")
            for item in data:
                is_pull_request = "pull_request" in item
                if is_pull_request and not include_pull_requests:
                    continue
                issues.append(_issue_from_json(repo.short_name, item, is_pull_request))
            if len(data) < 100:
                return issues
            page += 1

    async def _request_json(self, url: str, params: dict[str, str]) -> Any:
        session = self._get_session()
        async with session.get(url, params=params) as response:
            if response.status >= 400:
                message = await _error_message(response)
                raise GitHubAPIError(message)
            return await response.json()

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            headers = {
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "X-GitHub-Api-Version": self._api_version,
                "User-Agent": "github-workboard-bot",
            }
            self._session = aiohttp.ClientSession(headers=headers)
        return self._session


def _issue_from_json(repo: str, item: dict[str, Any], is_pull_request: bool) -> Issue:
    labels = tuple(label["name"] for label in item.get("labels", []) if "name" in label)
    assignees = tuple(user["login"] for user in item.get("assignees", []) if "login" in user)
    return Issue(
        repo=repo,
        number=int(item["number"]),
        title=str(item["title"]),
        url=str(item["html_url"]),
        labels=labels,
        assignees=assignees,
        created_at=_parse_github_datetime(str(item["created_at"])),
        updated_at=_parse_github_datetime(str(item["updated_at"])),
        is_pull_request=is_pull_request,
    )


def _parse_github_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _error_message(response: aiohttp.ClientResponse) -> str:
    reset = response.headers.get("x-ratelimit-reset")
    if response.status == 403 and response.headers.get("x-ratelimit-remaining") == "0" and reset:
        reset_at = _format_http_timestamp(reset)
        return f"GitHub rate limit exceeded. It resets at {reset_at}."
    try:
        payload = await response.json()
    except Exception:
        text = await response.text()
        return f"GitHub API error {response.status}: {text}"
    message = payload.get("message", "Unknown error") if isinstance(payload, dict) else "Unknown error"
    return f"GitHub API error {response.status}: {message}"


def _format_http_timestamp(value: str) -> str:
    if value.isdigit():
        return datetime.fromtimestamp(int(value)).isoformat()
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError):
        return value
