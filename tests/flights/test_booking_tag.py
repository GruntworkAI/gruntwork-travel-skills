"""U2: domain-namespaced booking tag on the flight event model.

Covers tag emission on every event, locator normalization, the no-locator
fallback (per-segment idempotency, no tag), and the explicit `booking_locator`
override seam that the U4 ladder uses for the hybrid / user-named tiers.
"""

import copy


def test_booking_tag_helper_is_domain_namespaced(flights_mod):
    assert flights_mod.booking_tag("flight", "ABC123") == "[ttc:booking:flight:ABC123]"
    assert flights_mod.booking_tag("lodging", "ABC123") == "[ttc:booking:lodging:ABC123]"
    # Bracket-terminated so a `contains` search for a shorter locator can't match:
    tag = flights_mod.booking_tag("flight", "ABC123")
    assert tag.endswith("]")
    assert "[ttc:booking:flight:ABC12]" not in tag


def test_normalize_locator_uppercases_and_strips_whitespace(flights_mod):
    assert flights_mod.normalize_locator("tr7xq2") == "TR7XQ2"
    assert flights_mod.normalize_locator("  ab 12 34 ") == "AB1234"


def test_every_event_carries_the_booking_tag(flights_mod, flights_profile, load_fixture):
    data = load_fixture("flights/fixtures/lax_ase_roundtrip.json")
    result = flights_mod.build_events(data, flights_profile)
    assert result["booking_tag"] == "[ttc:booking:flight:TR7XQ2]"
    # Tag on ALL events — flights and derived legs alike — so the whole booking
    # reconciles as a unit.
    assert all("[ttc:booking:flight:TR7XQ2]" in e["body"] for e in result["events"])
    assert all("[ttc:booking:flight:TR7XQ2]" in e["write"]["description"] for e in result["events"])


def test_lowercase_pnr_is_normalized_into_the_tag(flights_mod, flights_profile, load_fixture):
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    for seg in data["segments"]:
        seg["pnr"] = "tr7xq2"
    result = flights_mod.build_events(data, flights_profile)
    assert result["booking_tag"] == "[ttc:booking:flight:TR7XQ2]"


def test_no_pnr_means_no_booking_tag(flights_mod, flights_profile, load_fixture):
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    for seg in data["segments"]:
        seg.pop("pnr", None)
    result = flights_mod.build_events(data, flights_profile)
    # No determinable locator -> no tag; the skill falls back to per-segment
    # idempotency (marker-only), and bodies carry no booking token.
    assert result["booking_tag"] is None
    assert all("ttc:booking" not in e["body"] for e in result["events"])


def test_conflicting_pnrs_means_no_booking_tag(flights_mod, flights_profile, load_fixture):
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    data["segments"][0]["pnr"] = "AAA111"
    data["segments"][1]["pnr"] = "BBB222"
    result = flights_mod.build_events(data, flights_profile)
    # Two distinct locators can't be grouped safely -> no tag.
    assert result["booking_tag"] is None


def test_same_pnr_different_case_is_not_treated_as_conflicting(flights_mod, flights_profile, load_fixture):
    """Normalize-before-dedup: one booking whose segments spell the PNR differently
    must still resolve to a single tag, not read as conflicting -> None."""
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    data["segments"][0]["pnr"] = "tr7xq2"
    data["segments"][1]["pnr"] = "TR7 XQ2"
    result = flights_mod.build_events(data, flights_profile)
    assert result["booking_tag"] == "[ttc:booking:flight:TR7XQ2]"


def test_explicit_mixed_case_locator_is_canonicalized(flights_mod, flights_profile, load_fixture):
    """A caller-supplied booking_locator is canonicalized so the written tag matches
    the searched tag; a `u-` slug is preserved as-is."""
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    data["booking_locator"] = "ab 12 cd"
    assert flights_mod.build_events(data, flights_profile)["booking_tag"] == "[ttc:booking:flight:AB12CD]"
    data["booking_locator"] = "u-keep-me"
    assert flights_mod.build_events(data, flights_profile)["booking_tag"] == "[ttc:booking:flight:u-keep-me]"


def test_user_named_locator_rejects_empty_slug(flights_mod):
    import pytest
    with pytest.raises(ValueError):
        flights_mod.user_named_locator("!!! ---")


def test_explicit_booking_locator_overrides_pnr(flights_mod, flights_profile, load_fixture):
    """The U4 ladder injects a resolved locator (hybrid / user-named) via
    booking_locator; it wins over the segments' PNR."""
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    data["booking_locator"] = "u-summer-colorado"
    result = flights_mod.build_events(data, flights_profile)
    assert result["booking_tag"] == "[ttc:booking:flight:u-summer-colorado]"
    assert all("[ttc:booking:flight:u-summer-colorado]" in e["body"] for e in result["events"])


# --- U4: Tier-3 user-named locator helpers ---

def test_slugify_produces_clean_ascii_slugs(flights_mod):
    assert flights_mod.slugify("Summer in Colorado") == "summer-in-colorado"
    assert flights_mod.slugify("Tokyo / March 2026!") == "tokyo-march-2026"
    assert flights_mod.slugify("  multi   space _under ") == "multi-space-under"


def test_user_named_locator_is_u_prefixed(flights_mod):
    assert flights_mod.user_named_locator("Summer in Colorado") == "u-summer-in-colorado"
    # Composes into a well-formed, domain-namespaced tag.
    tag = flights_mod.booking_tag("flight", flights_mod.user_named_locator("Summer in Colorado"))
    assert tag == "[ttc:booking:flight:u-summer-in-colorado]"


def test_user_named_locator_flows_through_build(flights_mod, flights_profile, load_fixture):
    """Tier 3 end-to-end: a user-named trip with no PNR still tags every event."""
    data = copy.deepcopy(load_fixture("flights/fixtures/lax_ase_roundtrip.json"))
    for seg in data["segments"]:
        seg.pop("pnr", None)
    data["booking_locator"] = flights_mod.user_named_locator("Aspen ski week")
    result = flights_mod.build_events(data, flights_profile)
    assert result["booking_tag"] == "[ttc:booking:flight:u-aspen-ski-week]"
    assert all("[ttc:booking:flight:u-aspen-ski-week]" in e["body"] for e in result["events"])
