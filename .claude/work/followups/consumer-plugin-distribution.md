# Followup: consumer distribution via plugin marketplace (ADR-003 revised)

Captured 2026-07-11. Supersedes the "Path A = two individual skill zips" idea.

## The pivot
Verified (Anthropic docs, 2026-07): the claude.ai / Claude Desktop **consumer app supports
plugins** installed from a **user-added GitHub marketplace** (Customize > Plugins > "+" >
Add marketplace > a repo with `.claude-plugin/marketplace.json`). A plugin bundles multiple
skills and installs identically on Claude Code AND the consumer app. So the family maps to a
**plugin**, not two separate skill ZIP uploads. (Michael's own `lastmilefirst` plugin in
`gruntwork-marketplace` is the working template: `marketplace.json` + `plugins/<name>/.claude-plugin/plugin.json`
+ `skills/<name>/{SKILL.md,scripts/}`.)

## Decisions (Archer ADR-003 revised + Michael 2026-07-11)

**D1 — Own single-plugin marketplace in the existing public repo.** Install string:
`GruntworkAI/gruntwork-travel-skills` (NOT a plugin inside the internal `gruntwork-marketplace`
— audience separation, own release cadence, public hygiene). Restructure to:
```
gruntwork-travel-skills/
├── .claude-plugin/marketplace.json          # NEW — lists one plugin, source ./plugins/gruntwork-travel-skills
├── plugins/gruntwork-travel-skills/
│   ├── .claude-plugin/plugin.json           # NEW
│   ├── config.example.json                  # MOVED (one canonical copy at plugin root)
│   ├── config-builder.html                  # MOVED (power-user/filesystem tool)
│   └── skills/{flights-to-calendar,lodging-to-calendar}/{SKILL.md,scripts/}  # MOVED from repo root
├── README.md   ├── LICENSE
```
- `core/` stays empty (rule of three); recreate at plugin root when the 3rd skill lands.
- `package.sh`/`release.yml` **zip demoted to legacy fallback** (bare OpenClaw/ZeroClaw manual install).
- **New invariant:** version bump touches `plugin.json` + `marketplace.json` + README **together**
  (from gruntwork-marketplace/CLAUDE.md) — else `/plugin update` serves stale versions. Add to repo CLAUDE.md.

