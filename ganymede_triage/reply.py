"""Turns a decision into labels and a comment. Every word posted is written here or in the maintainers' rules file:
the model only chooses which sentences appear and which issue numbers and labels go with them."""
from __future__ import annotations

MARKER = "<!-- ganymede-flow-issue-triage -->"
HOME = "https://github.com/ziv-shapira/ganymede-flow-issue-triage"


def labels(facts: dict, decision: dict) -> list[str]:
    """Checked again here, against the facts, so this step does not rest on the one that called the model."""
    chosen = decision.get("labels") or []
    return [r["name"] for r in facts["rules"]["labels"] if r["name"] in chosen][:3]


def duplicates(facts: dict, decision: dict) -> list[int]:
    chosen = decision.get("duplicates") or []
    return [e["number"] for e in facts["earlier"] if e["number"] in chosen]


def questions(facts: dict, decision: dict) -> list[str]:
    chosen = decision.get("missing") or []
    return [q["ask"] for i, q in enumerate(facts["rules"]["questions"])
            if i in chosen and decision.get("kind") in q["kinds"]][:5]


def comment(facts: dict, decision: dict, credit: bool = True) -> str | None:
    """The comment, or None when there is nothing the reporter needs to hear."""
    parts = []
    dups, asks = duplicates(facts, decision), questions(facts, decision)
    if dups:
        parts.append(f"This looks like the same thing as {', '.join(f'#{n}' for n in dups)}. If it is, please add "
                     "anything new there. If it isn't, tell us what is different.")
    if asks:
        parts.append("Could you add a few details?\n\n" + "\n".join(f"- {a}" for a in asks))
    n = facts["absent_files"]
    if n and decision.get("kind") == "bug":
        what = "One file this issue names is" if n == 1 else f"{n} files this issue names are"
        parts.append(f"{what} not on the default branch. If you are on another version, please say which.")
    if not parts:
        return None
    end = "This is an automatic first look, not a maintainer's decision."
    if credit:
        end += f" [How it works]({HOME})"
    return "\n\n".join([MARKER, *parts, f"<sub>{end}</sub>"])


def summary(facts: dict, decision: dict, text: str | None) -> str:
    """For the maintainers: the workflow run's summary page, or the terminal."""
    def shown(xs):
        return ", ".join(xs) or "none"
    lines = [f"Issue #{facts['number']}: {decision['kind']}", f"- Labels: {shown(labels(facts, decision))}",
             f"- Compared with: {shown([f'#{e['number']}' for e in facts['earlier']])}",
             f"- Possible duplicates: {shown([f'#{n}' for n in duplicates(facts, decision)])}"]
    if decision.get("unread"):
        lines.append(f"- Comparisons that got no usable answer: {decision['unread']}")
    lines += ["- Comment:" if text else "- Comment: none needed", *([""] + [f"> {x}" for x in text.splitlines()[2:]] if text else [])]
    return "\n".join(lines) + "\n"
