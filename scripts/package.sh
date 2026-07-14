#!/usr/bin/env bash
# LEGACY: build a clean, drop-in zip of the travel-skills PLUGIN for users who
# can't install from the marketplace (the supported path is now
# `/plugin marketplace add GruntworkAI/gruntwork-travel-skills`). Kept for
# side-loading / archival; no CI runs this anymore.
#
# Usage:
#   scripts/package.sh [version]
#
# version defaults to the plugin manifest's version (plugin.json), falling back
# to "dev" if it can't be read. Output goes to
# dist/gruntwork-travel-skills-<version>.zip.
#
# What ships: the plugin dir (plugins/gruntwork-travel-skills/) — its
# .claude-plugin/plugin.json manifest, config.example.json, config-builder.html,
# core/, and skills/ — plus the repo-root README.md and LICENSE, so the zip
# drops in as a plugin.
# What does NOT ship: .git/, .github/, .claude/, CLAUDE.md, dist/, docs/, tests/.

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

version="${1:-v$(python3 -c "import json;print(json.load(open('plugins/gruntwork-travel-skills/.claude-plugin/plugin.json'))['version'])" 2>/dev/null || echo dev)}"
name="gruntwork-travel-skills"
plugin_dir="plugins/$name"
stage="$(mktemp -d)"
out_dir="$repo_root/dist"
out="$out_dir/${name}-${version}.zip"

# The exact set an installer needs, relative to the plugin dir — keep this list
# explicit, not exclusion-based, so nothing dev-only leaks in by accident.
include=(
  ".claude-plugin/plugin.json"
  "config.example.json"
  "config-builder.html"
  "core"
  "skills/flights-to-calendar"
  "skills/lodging-to-calendar"
  "skills/cars-to-calendar"
)

dest="$stage/$name"
mkdir -p "$dest"
for path in "${include[@]}"; do
  if [[ ! -e "$plugin_dir/$path" ]]; then
    echo "error: expected '$plugin_dir/$path' not found" >&2
    exit 1
  fi
  mkdir -p "$dest/$(dirname "$path")"
  # -R copies dirs; structure preserved under $dest/<path>
  cp -R "$plugin_dir/$path" "$dest/$(dirname "$path")/"
done

# Repo-root docs that ship alongside the plugin content.
for path in README.md LICENSE; do
  if [[ ! -e "$path" ]]; then
    echo "error: expected '$path' not found in repo root" >&2
    exit 1
  fi
  cp "$path" "$dest/"
done

# Belt-and-suspenders: strip anything personal or transient that could ride along
# inside a skill's scripts/ (caches, a stray personal config, OS cruft).
find "$dest" \( -name '__pycache__' -o -name '*.pyc' \) -prune -exec rm -rf {} + 2>/dev/null || true
find "$dest" \( -name 'config.json' -o -name '.DS_Store' \) -delete 2>/dev/null || true

mkdir -p "$out_dir"
rm -f "$out"
( cd "$stage" && zip -qr "$out" "$name" )
rm -rf "$stage"

echo "Built $out"
unzip -l "$out"
