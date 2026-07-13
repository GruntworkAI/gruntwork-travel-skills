---
title: "feat: consumer plugin distribution + runtime-adaptive config"
date: 2026-07-12
type: feat
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
execution: code
product_contract_source: ce-plan-bootstrap
origin: .claude/work/followups/consumer-plugin-distribution.md
depth: standard
reviewed: 2026-07-12
---

# feat: consumer plugin distribution + runtime-adaptive config

**Target repo:** gruntwork-travel-skills (public, MIT). Paths are repo-relative.
**Intended executor:** an autonomous loop. See **Autonomous Execution & Loop Handoff** (bottom) for
the terminal condition, the must-verify-first gates, and the human checkpoints — read it first.

Origin: `.claude/work/followups/consumer-plugin-distribution.md` (Archer ADR-003 final, six sign-offs
approved). Hardened 2026-07-12 after a three-lens doc review (coherence / feasibility / adversarial).

---

## Summary

Make `gruntwork-travel-skills` installable as a **plugin from its own GitHub marketplace** — the one
mechanism that works on **both Claude Code and the claude.ai / Desktop consumer app**. Today the repo
is a two-skill family bundle shaped for filesystem drop-in; a consumer can't install it. The fix is
(1) restructure into the proven plugin/marketplace layout, and (2) a **runtime-adaptive config model**
so the same config works where a file persists (Claude Code) and where the container is ephemeral
(consumer): native `userConfig` + a persistent plugin-data dir on Claude Code, and a config blob
pasted into a claude.ai Project's custom instructions on consumer — bridged by a source-agnostic
`--config-json` entry point on the build scripts. The bespoke update-check is dropped (native
`/plugin update`); the config-builder gains a paste-blob mode but no restyle.

---

## Problem Frame

**Who:** an end user installing the travel skills into their Claude app.

**What's broken:** the release zip is a family bundle; the consumer individual-skill uploader takes one
skill per zip and won't accept it. Even installed, the interview writes `config.json`, which does not
persist in the consumer app's ephemeral container — config is lost every conversation.

**Why a plugin fixes it (verified, ADR-003):** the consumer app installs plugins from a user-added
GitHub marketplace; a plugin bundles both skills natively and installs identically on Claude Code and
consumer. Config persistence is orthogonal to delivery, so the runtime-adaptive model is still required.

---

## Scope Boundaries

**In scope:** restructure to a single-plugin marketplace; `--config-json` inline entry point on both
build scripts; step-0 config-resolution rewrite to the D3 four-source ladder + `userConfig` block +
generalized "unconfigured" heuristic + consumer first-run copy; `config-builder.html` paste-blob mode;
README/CLAUDE.md rewrites; retire the tag-driven zip release.

**Outside this product's identity:** any config write into the plugin cache or `${CLAUDE_PLUGIN_ROOT}`;
creating/targeting a calendar the skill doesn't own.

### Deferred to Follow-Up Work
- `config-builder.html` restyle via the gruntwork design system (functional paste-mode only here).
- `cars-to-calendar` (third skill) + the `core/` extraction (rule of three).
- Bespoke update-check — **dropped** (native `/plugin update`), not deferred.

---

## Key Technical Decisions

From ADR-003 (approved); see origin for rationale.

- **KTD1 — Own single-plugin marketplace** in the existing public repo. Install string
  `GruntworkAI/gruntwork-travel-skills`; plugin `name` = `gruntwork-travel-skills`. Layout mirrors the
  proven `lastmilefirst` plugin.
- **KTD2 — Runtime-adaptive config, one schema.** The config object is byte-identical everywhere; only
  the read-source and write-sink vary. A misdetect degrades safely.
- **KTD3 — `--config-json` over discrete flags.** Build scripts accept `--config-json '{…}'` (the same
  `config.json` content inline) beside `--config <path>`; `--config-json` wins if both.
- **KTD4 — Claude Code config split by capability.** `userConfig` handles the typed knobs; the interview
  handles calendar list-and-pick and writes `calendar_ref` to `${CLAUDE_PLUGIN_DATA}`. **The SKILL
  assembles both sources into one `{profiles:{…}}` object before invoking a script** (see U3 — this is
  the load-bearing glue the review flagged).
- **KTD5 — Consumer config = Project custom instructions (primary).** The `# ttc-config v1` blob lives
  in the Project's instructions; the model passes it to the scripts via `--config-json`. Per-conversation
  capture is the fallback.
