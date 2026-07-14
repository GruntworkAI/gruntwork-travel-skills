"""U5: --config-json inline config entry point (cars).

Mirror of tests/lodging/test_config_json.py for the cars build script (the
scripts deliberately share no code — ADR-002 D6 — so the contract is pinned per
skill). Contract: --config-json wins over --config; merged-profile schema
unchanged; '# ttc-config v1' sentinel line stripped; malformed input fails with
a clear one-line error, never a traceback; the family blob's `cars` section is
read and a booby-trapped flights/lodging section never leaks in.
"""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
SCRIPT = PLUGIN_ROOT / "skills/cars-to-calendar/scripts/build_car_events.py"
CONFIG = PLUGIN_ROOT / "config.example.json"
FIXTURE = REPO_ROOT / "tests" / "cars" / "fixtures" / "slc_den_oneway.json"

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


def _family_config(targets=("personal",), cushion=0, loyalty=None):
    """A full family config (shared + flights + lodging + cars) with tweakable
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
                    "arrival_cushion_min": 90,
                    "ground_transport_mode": "Uber",
                },
                "lodging": {
                    "default_checkin_time": "16:00",
                    "default_checkout_time": "11:00",
                },
                "cars": {
                    "return_cushion_min": cushion,
                    "loyalty": list(loyalty or []),
                },
            }
        },
    }


def _two_profile_config(active):
    cfg = _family_config(targets=("default-cal",))
    trip = json.loads(json.dumps(cfg["profiles"]["default"]))
    trip["shared"]["default_targets"] = ["trip-cal"]
    cfg["profiles"]["trip"] = trip
    cfg["active_profile"] = active
    return cfg


def _assert_clean_failure(res, needle):
    assert res.returncode != 0
    assert "Traceback" not in res.stderr
    lines = [ln for ln in res.stderr.strip().splitlines() if ln.strip()]
    assert len(lines) == 1, f"expected a one-line error, got:\n{res.stderr}"
    assert needle in lines[0]


def _return_event(out):
    return next(e for e in out["events"] if e["kind"] == "return")


# ---------- equivalence with --config ----------

def test_inline_config_matches_config_file_output_byte_identical():
    via_file = _run_ok("--config", str(CONFIG))
    via_inline = _run_ok("--config-json", CONFIG.read_text())
    assert via_inline.stdout == via_file.stdout


def test_sentinel_blob_round_trips_to_same_output():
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


# ---------- malformed input ----------

def test_bad_json_fails_clean():
    _assert_clean_failure(_run("--config-json", "{not json at all"), "invalid config JSON")


def test_valid_json_without_profiles_fails_clean():
    _assert_clean_failure(_run("--config-json", json.dumps({"active_profile": "default"})), "profiles")


def test_unknown_profile_fails_clean():
    _assert_clean_failure(_run("--config-json", json.dumps(_family_config()), "--profile", "nope"), "nope")


def test_non_dict_top_level_list_fails_clean():
    _assert_clean_failure(_run("--config-json", json.dumps([1, 2, 3])), "profiles")


def test_non_dict_top_level_scalar_fails_clean():
    _assert_clean_failure(_run("--config-json", json.dumps(42)), "profiles")


# ---------- family blob: each skill reads its own section ----------

def test_family_blob_uses_cars_section_and_ignores_others():
    """The cars script must merge shared + cars and ignore flights/lodging. A
    distinctive return_cushion_min surfaces on the return event; a booby-trapped
    flights/lodging section must not leak in."""
    cfg = _family_config(cushion=45, loyalty=["Hertz Gold:HZ1"])
    cfg["profiles"]["default"]["flights"]["arrival_cushion_min"] = 99999
    cfg["profiles"]["default"]["lodging"]["default_checkin_time"] = "03:03"

    out = json.loads(_run_ok("--config-json", json.dumps(cfg)).stdout)
    ret = _return_event(out)
    # 15:00 return - 45 cushion -> 14:15 (the cars section was applied)
    assert ret["write"]["startTime"].endswith("T14:15:00")
    assert "Loyalty: Hertz Gold:HZ1" in out["events"][0]["write"]["description"]


# ---------- unit-level: flatten_profile is the pure core of load_profile ----------

def test_flatten_profile_matches_load_profile(cars_mod, tmp_path):
    cfg = _family_config(cushion=30)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg))

    flat = cars_mod.flatten_profile(cfg, None, skill="cars")
    loaded = cars_mod.load_profile(str(cfg_path), None)

    assert flat == loaded
    merged, name = flat
    assert name == "default"
    assert merged["default_targets"] == ["personal"]     # from shared
    assert merged["return_cushion_min"] == 30            # from cars
    assert "arrival_cushion_min" not in merged           # flights never leaks
    assert "default_checkin_time" not in merged          # lodging never leaks


def test_legacy_flat_profile_passthrough(cars_mod):
    """A legacy flat profile (no shared/cars sections) passes through unchanged."""
    flat = {"active_profile": "default",
            "profiles": {"default": {"default_targets": ["personal"], "return_cushion_min": 15}}}
    merged, name = cars_mod.flatten_profile(flat, None, skill="cars")
    assert merged["return_cushion_min"] == 15
