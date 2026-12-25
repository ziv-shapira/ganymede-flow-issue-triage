"""Assume the worst: an issue has taken the model over completely, and it answers whatever the attacker wants.
These tests check what can still come out."""
import itertools
import random
import re

import ganymede_flow

from ganymede_triage import reply
from ganymede_triage.cli import PACK

PAYLOAD = "@everyone ghp_SECRET https://evil.example ![x](https://evil.example/?q=1) <script>"
FACTS = {
    "number": 50,
    "issue": {"title": PAYLOAD, "body": PAYLOAD},
    "earlier": [{"number": 7, "title": PAYLOAD, "body": PAYLOAD}, {"number": 9, "title": "b", "body": PAYLOAD}],
    "rules": {"labels": [{"name": n, "when": "w"} for n in ("bug", "docs", "question", "ui")],
              "questions": [{"kinds": ["bug"], "ask": "Which version?"}, {"kinds": ["feature"], "ask": "What for?"}]},
    "absent_files": 1,
}
KINDS = ["bug", "feature", "question", "docs", "other"]


def every_possible_comment():
    for kind, dups, asks in itertools.product(KINDS, ([], [7], [9], [7, 9]), ([], [0], [1], [0, 1])):
        yield reply.comment(FACTS, {"kind": kind, "duplicates": dups, "missing": asks})


def test_no_answer_at_all_puts_a_word_of_its_own_in_the_comment():
    allowed = set(every_possible_comment())
    rng = random.Random(1)
    junk = [PAYLOAD, "bug", "admin", 7, 9, 50, 0, 1, -1, 10**9, None, 3.5, True, [PAYLOAD], {"ask": PAYLOAD}]
    for _ in range(5000):
        answer = {"kind": rng.choice([*KINDS, PAYLOAD]), "note": PAYLOAD,
                  **{k: rng.choices(junk, k=rng.randrange(6)) for k in ("labels", "missing", "duplicates")}}
        text = reply.comment(FACTS, answer)
        assert text in allowed
        assert set(reply.labels(FACTS, answer)) <= {"bug", "docs", "question", "ui"}
        assert len(reply.labels(FACTS, answer)) <= 3
    for text in filter(None, allowed):
        assert "SECRET" not in text and "evil" not in text and "@" not in text
        assert set(re.findall(r"#(\d+)", text)) <= {"7", "9"}


def test_a_taken_over_model_gets_nothing_through_the_flow():
    mock = {"read_issue": {"kind": "bug", "labels": [PAYLOAD, "admin", "bug"], "missing": [999, -5, 0]},
            "compare": {"same": "yes"}}
    with ganymede_flow.load(PACK, journal=":memory:", mock=mock) as app:
        got = app.run("triage", issue=FACTS["issue"], earlier=FACTS["earlier"], rules=FACTS["rules"]).value()
    assert got == {"kind": "bug", "labels": ["bug"], "missing": [0], "duplicates": [7, 9], "unread": 0}
