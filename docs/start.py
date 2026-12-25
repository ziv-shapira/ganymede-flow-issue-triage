"""Record docs/start.svg: from an empty folder to a triage workflow, with Claude Code and the ganymede-flow plugin.

    python docs/start.py ../ganymede-flow        # a checkout of ganymede-flow, whose recorder this uses

The conversation is written to follow the plugin's guided skill. Every `gmd` line is real output, run on the files in
docs/start/, and the issue is read from GitHub, so it needs a network. No model is called.
"""
from __future__ import annotations

import json
import runpy
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "start"
PLAN = {"summary": "Read an issue, choose a label, and add it once a person approves.",
        "items": [{"kind": "agent", "name": "choose", "summary": "Picks one label from a fixed list."},
                  {"kind": "flow", "name": "pick_label", "summary": "Chooses a label; touches nothing outside."},
                  {"kind": "flow", "name": "triage", "summary": "Reads, chooses, waits for approval, then labels."},
                  {"kind": "test", "name": "3 tests", "summary": "A bug; approved; turned down."}]}
MOCK = {"choose": [{"label": "enhancement"}]}
LABEL = ["  Can reach       api.github.com, and nothing else",
         "  Asks you        before adding a label"]


def main(checkout: str) -> None:
    rec = runpy.run_path(str(Path(checkout).resolve() / "docs/demo/record.py"), run_name="recorder")
    Chat, Files, pick = rec["Chat"], rec["Files"], rec["pick"]
    draft = {"source": (SOURCE / "main.gmd").read_text(encoding="utf-8"), "mock_json": json.dumps(MOCK)}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "start"
        rec["shutil"].copytree(SOURCE, folder)
        (folder / "script.json").write_text(json.dumps({"plan_project": [PLAN], "write_draft": [draft]}), encoding="utf-8")
        project = "issue-triage"
        scenes = [
            Chat("claude", ["Claude Code, in an empty folder"], 1.2, "$ "),
            Chat("/plugin install ganymede-flow --marketplace ziv-shapira/ganymede-flow",
                 ["ganymede-flow installed, with /ganymede-flow:new-project and /ganymede-flow:change"], 1.4),
            Chat("/ganymede-flow:new-project",
                 ["This needs ganymede-flow-cli, which isn't installed. Install it with pip?"], 1.4),
            Chat("Yes", ["Installed. What should your project do?"], 1.2),
            Chat("Label new issues in my GitHub repo. Strangers write them, so don't trust what they say.",
                 ["Which issue can I try reading? And should I ask you before adding a label?"], 1.8),
            Chat("Issue 42 in ziv-shapira/ganymede-flow. Yes, ask me first.",
                 ["issue-triage: reads an issue, picks one label from a fixed list and adds it",
                  "  Costs at most   $0.10 a run (the limit; the real worst case comes once it is written)",
                  *LABEL, "", "Build this?"], 5.0),
            Chat("Yes", ["Writing it. gmd checks the draft and runs its tests before it saves anything:"], 0.8),
            ("gmd generate issue-triage.toml --mock script.json --yes --max-attempts 0",
             ["generate", "issue-triage.toml", "--mock", "script.json", "--yes", "--max-attempts", "0"], None, 2.4, ".",
             "generated"),
            Files({"tools/github_issue.py": f"{project}/tools/github_issue.py",
                   "tools/github_add_label.py": f"{project}/tools/github_add_label.py",
                   "try_tool.gmd": f"{project}/src/try_tool.gmd"}),
            Chat("I wrote the code that talks to GitHub. Reading changes nothing, so I'll try it for real:", [], 0.8, "● "),
            ("gmd run src/try_tool.gmd try_tool --no-journal --mock mock.json",
             ["run", "src/try_tool.gmd", "try_tool", "--no-journal", "--mock", "mock.json"], None, 3.2, project),
            Files({}, remove=[f"{project}/src/try_tool.gmd"]),
            ("gmd test", ["test"], None, 2.4, project),
            ("gmd estimate src/main.gmd triage", ["estimate", "src/main.gmd", "triage"],
             pick(r"^flow ", r"statement", r"total", r"declared", r"[✓✗] "), 2.8, project),
            ("gmd run src/main.gmd triage ziv-shapira/ganymede-flow 42 --mock mock.json",
             ["run", "src/main.gmd", "triage", "ziv-shapira/ganymede-flow", "42", "--mock", "mock.json"], None, 4.0, project),
            Chat("Done. It stopped to ask you before touching the issue. What you have:",
                 ["issue-triage: reads an issue, picks one label from a fixed list and adds it",
                  "  Costs at most   {cost} a run (worst case, from gmd estimate)", *LABEL,
                  "  Tried for real  reading an issue: yes. Adding a label: not yet", "",
                  "The label above was scripted. To use a real model, set ANTHROPIC_API_KEY."], 6.5, "● ")]
        recording = rec["Recording"](
            "start.svg", folder, "Build an issue triage workflow with Claude Code and the ganymede-flow plugin",
            "In Claude Code, the ganymede-flow plugin asks what to build and shows what it can cost, what it can reach "
            "and when it asks you. It writes the project, reads a real GitHub issue, passes its tests, and stops for "
            "approval before adding a label", scenes)
        shown = rec["record"](recording)
    for prompt, said, lines, _ in shown:
        print(prompt + said, *("    " + l for l in lines), sep="\n")
    (HERE / "start.svg").write_text(rec["svg"](shown, recording.title, recording.label), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