- **KTD6 — Never write the plugin cache.** Write sink is `${CLAUDE_PLUGIN_DATA}` (Claude Code) or the
  paste blob (consumer). Never `${CLAUDE_PLUGIN_ROOT}` / `~/.claude/plugins/cache/…`.
- **KTD7 — Retire the zip release; native `/plugin update` is the update path.** Version bumps touch
  `plugin.json` + `marketplace.json` + README **together** (new invariant).

---

## High-Level Technical Design

### Config resolution — the D3 ladder (both surfaces, one schema)

```mermaid
flowchart TD
  Start[Step 0: resolve config] --> R1{userConfig present?<br/>env / settings.json}
  R1 -->|yes| Asm
  R1 -->|no| R2{"${CLAUDE_PLUGIN_DATA}/config.json?"}
  R2 -->|yes| Asm
  R2 -->|no| R3{"# ttc-config v1 blob in context?"}
  R3 -->|yes| Blob[use blob's inner JSON directly]
  R3 -->|no| Un[UNCONFIGURED -> interview 0a]
  Asm["ASSEMBLE full {profiles:{shared,flights,lodging}}<br/>from userConfig knobs + calendar_ref"] --> C
  Blob --> C
  C{filled? not REPLACE_ME /<br/>home_airports non-empty}
  C -->|no| Un
  C -->|yes| Use["build scripts via --config-json (assembled/blob)<br/>or --config (materialized file)"]
  Un --> W{write sink}
  W -->|Claude Code| WD["write assembled config to<br/>${CLAUDE_PLUGIN_DATA}/config.json"]
  W -->|consumer| WB["emit # ttc-config v1 paste blob<br/>'paste into your Travel Project instructions'"]
  WD --> Use
  WB --> Use
```

*Never write `${CLAUDE_PLUGIN_ROOT}` or the plugin cache. The `ASSEMBLE` step is the review-flagged glue:
`load_profile` requires a `{profiles:{…}}` document, but the Claude Code sources are a partial file +
scalar env vars — the SKILL composes them into one valid object before any `--config`/`--config-json` call.*

### `# ttc-config v1` sentinel — canonical grammar (single source of truth)

The blob pasted into Project instructions (and emitted by `config-builder.html`) is:

```
# ttc-config v1
{ …the exact config.json content: {"active_profile":…, "profiles":{…}}… }
```

- Line 1 is the literal sentinel `# ttc-config v1`. The remainder is the config JSON verbatim.
- A reader (SKILL step-0, or `--config-json`) **strips line 1** and parses the rest as the config object.
- This grammar is defined **only here**; U2 (parser), U3 (reader/emitter), and U4 (builder emitter) all
  reference this block. A round-trip test (U4) proves emitter output == what `--config-json` accepts.

### How the build script gets config, by surface

| Surface | Read sources | Assembled by | Delivered to script |
|---------|--------------|--------------|---------------------|
| Claude Code | `userConfig` env + `${CLAUDE_PLUGIN_DATA}/config.json` (calendar_ref) | SKILL step-0 composes `{profiles:{…}}` | `--config-json` (or writes then `--config <path>`) |
| Consumer app | `# ttc-config v1` blob in Project instructions | already a full object | `--config-json '{…}'` |

---

## Output Structure

Final end-state across all units (U1 does the moves except `config-builder.html`, moved by U4):

```
gruntwork-travel-skills/
├── .claude-plugin/marketplace.json              # NEW (U1) — one plugin, source ./plugins/gruntwork-travel-skills
├── plugins/gruntwork-travel-skills/
│   ├── .claude-plugin/plugin.json               # NEW (U1 base; U3 adds userConfig)
│   ├── config.example.json                      # MOVED (U1); _comment updated (U3)
│   ├── config-builder.html                      # MOVED (U4) from .claude/work/plans/prototypes/01-config-builder/
│   ├── core/                                     # MOVED (U1) — empty-but-README (rule of three)
│   └── skills/
│       ├── flights-to-calendar/{SKILL.md, README.md, scripts/build_events.py}   # MOVED (U1)
│       └── lodging-to-calendar/{SKILL.md, README.md, scripts/build_lodging_events.py}  # MOVED (U1)
├── tests/                                        # stays; import + CLI SCRIPT/CONFIG paths updated (U1)
├── scripts/package.sh                            # kept, LEGACY (zips the plugin dir) (U1)
├── README.md   ├── LICENSE   ├── CLAUDE.md       # updated (U1)
└── .github/workflows/                            # release.yml REMOVED (U1)
```

