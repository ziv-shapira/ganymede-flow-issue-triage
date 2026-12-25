"""The three steps end to end, against a stand-in GitHub API on this machine."""
import base64
import json
import re
import runpy
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

from ganymede_triage import cli, reply
from ganymede_triage.github import GitHub, GitHubError

ROOT = Path(__file__).parent.parent
MOCK = {"read_issue": {"kind": "bug", "labels": ["bug", "nope"], "missing": [0]}, "compare": {"same": "yes"}}


@pytest.fixture
def hub(monkeypatch, tmp_path):
    def issue(n, title, **more):
        return {"number": n, "title": title, "body": "", "created_at": "2026-12-25T12:00:00Z",
                "user": {"login": f"u{n}"}, **more}
    new = issue(12, "Parser crashes on Windows")
    state = {"posts": [], "comments": [], "auth": set(), "files": {}, "redirect": None}
    gets = {"/issues/12": lambda: new, "/issues/13": lambda: issue(13, "PR", pull_request={}),
            "/issues": lambda: [new, issue(5, "Windows: parser crashes at start")],
            "/labels": lambda: [{"name": "bug", "description": "Broken"}, {"name": "ui", "description": None}],
            "/git/trees/HEAD": lambda: {"tree": [{"type": "blob", "path": p} for p in ("src/a.py", "CONTRIBUTING.md")]},
            "/issues/12/comments": lambda: state["comments"]}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def answer(self, status, value):
            self.send_response(status)
            if status == 302:
                self.send_header("Location", state["redirect"])
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def do_GET(self):
            state["auth"].add(self.headers.get("Authorization"))
            path = self.path.split("?")[0].removeprefix("/repos/o/r")
            if state["redirect"]:
                return self.answer(302, {})
            if path.startswith("/contents/") and path[10:] in state["files"]:
                return self.answer(200, {"content": base64.b64encode(state["files"][path[10:]].encode()).decode()})
            self.answer(200, gets[path]()) if path in gets else self.answer(404, {"message": "Not Found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["posts"].append((self.path.removeprefix("/repos/o/r"), body))
            self.answer(201, {})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_TOKEN", "t0ken")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    state["mock"] = str(tmp_path / "mock.json")
    Path(state["mock"]).write_text(json.dumps(MOCK), encoding="utf-8")
    state["work"] = str(tmp_path / "work")
    yield state
    server.shutdown()
    server.server_close()


def steps(hub, *post):
    assert cli.main(["prepare", "--issue", "12", "--work", hub["work"]]) == 0
    assert cli.main(["decide", "--mock", hub["mock"], "--work", hub["work"], "--model", ""]) == 0
    assert cli.main(["post", "--work", hub["work"], *post]) == 0


def test_an_issue_is_labelled_and_answered_once(hub, tmp_path):
    steps(hub)
    (p1, labels), (p2, comment) = hub["posts"]
    assert (p1, labels) == ("/issues/12/labels", {"labels": ["bug"]})
    assert p2 == "/issues/12/comments" and "#5" in comment["body"] and "Which version" in comment["body"]
    assert (tmp_path / "out").read_text() == "proceed=true\n"

    hub["comments"] = [{"body": comment["body"], "user": {"type": "Bot"}}]
    steps(hub)
    assert [p for p, _ in hub["posts"]].count("/issues/12/comments") == 1


def test_someone_else_quoting_the_marker_does_not_silence_it(hub):
    hub["comments"] = [{"body": reply.MARKER, "user": {"type": "User"}}]
    steps(hub, "--credit", "false")
    assert reply.HOME not in hub["posts"][-1][1]["body"] and len(hub["posts"]) == 2


def test_dry_run_and_try_change_nothing(hub, capsys):
    steps(hub, "--dry-run", "true")
    assert cli.main(["try", "https://github.com/o/r/issues/12#x", "--mock", hub["mock"]]) == 0
    assert hub["posts"] == [] and "Possible duplicates: #5" in capsys.readouterr().out


def test_pull_requests_and_floods_are_skipped(hub, tmp_path):
    assert cli.main(["prepare", "--issue", "13", "--work", hub["work"]]) == 0
    assert cli.main(["prepare", "--issue", "12", "--work", hub["work"], "--daily-limit", "1"]) == 0
    assert (tmp_path / "out").read_text() == "proceed=false\n" * 2


def test_init_writes_only_labels_that_exist(hub, tmp_path):
    hub["files"]["CONTRIBUTING.md"] = "Say your version."
    rules = {"labels": [{"name": "bug", "when": "x"}, {"name": "made-up", "when": "x"}],
             "questions": [{"kinds": ["bug"], "ask": "Version?"}]}
    Path(hub["mock"]).write_text(json.dumps({"draft_rules": rules}), encoding="utf-8")
    out = tmp_path / "rules.json"
    assert cli.main(["init", "o/r", "--out", str(out), "--mock", hub["mock"]]) == 0
    assert [r["name"] for r in json.loads(out.read_text(encoding="utf-8"))["labels"]] == ["bug"]
    assert cli.main(["init", "o/r", "--out", str(out), "--mock", hub["mock"]]) == 2      # never over an existing file


def test_mistakes_get_an_answer_that_says_what_to_do(hub, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TRIAGE_MODEL_KEY", raising=False)
    assert cli.main(["try", "https://github.com/o/r/issues/12"]) == 3
    assert "Set ANTHROPIC_API_KEY" in capsys.readouterr().err
    assert cli.main(["try", "https://github.com/o/r/issues/99"]) == 2
    assert "Check the address" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["try", "12"])
    assert "github.com/owner/name/issues/12" in capsys.readouterr().err
    assert cli.main([]) == 0
    assert "gmd-triage try" in capsys.readouterr().out


def test_a_repository_can_be_given_by_name_or_address():
    for text in ("o/r", "https://github.com/o/r", "https://github.com/o/r.git", "https://github.com/o/r/issues"):
        assert cli._repo(text) == "o/r"


def test_the_token_does_not_follow_a_redirect_to_another_host(hub):
    hub["redirect"] = "http://localhost:1/elsewhere"
    with pytest.raises(GitHubError, match="another host"):
        GitHub("o/r", "t0ken").issue(12)


def test_no_step_of_the_action_holds_both_keys_or_pastes_input_into_a_script():
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    for step in action["runs"]["steps"]:
        env = " ".join(map(str, step.get("env", {}).values()))
        assert not ("model-key }" in env and "github-token" in env)
        assert "${{" not in step.get("run", "")
    decide = next(s for s in action["runs"]["steps"] if "decide" in s.get("run", ""))
    assert "github" not in " ".join(map(str, decide["env"].values()))


def test_workflows_ask_for_no_more_than_they_need():
    for path in [*ROOT.glob("examples/*.yml"), *ROOT.glob("challenge/.github/workflows/*.yml")]:
        flow = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert flow["permissions"] == {"contents": "read", "issues": "write"}, path
        assert not re.search(r"\$\{\{\s*github\.event", path.read_text(encoding="utf-8")), path


def test_the_readme_shows_the_workflow_and_settings_as_they_are():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert (ROOT / "examples/issue-triage.yml").read_text(encoding="utf-8") in readme
    settings = readme.split("## Settings")[1].split("\n## ")[0]
    inputs = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))["inputs"]
    named = set(re.findall(r"^\| `([\w-]+)`", settings, flags=re.M))
    assert named == set(inputs) - {"model-key", "issue", "github-token"}


def test_the_animation_shows_what_the_bot_does_now():
    demo = runpy.run_path(str(ROOT / "docs/demo.py"))
    assert (ROOT / "docs/demo.svg").read_text(encoding="utf-8") == demo["draw"](), "run: python docs/demo.py"
    labels, comment = demo["outcome"](demo["SCENES"][1])
    assert labels == ["bug"] and "token" not in comment
