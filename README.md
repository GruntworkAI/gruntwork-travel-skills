# gruntwork-travel-skills

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

A family of Claude skills that turn travel confirmations into clean, accurate
calendar events. Each skill handles one domain (flights and lodging today; ground
transport planned) and shares a single setup: one dedicated calendar, one config,
one first-run interview.

Published by **GruntworkAI**.

> **Heads up — these skills write to your calendar.** They create and update
> events through your connected Google Calendar account (v1 is Google-only — see
> [Work / Outlook calendars](#work--outlook-calendars)). By design a skill only
> writes after you review and confirm a proposal, and only to the dedicated
> calendar you name in config (it never creates a calendar and never touches your
> other calendars). Install pointing at a **dedicated, empty calendar** you made
> for this, review proposals before approving, and note that the same write
> access applies in an unattended runtime (e.g. an always-on agent). Keep the
> travel calendar skill-owned and the blast radius stays bound to it.

---

## Skills in this family

| Skill | Status | What it does |
|---|---|---|
| [`flights-to-calendar`](./plugins/gruntwork-travel-skills/skills/flights-to-calendar) | available | Flight confirmations → door-to-door events (flights, layovers, airport time, ground transport), each in the correct local timezone |
| [`lodging-to-calendar`](./plugins/gruntwork-travel-skills/skills/lodging-to-calendar) | available | Hotels, Airbnbs, or a friend/family stay → all-day "where am I" span (+ timed check-in/out for hotels), in local time |
| [`cars-to-calendar`](./plugins/gruntwork-travel-skills/skills/cars-to-calendar) | available | Agency car rentals → all-day "I have a car" span + timed pickup/return (one-way supported), in local time |

Each skill has its own `SKILL.md` and `README.md` with domain-specific detail.
This file covers the setup they share.

---

## Shared setup (do this once for the whole family)

### 1. Create a dedicated travel calendar (you, not the skill)

Make a new, empty **Google** calendar just for this — e.g. `Travel`. The skills
**never create a calendar**; they write only to the one you name in config, and
stop with an error if it doesn't exist. A dedicated calendar bounds blast radius
and keeps flight-tracker ingestion clean (see the flights skill's README for the
Flighty setup). (Want events in Outlook too? See
[Work / Outlook calendars](#work--outlook-calendars).)

### 2. Connect the calendar connector

Authorize **Google Calendar** in Claude. On Claude Desktop this is the connectors
settings; Claude Code inherits connectors authorized on the same Claude account.
The hosted Google connector must be authorized from Claude.ai / Desktop.

The hosted Microsoft 365 connector is **read-only** — it can't create events — so
v1 doesn't use it for writes; there's no need to authorize it for these skills.
See [Work / Outlook calendars](#work--outlook-calendars) for how Outlook fits in.

### 3. Install

The repo is its own plugin marketplace — one add, and updates arrive through the
native plugin mechanism (no zips to download).

**Current version:** 0.4.0

**Claude Code:**

```
/plugin marketplace add GruntworkAI/gruntwork-travel-skills
/plugin install gruntwork-travel-skills
```

Later, `/plugin update gruntwork-travel-skills` picks up new versions.

**Claude app (claude.ai / Desktop / mobile):** Settings → Customize → Plugins →
Add marketplace, enter `GruntworkAI/gruntwork-travel-skills`, then install the
`gruntwork-travel-skills` plugin from it.

**OpenClaw / ZeroClaw (self-hosted filesystem runtimes):** clone the repo and
point your runtime at the plugin's skills under
`plugins/gruntwork-travel-skills/skills/` (`flights-to-calendar/`, etc.); the
shared `config.json` lives at the plugin root
(`plugins/gruntwork-travel-skills/config.json`). See
[Running in OpenClaw / ZeroClaw](#running-in-openclaw--zeroclaw) below for the
self-hosted specifics. If you need a drop-in copy without git,
`scripts/package.sh` (legacy) still builds a clean zip of the plugin.

### 4. Configure (once, shared by every skill)

How setup happens depends on your runtime:

- **Filesystem runtimes (Claude Code / OpenClaw / ZeroClaw):** just start a skill.
  On first use it detects there's no `config.json`, runs a short interview, and
  **writes `config.json` for you** — nothing to copy by hand.
- **Claude Desktop:** Desktop has no filesystem access, so the skill can't save
  the file for you. It interviews you the same way, then shows you the finished
  config to save once into the skills folder. (Prefer to do it yourself? Copy
  `config.example.json` to `config.json` and fill in the `REPLACE_ME` values.)

The config is a profile with a `shared` section (calendars, targets, home label —
used by every skill) plus one section per skill (e.g. `flights` for the
flight-specific knobs). `config.json` is gitignored, so your personal values are
never published.

```jsonc
{
  "active_profile": "default",
  "profiles": {
    "default": {
      "shared": {
        "calendars": { "personal": { "connector": "google", "calendar_name": "Travel" } },
        "default_targets": ["personal"],
        "home_label": "Home"
      },
      "flights": { "home_airports": ["LAX"], "arrival_cushion_min": 90, "...": "..." }
    }
  }
}
```

---

## Work / Outlook calendars

**v1 is Google-only.** The skills write events directly to Google calendars. The
hosted Microsoft 365 / Outlook connector is **read-only** — it can't create
events — so there's no truthful "write to Outlook" path to ship yet, and the
config (including a `work` calendar) resolves to Google.

If you live in Outlook, three bridges are planned for **v2** to get these events
in front of you without a write that silently fails:

- **Subscribe to the Google calendar from Outlook** — add your travel Google
  calendar to Outlook as a subscribed (read-only) calendar; events flow one way.
- **Add yourself as an invitee** — the skill writes to Google as usual but adds
  your Outlook address as an event invitee, so Google emails an invite that lands
  in your Outlook calendar (per-event or whole-itinerary opt-in).
- **Generate an `.ics` file** — export a whole itinerary (or one event) as an
  `.ics` you import into Outlook.

Until v2 lands, point `work` at a Google calendar.

---

## Requirements

- A Claude runtime that loads skills (OpenClaw / ZeroClaw, Claude Code, Claude
  Desktop).
- A Google Calendar connector (v1 writes to Google only; see
  [Work / Outlook calendars](#work--outlook-calendars)).
- A paid Claude plan (hosted connectors require one).
- Code execution is optional (accelerates the deterministic helpers where
  available; skills follow the same rules inline where it isn't).

---

## Running in OpenClaw / ZeroClaw

These skills are runtime-agnostic by design — each `SKILL.md` discovers the
calendar tools at runtime and never hardcodes tool names — so they run in a
self-hosted runtime as-is. What differs from Claude Desktop is the *environment*
around them, not the skills:

**1. You provide the calendar tools.** Desktop's hosted Google connector doesn't
exist in a self-hosted runtime. Stand up a Google Calendar **MCP server** in the
runtime and authorize it with your own OAuth credentials or service account. The
skills will discover and use whatever create/update/search-event tools the runtime
exposes; your job is to make those tools present. The config's logical `connector`
label (`"google"`) maps to whichever discovered tool serves that calendar — the
names need not match literally. (The schema keeps `connector` per calendar so v2
can add Outlook without a migration, but v1 resolves every target to Google.)

**2. Validate the calendar semantics once.** The skills depend on two behaviors
that MCP servers expose differently: all-day events stored as a *date* type with
an exclusive end date (lodging), and timed flight events that carry an explicit
UTC offset so a cross-timezone flight renders correctly. Before trusting an
unattended agent, do one round-trip test against your server — create a lodging
all-day span and a cross-zone flight, then read them back and confirm the dates
and local times render as written. If your server normalizes times to one zone or
drops the all-day date type, fix that at the server before going live.

**3. Decide the unattended-write policy.** Every skill *proposes before it writes*
and waits for a human to confirm. An always-on agent has no human in the loop, so
that gate is governed by `shared.auto_approve` in `config.json`:

```jsonc
"auto_approve": {
  "enabled": false,             // default: still require confirmation; nothing auto-writes
  "calendars": ["personal"],    // auto-writes allowed only to these logical targets
  "max_events_per_run": 20,     // refuse a run that would write more (runaway-parse guard)
  "future_dated_only": true,    // never auto-touch past-dated events
  "updates_via_marker_only": false  // true = only update marker-matched events, never create
}
```

With `enabled: false` (the default, and the only behavior in Desktop / Claude
Code), an unattended run **surfaces the proposal and stops** rather than writing
blind. Turn it on only once you've validated step 2, and keep the guardrails tight
— the dedicated travel calendar is what bounds the blast radius. A run that would
breach a guardrail stops and reports instead of writing.

---

## Repo layout

```
gruntwork-travel-skills/
  README.md                          <- you are here (shared setup)
  LICENSE                            <- MIT
  .gitignore                         <- ignores config.json
  .claude-plugin/
    marketplace.json                 <- marketplace index (this repo IS the marketplace)
  plugins/
    gruntwork-travel-skills/         <- the plugin (what an install ships)
      .claude-plugin/plugin.json     <- plugin manifest (name, version)
      config.example.json            <- template (committed)
      config.json                    <- your values (gitignored; you create)
      core/                          <- shared spine (placeholder; see core/README.md)
      skills/
        flights-to-calendar/         <- SKILL.md + README.md + scripts/
        lodging-to-calendar/         <- SKILL.md + README.md + scripts/
        cars-to-calendar/            <- SKILL.md + README.md + scripts/
  scripts/package.sh                 <- legacy repo tooling: builds a side-load zip (not shipped)
  tests/                             <- dev-only test harness (not shipped)
```

A marketplace install ships the plugin directory only. The legacy side-load zip
(`scripts/package.sh`) contains the plugin content plus `README.md` and `LICENSE`
— the repo tooling above and the `.claude/` working directory are stripped out.

---

## Design notes

- **Shared config, not yet shared code.** The family-level config is shared from
  day one because the user's setup is obviously common. Shared executable code
  (`core/`) is deliberately deferred until a second skill defines the seam — see
  `core/README.md`.
- **Propose before write.** Every skill parses, proposes, and writes only on
  confirmation. This matters most in unattended runtimes.
- **Idempotent.** Events carry a hidden marker so re-running an itinerary updates
  in place instead of duplicating.

---

## License

MIT — see [`LICENSE`](./LICENSE). © 2026 GruntworkAI.
