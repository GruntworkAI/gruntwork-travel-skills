# gruntwork-travel-skills

A family of Claude skills that turn travel confirmations into clean, accurate
calendar events. Published by **GruntworkAI** under MIT.

## Archetype: Usable

A distributable skill bundle others install into a Claude runtime. Optimize for
the installer/end-user experience, not just our dev loop.

## Workspace

- Org: gruntwork (`~/Code/gruntwork/gruntwork-travel-skills`)
- Repo: `GruntworkAI/gruntwork-travel-skills` (GitHub, public)

## Layout

The repo is a **self-contained single-plugin marketplace**: the root
`marketplace.json` indexes one plugin, and the plugin dir is what an install
ships (Claude Code and the claude.ai consumer app both install from it).

```
README.md                        # shared setup (the family-level entry point)
LICENSE                          # MIT
.claude-plugin/marketplace.json  # marketplace index (one plugin entry)
plugins/gruntwork-travel-skills/ # THE PLUGIN — everything an install ships
  .claude-plugin/plugin.json     # plugin manifest (name, version, license)
  config.example.json            # template (committed)
  config.json                    # personal values (GITIGNORED — never commit)
  config-builder.html            # offline config UI (download config.json + claude.ai paste-blob)
  core/                          # shared spine, still empty — rule-of-three bridge reached with cars; extraction deferred
  skills/
    flights-to-calendar/         # SKILL.md + README.md + scripts/build_events.py
    lodging-to-calendar/         # SKILL.md + README.md + scripts/build_lodging_events.py
    cars-to-calendar/            # SKILL.md + README.md + scripts/build_car_events.py
scripts/package.sh               # LEGACY side-load zip builder (not the install path)
tests/                           # dev-only pytest harness (not shipped)
docs/                            # reference docs (for users/deployers)
.claude/work/                    # plans, sessions, todos (for developers — not shipped intent)
```

## Invariants (do not break)

- **`config.json` is gitignored and stays that way.** It holds the user's real
  calendar names. Only `config.example.json` is committed.
- **Propose before write.** Every skill parses → proposes → writes only on
  confirmation. Critical in unattended runtimes (these skills write to a live
  calendar).
- **Dedicated-calendar guarantee.** Skills write only to the calendar named in
  config and never create one. Don't add code that creates/targets other calendars.
- **Idempotent writes.** Events carry a hidden marker; re-running an itinerary
  updates in place via search → update → create → reconcile. Don't regress to blind
  creates.
- **`core/` stays empty; the rule-of-three bridge is now reached (cars is the
  third skill), but extraction is a separate, deferred decision.** Each SKILL.md
  must stand alone; shared scripts are accelerators, not hard deps (self-contained
  runtimes like Claude Desktop have no shared filesystem).

## Conventions

- Python helpers under each skill's `scripts/`; deterministic, no network beyond
  the calendar connector.
- snake_case across config keys and Python (org convention).
- README at root = shared setup; each skill's README = domain-specific detail.

## Change management

- Solo project: code changes go through a branch + PR; doc/session-note touch-ups
  may go direct to `main`.
- This is a public repo — run `/run-scan-secrets` before pushing changes that touch
  config or scripts.

## Releases & packaging (marketplace-native)

The repo is the source of truth **and** the distribution channel: users add the
marketplace (`/plugin marketplace add GruntworkAI/gruntwork-travel-skills` in
Claude Code; Settings → Customize → Plugins → Add marketplace in the consumer
app) and install the plugin from it. Updates flow through the native
`/plugin update` mechanism — merging to `main` with a bumped version IS the
release for Claude Code (which resolves the marketplace from the default branch).
The old tag-driven zip release (`.github/workflows/release.yml`) is retired and
removed.

**CONSUMER SURFACE NEEDS A GITHUB RELEASE/TAG (learned 2026-07-14, Path B).** The
claude.ai / Claude **Desktop** install resolves the plugin via the repo's GitHub
**release/tag**, not the default branch. If the latest release predates the current
layout (or there's no release for the current version), the consumer install
**404s** — this happened: "Latest" was a pre-restructure `v0.1.1`, and Desktop
couldn't find `plugins/…`. So merging to `main` alone is **not** a complete release:
after the version-bump merge, **cut a GitHub release + tag at `main` for the new
version** (`gh release create vX.Y.Z --target main --latest …`) so release/tag
resolvers get the current layout. Keep stale/old-layout releases from being
"Latest".

### Cutting a release (version-bump mechanism)

**Invariant: version bumps touch `plugins/gruntwork-travel-skills/.claude-plugin/plugin.json`
+ `.claude-plugin/marketplace.json` + `README.md` together** (the marketplace
index is what clients read for updates — a plugin.json-only bump looks stale to
`/plugin update`). Bump all in the same commit, merge to `main`, **then cut the
`vX.Y.Z` GitHub release/tag at `main` and mark it `--latest`** (required for the
consumer-app install path — see the note above).

### Legacy side-load zip

- **`scripts/package.sh [version]`** — LEGACY, kept for side-loading into
  runtimes without marketplace support (OpenClaw / ZeroClaw). Builds
  `dist/gruntwork-travel-skills-<version>.zip` containing the **plugin dir**
  (`.claude-plugin/plugin.json`, `config.example.json`, `config-builder.html`,
  `core/`, `skills/`) plus
  `README.md` and `LICENSE`, so the zip drops in as a plugin. It uses an
  **explicit allowlist** (not exclusions) so dev/git metadata can't leak.
  Excluded by design: `.git/`, `.github/`, `.claude/`, `CLAUDE.md`, `docs/`,
  `dist/`, `tests/`, and any stray `config.json` / `__pycache__` / `.DS_Store`.
  `dist/` is gitignored — built zips are never committed. If you run it,
  inspect the printed file list: no dev artifacts, no personal data (synthetic
  examples only; see the personal-data lesson in the migration session note).

## Gotchas

| Issue | Symptom | Cause / fix |
|-------|---------|-------------|
| **Never test against the "Travel Agent" calendar** | Test events show up in Flighty as real flights. | "Travel Agent" is wired into the Flighty chain (skill → Google calendar → Apple Calendar → Flighty). Writes there reach a live flight tracker. **Use the "Incognito" calendar for all testing.** This is a dev-workflow rule, not a config default — the skills honor whatever config names, so nothing stops you pointing a test run at the live calendar. |
| **All-day events need full midnight ISO timestamps** | Calendar tool rejects the write: `start_time must be an ISO 8601 timestamp`. | A bare date is not accepted. Send `2026-06-22T00:00:00` — the midnight-timestamp form is stored as a proper date-type all-day event. End date is check-out **+ 1**. See `skills/lodging-to-calendar/SKILL.md` (~line 268). |
| **Reconcile must list the whole trip window, unfiltered** | An itinerary change deletes the flights but strands old ground legs on the calendar. | Matching by PNR/confirmation text misses legacy ground legs that never carried the code. Gather the **full window** and match by hidden marker instead. Caught 2026-07-13 on the G3ZQDV Aspen→SLC swap. See `gather_legacy_existing` in `skills/flights-to-calendar/SKILL.md` (~line 561) — and note that a count mismatch means the full-window list wasn't gathered, *not* that the old trip was smaller. |
