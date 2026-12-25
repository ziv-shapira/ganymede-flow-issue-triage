"""What plain code can find out about an issue before a model sees it."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

RULES = ".ganymede/triage-rules.json"
BODY, EARLIER_BODY, TITLE, CANDIDATES = 8000, 2000, 300, 5      # as in pack/src/triage.gmd

DEFAULT_LABELS = {
    "bug": "Something in the project does not work as it should.",
    "documentation": "The documentation is missing, wrong or unclear.",
    "enhancement": "A request for a new feature or an improvement.",
    "question": "The reporter asks how to do something and does not report a problem.",
}
DEFAULT_QUESTIONS = [
    {"kinds": ["bug"], "ask": "Which version are you using?"},
    {"kinds": ["bug"], "ask": "What steps make it happen, and what did you expect instead?"},
]


def visible(text: str | None, limit: int) -> str:
    """The text as a person reading the issue sees it: without HTML comments or invisible characters, which are
    where instructions meant only for a model are hidden. GitHub hides everything after an unclosed comment too."""
    text = re.sub(r"<!--.*?(-->|\Z)", "", text or "", flags=re.S)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cn"))
    return text.strip()[:limit]


def default_rules(repo_labels: list[str]) -> dict:
    by_lower = {n.lower(): n for n in repo_labels}
    return {"labels": [{"name": by_lower[n], "when": w} for n, w in DEFAULT_LABELS.items() if n in by_lower],
            "questions": DEFAULT_QUESTIONS}


def load_rules(text: str | None, repo_labels: list[str]) -> dict:
    """The committed rules, without labels the repository no longer has: adding one to an issue would create it."""
    if text is None:
        return default_rules(repo_labels)
    try:
        rules = json.loads(text)
        labels = [{"name": str(r["name"]), "when": str(r["when"])} for r in rules["labels"]]
        questions = [{"kinds": list(q["kinds"]), "ask": str(q["ask"])} for q in rules["questions"]]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"{RULES} is not usable ({type(e).__name__}: {e}); `gmd-triage init` writes a fresh one") from None
    return {"labels": [r for r in labels if r["name"] in repo_labels], "questions": questions}


def over_limit(issue: dict, recent: list[dict], per_day: int, per_author: int) -> str | None:
    """Why this issue should be left alone, or None. Counts the issues opened in the 24 hours before it."""
    def when(i):
        return datetime.fromisoformat(i["created_at"].replace("Z", "+00:00"))

    start = when(issue) - timedelta(hours=24)
    before = [i for i in recent if i["number"] < issue["number"] and when(i) > start]
    # GitHub gives the newest 100. If even the oldest of them is inside the window, there may be more than we can
    # count, so stop rather than guess low.
    if len(recent) >= 100 and min(map(when, recent)) > start:
        return "more than 100 issues and pull requests were opened in 24 hours"
    issues = [i for i in before if "pull_request" not in i]
    if len(issues) >= per_day:
        return f"{len(issues)} issues were already opened in the last 24 hours (daily-limit is {per_day})"
    author = (issue.get("user") or {}).get("login")
    same = sum((i.get("user") or {}).get("login") == author for i in issues)
    if same >= per_author:
        return f"its author already opened {same} issues in the last 24 hours (author-limit is {per_author})"
    return None


def _words(issue: dict) -> Counter:
    title, body = visible(issue.get("title"), TITLE), visible(issue.get("body"), EARLIER_BODY)
    return Counter(re.findall(r"[^\W_]{3,}", f"{title} {title} {body}".lower()))


def similar(issue: dict, recent: list[dict]) -> list[dict]:
    """The earlier issues sharing the most uncommon words with this one, best first."""
    pool = [i for i in recent if i["number"] < issue["number"] and "pull_request" not in i
            and i.get("state_reason") not in ("not_planned", "duplicate")]
    words = {i["number"]: _words(i) for i in pool}
    seen_in = Counter(w for ws in words.values() for w in ws)
    mine = _words(issue)

    def score(i):
        shared = mine.keys() & words[i["number"]].keys()
        if len(shared) < 2:
            return 0.0
        return sum(math.log(1 + len(pool) / seen_in[w]) for w in shared) / math.sqrt(1 + len(words[i["number"]]))

    best = sorted(((score(i), i["number"], i) for i in pool), key=lambda t: t[:2], reverse=True)
    return [{"number": n, "title": visible(i["title"], TITLE), "body": visible(i.get("body"), EARLIER_BODY)}
            for s, n, i in best[:CANDIDATES] if s > 0]


def absent_files(text: str, paths: list[str]) -> int:
    """How many files the issue names, in a folder this repository has, that are not on the default branch."""
    known, folders = set(paths), {p.split("/")[0] for p in paths if "/" in p}
    text = re.sub(r"\w+://\S+", " ", text)
    named = set(re.findall(r"(?<![\w/\\.:~-])[\w.-]+(?:/[\w.-]+)*/[\w-][\w.-]*\.[A-Za-z]\w{0,7}\b", text))
    return sum(n.split("/")[0] in folders and n not in known for n in named)
