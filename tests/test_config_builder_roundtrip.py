"""U4: config-builder.html paste-blob mode — round-trip against the real JS.

The offline config builder emits two artifacts from the same config object:
a downloadable config.json and a paste blob for a claude.ai Project. Contract
(the canonical sentinel grammar): blob line 1 is the literal `# ttc-config v1`;
the remainder is the config JSON verbatim — exactly what the build scripts'
--config-json accepts (U2 reader side).

These tests exercise the REAL JS emitters from the HTML file, not a Python
reimplementation: the builder keeps its pure emitter functions (buildConfig /
buildConfigJson / buildPasteBlob) in a marked, DOM-free block that we extract
verbatim and drive under node, then feed the emitted blob to the real
build_events.py via --config-json.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
HTML = PLUGIN_ROOT / "config-builder.html"
SCRIPT = PLUGIN_ROOT / "skills/flights-to-calendar/scripts/build_events.py"
FIXTURE = REPO_ROOT / "tests" / "flights" / "fixtures" / "lax_slc_roundtrip.json"

SENTINEL = "# ttc-config v1"
PURE_START = "// [ttc-pure-start]"
PURE_END = "// [ttc-pure-end]"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not available"
)


# ---------- extraction helpers (real JS, no reimplementation) ----------

def _pure_block():
    """The builder's pure emitter functions, extracted verbatim from the HTML.

    The block is DOM-free by contract, so it runs standalone under node."""
    text = HTML.read_text()
    assert PURE_START in text, (
        f"config-builder.html must mark its pure emitter block with {PURE_START}"
    )
    assert PURE_END in text, (
        f"config-builder.html must close its pure emitter block with {PURE_END}"
    )
    block = text.split(PURE_START, 1)[1].split(PURE_END, 1)[0]
    for dom_token in ("document.", "getElementById", "window."):
        assert dom_token not in block, (
            f"pure emitter block must be DOM-free; found {dom_token!r}"
        )
    return block


def _emit(values, tmp_path):
    """Run the extracted JS emitters under node for a form-values object.

    Returns {"sentinel": ..., "download": <json string>, "blob": <blob string>}
    exactly as the page's own script would produce them."""
    harness = (
        _pure_block()
        + "\nvar v = JSON.parse(process.argv[2]);\n"
        + "var cfg = buildConfig(v);\n"
        + "process.stdout.write(JSON.stringify({\n"
        + "  sentinel: CONFIG_SENTINEL,\n"
        + "  download: buildConfigJson(cfg),\n"
        + "  blob: buildPasteBlob(cfg)\n"
        + "}));\n"
    )
    js_path = tmp_path / "harness.js"
    js_path.write_text(harness)
    res = subprocess.run(
        ["node", str(js_path), json.dumps(values)],
        capture_output=True, text=True,
    )
    assert res.returncode == 0, f"node harness failed:\n{res.stderr}"
    return json.loads(res.stdout)


def _form_values(**over):
    """A form-values object mirroring the page's defaults with the minimal
    fill (calendar name entered, confirmation checked, one home airport —
    the page's validate() requires at least one). Keys/shapes match what
    the page's readForm() gathers from the DOM."""
    v = {
        "cal": "Travel",
        "work": "",
        "homeLabel": "Home",
        "airports": "LAX",
        "cushion": "90",
        "ride": "60",
        "deplane": "30",
        "ground": "Uber",
        "checkin": "16:00",
        "checkout": "11:00",
        "returnCushion": "0",
        "loyalty": "",
        "aa": False,
        "aaMax": "20",
        "aaFuture": "true",
        "aaMarker": "false",
    }
    v.update(over)
    return v


# ---------- build-script runner (mirrors tests/flights/test_config_json.py) ----------

def _run_build(*args):
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(FIXTURE), *args],
        capture_output=True, text=True,
    )
    assert res.returncode == 0, f"build script failed; stderr:\n{res.stderr}"
    return res


# ---------- sentinel is single-sourced ----------

