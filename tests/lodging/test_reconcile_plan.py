"""U7: lodging booking tag + reconcile diff engine (ported from flights).

Confirms tag parity (Tier 1 own confirmation, Tier 2 hybrid anchored to a flight
PNR, no-confirmation fallback) and that the diff engine behaves identically for a
moved stay, an idempotent re-run, and a cancellation.
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
SCRIPT = PLUGIN_ROOT / "skills/lodging-to-calendar/scripts/build_lodging_events.py"
CONFIG = PLUGIN_ROOT / "config.example.json"


def _as_existing(build_result):
    return [
        {"marker": e["marker"], "event_id": f"evt-{i}"}
        for i, e in enumerate(build_result["events"])
    ]


def test_tier1_own_confirmation_tags_every_event(lodging_mod, lodging_profile, load_fixture):
    result = lodging_mod.build_events(load_fixture("lodging/fixtures/hotel_stay.json"), lodging_profile)
    assert result["booking_tag"] == "[ttc:booking:lodging:HIL789]"
    assert all("[ttc:booking:lodging:HIL789]" in e["write"]["description"] for e in result["events"])


def test_tier2_hybrid_anchors_to_flight_pnr(lodging_mod, lodging_profile, load_fixture):
    """A stay with no own confirmation, anchored to the trip's flight PNR: same root
    locator as the flight, but the `lodging` domain keeps the delete scopes disjoint."""
    data = copy.deepcopy(load_fixture("lodging/fixtures/hotel_stay.json"))
    for r in data["reservations"]:
        r.pop("confirmation", None)
    data["booking_locator"] = "TR7XQ2"  # the flight's root PNR, offered via Resolution B
    result = lodging_mod.build_events(data, lodging_profile)
    assert result["booking_tag"] == "[ttc:booking:lodging:TR7XQ2]"


def test_no_confirmation_means_no_tag(lodging_mod, lodging_profile, load_fixture):
    data = copy.deepcopy(load_fixture("lodging/fixtures/hotel_stay.json"))
    for r in data["reservations"]:
        r.pop("confirmation", None)
    result = lodging_mod.build_events(data, lodging_profile)
    assert result["booking_tag"] is None
    assert all("ttc:booking" not in e["write"]["description"] for e in result["events"])


def test_moved_stay_deletes_old_creates_new(lodging_mod, lodging_profile, load_fixture):
    """A stay moved to a different check-in date changes the marker -> old events
    delete, new events create (no orphan)."""
    original = load_fixture("lodging/fixtures/hotel_stay.json")
    moved = copy.deepcopy(original)
    moved["reservations"][0]["checkin_date"] = "2026-08-12"

    existing = _as_existing(lodging_mod.build_events(original, lodging_profile))
    new = lodging_mod.build_events(moved, lodging_profile)

    plan = lodging_mod.plan_reconcile(new["events"], existing)
    assert plan["to_update"] == []
    assert len(plan["to_create"]) == 3
    assert len(plan["to_delete"]) == 3


def test_same_stay_re_run_is_all_update(lodging_mod, lodging_profile, load_fixture):
    result = lodging_mod.build_events(load_fixture("lodging/fixtures/hotel_stay.json"), lodging_profile)
    plan = lodging_mod.plan_reconcile(result["events"], _as_existing(result))
    assert len(plan["to_update"]) == 3
    assert plan["to_create"] == []
    assert plan["to_delete"] == []


def test_cancelled_stay_deletes_all(lodging_mod, lodging_profile, load_fixture):
    """The stay is cancelled (no reservations in the new input) -> all events delete."""
    existing = _as_existing(lodging_mod.build_events(load_fixture("lodging/fixtures/hotel_stay.json"), lodging_profile))
    new = lodging_mod.build_events({"reservations": []}, lodging_profile)
    plan = lodging_mod.plan_reconcile(new["events"], existing)
    assert plan["to_create"] == []
    assert plan["to_update"] == []
    assert len(plan["to_delete"]) == 3


def test_lodging_bridge_refuses_to_adopt_flight_events(lodging_mod):
    """The domain guard keeps the lodging legacy bridge from adopting FLIGHT events
    that share the locator string — the core Tier-2 cross-domain hazard."""
    calendar = [
        {"marker": "[ttc:UA5501:2026-08-10:ALX]", "event_id": "flight-1",
         "body": "Confirmation: TR7XQ2\n[ttc:UA5501:2026-08-10:ALX]"},
        {"marker": "[ttc:lodging:ASPEN:2026-08-11]:stay", "event_id": "stay-1",
         "body": "Confirmation: TR7XQ2\n[ttc:lodging:ASPEN:2026-08-11]"},
    ]
    existing, skip = lodging_mod.gather_legacy_existing(calendar, "TR7XQ2")
    ids = {e["event_id"] for e in existing}
    assert "flight-1" not in ids   # never adopt the flight from a lodging reconcile
    assert "stay-1" in ids         # only our own lodging event


def test_lodging_explicit_locator_is_canonicalized(lodging_mod, lodging_profile, load_fixture):
    data = copy.deepcopy(load_fixture("lodging/fixtures/hotel_stay.json"))
    for r in data["reservations"]:
        r.pop("confirmation", None)
    data["booking_locator"] = "tr7 xq2"
    result = lodging_mod.build_events(data, lodging_profile)
    assert result["booking_tag"] == "[ttc:booking:lodging:TR7XQ2]"


def test_plan_cli_emits_reconcile_actions(tmp_path, load_fixture):
    data = copy.deepcopy(load_fixture("lodging/fixtures/hotel_stay.json"))
    data["existing"] = [{"marker": "[ttc:lodging:SALTLAKECITY:2026-07-01]:stay", "event_id": "old-stay"}]
    input_path = tmp_path / "reconcile_input.json"
    input_path.write_text(json.dumps(data))

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_path), "--config", str(CONFIG), "--plan"],
        capture_output=True, text=True, check=True,
    )
    out = json.loads(proc.stdout)
    assert out["booking_tag"] == "[ttc:booking:lodging:HIL789]"
    assert out["plan"]["to_delete"] == ["old-stay"]
    assert len(out["plan"]["to_create"]) == 3
