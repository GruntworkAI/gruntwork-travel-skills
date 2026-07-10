"""Characterization of build_lodging_events.py current output (U7).

Locks the event count, markers, and body construction. The booking-tag assertions
below reflect the post-port state (U7 adds the tag); if you are reading this as the
pre-port characterization, the only intended change is the appended tag line.
"""

BASE = "[ttc:lodging:SALTLAKECITY:2026-08-11]"
EXPECTED_MARKERS = [f"{BASE}:stay", f"{BASE}:in", f"{BASE}:out"]


def _descriptions(result):
    return [e["write"]["description"] for e in result["events"]]


def test_hotel_stay_count_and_markers(lodging_mod, lodging_profile, load_fixture):
    data = load_fixture("lodging/fixtures/hotel_stay.json")
    result = lodging_mod.build_events(data, lodging_profile)
    assert result["expected_count"] == 3
    assert result["markers"] == EXPECTED_MARKERS
    assert [e["kind"] for e in result["events"]] == ["stay", "checkin", "checkout"]


def test_hotel_stay_bodies_have_confirmation_marker_and_booking_tag(lodging_mod, lodging_profile, load_fixture):
    data = load_fixture("lodging/fixtures/hotel_stay.json")
    result = lodging_mod.build_events(data, lodging_profile)
    # U7: every lodging event body is Confirmation + base marker + the booking tag.
    # (The body uses the base marker, not the per-event suffixed one.)
    for desc in _descriptions(result):
        assert desc == f"Confirmation: HIL789\n{BASE}\n[ttc:booking:lodging:HIL789]"
