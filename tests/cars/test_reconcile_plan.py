"""U1: cars booking tag + reconcile diff engine (ported from lodging/flights).

Covers idempotent re-run, a re-dated rental, a cancellation, the delete guardrail,
and the domain guard that keeps the car legacy bridge from adopting flight/lodging
events sharing a confirmation string.
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
SCRIPT = PLUGIN_ROOT / "skills/cars-to-calendar/scripts/build_car_events.py"
CONFIG = PLUGIN_ROOT / "config.example.json"


def _as_existing(build_result):
    return [
        {"marker": e["marker"], "event_id": f"evt-{i}"}
        for i, e in enumerate(build_result["events"])
    ]


def test_same_rental_re_run_is_all_update(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    plan = cars_mod.plan_reconcile(result["events"], _as_existing(result))
    assert len(plan["to_update"]) == 3
    assert plan["to_create"] == []
    assert plan["to_delete"] == []


def test_redated_rental_updates_and_deletes(cars_mod, cars_profile, load_fixture):
    """Covers AE5. A rental re-dated under the same confirmation (new pickup date)
    changes the marker key -> old events delete, new events create; nothing outside
    the booking is a delete candidate."""
    original = load_fixture("cars/fixtures/slc_den_oneway.json")
    moved = copy.deepcopy(original)
    moved["rentals"][0]["pickup_date"] = "2026-08-06"
    moved["rentals"][0]["return_date"] = "2026-08-10"

    existing = _as_existing(cars_mod.build_events(original, cars_profile))
    new = cars_mod.build_events(moved, cars_profile)
    plan = cars_mod.plan_reconcile(new["events"], existing)

    assert plan["to_update"] == []
    assert len(plan["to_create"]) == 3
    assert len(plan["to_delete"]) == 3


def test_extended_rental_same_pickup_updates_in_place(cars_mod, cars_profile, load_fixture):
    """A rental extended from 4 to 6 days but with the SAME pickup date/city keeps
    its marker key -> all three events update in place, nothing duplicates."""
    original = load_fixture("cars/fixtures/slc_den_oneway.json")
    extended = copy.deepcopy(original)
    extended["rentals"][0]["return_date"] = "2026-08-10"

    existing = _as_existing(cars_mod.build_events(original, cars_profile))
    new = cars_mod.build_events(extended, cars_profile)
    plan = cars_mod.plan_reconcile(new["events"], existing)

    assert len(plan["to_update"]) == 3
    assert plan["to_create"] == []
    assert plan["to_delete"] == []


def test_cancelled_rental_deletes_all(cars_mod, cars_profile, load_fixture):
    existing = _as_existing(cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile))
    new = cars_mod.build_events({"rentals": []}, cars_profile)
    plan = cars_mod.plan_reconcile(new["events"], existing)
    assert plan["to_create"] == []
    assert plan["to_update"] == []
    assert len(plan["to_delete"]) == 3


def test_delete_guardrail_default_skips_deletes(cars_mod):
    plan = {"to_delete": ["a", "b"]}
    verdict = cars_mod.delete_guardrail(plan, {})  # allow_deletes defaults false
    assert verdict["action"] == "skip_deletes"


def test_delete_guardrail_aborts_over_cap(cars_mod):
    plan = {"to_delete": ["a", "b", "c"]}
    verdict = cars_mod.delete_guardrail(plan, {"allow_deletes": True, "max_deletes_per_run": 2})
    assert verdict["action"] == "abort_run"
    assert verdict["stop"] is True


def test_delete_guardrail_proceeds_within_cap(cars_mod):
    plan = {"to_delete": ["a"]}
    verdict = cars_mod.delete_guardrail(plan, {"allow_deletes": True, "max_deletes_per_run": 5})
    assert verdict["action"] == "proceed"


def test_delete_guardrail_empty_deletes_proceeds(cars_mod):
    assert cars_mod.delete_guardrail({"to_delete": []}, {})["action"] == "proceed"


def test_delete_guardrail_marker_only_skips_deletes(cars_mod):
    verdict = cars_mod.delete_guardrail({"to_delete": ["a"]},
                                        {"allow_deletes": True, "updates_via_marker_only": True})
    assert verdict["action"] == "skip_deletes"


def test_reconcile_drops_foreign_markers_from_delete_scope(cars_mod, cars_profile, load_fixture):
    """Defense-in-depth: even if a caller over-gathers a flight/lodging event into
    `existing`, plan_reconcile must never emit its id in to_delete (domain guard)."""
    new = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    existing = [
        {"marker": "[ttc:UA5:2026-08-04:SLC]:from", "event_id": "flight-leg"},  # foreign
        {"marker": "[ttc:lodging:DENVER:2026-08-04]:stay", "event_id": "stay"},  # foreign
        {"marker": "[ttc:car:SALTLAKECITY:2026-07-01]:span", "event_id": "old-car"},  # ours, stale
    ]
    plan = cars_mod.plan_reconcile(new["events"], existing)
    assert plan["to_delete"] == ["old-car"]  # only the car event, never the flight/lodging


def test_bridge_refuses_to_adopt_flight_events(cars_mod):
    """The domain guard keeps the car legacy bridge from adopting a FLIGHT event that
    shares the confirmation string — the cross-domain hazard."""
    calendar = [
        {"marker": "[ttc:UA5:2026-08-04:SLC]", "event_id": "flight-1",
         "body": "Confirmation: H3ZQ9X\n[ttc:UA5:2026-08-04:SLC]"},
        {"marker": "[ttc:car:SALTLAKECITY:2026-08-04]:span", "event_id": "car-1",
         "body": "Confirmation: H3ZQ9X\n[ttc:car:SALTLAKECITY:2026-08-04]"},
    ]
    existing, skip = cars_mod.gather_legacy_existing(calendar, "H3ZQ9X")
    ids = {e["event_id"] for e in existing}
    assert "flight-1" not in ids
    assert "car-1" in ids


def test_plan_cli_emits_reconcile_actions(tmp_path, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["existing"] = [{"marker": "[ttc:car:SALTLAKECITY:2026-07-01]:span", "event_id": "old-span"}]
    input_path = tmp_path / "reconcile_input.json"
    input_path.write_text(json.dumps(data))

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_path), "--config", str(CONFIG), "--plan"],
        capture_output=True, text=True, check=True,
    )
    out = json.loads(proc.stdout)
    assert out["booking_tag"] == "[ttc:booking:car:H3ZQ9X]"
    assert out["plan"]["to_delete"] == ["old-span"]
    assert len(out["plan"]["to_create"]) == 3
