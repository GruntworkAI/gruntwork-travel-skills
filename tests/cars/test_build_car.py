"""U1: cars event construction — span/pickup/return shape, marker grammar,
one-way locations, return cushion, loyalty injection, locator ladder.
"""

import copy


def _by_kind(result):
    return {e["kind"]: e for e in result["events"]}


def test_oneway_shape_and_locations(cars_mod, cars_profile, load_fixture):
    """Covers AE1. One-way SLC->DEN: span Tue-Fri (exclusive end Sat), pickup at
    SLC, return at DEN with the 3:00 PM deadline in its body."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    ev = _by_kind(result)

    assert result["expected_count"] == 3
    span, pickup, ret = ev["span"], ev["pickup"], ev["return"]

    # Span: all-day, exclusive end = return + 1.
    assert span["write"]["allDay"] is True
    assert span["write"]["startTime"] == "2026-08-04T00:00:00"
    assert span["write"]["endTime"] == "2026-08-09T00:00:00"
    assert span["title"] == "Salt Lake City — Hertz"

    # Pickup at SLC, return at DEN (one-way: each names its own location).
    assert pickup["write"]["location"] == "SLC Airport"
    assert pickup["write"]["startTime"] == "2026-08-04T10:30:00"
    assert pickup["write"]["endTime"] == "2026-08-04T11:00:00"
    assert "Salt Lake City" in pickup["title"]

    assert ret["write"]["location"] == "DEN Airport"
    assert "Denver" in ret["title"]
    # No cushion -> return event sits at the deadline.
    assert ret["write"]["startTime"] == "2026-08-08T15:00:00"
    assert "Return by 15:00" in ret["write"]["description"]


def test_marker_grammar_and_suffixes(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    assert result["markers"] == [
        "[ttc:car:SALTLAKECITY:2026-08-04]:span",
        "[ttc:car:SALTLAKECITY:2026-08-04]:pickup",
        "[ttc:car:SALTLAKECITY:2026-08-04]:return",
    ]


def test_return_cushion_shifts_start_and_notes_it(cars_mod, cars_profile, load_fixture):
    """Covers AE2. return_cushion_min 45, 15:00 return -> event starts 14:15,
    body still states the 15:00 return-by, and it is surfaced in needs_input."""
    profile = dict(cars_profile, return_cushion_min=45)
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), profile)
    ret = _by_kind(result)["return"]
    assert ret["write"]["startTime"] == "2026-08-08T14:15:00"
    assert ret["write"]["endTime"] == "2026-08-08T14:45:00"
    assert "Return by 15:00" in ret["write"]["description"]
    assert any("moved 45 min earlier" in n for n in result["needs_input"])


def test_no_cushion_has_no_needs_input_note(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    assert result["needs_input"] == []


def test_cushion_clamps_to_midnight(cars_mod, cars_profile, load_fixture):
    """A cushion larger than the return time floors at 00:00, never crossing to the
    previous day."""
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["return_time"] = "00:20"
    profile = dict(cars_profile, return_cushion_min=45)
    result = cars_mod.build_events(data, profile)
    ret = _by_kind(result)["return"]
    assert ret["write"]["startTime"] == "2026-08-08T00:00:00"


def test_roundtrip_uses_pickup_city_for_both(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_roundtrip.json"), cars_profile)
    ev = _by_kind(result)
    assert ev["span"]["title"] == "Salt Lake City — Avis"
    # No return_city/location -> falls back to pickup city.
    assert "Salt Lake City" in ev["return"]["title"]
    assert ev["return"]["write"]["location"] == "SLC Airport"


def test_loyalty_from_config_matches_company(cars_mod, cars_profile, load_fixture):
    profile = dict(cars_profile, loyalty=["Avis Preferred:9", "Hertz Gold Plus Rewards:1234567"])
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), profile)
    body = result["events"][0]["write"]["description"]
    assert "Loyalty: Hertz Gold Plus Rewards:1234567" in body


def test_loyalty_no_match_omits_line(cars_mod, cars_profile, load_fixture):
    profile = dict(cars_profile, loyalty=["Avis Preferred:9"])
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), profile)
    assert all("Loyalty:" not in e["write"]["description"] for e in result["events"])


def test_loyalty_matches_on_word_boundary_not_substring(cars_mod, cars_profile, load_fixture):
    """A company name that is a substring of an unrelated program word must NOT
    match: National (Car Rental) vs an 'International Emerald Club' entry."""
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["company"] = "National"
    profile = dict(cars_profile, loyalty=["International Emerald Club:0007"])
    result = cars_mod.build_events(data, profile)
    assert all("Loyalty:" not in e["write"]["description"] for e in result["events"])
    # ...but a real National entry still matches.
    profile2 = dict(cars_profile, loyalty=["National Emerald Club:1234"])
    result2 = cars_mod.build_events(data, profile2)
    assert "Loyalty: National Emerald Club:1234" in result2["events"][0]["write"]["description"]


def test_loyalty_lands_on_all_three_events(cars_mod, cars_profile, load_fixture):
    profile = dict(cars_profile, loyalty=["Hertz Gold:1"])
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), profile)
    assert all("Loyalty: Hertz Gold:1" in e["write"]["description"] for e in result["events"])


def test_per_rental_loyalty_overrides_config(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["loyalty"] = "Hertz Manual:0001"
    profile = dict(cars_profile, loyalty=["Hertz Gold Plus Rewards:1234567"])
    result = cars_mod.build_events(data, profile)
    body = result["events"][0]["write"]["description"]
    assert "Loyalty: Hertz Manual:0001" in body
    assert "Gold Plus" not in body


def test_expected_count_markers_and_booking_tag(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    assert result["expected_count"] == 3
    assert len(result["markers"]) == 3
    assert result["booking_tag"] == "[ttc:booking:car:H3ZQ9X]"
    assert all("[ttc:booking:car:H3ZQ9X]" in e["write"]["description"] for e in result["events"])


def test_confirmation_normalized_into_locator(cars_mod, cars_profile, load_fixture):
    """The roundtrip fixture's 'av 1234' confirmation normalizes (upper + no space)."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_roundtrip.json"), cars_profile)
    assert result["booking_tag"] == "[ttc:booking:car:AV1234]"


