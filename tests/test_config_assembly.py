"""U3: the documented split-source -> {profiles:{...}} config assembly is valid.

On Claude Code the config arrives split: scalar knobs from the plugin's
`userConfig` settings (surfaced as ${user_config.KEY} substitutions /
CLAUDE_PLUGIN_OPTION_<KEY> env vars) plus the interview-owned calendar data
(`calendars` incl. `calendar_ref`, and `default_targets`) from
${CLAUDE_PLUGIN_DATA}/config.json. Each SKILL.md step 0 instructs the model to
assemble one full config object before invoking a build script. That assembly
is model-performed at runtime (prose, not shipped code), so these tests encode
the SKILL's key->section mapping table in a helper and prove the documented
mapping produces an object the real flatten_profile accepts — for both skills —
and that the assembled object drives both build scripts end to end via
--config-json.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
PLUGIN_MANIFEST = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"
CONFIG_EXAMPLE = PLUGIN_ROOT / "config.example.json"

# ---------------------------------------------------------------------------
# The SKILL.md step-0 mapping table, encoded. Both SKILL.md files carry the
# identical table; `auto_approve_*` keys are handled by prefix (reassembled
# into the shared.auto_approve object with the prefix stripped).
# ---------------------------------------------------------------------------

AUTO_APPROVE_PREFIX = "auto_approve_"

SECTION_FOR_KEY = {
    "home_label": "shared",
    "home_airports": "flights",
    "home_to_airport_ride_min": "flights",
    "default_ride_min": "flights",
    "deplane_to_curb_min": "flights",
    "arrival_cushion_min": "flights",
    "layover_max_min": "flights",
    "layover_ambiguous_max_min": "flights",
    "ground_transport_mode": "flights",
    "default_checkin_time": "lodging",
    "default_checkout_time": "lodging",
}

# Representative userConfig-derived values. `home_airports` and
# `auto_approve_calendars` are `multiple: true` string options, so the runtime
# delivers them as ARRAYS of strings, never a joined/comma string.
USER_CONFIG = {
    "home_label": "Casa",
    "home_airports": ["LAX", "BUR"],
    "home_to_airport_ride_min": 45,
    "default_ride_min": 50,
    "deplane_to_curb_min": 25,
    "arrival_cushion_min": 120,  # distinctive: observable in built events
    "layover_max_min": 240,
    "layover_ambiguous_max_min": 360,
    "ground_transport_mode": "Uber",
    "default_checkin_time": "15:00",  # distinctive: observable in built events
    "default_checkout_time": "10:00",
    "auto_approve_enabled": True,
    "auto_approve_calendars": ["personal"],
    "auto_approve_max_events_per_run": 12,
    "auto_approve_future_dated_only": True,
    "auto_approve_updates_via_marker_only": False,
    "auto_approve_allow_deletes": True,
    "auto_approve_max_deletes_per_run": 2,
}

# The ${CLAUDE_PLUGIN_DATA}/config.json contribution: interview-owned calendar
# data, including a managed calendar_ref (ADR-001 shape).
CALENDAR_DATA = {
    "calendars": {
        "personal": {
            "connector": "google",
            "calendar_name": "Travel",
            "calendar_ref": {
                "id": "abc123@group.calendar.google.com",
                "captured_by": "google",
                "captured_at": "2026-07-01T00:00:00Z",
                "account_hint": "user@example.com",
            },
        }
    },
    "default_targets": ["personal"],
}

EXPECTED_AUTO_APPROVE = {
    "enabled": True,
    "calendars": ["personal"],
    "max_events_per_run": 12,
    "future_dated_only": True,
    "updates_via_marker_only": False,
    "allow_deletes": True,
    "max_deletes_per_run": 2,
}


def assemble_config(user_config, calendar_data):
    """The step-0 assembly exactly as the SKILL.md mapping table documents it."""
    sections = {"shared": {}, "flights": {}, "lodging": {}}
    # calendars (+ any calendar_ref) and default_targets come only from the
    # ${CLAUDE_PLUGIN_DATA}/config.json file, never from plugin settings.
    sections["shared"].update(calendar_data)
    auto_approve = {}
    for key, value in user_config.items():
        if key.startswith(AUTO_APPROVE_PREFIX):
            auto_approve[key[len(AUTO_APPROVE_PREFIX):]] = value
        else:
            sections[SECTION_FOR_KEY[key]][key] = value
    if auto_approve:
        sections["shared"]["auto_approve"] = auto_approve
    return {"active_profile": "default", "profiles": {"default": sections}}


# ---------- the assembled object flattens cleanly for each skill ----------

def test_assembly_flattens_for_flights(flights_mod):
    merged, name = flights_mod.flatten_profile(
        assemble_config(USER_CONFIG, CALENDAR_DATA), None
    )
    assert name == "default"
    # multiple:true delivered an array and it stayed an array
    assert merged["home_airports"] == ["LAX", "BUR"]
    # the flattened auto_approve_* knobs were reassembled into one object
    assert merged["auto_approve"] == EXPECTED_AUTO_APPROVE
    # the calendar file's contribution is intact, calendar_ref included
    assert merged["default_targets"] == ["personal"]
    assert merged["calendars"]["personal"]["calendar_name"] == "Travel"
    assert merged["calendars"]["personal"]["calendar_ref"]["id"]
    # flights knobs landed in the flights section
    assert merged["arrival_cushion_min"] == 120
    assert merged["home_label"] == "Casa"
    # lodging knobs never leak into the flights merge
    assert "default_checkin_time" not in merged


def test_assembly_flattens_for_lodging(lodging_mod):
    merged, name = lodging_mod.flatten_profile(
        assemble_config(USER_CONFIG, CALENDAR_DATA), None
    )
    assert name == "default"
    assert merged["default_checkin_time"] == "15:00"
    assert merged["default_checkout_time"] == "10:00"
    assert merged["auto_approve"] == EXPECTED_AUTO_APPROVE
    assert merged["default_targets"] == ["personal"]
    assert merged["calendars"]["personal"]["calendar_ref"]["id"]
    # flights knobs never leak into the lodging merge
    assert "home_airports" not in merged


# ---------- and it drives the real build scripts via --config-json ----------

def _run_script(script_rel, fixture_rel):
    cfg = assemble_config(USER_CONFIG, CALENDAR_DATA)
    res = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_ROOT / script_rel),
            "--input",
            str(REPO_ROOT / "tests" / fixture_rel),
            "--config-json",
            json.dumps(cfg),
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"script rejected assembled config:\n{res.stderr}"
    return json.loads(res.stdout)


def test_assembled_config_drives_flights_build_script():
    out = _run_script(
        "skills/flights-to-calendar/scripts/build_events.py",
        "flights/fixtures/lax_slc_roundtrip.json",
    )
    assert out["profile_used"] == "default"
    assert out["events"]
    assert all(e["targets"] == ["personal"] for e in out["events"])
    # the userConfig-derived cushion (120) is visible as airport-time duration
    apt = next(e for e in out["events"] if e["kind"] == "airport_time")
    start = datetime.fromisoformat(apt["start"]["dateTime"])
    end = datetime.fromisoformat(apt["end"]["dateTime"])
    assert end - start == timedelta(minutes=120)


def test_assembled_config_drives_lodging_build_script():
    out = _run_script(
        "skills/lodging-to-calendar/scripts/build_lodging_events.py",
        "lodging/fixtures/hotel_stay.json",
    )
    assert out["profile_used"] == "default"
    assert all(e["targets"] == ["personal"] for e in out["events"])
    # the fixture states no times, so the userConfig-derived defaults surface
    checkin = next(e for e in out["events"] if e["kind"] == "checkin")
    checkout = next(e for e in out["events"] if e["kind"] == "checkout")
    assert checkin["write"]["startTime"].endswith("T15:00:00")
    assert checkout["write"]["startTime"].endswith("T10:00:00")


# ---------- the mapping table and the manifest cover each other ----------

def test_mapping_covers_every_declared_userconfig_knob():
    manifest = json.loads(PLUGIN_MANIFEST.read_text())
    assert "userConfig" in manifest, "plugin.json declares no userConfig block"
    knobs = set(manifest["userConfig"])

    # every declared knob is placed by the documented mapping
    unmapped = [
        k for k in knobs
        if k not in SECTION_FOR_KEY and not k.startswith(AUTO_APPROVE_PREFIX)
    ]
    assert not unmapped, f"userConfig knobs missing from the mapping table: {unmapped}"

    # and the table documents no phantom knobs
    phantom = [k for k in SECTION_FOR_KEY if k not in knobs]
    assert not phantom, f"mapping table rows with no userConfig knob: {phantom}"

    # every field of config.example.json's auto_approve block (bar comments)
    # has a flattened scalar knob
    example = json.loads(CONFIG_EXAMPLE.read_text())
    auto = example["profiles"]["default"]["shared"]["auto_approve"]
    missing = [
        AUTO_APPROVE_PREFIX + k
        for k in auto
        if not k.startswith("_") and AUTO_APPROVE_PREFIX + k not in knobs
    ]
    assert not missing, f"auto_approve fields with no flattened knob: {missing}"
