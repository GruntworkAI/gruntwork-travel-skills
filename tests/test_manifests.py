"""Manifest coherence: plugin.json <-> marketplace.json.

CLAUDE.md declares the version-bump invariant release-fatal: the marketplace
index (.claude-plugin/marketplace.json) is what clients read for updates, so a
plugin.json-only bump looks stale to `/plugin update`. These tests pin the two
manifests together — same version everywhere a version appears, the marketplace
entry's source actually resolves to the plugin dir, and the plugin name matches
across both files.
"""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_NAME = "gruntwork-travel-skills"
PLUGIN_MANIFEST = REPO_ROOT / "plugins" / PLUGIN_NAME / ".claude-plugin" / "plugin.json"
MARKETPLACE_MANIFEST = REPO_ROOT / ".claude-plugin" / "marketplace.json"


def _load(path):
    return json.loads(path.read_text())


def test_manifests_parse():
    """Both manifests exist and are valid JSON objects."""
    plugin = _load(PLUGIN_MANIFEST)
    marketplace = _load(MARKETPLACE_MANIFEST)
    assert isinstance(plugin, dict)
    assert isinstance(marketplace, dict)


def test_versions_match_everywhere():
    """plugin.json version == marketplace plugins[0].version == marketplace
    metadata.version — a partial bump is the release-fatal drift."""
    plugin = _load(PLUGIN_MANIFEST)
    marketplace = _load(MARKETPLACE_MANIFEST)

    plugin_version = plugin["version"]
    entry_version = marketplace["plugins"][0]["version"]
    metadata_version = marketplace["metadata"]["version"]

    assert plugin_version == entry_version, (
        f"plugin.json says {plugin_version} but the marketplace entry says "
        f"{entry_version} — bump both in the same commit (see CLAUDE.md)"
    )
    assert plugin_version == metadata_version, (
        f"plugin.json says {plugin_version} but marketplace metadata says "
        f"{metadata_version} — bump both in the same commit (see CLAUDE.md)"
    )


def test_marketplace_source_resolves_to_plugin_dir():
    """The marketplace entry's source path points at a directory that actually
    contains a .claude-plugin/plugin.json (i.e., is an installable plugin)."""
    marketplace = _load(MARKETPLACE_MANIFEST)
    source = marketplace["plugins"][0]["source"]
    source_dir = (REPO_ROOT / source).resolve()
    assert source_dir.is_dir(), f"marketplace source '{source}' is not a directory"
    assert (source_dir / ".claude-plugin" / "plugin.json").is_file(), (
        f"marketplace source '{source}' has no .claude-plugin/plugin.json"
    )


def test_plugin_names_match():
    """plugin.json name == marketplace plugins[0].name == the canonical name."""
    plugin = _load(PLUGIN_MANIFEST)
    marketplace = _load(MARKETPLACE_MANIFEST)
    assert plugin["name"] == PLUGIN_NAME
    assert marketplace["plugins"][0]["name"] == PLUGIN_NAME
