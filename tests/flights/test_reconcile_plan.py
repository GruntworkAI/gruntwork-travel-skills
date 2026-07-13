"""U3: reconcile diff engine (plan_reconcile) + --plan CLI mode.

The engine diffs a freshly built event set against the booking's existing
calendar events (gathered by booking-tag search) and returns update/create/delete
actions. The headline case is the real LAX<->ASE -> LAX<->SLC rebooking (AE1).
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
SCRIPT = PLUGIN_ROOT / "skills/flights-to-calendar/scripts/build_events.py"
CONFIG = PLUGIN_ROOT / "config.example.json"


def _as_existing(build_result):
    """Turn a build result into the calendar's existing-events view:
    [{marker, event_id}], as a booking-tag search would return."""
    return [
        {"marker": e["marker"], "event_id": f"evt-{i}"}
        for i, e in enumerate(build_result["events"])
    ]


def test_ae1_total_rebooking_is_all_delete_all_create(flights_mod, flights_profile, load_fixture):
    """AE1: same PNR, zero marker overlap -> every old event deleted, every new
    event created, nothing updated."""
    lax_ase = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    lax_slc = flights_mod.build_events(load_fixture("flights/fixtures/lax_slc_roundtrip.json"), flights_profile)
    existing = _as_existing(lax_ase)

    plan = flights_mod.plan_reconcile(lax_slc["events"], existing)

    assert plan["to_update"] == []
    assert len(plan["to_create"]) == 10
    assert set(plan["to_delete"]) == {e["event_id"] for e in existing}
    assert len(plan["to_delete"]) == 10


def test_ae2_retime_to_another_day_moves_only_that_journey(flights_mod, flights_profile, load_fixture):
    """AE2: the return leg moves to a different day (marker changes); the outbound
    is untouched. The moved journey's old events delete, its new events create;
    the outbound journey updates in place."""
    original = load_fixture("flights/fixtures/lax_ase_roundtrip.json")
    moved = copy.deepcopy(original)
    moved["segments"][1]["depart_local"] = "2026-08-16T15:00:00"
    moved["segments"][1]["arrive_local"] = "2026-08-16T18:30:00"

    existing = _as_existing(flights_mod.build_events(original, flights_profile))
    new = flights_mod.build_events(moved, flights_profile)

    plan = flights_mod.plan_reconcile(new["events"], existing)

    assert len(plan["to_update"]) == 5   # outbound quintet, markers unchanged
    assert len(plan["to_create"]) == 5   # return quintet, new date -> new markers
    assert len(plan["to_delete"]) == 5   # return quintet, old date -> orphaned
    # Updated events carry the matched existing event_id for in-place update.
    assert all("event_id" in e for e in plan["to_update"])


def test_ae3_cancellation_deletes_the_dropped_segment(flights_mod, flights_profile, load_fixture):
    """AE3: the return is cancelled (new itinerary has only the outbound). Its
    events delete; the surviving outbound updates."""
    original = load_fixture("flights/fixtures/lax_ase_roundtrip.json")
    cancelled = copy.deepcopy(original)
    cancelled["segments"] = cancelled["segments"][:1]  # drop the return

    existing = _as_existing(flights_mod.build_events(original, flights_profile))
    new = flights_mod.build_events(cancelled, flights_profile)

    plan = flights_mod.plan_reconcile(new["events"], existing)

    assert len(plan["to_update"]) == 5
    assert plan["to_create"] == []
    assert len(plan["to_delete"]) == 5


def test_same_itinerary_is_all_update(flights_mod, flights_profile, load_fixture):
    """Re-running an unchanged itinerary updates in place — never duplicates,
    never deletes (idempotency preserved)."""
    data = load_fixture("flights/fixtures/lax_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    existing = _as_existing(result)

    plan = flights_mod.plan_reconcile(result["events"], existing)

    assert len(plan["to_update"]) == 10
    assert plan["to_create"] == []
    assert plan["to_delete"] == []


def test_empty_existing_is_all_create(flights_mod, flights_profile, load_fixture):
    """First write of a booking: nothing on the calendar yet -> all create, no delete."""
    result = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    plan = flights_mod.plan_reconcile(result["events"], [])
    assert len(plan["to_create"]) == 10
    assert plan["to_update"] == []
    assert plan["to_delete"] == []


def test_deleted_flight_takes_its_derived_legs(flights_mod, flights_profile, load_fixture):
    """A dropped flight's derived legs (:to/:apt/:curb/:from) are deleted with it —
    their markers are equally absent from the new set."""
    original = load_fixture("flights/fixtures/lax_ase_roundtrip.json")
    cancelled = copy.deepcopy(original)
    cancelled["segments"] = cancelled["segments"][:1]

    build_original = flights_mod.build_events(original, flights_profile)
    existing = _as_existing(build_original)
    marker_by_id = {f"evt-{i}": e["marker"] for i, e in enumerate(build_original["events"])}
    new = flights_mod.build_events(cancelled, flights_profile)

    plan = flights_mod.plan_reconcile(new["events"], existing)

    deleted_markers = {marker_by_id[eid] for eid in plan["to_delete"]}
    # The return flight AND all four of its derived legs are in the delete set.
    assert "[ttc:UA5502:2026-08-14:ASE]" in deleted_markers
    for suffix in (":to", ":apt", ":curb", ":from"):
        assert f"[ttc:UA5502:2026-08-14:ASE]{suffix}" in deleted_markers


def test_plan_cli_emits_reconcile_actions(tmp_path, load_fixture):
    """The --plan CLI mode builds events and diffs them against `existing` in the
    input, emitting a `plan` block."""
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_slc_roundtrip.json"))
    # An old LAX event sits on the calendar under this booking; it must be deleted.
    data["existing"] = [{"marker": "[ttc:UA5501:2026-08-10:LAX]", "event_id": "old-flight-1"}]
    input_path = tmp_path / "reconcile_input.json"
    input_path.write_text(json.dumps(data))

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_path),
         "--config", str(CONFIG), "--plan"],
        capture_output=True, text=True, check=True,
    )
    out = json.loads(proc.stdout)

    assert out["booking_tag"] == "[ttc:booking:flight:TR7XQ2]"
    assert out["plan"]["to_delete"] == ["old-flight-1"]
    assert len(out["plan"]["to_create"]) == 10
    assert out["plan"]["to_update"] == []
