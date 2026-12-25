# Issue triage for GitHub

When someone opens an issue, this GitHub Action **adds the right label**, **points out likely duplicates** and
**asks for missing details**. It's built so that a malicious issue can't use the AI against you.

![A bug report gets the label "bug" and a comment that points to a likely duplicate, #7, and asks which version is used. Then someone opens an issue with hidden instructions telling the AI to post a token and add an "admin" label: the bot adds only the label "bug" and asks for the version.](docs/demo.svg)

<sub>An illustration with scripted AI answers. The labels and comments are what the bot's own code does with them.</sub>

It never closes, edits or assigns an issue. When it has nothing useful to say, it doesn't comment.

## Set it up

You need an [Anthropic API key](https://platform.claude.com/settings/keys), ideally one with a spending limit.

1. **Add the key.** In your repository on GitHub, open **Settings → Secrets and variables → Actions → New repository
   secret**. Name it `ANTHROPIC_API_KEY` and paste the key.
2. **Add the workflow.** Save this as `.github/workflows/issue-triage.yml` on your default branch:

```yaml
# Save as .github/workflows/issue-triage.yml
name: issue triage
on:
  issues:
    types: [opened]

permissions:
  contents: read
  issues: write

jobs:
  triage:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: ziv-shapira/ganymede-flow-issue-triage@v0.1.0
        with:
          model-key: ${{ secrets.ANTHROPIC_API_KEY }}
          dry-run: true        # delete this line when you are happy with the results
```

3. **Open an issue to test it.** In the **Actions** tab, open the "issue triage" run. Its summary shows the labels
   and comment it would add.
4. **Turn it on.** When you like the results, delete the `dry-run: true` line.

That's all. It uses whichever of the labels `bug`, `documentation`, `enhancement` and `question` you have.

## Try it on your computer first (optional)

See what it would do with any public issue, without changing anything. You need Python 3.12 or newer and git.

```powershell
pip install "git+https://github.com/ziv-shapira/ganymede-flow-issue-triage@v0.1.0"
```

```powershell
$env:ANTHROPIC_API_KEY = "your key"
```

```powershell
gmd-triage try https://github.com/owner/name/issues/12
```

On macOS or Linux, the second command is `export ANTHROPIC_API_KEY="your key"`.

## Use your own labels and questions (optional)

After the install above, run this inside your repository's folder:

```powershell
gmd-triage init owner/name
```

It reads your labels, contributor guide and issue templates, and writes `.ganymede/triage-rules.json`:

```json
{
  "labels": [
    {"name": "area: parser", "when": "The problem is in reading input files."}
  ],
  "questions": [
    {"kinds": ["bug"], "ask": "Which version are you using?"}
  ]
}
```

Check it, change what you like, and commit it. The questions are posted word for word. `kinds` can be `bug`,
`feature`, `question`, `docs` or `other`.

## What it costs

About $0.05 per issue at the very most with the default model, Claude Haiku 5.5, and usually much less. Each issue
stops at $0.25 whatever happens. It handles up to 50 issues in 24 hours, and 5 from any one person, then ignores the
rest, so a flood of issues can't run up your bill.

## Settings

Add these under `with:` in the workflow. All of them are optional.

| Setting | Default | What it does |
|---|---|---|
| `dry-run` | `false` | `true` shows results in the run's summary and changes nothing |
| `daily-limit` | `50` | The most issues to handle in 24 hours |
| `author-limit` | `5` | The most issues from one person in 24 hours |
| `credit` | `true` | `false` removes the "How it works" link from comments |
| `model` | Claude Haiku 5.5 | Another model id. The cost limit needs its price in `.ganymede/triage.toml` |
| `model-key-env` | `ANTHROPIC_API_KEY` | Only for other providers, such as OpenRouter: see [examples/triage.toml](examples/triage.toml) |

## If something goes wrong

| What you see | What to do |
|---|---|
| "no model key" | The secret is missing, or its name isn't exactly `ANTHROPIC_API_KEY` |
| No run appears in the Actions tab | The workflow file must be on the default branch, and only issues opened after that count |
| "Skipped: ..." in the summary | A limit was reached. The message says which one |
| No label was added | The label must exist in your repository, and in `triage-rules.json` if you have one |
| GitHub answered 403 on your computer | Set `GITHUB_TOKEN`: without one, GitHub allows 60 requests an hour |

## How it works

Anyone can write an issue, including someone who hides instructions in it for your AI. Such issues have
[exposed workflow secrets][ms] and [leaked private repository details][gitlost]. This Action assumes the model
**will** be fooled, and leaves it nothing worth taking:

- **It never sees your GitHub token.** Reading and posting happen in separate steps that don't use a model.
- **It has no tools.** It can't run commands, read files or open web pages.
- **It can't write text.** It only picks an issue type, labels from your list, and numbers. Every word of the comment
  comes from this repository or your own rules file.

A malicious issue can still get itself a wrong label from your list, a wrong "looks like #7" or an unneeded question.

The three steps are in [action.yml](action.yml). The part that uses the model is
[triage.gmd](ganymede_triage/pack/src/triage.gmd), a short [ganymede-flow](https://github.com/ziv-shapira/ganymede-flow)
program, which is checked for what it may access and what it can cost before it runs. You don't need to know that
language to use the Action. [test_hostile.py](tests/test_hostile.py) swaps the model for one controlled by an
attacker and checks that none of its words get out.

[ms]: https://microsoft.com/en-us/security/blog/2026/06/05/securing-ci-cd-in-agentic-world-claude-code-github-action-case
[gitlost]: https://www.scworld.com/news/gitlost-prompt-injection-leaks-private-repos-via-github-agentic-workflows

## Build your own

Want a workflow like this for something else? With [Claude Code](https://claude.com/claude-code) and the ganymede-flow
plugin, you say what you want in plain words. Before anything is built, you see what it can cost, what it can reach and
when it will ask you.

![In Claude Code, someone installs the ganymede-flow plugin and asks for a workflow that labels new GitHub issues. Claude shows what it can cost, that it can reach only api.github.com, and that it asks before adding a label. After a yes, it writes the project, reads a real issue, passes three tests, and stops for approval before adding the label.](docs/start.svg)

<sub>This builds a simpler flow than the bot above: it picks one label and asks a person first. The conversation is an
illustration and the label is a scripted answer; the `gmd` output is real.</sub>

Open Claude Code in an empty folder and type these, one at a time:

```
/plugin install ganymede-flow --marketplace ziv-shapira/ganymede-flow
```

```
/ganymede-flow:new-project
```

## Good to know

- How often it picks the right label hasn't been measured yet, which is why the setup starts with `dry-run`.
- Issue text is sent to your model provider, including up to five earlier issues it compares with.
- It looks for duplicates among your 100 newest issues and pull requests.
- ganymede-flow is installed at an exact version, but that package's own dependencies are not pinned.

## Development

```powershell
pip install -e ".[test]"
```

```powershell
python -m pytest
```

[Apache License 2.0](LICENSE)
