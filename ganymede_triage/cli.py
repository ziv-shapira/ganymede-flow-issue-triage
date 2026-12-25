"""Labels new GitHub issues, spots likely duplicates and asks for missing details.

  gmd-triage try https://github.com/owner/name/issues/12
      Show what it would do with an issue. Changes nothing.

  gmd-triage init owner/name
      Write a rules file from your labels and contributor guide, for you to check and commit. Optional.

Both need a model key in ANTHROPIC_API_KEY. To run it on every new issue, use the GitHub Action:
https://github.com/ziv-shapira/ganymede-flow-issue-triage
"""

# The Action runs three more commands, each with only what it needs:
#   prepare   reads GitHub                       (GitHub token, no model key)
#   decide    asks the model                     (model key, no GitHub token)
#   post      adds the labels and the comment    (GitHub token, no model key)
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import facts, reply, settings
from .github import GitHub, GitHubError

PACK = Path(__file__).resolve().parent / "pack"
NO_KEY = ("no model key. Set ANTHROPIC_API_KEY to your Anthropic API key and run this again. In the GitHub Action, "
          "add it as a repository secret and pass it as `model-key`. For another provider, see examples/triage.toml.")
GUIDANCE = ("CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")


def _repo(text: str) -> str:
    """owner/name, from that or from any address inside the repository on GitHub."""
    m = re.fullmatch(r"(?:https?://[^/\s]+/)?([\w.-]+/[\w.-]+?)(?:\.git)?(?:/.*)?", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"expected owner/name or its GitHub address, not {text!r}")
    return m.group(1)


def _issue(text: str) -> tuple[str, int]:
    m = re.fullmatch(r"https?://[^/\s]+/([\w.-]+/[\w.-]+)/issues/(\d+)(?:[?#].*)?", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(
            f"expected an issue's address, like https://github.com/owner/name/issues/12, not {text!r}")
    return m.group(1), int(m.group(2))


def _github(args) -> GitHub:
    return GitHub(args.repo, os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))


def _run(flow: str, toml: str | None, args, **values) -> dict:
    import ganymede_flow

    key, name = os.environ.get("TRIAGE_MODEL_KEY"), os.environ.get("TRIAGE_MODEL_KEY_ENV") or "ANTHROPIC_API_KEY"
    if key:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*_(KEY|TOKEN)", name):
            raise ValueError(f"model-key-env must look like OPENROUTER_API_KEY, not {name!r}")
        os.environ[name] = key
    with settings.project(PACK, toml) as folder:
        with ganymede_flow.load(folder, journal=":memory:", mock=args.mock, model=args.model or None) as app:
            return app.run(flow, **values).value()


def _prepare(args) -> dict:
    gh = _github(args)
    issue = gh.issue(args.issue)
    if "pull_request" in issue:
        return {"skip": "it is a pull request"}
    recent = gh.recent()
    why = args.daily_limit and facts.over_limit(issue, recent, args.daily_limit, args.author_limit)
    if why:
        return {"skip": why}
    title, body = facts.visible(issue["title"], facts.TITLE), facts.visible(issue.get("body"), facts.BODY)
    return {"number": issue["number"], "issue": {"title": title, "body": body},
            "earlier": facts.similar(issue, recent),
            "rules": facts.load_rules(gh.file(facts.RULES), [x["name"] for x in gh.labels()]),
            "absent_files": facts.absent_files(f"{title}\n{body}", gh.paths()),
            "settings": gh.file(settings.FILE)}


def _decide(got: dict, args) -> dict:
    return _run("triage", got["settings"], args, issue=got["issue"], earlier=got["earlier"], rules=got["rules"])


def _read(work: Path, name: str) -> dict:
    return json.loads((work / name).read_text(encoding="utf-8"))


def _write(work: Path, name: str, value: dict) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _append(variable: str, text: str) -> None:
    if os.environ.get(variable):
        with open(os.environ[variable], "a", encoding="utf-8") as f:
            f.write(text)


def cmd_prepare(args) -> None:
    got = _prepare(args)
    _write(args.work, "facts.json", got)
    _append("GITHUB_OUTPUT", f"proceed={'false' if 'skip' in got else 'true'}\n")
    if "skip" in got:
        print(f"Skipped: {got['skip']}.")
        _append("GITHUB_STEP_SUMMARY", f"Skipped: {got['skip']}.\n")


def cmd_decide(args) -> None:
    _write(args.work, "decision.json", _decide(_read(args.work, "facts.json"), args))


