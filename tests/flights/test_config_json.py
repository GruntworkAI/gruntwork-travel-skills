"""U2: --config-json inline config entry point (flights).

A consumer surface (claude.ai Project instructions) has no persistent file to
point --config at, so the build script must accept the config.json content
inline. Contract: --config-json wins over --config when both are given; the
merged-profile schema is unchanged (build_events never knows which path
supplied it); a leading '# ttc-config v1' sentinel line (the paste-blob
grammar) is stripped before parsing; malformed input fails with a clear
one-line error, never a traceback.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
SCRIPT = PLUGIN_ROOT / "skills/flights-to-calendar/scripts/build_events.py"
CONFIG = PLUGIN_ROOT / "config.example.json"
FIXTURE = REPO_ROOT / "tests" / "flights" / "fixtures" / "lax_slc_roundtrip.json"

SENTINEL = "# ttc-config v1"


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(FIXTURE), *args],
        capture_output=True, text=True,
    )


def _run_ok(*args):
    res = _run(*args)
    assert res.returncode == 0, f"expected success; stderr:\n{res.stderr}"
    return res


def _family_config(targets=("personal",), cushion=90):
    """A full family config (shared + flights + lodging) with tweakable
    distinguishing values, mirroring config.example.json's shape."""
    return {
        "active_profile": "default",
        "profiles": {
            "default": {
                "shared": {
                    "default_targets": list(targets),
                    "home_label": "Home",
                },
                "flights": {
                    "home_airports": [],
                    "home_to_airport_ride_min": 60,
                    "default_ride_min": 60,
                    "deplane_to_curb_min": 30,
                    "arrival_cushion_min": cushion,
                    "layover_max_min": 240,
                    "layover_ambiguous_max_min": 360,
                    "ground_transport_mode": "Uber",
                },
                "lodging": {
                    "default_checkin_time": "16:00",
                    "default_checkout_time": "11:00",
                },
            }
        },
    }


def _two_profile_config(active):
    """'default' targets default-cal; a second profile 'trip' targets trip-cal."""
    cfg = _family_config(targets=("default-cal",))
    trip = json.loads(json.dumps(cfg["profiles"]["default"]))
    trip["shared"]["default_targets"] = ["trip-cal"]
    cfg["profiles"]["trip"] = trip
    cfg["active_profile"] = active
    return cfg


def _assert_clean_failure(res, needle):
    """Nonzero exit, exactly one stderr line, no traceback, message on point."""
    assert res.returncode != 0
    assert "Traceback" not in res.stderr
    lines = [ln for ln in res.stderr.strip().splitlines() if ln.strip()]
    assert len(lines) == 1, f"expected a one-line error, got:\n{res.stderr}"
    assert needle in lines[0]


# ---------- equivalence with --config ----------

def test_inline_config_matches_config_file_output_byte_identical():
    """--config-json of the file's exact content == --config <file>, byte for byte."""
    via_file = _run_ok("--config", str(CONFIG))
    via_inline = _run_ok("--config-json", CONFIG.read_text())
    assert via_inline.stdout == via_file.stdout


def test_sentinel_blob_round_trips_to_same_output():
    """A paste blob (line 1 = '# ttc-config v1', remainder = config.json content
    verbatim) is accepted and yields output identical to --config of the file."""
    blob = SENTINEL + "\n" + CONFIG.read_text()
    via_file = _run_ok("--config", str(CONFIG))
    via_blob = _run_ok("--config-json", blob)
    assert via_blob.stdout == via_file.stdout


# ---------- precedence ----------

def test_config_json_wins_over_config_file(tmp_path):
    file_cfg = _family_config(targets=("file-cal",))
    inline_cfg = _family_config(targets=("inline-cal",))
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(file_cfg))

    res = _run_ok("--config", str(cfg_path), "--config-json", json.dumps(inline_cfg))
    out = json.loads(res.stdout)

    assert out["events"], "no events built"
    assert all(e["targets"] == ["inline-cal"] for e in out["events"])


# ---------- profile selection ----------

def test_active_profile_honored_in_inline_config():
    res = _run_ok("--config-json", json.dumps(_two_profile_config(active="trip")))
    out = json.loads(res.stdout)
    assert out["profile_used"] == "trip"
    assert all(e["targets"] == ["trip-cal"] for e in out["events"])


def test_profile_flag_overrides_active_profile_with_inline_config():
    res = _run_ok("--config-json", json.dumps(_two_profile_config(active="default")),
                  "--profile", "trip")
    out = json.loads(res.stdout)
    assert out["profile_used"] == "trip"
    assert all(e["targets"] == ["trip-cal"] for e in out["events"])


# ---------- malformed input ----------

def test_bad_json_fails_clean():
    res = _run("--config-json", "{not json at all")
    _assert_clean_failure(res, "invalid config JSON")


def test_valid_json_without_profiles_fails_clean():
    res = _run("--config-json", json.dumps({"active_profile": "default"}))
    _assert_clean_failure(res, "profiles")


def test_unknown_profile_fails_clean():
    res = _run("--config-json", json.dumps(_family_config()), "--profile", "nope")
    _assert_clean_failure(res, "nope")


def test_non_dict_top_level_list_fails_clean():
    """Valid JSON whose top level is a list, not the config object."""
    res = _run("--config-json", json.dumps([1, 2, 3]))
    _assert_clean_failure(res, "profiles")


def test_non_dict_top_level_scalar_fails_clean():
    """Valid JSON whose top level is a bare scalar."""
    res = _run("--config-json", json.dumps(42))
    _assert_clean_failure(res, "profiles")


# ---------- family blob: each skill reads its own section ----------

def test_family_blob_uses_flights_section():
    """The flights script must merge shared + flights and ignore lodging. A
    distinctive arrival cushion shows up as the airport_time event's duration;
    a booby-trapped lodging section must not leak in."""
    cfg = _family_config(cushion=120)
    cfg["profiles"]["default"]["lodging"]["default_checkin_time"] = "03:33"

    out = json.loads(_run_ok("--config-json", json.dumps(cfg)).stdout)

    apt = next(e for e in out["events"] if e["kind"] == "airport_time")
    start = datetime.fromisoformat(apt["start"]["dateTime"])
    end = datetime.fromisoformat(apt["end"]["dateTime"])
    assert end - start == timedelta(minutes=120)


# ---------- unit-level: flatten_profile is the pure core of load_profile ----------

def test_flatten_profile_matches_load_profile(flights_mod, tmp_path):
    cfg = _family_config()
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg))

    flat = flights_mod.flatten_profile(cfg, None, skill="flights")
    loaded = flights_mod.load_profile(str(cfg_path), None)

    assert flat == loaded
    merged, name = flat
    assert name == "default"
    assert merged["default_targets"] == ["personal"]      # from shared
    assert merged["arrival_cushion_min"] == 90            # from flights
    assert "default_checkin_time" not in merged           # lodging never leaks
