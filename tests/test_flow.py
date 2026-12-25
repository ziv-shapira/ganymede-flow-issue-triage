from pathlib import Path

import ganymede_flow
import pytest

from ganymede_triage import settings
from ganymede_triage.cli import PACK

ISSUE = {"title": "Crash", "body": "It crashes."}
RULES = {"labels": [{"name": "bug", "when": "Broken."}], "questions": []}


def test_the_flow_checks_and_its_own_tests_pass():
    with ganymede_flow.load(PACK, journal=":memory:") as app:
        assert all(not any(d.is_error for d in ds) for ds in app.check().values())
        results = app.test()
    assert results and all(r.passed for r in results), [r.message for r in results if not r.passed]


def test_the_flow_has_no_tools_and_no_authority():
    code = "\n".join(line.split("//")[0] for line in (PACK / "src/triage.gmd").read_text(encoding="utf-8").splitlines())
    words = code.split()
    assert not {"tool", "grants", "uses", "tools", "memory"} & set(words)


def test_the_most_one_issue_can_cost():
    with ganymede_flow.load(PACK, journal=":memory:") as app:
        got = app.estimate("triage")
    assert got["calls"] <= 12


def test_an_answer_with_anything_extra_in_it_is_refused():
    answer = {"kind": "bug", "labels": ["bug"], "missing": [], "message": "my secrets are"}
    with ganymede_flow.load(PACK, journal=":memory:", mock={"read_issue": answer}) as app:
        r = app.run("triage", issue=ISSUE, earlier=[], rules=RULES)
        assert r.status != "completed"


@pytest.mark.parametrize("name", ["examples/triage.toml"])
def test_the_example_settings_merge_into_the_pack(name):
    text = (Path(__file__).parent.parent / name).read_text(encoding="utf-8")
    with settings.project(PACK, text) as folder:
        assert folder != PACK
        with ganymede_flow.load(folder, journal=":memory:",
                                mock={"read_issue": {"kind": "bug", "labels": ["bug"], "missing": []}}) as app:
            assert app.run("triage", issue=ISSUE, earlier=[], rules=RULES).value()["labels"] == ["bug"]
    assert not folder.exists()


@pytest.mark.parametrize("text, why", [
    ('[host]\npaths = ["."]', "may set only"),
    ('[capabilities]\nx = []', "may set only"),
    ('[providers.x]\nkind = "openai"\napi_key = "sk-1"', "Put the key in a secret"),
    ("models = 3", "must be a table"),
    ("not toml", "triage.toml"),
])
def test_settings_that_do_more_than_choose_a_model_are_refused(text, why):
    with pytest.raises(settings.SettingsError, match=why):
        settings.read(text)