def cmd_post(args) -> None:
    got, decision = _read(args.work, "facts.json"), _read(args.work, "decision.json")
    text = reply.comment(got, decision, credit=args.credit != "false")
    shown = reply.summary(got, decision, text)
    print(shown)
    _append("GITHUB_STEP_SUMMARY", shown)
    if args.dry_run == "true":
        print("Dry run: nothing was changed.")
        return
    gh = _github(args)
    names = reply.labels(got, decision)
    if names:
        gh.add_labels(got["number"], names)
    if text and not any(reply.MARKER in (c.get("body") or "") and (c.get("user") or {}).get("type") == "Bot"
                        for c in gh.comments(got["number"])):
        gh.comment(got["number"], text)


def cmd_try(args) -> None:
    args.repo, args.issue = args.address
    args.daily_limit = None             # looking at one issue by hand is not limited
    got = _prepare(args)
    if "skip" in got:
        print(f"Would skip it: {got['skip']}.")
        return
    if args.settings:
        got["settings"] = Path(args.settings).read_text(encoding="utf-8-sig")
    decision = _decide(got, args)
    print(reply.summary(got, decision, reply.comment(got, decision)))
    print("Nothing was changed.")


def cmd_init(args) -> None:
    out = Path(args.out)
    if out.exists() and not args.force:
        raise ValueError(f"{out} exists: pass --force to write it again")
    gh = _github(args)
    found = gh.labels()
    names = [x["name"] for x in found]
    sources = [g for g in GUIDANCE if g in (paths := gh.paths())][:1]
    sources += [p for p in paths if p.startswith(".github/ISSUE_TEMPLATE/") and p.endswith((".md", ".yml", ".yaml"))]
    guidance = "\n\n".join(f"## {p}\n\n{gh.file(p)}" for p in sources[:8])[:40000]
    toml = Path(args.settings).read_text(encoding="utf-8-sig") if args.settings else gh.file(settings.FILE)
    rules = _run("setup", toml, args, guidance=guidance,
                 labels=[f"{x['name']}: {x.get('description') or ''}"[:200] for x in found][:40])
    rules["labels"] = [r for r in rules["labels"] if r["name"] in names]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out}: {len(rules['labels'])} labels, {len(rules['questions'])} questions, from "
          f"{', '.join(sources[:8]) or 'the labels alone'}.")
    print("Read it and fix what the model got wrong. Its questions are posted word for word. Then commit it.")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="gmd-triage", description=__doc__, usage="gmd-triage {try,init} ...",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", metavar="")

    def command(name, fn, *, repo=False, issue=False, model=False, work=False):
        s = sub.add_parser(name, prog=f"gmd-triage {name}")
        s.set_defaults(fn=fn)
        if repo:
            s.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name")
        if issue:
            s.add_argument("--issue", type=int, required=True, help="the issue's number")
            s.add_argument("--daily-limit", type=int, default=50, help="issues triaged in any 24 hours")
            s.add_argument("--author-limit", type=int, default=5, help="issues by one person in any 24 hours")
        if model:
            s.add_argument("--model", help="a model id instead of the default")
            s.add_argument("--mock", help="scripted model answers (JSON), to try it without a model")
        if work:
            s.add_argument("--work", type=Path, required=True, help="the folder the three steps share")
        return s

    command("prepare", cmd_prepare, repo=True, issue=True, work=True)
    command("decide", cmd_decide, model=True, work=True)
    s = command("post", cmd_post, repo=True, work=True)
    s.add_argument("--dry-run", default="false", choices=("true", "false"))
    s.add_argument("--credit", default="true", choices=("true", "false"))
    s = command("try", cmd_try, model=True)
    s.add_argument("address", type=_issue, metavar="ISSUE", help="like https://github.com/owner/name/issues/12")
    s.add_argument("--settings", help="a model settings file to use instead of the repository's")
    s = command("init", cmd_init, model=True)
    s.add_argument("repo", type=_repo, metavar="REPOSITORY", help="owner/name, or its address")
    s.add_argument("--settings", help="a model settings file to use instead of the repository's")
    s.add_argument("--out", default=facts.RULES, help=f"where to write the rules (default: {facts.RULES})")
    s.add_argument("--force", action="store_true", help="replace existing rules")

    args = p.parse_args(argv)
    if not args.cmd:
        p.print_help()
        return 0
    try:
        args.fn(args)
        return 0
    except (GitHubError, settings.SettingsError, ValueError, OSError) as e:
        print(f"gmd-triage: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        if type(e).__name__ not in ("RunFailed", "GanymedeUsageError"):
            raise
        # One line, because an error can quote the model, and a line of its own could be a command to GitHub Actions.
        why = NO_KEY if "no model access" in str(e) else f"the model step did not finish: {' '.join(str(e).split())}"
        print(f"gmd-triage: {why}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