---

## Implementation Units

### U1. Restructure to plugin + own-marketplace

**Goal:** convert the repo into a self-contained single-plugin marketplace installable on both surfaces,
with the whole existing test suite green.
**Requirements:** KTD1, KTD7.
**Dependencies:** none.
**Files:**
- create `.claude-plugin/marketplace.json`, `plugins/gruntwork-travel-skills/.claude-plugin/plugin.json`
- `git mv` `flights-to-calendar/`, `lodging-to-calendar/` → `plugins/gruntwork-travel-skills/skills/…`
- `git mv` `config.example.json`, `core/` → `plugins/gruntwork-travel-skills/…`
- `tests/conftest.py` (the two `_load_module` paths)
- **`tests/flights/test_reconcile_plan.py` + `tests/lodging/test_reconcile_plan.py`** — each hardcodes
  `SCRIPT = REPO_ROOT / "…/scripts/…"` and `CONFIG = REPO_ROOT / "config.example.json"`; update both to
  the new plugin paths (the reconcile CLI subprocess tests break otherwise — this is NOT a no-op move).
- **the two build scripts' `main()` default-config path** — `here.parent.parent / "config.json"` is now
  off by one after the move (`here.parent.parent` = the `skills/` dir; `config.example.json` sits at the
  plugin root = `here.parent.parent.parent`). **Mandatory fix:** repoint to the plugin root (or drop
  layout-relative discovery and require explicit `--config`/`--config-json`). Add a test (see below) —
  no existing test exercises `main()`/`load_profile`, so pytest alone will not catch this.
- `scripts/package.sh` (see Approach — legacy plugin zip), `.github/workflows/release.yml` (remove)
- `README.md` (install section + the layout tree around README:207-211), `CLAUDE.md` (Layout +
  Releases & packaging sections → marketplace install; add the triple-file version-bump invariant)
**Approach:** `git mv` everything so history follows. `marketplace.json` and `plugin.json` mirror the
`lastmilefirst` manifests (include all required fields: name, owner/author, version, description, source,
license — not just name). `package.sh` (legacy) zips the **plugin dir** `plugins/gruntwork-travel-skills/`
**including its `.claude-plugin/plugin.json`** so the zip drops in as a plugin; update its allowlist +
`find … -delete` paths to the new nesting; keep the no-dev-artifact-leak guarantee.
**Execution note:** After the `git mv`s + all path fixes (conftest, both reconcile CLI tests, the
default-config path), run pytest and confirm green **before** touching manifests/docs.
**Patterns to follow:** `~/Code/gruntwork/gruntwork-marketplace/.claude-plugin/marketplace.json`,
`plugins/lastmilefirst/.claude-plugin/plugin.json`.
**Test scenarios:**
- Full suite green after the move + all path fixes (conftest + both reconcile CLI `SCRIPT`/`CONFIG`).
- New test: the build scripts' default-config discovery no longer resolves to the old repo-root layout
  (running with neither `--config` nor `--config-json` fails with the clear "needs a config" message, or
  resolves to the plugin root — whichever the fix chose).
- `marketplace.json` / `plugin.json` are valid JSON, carry all required fields, `plugin.json.name` ==
  `gruntwork-travel-skills`, `marketplace.json.source` resolves to a dir containing `.claude-plugin/plugin.json`.
- Both `skills/*/SKILL.md` exist at the expected plugin paths with intact frontmatter.
- `package.sh` (legacy) zips the plugin dir incl. `plugin.json`; assert contents: no `.claude/`, no
  `config.json`, no `tests/`, no dev artifacts.
**Verification (agent-checkable):** pytest green; manifests parse + required-fields + name/source
assertions pass; `package.sh` content assertion passes; **`/run-audit-plugin` against the local plugin
path reports no structural errors** (the repo ships this Griffith-backed validator — use it, not just
`json.loads`). **HUMAN CHECKPOINT:** actual install on Claude Code and the consumer app (agent cannot do).

### U2. `--config-json` inline entry point on the build scripts

