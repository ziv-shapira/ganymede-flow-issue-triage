"""The title and text of one issue."""
import json
import urllib.request


def run(repo: str, number: int) -> str:
    url = f"https://api.github.com/repos/{repo}/issues/{number}"
    with urllib.request.urlopen(url, timeout=20) as answer:
        issue = json.load(answer)
    return f"{issue['title']}\n\n{issue['body'] or ''}"