def test_html_sentinel_constant_matches_grammar():
    """The HTML carries the literal sentinel as a constant; it must equal the
    canonical grammar's line 1 that the build scripts strip."""
    m = re.search(r'CONFIG_SENTINEL\s*=\s*"([^"]*)"', HTML.read_text())
    assert m, "config-builder.html must define CONFIG_SENTINEL"
    assert m.group(1) == SENTINEL


# ---------- blob grammar: sentinel line + download JSON verbatim ----------

@needs_node
def test_blob_is_sentinel_plus_download_json(tmp_path):
    out = _emit(_form_values(), tmp_path)
    assert out["sentinel"] == SENTINEL

    lines = out["blob"].split("\n")
    assert lines[0] == SENTINEL, "blob line 1 must be the literal sentinel"

    remainder = "\n".join(lines[1:])
    assert remainder == out["download"], (
        "blob minus the sentinel line must be the download JSON verbatim"
    )
    assert json.loads(remainder) == json.loads(out["download"])

    cfg = json.loads(out["download"])
    assert cfg["active_profile"] == "default"
    assert "profiles" in cfg
    personal = cfg["profiles"]["default"]["shared"]["calendars"]["personal"]
    assert personal == {"connector": "google", "calendar_name": "Travel"}


# ---------- full round trip: blob verbatim into the real build script ----------

@needs_node
def test_blob_round_trips_through_build_script(tmp_path):
    """The paste blob, fed VERBATIM to --config-json, must produce the same
    output as --config <file> of the download JSON."""
    out = _emit(_form_values(), tmp_path)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(out["download"])

    via_file = _run_build("--config", str(cfg_path))
    via_blob = _run_build("--config-json", out["blob"])

    assert via_blob.stdout == via_file.stdout
    parsed = json.loads(via_blob.stdout)
    assert parsed["profile_used"] == "default"
    assert parsed["events"], "round-trip produced no events"
    assert all(e["targets"] == ["personal"] for e in parsed["events"])


@needs_node
def test_builder_emits_cars_section(tmp_path):
    """The builder produces a `cars` section: return_cushion_min (number) and a
    loyalty list (one Program:Number entry per line)."""
    values = _form_values(returnCushion="45", loyalty="Hertz Gold:123\nAvis Preferred:9")
    out = _emit(values, tmp_path)
    cars = json.loads(out["download"])["profiles"]["default"]["cars"]
    assert cars["return_cushion_min"] == 45
    assert cars["loyalty"] == ["Hertz Gold:123", "Avis Preferred:9"]

    # Defaults: empty cushion -> 0, empty loyalty -> [].
    default_cars = json.loads(_emit(_form_values(), tmp_path)["download"])["profiles"]["default"]["cars"]
    assert default_cars == {"return_cushion_min": 0, "loyalty": []}


@needs_node
def test_blob_round_trips_with_work_calendar_and_auto_approve(tmp_path):
    """Exercise the emitters' branches: a work calendar (second target) and
    the auto_approve block. Blob and file paths must still agree."""
    values = _form_values(
        work="Work Travel",
        airports="LAX BUR",
        aa=True,
        aaMax="12",
        aaFuture="true",
        aaMarker="true",
    )
    out = _emit(values, tmp_path)

    cfg = json.loads(out["download"])
    shared = cfg["profiles"]["default"]["shared"]
    assert shared["default_targets"] == ["personal", "work"]
    assert shared["calendars"]["work"]["calendar_name"] == "Work Travel"
    assert shared["auto_approve"]["enabled"] is True
    assert shared["auto_approve"]["max_events_per_run"] == 12
    assert shared["auto_approve"]["updates_via_marker_only"] is True
    assert cfg["profiles"]["default"]["flights"]["home_airports"] == ["LAX", "BUR"]

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(out["download"])

    via_file = _run_build("--config", str(cfg_path))
    via_blob = _run_build("--config-json", out["blob"])

    assert via_blob.stdout == via_file.stdout
    parsed = json.loads(via_blob.stdout)
    assert all(e["targets"] == ["personal", "work"] for e in parsed["events"])