**Goal:** both build scripts accept config inline so the consumer surface (and the Claude Code assembly)
can pass config with no persistent file.
**Requirements:** KTD3, KTD5.
**Dependencies:** U1.
**Files:** both build scripts; `tests/flights/test_config_json.py`, `tests/lodging/test_config_json.py` (new).
**Approach:** **refactor `load_profile` first** — it currently fuses file-read + profile-select + flatten.
Extract a pure `flatten_profile(cfg_dict, profile_name, skill) -> (merged, name)`; `load_profile` reads
the file then delegates. Add `--config-json '{…}'` that `json.loads` the string (in a `try/except` → a
clear "invalid config JSON" message, not a stack trace) and calls `flatten_profile` directly. Precedence:
`--config-json` wins over `--config`; neither → the (fixed) default/unconfigured path. Merged-profile
schema stays identical so `build_events(data, profile)` is unchanged.
**Execution note:** Test-first — two surfaces depend on this contract.
**Test scenarios:**
- `--config-json` with the default profile yields byte-identical output to `--config <file>` of the same
  content (both skills).
- Precedence: both flags → `--config-json` wins.
- Profile selection honored via `active_profile` / `--profile`.
- Malformed `--config-json` (bad JSON; missing `profiles`; unknown profile) → clear error, no stack trace.
- Family blob (shared + flights + lodging) → each skill uses its own section.
- Round-trip with the sentinel (shared with U4): strip `# ttc-config v1` line → feed remainder to
  `--config-json` → identical merged profile vs `--config` of the same content.
**Verification (agent-checkable):** the suite proves inline == file config and rejects malformed input clearly.

### U3. Step-0 config-resolution rewrite + config assembly + `userConfig` + presence heuristic

**Goal:** both skills resolve config via the D3 ladder, **assemble a valid `{profiles:{…}}` object from the
split Claude Code sources**, persist to the right sink per surface; `plugin.json` declares the native
knobs; "unconfigured" generalizes across sources.
**Requirements:** KTD2, KTD4, KTD5, KTD6.
**Dependencies:** U1, U2.
**Files:** both `SKILL.md` (step 0 + 0a); `plugins/gruntwork-travel-skills/.claude-plugin/plugin.json`
(`userConfig`); `plugins/gruntwork-travel-skills/config.example.json` (`_comment` — update to describe
the two homes: `${CLAUDE_PLUGIN_DATA}` on Claude Code, `# ttc-config v1` blob on consumer).
**Approach:**
1. **Rewrite step 0** to the four-source read ladder (see HTD): userConfig env → `${CLAUDE_PLUGIN_DATA}/config.json`
   → `# ttc-config v1` blob (strip line 1) → unconfigured. Generalize "unconfigured" to "no *filled* config
   in **any** source" (the `REPLACE_ME` / empty-`home_airports` content test still disambiguates; a template
   in the cache is never authoritative).
2. **Specify the assembly step (the load-bearing glue):** on Claude Code the SKILL model reads the scalar
   `${user_config.*}` values + the `calendar_ref` from `${CLAUDE_PLUGIN_DATA}/config.json` and **composes a
   full `{active_profile, profiles:{default:{shared, flights, lodging}}}` object**, mapping each knob to its
   section. Include the explicit key→section mapping table in the SKILL prose:
   `calendar_ref`/`calendars`/`home_label` → `shared`; `home_airports`/ride/cushion knobs → `flights`;
   check-in/out defaults → `lodging`; `auto_approve` → `shared`. Then pass that object via `--config-json`
   (or write it to `${CLAUDE_PLUGIN_DATA}` and pass `--config`).
3. **`userConfig` block in `plugin.json`.** ⚑ **VERIFY FIRST** (must-verify gate): confirm `userConfig`
   field types against the plugins reference. If **scalar-only** (the likely case — no array/object support;
   `lastmilefirst` has no `userConfig` to copy): declare `home_airports` as a **space/comma-separated string**
   (add a `.split()` where the script does `set(profile.get("home_airports", []))`) and **flatten
   `auto_approve` into scalar knobs** (`auto_approve_enabled`, `auto_approve_allow_deletes`,
   `auto_approve_max_deletes_per_run`, …) rather than a nested object. Record which representation was used.
4. **Write sink** (step 0a end): Claude Code → `${CLAUDE_PLUGIN_DATA}/config.json`; consumer → emit the
   `# ttc-config v1` paste blob with copy "paste this into your Travel Project's instructions." Never the
   plugin cache / `${CLAUDE_PLUGIN_ROOT}`.
**Execution note:** Instruction-prose + manifest + the config-assembly contract. The assembly is behavior
that MUST be tested (see below), not just prose.
**Test scenarios:**
- **Assembly:** feed representative `userConfig`-derived scalar values (incl. `home_airports` as a string)
  + a `calendar_ref` through the assembly + `flatten_profile`, assert a valid merged profile (no
  `ValueError`/"Profile default not found"), with `home_airports` a non-empty list and `auto_approve`
  reconstructed. Do this for both skills.