def test_user_named_locator_helper(cars_mod):
    """The runtime slugs a user-supplied trip name into `u-{slug}` before passing it
    as booking_locator (the SKILL.md ladder's job, mirroring lodging)."""
    assert cars_mod.user_named_locator("Summer Roadtrip") == "u-summer-roadtrip"


def test_explicit_u_locator_passes_through(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0].pop("confirmation")
    data["booking_locator"] = "u-summer-roadtrip"
    result = cars_mod.build_events(data, cars_profile)
    assert result["booking_tag"] == "[ttc:booking:car:u-summer-roadtrip]"


def test_explicit_record_locator_is_normalized(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0].pop("confirmation")
    data["booking_locator"] = "h3z q9x"
    result = cars_mod.build_events(data, cars_profile)
    assert result["booking_tag"] == "[ttc:booking:car:H3ZQ9X]"


def test_no_locator_means_no_tag(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0].pop("confirmation")
    result = cars_mod.build_events(data, cars_profile)
    assert result["booking_tag"] is None
    assert all("ttc:booking" not in e["write"]["description"] for e in result["events"])


def test_invalid_timezone_raises(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["tz"] = "Mars/Phobos"
    try:
        cars_mod.build_events(data, cars_profile)
        assert False, "expected ValueError on bad timezone"
    except ValueError as e:
        assert "Mars/Phobos" in str(e)


def test_return_before_pickup_warns(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["return_date"] = "2026-08-01"
    result = cars_mod.build_events(data, cars_profile)
    assert any("before pickup" in w for w in result["warnings"])


def test_negative_cushion_is_clamped_to_zero(cars_mod, cars_profile, load_fixture):
    """A negative cushion must not push the return later or wrap the time; it
    clamps to 0 (no shift, no needs_input note)."""
    profile = dict(cars_profile, return_cushion_min=-30)
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), profile)
    ret = _by_kind(result)["return"]
    assert ret["write"]["startTime"] == "2026-08-08T15:00:00"
    assert result["needs_input"] == []


def test_late_night_pickup_end_rolls_to_next_day(cars_mod, cars_profile, load_fixture):
    """A 23:45 pickup ends 00:15 the NEXT day, not 00:15 the same day (which
    would be end < start and rejected by calendar backends)."""
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["pickup_time"] = "23:45"
    result = cars_mod.build_events(data, cars_profile)
    pickup = _by_kind(result)["pickup"]
    assert pickup["write"]["startTime"] == "2026-08-04T23:45:00"
    assert pickup["write"]["endTime"] == "2026-08-05T00:15:00"