**D4 — Two-skills-one-config dissolves.** The plugin is the shared parent. `shared`/per-skill
split unchanged. Read template/code via `${CLAUDE_PLUGIN_ROOT}`. **Wrinkle:** do NOT write the
user's `config.json` into the plugin cache (`~/.claude/plugins/cache/...`) — clobbered on
`/plugin update` (Michael's "never develop in cache" rule). Personal values live at a
**user-stable path outside the cache** — proposed `~/.travel-skills/config.json` (name TBD).

**D2/D3 — Runtime-adaptive config model STANDS (pending research flag).** Filesystem:
`config.json` at the user-stable path (read via step-0 ladder). Consumer/ephemeral: portable
sentinel-marked blob (`# ttc-config v1`) in Project custom instructions (primary) + per-conversation
capture (fallback). D3 ladder resolves from (1) user-stable disk path, (2) `${CLAUDE_PLUGIN_ROOT}`
template ONLY (never as live config), (3) sentinel block in context; **never writes into the
plugin cache**. "Unconfigured" = no *filled* config in any source (REPLACE_ME / empty home_airports
content test still disambiguates).

**⚑ OPEN RESEARCH FLAG (Michael: research first, 2026-07-11):** does a consumer-installed plugin
expose a **durable per-user settings/config store** across conversations? If YES → replaces the
Project-instructions paste model (native, cleaner) → becomes D2 primary. If NO → model above
stands. Owner: Reese (docs/empirical) + Max (plugin settings surface). Must resolve BEFORE the
first-run config UX / marker format locks.

## Decisions locked by Michael
- **Update-check: DROPPED** — native `/plugin update` + marketplace version bump handles it
  (also the graceful answer under consumer "varying network"). No bespoke VERSION-stamp/releases
  check to build.
- **config-builder.html styling: de-prioritized** — reduced consumer relevance (a consumer can't
  open a file out of the plugin cache; the interview emits the blob). Keep as a power-user/filesystem
  tool; styling is low-value now.
- **home_airports brittleness: folded** into D3's generalized presence heuristic.

## Next
1. Reese/Max resolve the settings-store research flag → lock D2 primary.
2. `/ce-plan`: repo restructure to plugin form + runtime-adaptive config model + user-stable path +
   README/CLAUDE.md rewrites. (No bespoke update-check; config-builder minimal.)
3. Build → publish plugin/marketplace → real live test via Customize > Plugins > Add marketplace.

Sign-offs still pending from Michael: sentinel format `# ttc-config v1`; consumer first-run copy divergence.

## Research resolved (Reese, 2026-07-11) — HIGH confidence
**NO native durable per-user config store on the consumer app.** No consumer plugin-settings UI,
no writable settings.json, no code-readable per-user store (ephemeral container). Claude Memory is
model-context/non-deterministic — not an engineering store. → **Project custom instructions is the
PRIMARY consumer config mechanism** (model reads it from context, passes values to skill scripts as
invocation args; container code never reads a config file on consumer).

**Claude Code natives found (improve the filesystem design):**
- **`userConfig`** in `plugin.json` — declares user-configurable values; Claude Code prompts at
  plugin-enable time, persists to `~/.claude/settings.json` (`pluginConfigs[<id>].options`),
  secrets → keychain; exposed as `${user_config.KEY}` + `CLAUDE_PLUGIN_OPTION_<KEY>` env vars.
  Claude-Code-only. A NATIVE first-run config for that surface.
- **`${CLAUDE_PLUGIN_DATA}`** (`~/.claude/plugins/data/{id}/`) — persistent plugin-state dir that
  **survives `/plugin update`**. **Supersedes the ad-hoc `~/.travel-skills/config.json` proposal.**
  `${CLAUDE_PLUGIN_ROOT}` stays read-only template/code.

**Config model (final shape):**
| Surface | Config home | Skill gets values via |
|---|---|---|
| Claude Code | `userConfig` (settings.json) and/or `${CLAUDE_PLUGIN_DATA}` file | env vars / read data-dir file |
| Consumer app | Project custom instructions (config blob) | model reads context → passes as script args |

## ADR-003 FINALIZED & APPROVED by Michael (2026-07-11) — Accepted

**D2 (consumer):** Project custom instructions = PRIMARY store (`# ttc-config v1` sentinel blob);
model reads it from context and passes values to scripts AS ARGUMENTS (container never reads a
config file on consumer). Per-conversation capture = fallback. Consumer first-run copy: "paste this
into your Travel Project's instructions."

**Script-interface change (the one code contract):** `build_events.py` / `build_lodging_events.py`
gain `--config-json '{...}'` (inline, same single schema) ALONGSIDE `--config <path>`.
`--config-json` wins if both given. Rejected: discrete per-field flags (forks the config shape).

**D2b (Claude Code) — split by capability:**
- `userConfig` in `plugin.json` = typed knobs (home_airports, home_label, ride/cushion defaults,
  auto_approve). Native enable-time prompt → `~/.claude/settings.json`; `${user_config.KEY}` /
  `CLAUDE_PLUGIN_OPTION_<KEY>` env vars. No interview for these.
- Interview stays ONLY for connector-driven calendar list-and-pick (the typo-fatal field) →
  writes `calendar_ref` to `${CLAUDE_PLUGIN_DATA}/config.json` (survives `/plugin update`).
  **`${CLAUDE_PLUGIN_DATA}` supersedes the `~/.travel-skills/` proposal.** `${CLAUDE_PLUGIN_ROOT}`
  stays read-only template/code.

**D3 read ladder (first hit):** (1) `${user_config.*}` → (2) `${CLAUDE_PLUGIN_DATA}/config.json`
→ (3) `# ttc-config` blob in context → (4) unconfigured → interview (content test: REPLACE_ME /
empty home_airports still = unconfigured). **Write:** Claude Code → `${CLAUDE_PLUGIN_DATA}`;
consumer → emit paste blob. NEVER `${CLAUDE_PLUGIN_ROOT}` or plugin cache.

**Approved sign-offs (all 6):** D1 (own marketplace + restructure + package.sh legacy + triple-file
version bump); D2 (Project-instructions primary + consumer copy); marker `# ttc-config v1`;
`--config-json` entry point; D2b split; D3 ladder. Paloma `userConfig` probe = opportunistic,
non-blocking.

**Plan units (Archer's dependency order):** U1 repo restructure + marketplace.json/plugin.json +
package.sh demotion (no blockers) → U2 `--config-json` entry point in both build scripts → U3
step-0 four-source ladder in both SKILL.md + plugin.json `userConfig` block → U4 config-builder
paste-mode. Paloma owns U2/U3.

**Next:** `/ce-plan`.
