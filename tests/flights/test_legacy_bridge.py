"""U5: legacy bridge — adopt events written before the booking tag existed.

When a booking-tag search comes up empty but a locator is known, the skill finds
the booking's legacy events by the PNR in their body, gathers their derived legs by
shared marker base, and feeds them to plan_reconcile (the update path backfills the
tag). Foreign matches (fromGmail) are surfaced, never auto-adopted.
"""


def _legacy_calendar(build_result):
    """Simulate a pre-tag calendar: strip the booking tag from every event body,
    as it would be for events written before U2."""
    events = []
    for i, e in enumerate(build_result["events"]):
        body = "\n".join(
            line for line in e["body"].splitlines() if not line.startswith("[ttc:booking:")
        )
        events.append({"marker": e["marker"], "event_id": f"evt-{i}", "body": body})
    return events


def test_base_marker_strips_derived_suffix(flights_mod):
    assert flights_mod.base_marker("[ttc:UA5:2026-08-10:LAX]:to") == "[ttc:UA5:2026-08-10:LAX]"
    assert flights_mod.base_marker("[ttc:UA5:2026-08-10:LAX]") == "[ttc:UA5:2026-08-10:LAX]"


def test_legacy_match_is_case_insensitive(flights_mod):
    body = "Confirmation: tr7xq2\n[ttc:UA5501:2026-08-10:LAX]"
    assert flights_mod.is_legacy_booking_event(body, "TR7XQ2") is True


def test_tagged_event_is_not_legacy(flights_mod):
    body = "Confirmation: TR7XQ2\n[ttc:UA5501:2026-08-10:LAX]\n[ttc:booking:flight:TR7XQ2]"
    assert flights_mod.is_legacy_booking_event(body, "TR7XQ2") is False


def test_legacy_total_rebooking_reconciles_as_a_unit(flights_mod, flights_profile, load_fixture):
    """AE1 via the bridge: legacy LAX events (marker + PNR, no booking tag) are found
    and gathered whole — flights by PNR, derived legs by marker base — so the LAX
    rebooking proposes remove-all-old / add-all-new."""
    old = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    lax = flights_mod.build_events(load_fixture("flights/fixtures/lax_slc_roundtrip.json"), flights_profile)
    legacy = _legacy_calendar(old)

    existing, skip = flights_mod.gather_legacy_existing(legacy, "TR7XQ2")

    assert skip == []
    assert len(existing) == 10  # 2 flights matched by PNR + their 8 derived legs

    plan = flights_mod.plan_reconcile(lax["events"], existing)
    assert len(plan["to_delete"]) == 10
    assert len(plan["to_create"]) == 10
    assert plan["to_update"] == []


def test_gmail_added_flight_is_surfaced_not_adopted(flights_mod, flights_profile, load_fixture):
    """A fromGmail match is skipped (surfaced for confirmation), and neither it nor
    its associated legs enter the auto-delete set."""
    old = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    legacy = _legacy_calendar(old)
    flight_idx = next(i for i, e in enumerate(old["events"]) if e["kind"] == "flight")
    legacy[flight_idx]["event_type"] = "fromGmail"

    existing, skip = flights_mod.gather_legacy_existing(legacy, "TR7XQ2")

    assert len(skip) == 1
    assert skip[0]["event_id"] == f"evt-{flight_idx}"
    assert all(e.get("event_type") != "fromGmail" for e in existing)
    # Only the other journey's events are safely adopted.
    assert len(existing) == 5


def test_foreign_domain_event_sharing_the_locator_is_not_adopted(flights_mod, flights_profile, load_fixture):
    """A lodging event whose body carries the same confirmation string (a cross-domain
    locator collision, or the Tier-2 case) must NOT be adopted or delete-candidated by
    the flights bridge — the domain guard restores the cross-domain disjointness the
    tag search has by construction."""
    old = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    legacy = _legacy_calendar(old)
    # A hotel event on the same calendar that happens to share the PNR string.
    legacy.append({
        "marker": "[ttc:lodging:ASPEN:2026-08-10]:stay",
        "event_id": "hotel-1",
        "body": "Confirmation: TR7XQ2\n[ttc:lodging:ASPEN:2026-08-10]:stay",
    })
    existing, skip = flights_mod.gather_legacy_existing(legacy, "TR7XQ2")
    ids = {e["event_id"] for e in existing}
    assert "hotel-1" not in ids           # never adopted
    assert len(existing) == 10            # only the flight booking's own events
    assert all(e["event_id"] != "hotel-1" for e in skip)


def test_already_tagged_calendar_yields_no_legacy(flights_mod, flights_profile, load_fixture):
    """When events already carry the booking tag (the normal path, bridge skipped),
    nothing is treated as legacy."""
    old = flights_mod.build_events(load_fixture("flights/fixtures/lax_ase_roundtrip.json"), flights_profile)
    tagged = [
        {"marker": e["marker"], "event_id": f"e{i}", "body": e["body"]}
        for i, e in enumerate(old["events"])
    ]
    existing, skip = flights_mod.gather_legacy_existing(tagged, "TR7XQ2")
    assert existing == []
    assert skip == []
