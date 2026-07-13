"""Default-config discovery for the plugin layout.

With no --config flag, each build script looks for config.json skill-locally
first (back-compat), then at the PLUGIN root (plugins/gruntwork-travel-skills/),
which is three levels up from the script (scripts/ -> skill dir -> skills/ ->
plugin root). Before the plugin restructure the fallback was two levels up
(the old repo-root family layout), which now lands in skills/ — these tests
pin the new arithmetic.

The scripts are copied into a temp tree that mirrors the plugin nesting, so we
test the path math itself, never a personal config.json.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"

CASES = {
    "flights": {
        "script": "skills/flights-to-calendar/scripts/build_events.py",
        "fixture": "flights/fixtures/lax_slc_roundtrip.json",
    },
    "lodging": {
        "script": "skills/lodging-to-calendar/scripts/build_lodging_events.py",
        "fixture": "lodging/fixtures/hotel_stay.json",
    },
}


def _stage_plugin_tree(tmp_path, skill, with_config):
    """Copy one build script into tmp mirroring the plugin nesting; optionally
    drop a config.json at the staged plugin root."""
    rel = Path(CASES[skill]["script"])
    staged_root = tmp_path / "plugroot"
    staged_script = staged_root / rel
    staged_script.parent.mkdir(parents=True)
    shutil.copy(PLUGIN_ROOT / rel, staged_script)
    if with_config:
        shutil.copy(PLUGIN_ROOT / "config.example.json", staged_root / "config.json")
    return staged_root, staged_script


def _run(script, input_path, cwd):
    return subprocess.run(
        [sys.executable, str(script), "--input", str(input_path)],
        capture_output=True, text=True, cwd=str(cwd),
    )


@pytest.mark.parametrize("skill", sorted(CASES))
def test_default_discovery_resolves_at_plugin_root(skill, tmp_path):
    """No --config + config.json at the plugin root => found and used."""
    staged_root, staged_script = _stage_plugin_tree(tmp_path, skill, with_config=True)
    input_path = REPO_ROOT / "tests" / CASES[skill]["fixture"]
    res = _run(staged_script, input_path, cwd=tmp_path)
    assert res.returncode == 0, (
        f"expected default discovery to find plugin-root config.json; "
        f"stderr:\n{res.stderr}"
    )
    out = json.loads(res.stdout)
    assert out["events"], "script ran but produced no events"


@pytest.mark.parametrize("skill", sorted(CASES))
def test_missing_default_config_fails_with_clear_message(skill, tmp_path):
    """No --config and no config anywhere => clear 'needs a config' failure,
    and the path it complains about is the plugin root, not skills/."""
    staged_root, staged_script = _stage_plugin_tree(tmp_path, skill, with_config=False)
    input_path = REPO_ROOT / "tests" / CASES[skill]["fixture"]
    res = _run(staged_script, input_path, cwd=tmp_path)
    assert res.returncode != 0
    assert "not found" in res.stderr
    assert "copy config.example.json to config.json" in res.stderr
    # The default path in the message must be <plugin root>/config.json —
    # the old repo-root arithmetic would point at <plugin root>/skills/config.json.
    expected = str(staged_root / "config.json")
    assert expected in res.stderr, (
        f"default config path should resolve at the plugin root ({expected}); "
        f"stderr:\n{res.stderr}"
    )
