"""U2: flights-seam advisory — classify a flight ground leg and detect overlap with
a car pickup/return window. Advisory only: cars never writes/edits/deletes a flight
event, so the flight id appears in no reconcile plan.
"""

import copy


def _flight_leg(marker, summary, start, end):
    return {"marker": marker, "summary": summary, "start": start, "end": end}


def test_is_flight_ground_leg_classification(cars_mod):
    assert cars_mod.is_flight_ground_leg("[ttc:AA100:2026-08-04:LAX]:to")
    assert cars_mod.is_flight_ground_leg("[ttc:UA5:2026-08-04:SLC]:from")
    # A bare flight segment (no :to/:from) is a flight, not a ground leg.
    assert not cars_mod.is_flight_ground_leg("[ttc:UA5:2026-08-04:SLC]")
    # Other domains never match.
    assert not cars_mod.is_flight_ground_leg("[ttc:car:SALTLAKECITY:2026-08-04]:pickup")
    assert not cars_mod.is_flight_ground_leg("[ttc:lodging:ASPEN:2026-08-11]:in")
    assert not cars_mod.is_flight_ground_leg("[ttc:booking:car:H3ZQ9X]")


def test_overlap_at_pickup_surfaces_advisory(cars_mod, cars_profile, load_fixture):
    """Covers AE4. Flights wrote 'Travel from SLC' 10:45-11:45; the rental pickup is
    SLC 10:30-11:00 -> one advisory naming that flight event, per-trip options only,
    and no global-config change suggested. The flight id is never a write target."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    calendar = [
        _flight_leg("[ttc:UA5:2026-08-04:SLC]:from", "Travel from SLC (Uber) to Home",
                    "2026-08-04T10:45:00", "2026-08-04T11:45:00"),
    ]
    advisories = cars_mod.flag_flight_overlaps(result["events"], calendar)
    assert len(advisories) == 1
    adv = advisories[0]
    assert adv["car_kind"] == "pickup"
    assert "Travel from SLC" in adv["flight_event"]
    assert len(adv["options"]) == 3
    # R12: no option tells the user to change the global ground_transport_mode as the fix.
    blob = " ".join(adv["options"]).lower()
    assert "per-trip" in blob or "self-drive" in blob
    assert not any(o.lower().startswith("change ground_transport_mode") for o in adv["options"])


def test_no_overlap_returns_empty(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    calendar = [
        _flight_leg("[ttc:UA5:2026-08-04:SLC]:from", "Travel from SLC",
                    "2026-08-04T06:00:00", "2026-08-04T07:00:00"),
    ]
    assert cars_mod.flag_flight_overlaps(result["events"], calendar) == []


def test_return_window_overlap_detected(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    # Return is 2026-08-08 15:00-15:30 at DEN; a flight ground leg overlapping it.
    calendar = [
        _flight_leg("[ttc:AA9:2026-08-08:DEN]:to", "Travel to DEN (Uber)",
                    "2026-08-08T15:10:00", "2026-08-08T16:00:00"),
    ]
    advisories = cars_mod.flag_flight_overlaps(result["events"], calendar)
    assert len(advisories) == 1
    assert advisories[0]["car_kind"] == "return"


def test_non_ground_leg_flight_event_is_ignored(cars_mod, cars_profile, load_fixture):
    """A bare flight segment overlapping the pickup window is NOT a ground leg, so no
    advisory fires (cars only warns about the airport RIDE, which it would duplicate)."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    calendar = [
        _flight_leg("[ttc:UA5:2026-08-04:SLC]", "UA5 SLC->DEN",
                    "2026-08-04T10:30:00", "2026-08-04T12:30:00"),
    ]
    assert cars_mod.flag_flight_overlaps(result["events"], calendar) == []


def test_plan_cli_emits_flight_overlaps(cars_mod, cars_profile, load_fixture, tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path

    plugin_root = Path(__file__).resolve().parents[2] / "plugins" / "gruntwork-travel-skills"
    script = plugin_root / "skills/cars-to-calendar/scripts/build_car_events.py"
    config = plugin_root / "config.example.json"

    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["calendar_events"] = [
        {"marker": "[ttc:UA5:2026-08-04:SLC]:from", "summary": "Travel from SLC",
         "start": "2026-08-04T10:45:00", "end": "2026-08-04T11:45:00"},
    ]
    input_path = tmp_path / "seam_input.json"
    input_path.write_text(json.dumps(data))

    proc = subprocess.run(
        [sys.executable, str(script), "--input", str(input_path), "--config", str(config), "--plan"],
        capture_output=True, text=True, check=True,
    )
    out = json.loads(proc.stdout)
    assert len(out["flight_overlaps"]) == 1
    assert out["flight_overlaps"][0]["car_kind"] == "pickup"
