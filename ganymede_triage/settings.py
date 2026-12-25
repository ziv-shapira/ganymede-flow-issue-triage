"""A repository's own model settings.

A repository may have `.ganymede/triage.toml` choosing where models are sent: `[providers.NAME]`, `[models]` and
`[prices."NAME:model"]`, written as in ganymede-flow's `ganymede.toml`. The flow itself lives inside the installed
package, so to use these settings it is copied to a temporary folder with them merged into its `ganymede.toml`, and
run from there. Nothing else can be changed this way.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import tomllib
from contextlib import contextmanager
from pathlib import Path

FILE = ".ganymede/triage.toml"
SECTIONS = {"providers", "models", "prices"}
PROVIDER_KEYS = {"kind", "key_env", "base_url"}


class SettingsError(Exception):
    """The settings cannot be used; the message says why."""


def read(text: str) -> dict:
    """The settings, after checking that they only choose models and providers, and hold no key."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"{FILE}: {e}") from None
    other = sorted(set(data) - SECTIONS)
    if other:
        raise SettingsError(f"{FILE} may set only [providers], [models] and [prices], not "
                            + ", ".join(f"[{s}]" for s in other))
    for section, entries in data.items():
        if not isinstance(entries, dict):
            raise SettingsError(f"{FILE}: {section} must be a table ([{section}])")
        for name, entry in entries.items():
            if section == "models" and not isinstance(entry, str):
                raise SettingsError(f"{FILE}: models.{name} must be a model id")
            if section != "models" and not isinstance(entry, dict):
                raise SettingsError(f"{FILE}: {section}.{name} must be a table")
            if section == "prices" and not all(type(v) in (int, float) for v in entry.values()):
                raise SettingsError(f"{FILE}: prices.{name} must hold numbers")
            if section == "providers":
                unknown = sorted(set(entry) - PROVIDER_KEYS)
                if unknown:
                    hint = (' Put the key in a secret and name its variable with key_env = "VAR".'
                            if any(re.search("key|token|secret", k, re.I) for k in unknown) else "")
                    raise SettingsError(f"{FILE}: providers.{name}: unknown key `{unknown[0]}` "
                                        f"(keys: kind, key_env, base_url).{hint}")
                if not all(isinstance(v, str) for v in entry.values()):
                    raise SettingsError(f"{FILE}: providers.{name} must hold text")
    return data


def _toml(data: dict, path: tuple[str, ...] = ()) -> str:
    """TOML for tables of text and numbers, which is all these files hold. A JSON string is a valid TOML one."""
    out = f"[{'.'.join(json.dumps(p) for p in path)}]\n" if path else ""
    out += "".join(f"{json.dumps(k)} = {json.dumps(v)}\n" for k, v in data.items() if not isinstance(v, dict | list))
    out += "".join(f"{json.dumps(k)} = {json.dumps(v)}\n" for k, v in data.items() if isinstance(v, list))
    return out + "".join("\n" + _toml(v, (*path, k)) for k, v in data.items() if isinstance(v, dict))


@contextmanager
def project(pack: Path, text: str | None):
    """The folder to run: the pack itself, or a temporary copy of it with the repository's settings merged in."""
    if text is None:
        yield pack
        return
    extra = read(text)
    tmp = Path(tempfile.mkdtemp(prefix="gmd-triage-"))
    try:
        copy = tmp / "pack"
        shutil.copytree(pack, copy, ignore=shutil.ignore_patterns("__pycache__", ".ganymede"))
        toml = copy / "ganymede.toml"
        merged = tomllib.loads(toml.read_text(encoding="utf-8"))
        for section, entries in extra.items():
            merged[section] = {**merged.get(section, {}), **entries}
        toml.write_text(_toml(merged), encoding="utf-8")
        yield copy
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
