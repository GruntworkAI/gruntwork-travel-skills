"""U6: unattended delete guardrails (delete_guardrail).

Deletes are gated harder than creates in unattended runtimes. Interactive
runtimes ignore this and always confirm.
"""

import pytest


def _plan(n_delete):
    return {"to_update": [], "to_create": [], "to_delete": [f"del-{i}" for i in range(n_delete)]}


def test_no_deletes_is_always_allowed(flights_mod):
    r = flights_mod.delete_guardrail(_plan(0), {"allow_deletes": False})
    assert r["deletes_allowed"] is True
    assert r["stop"] is False


def test_allow_deletes_false_surfaces_without_stopping(flights_mod):
    """AE5: default guardrails — deletes are not executed, but updates/creates still
    proceed (no hard stop)."""
    r = flights_mod.delete_guardrail(_plan(3), {"allow_deletes": False})
    assert r["deletes_allowed"] is False
    assert r["stop"] is False
    assert r["reasons"]


def test_updates_via_marker_only_forbids_deletes(flights_mod):
    r = flights_mod.delete_guardrail(_plan(2), {"allow_deletes": True, "updates_via_marker_only": True})
    assert r["deletes_allowed"] is False
    assert r["stop"] is False


def test_over_cap_stops_the_whole_run(flights_mod):
    r = flights_mod.delete_guardrail(_plan(3), {"allow_deletes": True, "max_deletes_per_run": 2})
    assert r["deletes_allowed"] is False
    assert r["stop"] is True


def test_within_cap_is_allowed(flights_mod):
    r = flights_mod.delete_guardrail(_plan(2), {"allow_deletes": True, "max_deletes_per_run": 2})
    assert r["deletes_allowed"] is True
    assert r["stop"] is False


def test_allow_deletes_true_no_cap_is_allowed(flights_mod):
    r = flights_mod.delete_guardrail(_plan(9), {"allow_deletes": True})
    assert r["deletes_allowed"] is True
    assert r["stop"] is False


@pytest.mark.parametrize("aa", [{}, {"enabled": False}])
def test_missing_delete_keys_default_to_no_deletes(flights_mod, aa):
    """A config predating this feature (no allow_deletes key) must NOT execute
    deletes — safe by default."""
    r = flights_mod.delete_guardrail(_plan(1), aa)
    assert r["deletes_allowed"] is False


def test_action_field_is_the_authoritative_verdict(flights_mod):
    """`action` collapses the two booleans into one unambiguous instruction so a
    model caller can't skip deletes yet still write updates/creates on an abort."""
    assert flights_mod.delete_guardrail(_plan(0), {})["action"] == "proceed"
    assert flights_mod.delete_guardrail(_plan(3), {"allow_deletes": False})["action"] == "skip_deletes"
    assert flights_mod.delete_guardrail(
        _plan(2), {"allow_deletes": True, "updates_via_marker_only": True})["action"] == "skip_deletes"
    assert flights_mod.delete_guardrail(
        _plan(3), {"allow_deletes": True, "max_deletes_per_run": 2})["action"] == "abort_run"
    assert flights_mod.delete_guardrail(
        _plan(2), {"allow_deletes": True, "max_deletes_per_run": 2})["action"] == "proceed"