- `plugin.json` `userConfig` is valid, uses only supported field types (per the verify-first gate), and
  `plugin.json` still parses.
- Greppable ladder gates: each `SKILL.md` step 0 contains all four sources by literal string
  (`user_config`, `${CLAUDE_PLUGIN_DATA}`, `# ttc-config v1`, unconfigured/interview); grep for a write to
  `${CLAUDE_PLUGIN_ROOT}` or `~/.claude/plugins/cache` returns **zero**; the two step-0 ladder blocks are
  structurally equivalent (flights/lodging parity).
**Verification (agent-checkable):** the assembly tests pass; `userConfig` parses with supported types; the
three greppable gates pass. **HUMAN CHECKPOINT:** an editorial read of both step-0 sections for ambiguity,
and the live run confirming the ladder behaves on each surface.

### U4. `config-builder.html` paste-blob mode

**Goal:** the offline builder emits the config as a `# ttc-config v1` blob to paste into a Project,
alongside the existing file download; output is exactly what `--config-json` accepts.
**Requirements:** KTD5.
**Dependencies:** U1; the sentinel grammar (defined in HTD / referenced by U2, U3).
**Files:** move `.claude/work/plans/prototypes/01-config-builder/config-builder.html` →
`plugins/gruntwork-travel-skills/config-builder.html`; add the paste-mode.
**Approach:** keep "download `config.json`"; add a **"Copy for claude.ai Project"** action emitting the
same JSON prefixed with the literal `# ttc-config v1` line (per the canonical grammar). Styling out of scope.
**Test scenarios:**
- **Round-trip (automated):** a headless assertion (node, or python driving a JS engine / regex+parse)
  loads the HTML, extracts the paste-mode output, strips the `# ttc-config v1` line, and asserts the inner
  JSON parses AND equals the file-download JSON AND is accepted by `--config-json` (identical merged profile).
  This is the emitter↔parser contract; it is NOT "Test expectation: none."
**Verification (agent-checkable):** the round-trip assertion passes. **HUMAN CHECKPOINT (optional):** eyeball
the builder UI.

---

## Risks & Dependencies

| Risk | Severity | Mitigation |
|------|----------|------------|
| **Claude Code config never assembled into `{profiles:{…}}`** → `ValueError` on first real run, past all gates | P1 | U3's explicit assembly step + assembly tests (above). |
| **`userConfig` may not support list/nested fields** → invalid/ignored `plugin.json` that still `json.loads` | P1 | U3 verify-first gate + scalar fallback (string `home_airports`, flattened `auto_approve`). |
| **`# ttc-config v1` format drift** across emitter/reader/parser ships green | P1 | Single canonical grammar (HTD) + U2/U4 round-trip test. |
| **Restructure breaks path-dependent tooling** (conftest, reconcile CLI tests, default `--config`, package.sh, release.yml, README/CLAUDE.md) | P1 | U1 enumerates all of them incl. the two reconcile CLI files + the mandatory default-path fix + a test for it. |
| **`${CLAUDE_PLUGIN_DATA}` may not exist / persist across `/plugin update`** — the sole durable Claude Code sink | P1 | ⚑ Verify-first gate (plugins reference / claude-code-guide) BEFORE U3 locks the sink; else fall back to a user-stable path (`~/.travel-skills/config.json`) and update KTD4/KTD6. Human-confirm persistence pre-merge. |
| **A consumer-installed plugin skill may not reach the calendar MCP connector** — the entire product function | P1 | ⚑ Blocking HUMAN CHECKPOINT before merge: confirm a consumer plugin skill can invoke the connector and write an event. Not agent-verifiable. |
| Manifests "parse" but are schema-invalid for the app | P2 | `/run-audit-plugin` gate in U1 (not just `json.loads`). |
| Stale `v0.2.0-rc1` zip release references the old layout | P2 | Expected — zip path retired (KTD7). Delete/relabel the `rc1` pre-release; marketplace install supersedes. |
| Public repo — config/script changes need a secret scan | P2 | `/run-scan-secrets` pre-PR gate (CLAUDE.md requirement). |

**Dependencies:** the `lastmilefirst` manifests as template; a connected calendar MCP tool at runtime; the
in-repo `/run-audit-plugin` (Griffith) validator; no new external deps.

---

## System-Wide Impact

