"""Shared pytest fixtures for the travel-skills test harness.

The skills ship as standalone scripts (no package), so we load each build script
by file path with importlib rather than importing it. Tests live here at the repo
top level, outside the packaged skill dirs, so scripts/package.sh's allowlist never
sweeps them into the installer zip.
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"


def _load_module(mod_name, rel_path):
    spec = importlib.util.spec_from_file_location(mod_name, PLUGIN_ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def flights_mod():
    return _load_module("build_events", "skills/flights-to-calendar/scripts/build_events.py")


@pytest.fixture(scope="session")
def lodging_mod():
    return _load_module("build_lodging_events", "skills/lodging-to-calendar/scripts/build_lodging_events.py")


@pytest.fixture(scope="session")
def cars_mod():
    return _load_module("build_car_events", "skills/cars-to-calendar/scripts/build_car_events.py")


@pytest.fixture
def flights_profile():
    """Flattened shared+flights profile mirroring config.example.json defaults,
    so characterization output matches what a real default install produces."""
    return {
        "default_targets": ["personal"],
        "home_label": "Home",
        "home_airports": [],
        "home_to_airport_ride_min": 60,
        "default_ride_min": 60,
        "deplane_to_curb_min": 30,
        "arrival_cushion_min": 90,
        "layover_max_min": 240,
        "layover_ambiguous_max_min": 360,
        "ground_transport_mode": "Uber",
    }


@pytest.fixture
def lodging_profile():
    """Flattened shared+lodging profile mirroring config.example.json defaults."""
    return {
        "default_targets": ["personal"],
        "default_checkin_time": "16:00",
        "default_checkout_time": "11:00",
    }


@pytest.fixture
def cars_profile():
    """Flattened shared+cars profile mirroring config.example.json defaults."""
    return {
        "default_targets": ["personal"],
        "return_cushion_min": 0,
        "loyalty": [],
    }


@pytest.fixture
def load_fixture():
    def _load(rel):
        return json.loads((REPO_ROOT / "tests" / rel).read_text())

    return _load
