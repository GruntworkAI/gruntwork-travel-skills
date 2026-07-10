"""Characterization of build_events.py current output (U1).

Locks the event count, marker list, and body construction BEFORE the booking tag
(U2) is added, so later units can't silently regress event construction. When U2
adds the additive `[ttc:booking:flight:{LOCATOR}]` token, the body assertions here
update in exactly one way (the appended tag line) — nothing else should drift.
"""

# A round trip = two single-segment journeys; each journey emits a to/apt/flight/
# curb/from quintet, so 10 events total. Markers key on airline+flight#+date+origin.
EXPECTED_MARKERS_ALX = [
    "[ttc:UA5501:2026-08-10:ALX]:to",
    "[ttc:UA5501:2026-08-10:ALX]:apt",
    "[ttc:UA5501:2026-08-10:ALX]",
    "[ttc:UA5501:2026-08-10:ALX]:curb",
    "[ttc:UA5501:2026-08-10:ALX]:from",
    "[ttc:UA5502:2026-08-14:ASE]:to",
    "[ttc:UA5502:2026-08-14:ASE]:apt",
    "[ttc:UA5502:2026-08-14:ASE]",
    "[ttc:UA5502:2026-08-14:ASE]:curb",
    "[ttc:UA5502:2026-08-14:ASE]:from",
]


def test_alx_ase_event_count_and_markers(flights_mod, flights_profile, load_fixture):
    data = load_fixture("flights/fixtures/alx_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    assert result["expected_count"] == 10
    assert len(result["events"]) == 10
    assert result["markers"] == EXPECTED_MARKERS_ALX
    # Two segments 4 days apart at the same airport = a journey boundary, not a
    # layover, so no ambiguity warning fires.
    assert result["warnings"] == []


def test_alx_ase_flight_bodies_have_confirmation_marker_and_booking_tag(flights_mod, flights_profile, load_fixture):
    data = load_fixture("flights/fixtures/alx_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    flights = [e for e in result["events"] if e["kind"] == "flight"]
    assert len(flights) == 2
    for e in flights:
        # U2: a flight body is Confirmation + marker + the additive booking tag.
        assert e["body"] == f"Confirmation: TR7XQ2\n{e['marker']}\n[ttc:booking:flight:TR7XQ2]"


def test_alx_ase_derived_bodies_are_marker_plus_booking_tag(flights_mod, flights_profile, load_fixture):
    data = load_fixture("flights/fixtures/alx_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    derived = [e for e in result["events"] if e["kind"] != "flight"]
    assert len(derived) == 8
    for e in derived:
        # U2: derived legs carry their marker + the booking tag. NOTE for U5: the
        # PNR/Confirmation line lives only on flight bodies, so the legacy
        # PNR-in-body bridge finds the flight event, not these derived legs.
        assert e["body"] == f"{e['marker']}\n[ttc:booking:flight:TR7XQ2]"


def test_write_description_embeds_body(flights_mod, flights_profile, load_fixture):
    """The calendar-written text (write.description) carries the body verbatim,
    so a booking tag added to body in U2 lands on the real event and is searchable."""
    data = load_fixture("flights/fixtures/alx_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    for e in result["events"]:
        assert e["body"] in e["write"]["description"]


def test_lax_slc_markers_do_not_overlap_alx_ase(flights_mod, flights_profile, load_fixture):
    """The golden rebooking premise (AE1): same PNR, ZERO marker overlap between
    the original and the rebooked itinerary."""
    alx = flights_mod.build_events(
        load_fixture("flights/fixtures/alx_ase_roundtrip.json"), flights_profile)
    lax = flights_mod.build_events(
        load_fixture("flights/fixtures/lax_slc_roundtrip.json"), flights_profile)
    assert set(alx["markers"]).isdisjoint(set(lax["markers"]))
    # Both itineraries are the same booking — the PNR is carried in each flight set.
    for result in (alx, lax):
        assert all(
            "Confirmation: TR7XQ2" in e["body"]
            for e in result["events"] if e["kind"] == "flight"
        )