- Install path changes for all users (unzip → add marketplace); README + CLAUDE.md rewritten; tag-driven
  release retired.
- Config UX diverges by surface; both `SKILL.md` step-0 sections rewritten in lockstep with the assembly
  contract.
- New invariant: version bumps touch `plugin.json` + `marketplace.json` + README together.
- Invariants preserved: propose-before-write, dedicated-calendar guarantee, `core/` empty until the third
  skill, snake_case, nothing writes the plugin cache.
- Out-of-repo drift: the travel-skills memory notes reference the old layout — update after merge.

---

## Definition of Done

**Agent-checkable (the autonomous loop's terminal gates):**
- `git mv` restructure complete; manifests valid (required fields, name/source) and pass `/run-audit-plugin`.
- Build scripts accept `--config-json` (== `--config`; wins when both); `load_profile` split into
  `flatten_profile` + reader; the mandatory default-config-path fix landed with its test.
- U3 assembly composes a valid `{profiles:{…}}` from split sources (tests pass); `userConfig` declared with
  supported field types; the three greppable step-0 gates pass; nothing writes the plugin cache.
- `config-builder.html` round-trip assertion passes; `release.yml` removed; `package.sh` (legacy) zips the
  plugin dir and passes the content assertion.
- README + CLAUDE.md describe the marketplace install + the triple-file version-bump invariant.
- **Full pytest suite green.** `/run-scan-secrets` clean.

**HUMAN CHECKPOINTS (after the loop — the agent cannot do these):**
- Live install on Claude Code **and** the consumer app (add marketplace → install → skills appear).
- A consumer-installed plugin skill invokes the calendar connector and writes an event.
- `${CLAUDE_PLUGIN_DATA}` persists a written config across `/plugin update`.
- The full real-confirmation → change reconcile flow on the Incognito calendar (per the shipped feature).

---

## Autonomous Execution & Loop Handoff

This plan is built to be executed by an autonomous loop. Rules for that loop:

**Terminal condition (what "successful implementation" means):** U1→U4 implemented in dependency order,
**every agent-checkable DoD gate green**, and a **PR opened** for Michael's review. **Stop there** — the
human checkpoints above are Michael's next step, not the loop's.

**Must-verify-FIRST gates (resolve the fact before building the dependent unit; if the fact is false, STOP
and surface — do not guess):**
1. Before U3's write-sink prose: is **`${CLAUDE_PLUGIN_DATA}`** a real Claude Code env var (persistent,
   survives `/plugin update`)? If not → fall back to `~/.travel-skills/config.json` and adjust KTD4/KTD6.
2. Before U3's `userConfig` block: what **field types** does `userConfig` support (scalar-only vs
   arrays/objects)? Represent `home_airports`/`auto_approve` accordingly (scalar fallback documented in U3).

**Pre-PR gates (all must pass):** full pytest suite; `/run-audit-plugin` on the local plugin path;
`/run-scan-secrets`; the `package.sh` content assertion.

**Loop discipline:** implement U1 fully and get it green before U2 (the restructure gates everything);
never mark a unit done on a red tree; when a unit's verification is a HUMAN CHECKPOINT, do the
agent-checkable part and leave the checkpoint for the PR. Surface any blocker (a false must-verify fact, an
unexpected schema, a test that can't be made to pass without changing scope) instead of improvising.

**Branch/PR:** branch first (never commit to `main`); open the PR, do not merge (Michael's call).

---

## Sources & Research

- Origin / ADR-003 final: `.claude/work/followups/consumer-plugin-distribution.md`.
- Structural template: `~/Code/gruntwork/gruntwork-marketplace/.claude-plugin/marketplace.json`,
  `plugins/lastmilefirst/.claude-plugin/plugin.json`.
- Consumer plugin + config research (Reese, 2026-07): no native per-user config store on consumer →
  Project instructions primary; `userConfig` + `${CLAUDE_PLUGIN_DATA}` are Claude-Code natives (both carry
  the verify-first flags above). [Plugins reference](https://code.claude.com/docs/en/plugins-reference),
  [Use plugins in Claude](https://support.claude.com/en/articles/13837440-use-plugins-in-claude).
- Three-lens doc review (2026-07-12): coherence / feasibility / adversarial — findings folded into U1–U4,
  the risk table, the split DoD, and this Autonomous Execution section.
- Current CLI/config contract: the two build scripts' `main()` + `load_profile` (default path
  `here.parent.parent / "config.json"`, now off-by-one; `load_profile` requires `{profiles:{…}}`).
