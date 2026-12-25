"""The few GitHub API calls triage makes. Only `prepare` and `post` use this; the step that calls a model does not."""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request


class GitHubError(Exception):
    """GitHub refused a call; the message says which and why."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class _SameHost(urllib.request.HTTPRedirectHandler):
    """urllib resends the token wherever a redirect points, so follow only those that stay on the same host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            raise GitHubError(f"GitHub redirected to another host ({new.netloc})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class GitHub:
    def __init__(self, repo: str, token: str | None = None, api: str | None = None):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
            raise GitHubError(f"not a repository name: {repo!r} (expected owner/name)")
        self.repo = repo
        self.token = token
        self.api = (api or os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
        self._open = urllib.request.build_opener(_SameHost).open

    def _call(self, method: str, path: str, body: dict | None = None):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ganymede-flow-issue-triage",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"{self.api}/repos/{self.repo}{path}", data=data, headers=headers, method=method)
        try:
            with self._open(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read().decode("utf-8")).get("message", "")
            except (ValueError, AttributeError):
                why = ""
            hint = {401: " Check GITHUB_TOKEN.",
                    403: " Without a token GitHub allows 60 requests an hour: set GITHUB_TOKEN for more."
                    if not self.token else " The token needs contents: read and issues: write.",
                    404: f" Check the address. If {self.repo} is private, set GITHUB_TOKEN to a token that can read it."}
            raise GitHubError(f"GitHub answered {e.code} {why} to {method} {self.repo}{path.split('?')[0]}."
                              + hint.get(e.code, ""), e.code) from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise GitHubError(f"{method} {path}: {e}") from None

    def issue(self, number: int) -> dict:
        return self._call("GET", f"/issues/{int(number)}")

    def recent(self) -> list[dict]:
        """The 100 newest issues and pull requests, newest first (GitHub lists them together)."""
        return self._call("GET", "/issues?state=all&sort=created&direction=desc&per_page=100")

    def labels(self) -> list[dict]:
        return self._call("GET", "/labels?per_page=100")

    def paths(self) -> list[str]:
        """Every file on the default branch."""
        return [t["path"] for t in self._call("GET", "/git/trees/HEAD?recursive=1")["tree"] if t["type"] == "blob"]

    def file(self, path: str) -> str | None:
        """A file on the default branch, or None if there is none."""
        try:
            got = self._call("GET", f"/contents/{urllib.parse.quote(path)}")
        except GitHubError as e:
            if e.status == 404:
                return None
            raise
        return base64.b64decode(got["content"]).decode("utf-8-sig")

    def comments(self, number: int) -> list[dict]:
        return self._call("GET", f"/issues/{int(number)}/comments?per_page=100")

    def add_labels(self, number: int, labels: list[str]) -> None:
        self._call("POST", f"/issues/{int(number)}/labels", {"labels": labels})

    def comment(self, number: int, body: str) -> None:
        self._call("POST", f"/issues/{int(number)}/comments", {"body": body})