def test_late_night_return_end_rolls_to_next_day(cars_mod, cars_profile, load_fixture):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["return_time"] = "23:50"
    result = cars_mod.build_events(data, cars_profile)
    ret = _by_kind(result)["return"]
    assert ret["write"]["startTime"] == "2026-08-08T23:50:00"
    assert ret["write"]["endTime"] == "2026-08-09T00:20:00"


def test_degenerate_user_locator_yields_no_tag(cars_mod, cars_profile, load_fixture):
    """A bare 'u-' (no slug payload) must not emit a collidable blank tag."""
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0].pop("confirmation")
    data["booking_locator"] = "u-"
    result = cars_mod.build_events(data, cars_profile)
    assert result["booking_tag"] is None


def test_whitespace_confirmation_yields_no_tag(cars_mod, cars_profile, load_fixture):
    """A whitespace-only confirmation normalizes to '' and must not emit a blank
    '[ttc:booking:car:]' tag that could collide across bookings."""
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    data["rentals"][0]["confirmation"] = "   "
    result = cars_mod.build_events(data, cars_profile)
    assert result["booking_tag"] is None


def test_empty_rentals_builds_nothing(cars_mod, cars_profile):
    result = cars_mod.build_events({"rentals": []}, cars_profile)
    assert result["events"] == []
    assert result["expected_count"] == 0
    assert result["booking_tag"] is None


def _two_rentals(load_fixture, second_conf="AV5678"):
    data = copy.deepcopy(load_fixture("cars/fixtures/slc_den_oneway.json"))
    second = copy.deepcopy(data["rentals"][0])
    second.update(company="Avis", pickup_city="Denver", pickup_location="DEN Airport",
                  return_city="Denver", return_location="DEN Airport",
                  pickup_date="2026-08-10", return_date="2026-08-12", confirmation=second_conf)
    data["rentals"].append(second)
    return data


def test_multi_rental_builds_six_events(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(_two_rentals(load_fixture), cars_profile)
    assert result["expected_count"] == 6
    assert len(result["markers"]) == 6


def test_multi_rental_same_confirmation_single_tag(cars_mod, cars_profile, load_fixture):
    result = cars_mod.build_events(_two_rentals(load_fixture, second_conf="H3ZQ9X"), cars_profile)
    assert result["booking_tag"] == "[ttc:booking:car:H3ZQ9X]"


def test_multi_rental_different_confirmations_no_tag(cars_mod, cars_profile, load_fixture):
    """Two rentals with distinct confirmations have no single locator -> no tag,
    reconcile falls back to per-rental marker only."""
    result = cars_mod.build_events(_two_rentals(load_fixture), cars_profile)
    assert result["booking_tag"] is None


def _car_marker_in_body(body):
    """The [ttc:car:...] marker line from an event body (not the booking tag)."""
    for line in body.splitlines():
        if line.startswith("[ttc:car:"):
            return line
    return None


def test_each_body_carries_its_own_suffixed_marker(cars_mod, cars_profile, load_fixture):
    """Self-identifying bodies (Path-B F1): each event's body embeds its OWN
    suffixed marker, so a reconcile gather reads it literally with no kind-inference.
    A model that re-composes descriptions can't produce an inconsistent set."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    by = {e["kind"]: e for e in result["events"]}
    assert _car_marker_in_body(by["span"]["write"]["description"]) == "[ttc:car:SALTLAKECITY:2026-08-04]:span"
    assert _car_marker_in_body(by["pickup"]["write"]["description"]) == "[ttc:car:SALTLAKECITY:2026-08-04]:pickup"
    assert _car_marker_in_body(by["return"]["write"]["description"]) == "[ttc:car:SALTLAKECITY:2026-08-04]:return"
    # every body still carries the booking tag on its own line
    assert all("[ttc:booking:car:H3ZQ9X]" in e["write"]["description"] for e in result["events"])


def test_reconcile_from_body_markers_is_idempotent(cars_mod, cars_profile, load_fixture):
    """End-to-end idempotency of the self-identifying design: gather `existing` by
    reading the marker LITERALLY from each event body (as a no-script runtime does),
    then reconcile a re-paste -> all updates, nothing churns."""
    result = cars_mod.build_events(load_fixture("cars/fixtures/slc_den_oneway.json"), cars_profile)
    existing = [
        {"marker": _car_marker_in_body(e["write"]["description"]), "event_id": f"evt-{i}"}
        for i, e in enumerate(result["events"])
    ]
    plan = cars_mod.plan_reconcile(result["events"], existing)
    assert len(plan["to_update"]) == 3
    assert plan["to_create"] == []
    assert plan["to_delete"] == []
