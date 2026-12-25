"""Adds a label to an issue. Needs GITHUB_TOKEN, which ganymede.toml must name under [host] env."""
import json
import os
import urllib.request


def run(repo: str, number: int, label: str) -> None:
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues/{number}/labels",
        data=json.dumps({"labels": [label]}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}, method="POST")
    urllib.request.urlopen(request, timeout=20).close()
