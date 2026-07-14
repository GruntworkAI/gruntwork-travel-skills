# Path B validation — cars-to-calendar on Claude Desktop (consumer surface)

**Date:** 2026-07-14
**Scope:** `cars-to-calendar` (v0.4.0) on **Claude Desktop** — the consumer install
path (add a GitHub marketplace in-app) + the paste-blob config model (no filesystem).
**Data:** real rental confirmation, real calendar — **NOT "Travel Agent"** (wired to
Flighty; it propagates). Pick any other real calendar in the first-run interview.

## Why this is different from Path A (and what we're really testing)

Path A (Claude Code, PASSED) installs via `/plugin` and persists config to
`${CLAUDE_PLUGIN_DATA}/config.json` on disk, and the Python build script runs.

**On Desktop the build script does NOT run** — the consumer surface has no code
execution / filesystem for plugin scripts. So the model reads `SKILL.md` and builds
the events **inline, by hand**, then calls the Google Calendar connector directly.
Config likewise has no file: it travels as a `# ttc-config v1` **paste-blob** in the
Travel **Project's custom instructions**, which the model reads from context.

**OPEN QUESTION (Michael, 2026-07-14): Desktop skills CAN run bundled Python** —
so the "no script on Desktop" assumption may be wrong. We determine it empirically
at CP3 rather than assuming. Either outcome is a useful finding.

### Determining whether `build_car_events.py` actually ran (reusable method)

1. **Tool-call inspection (definitive).** Expand the skill's work / tool chips.
   A code-execution/bash tool invoking `build_car_events.py` (or `python3 …path`)
   → **script ran**. Only a Google Calendar `create_event` call, events reasoned in
   prose → **built inline**.
2. **Output fingerprint.** Verbatim appearance of the script's machine artifacts
   proves it ran: field names `expected_count` / `markers` / `booking_tag` /
   `needs_input` / per-event `write` blocks, and the exact cushion sentence
   `"… return event moved N min earlier (leave by X; return by Y)."` (script-generated
   phrasing). Model paraphrase + no such keys → inline.
3. **Ask it:** "Did you run build_car_events.py or build the events by hand?"
   Cross-check against #1.

**2×2 verdict (diff the Desktop events against the script reference below):**

| Script tool-call? | Matches script exactly? | Conclusion |
|---|---|---|
| Yes | Yes | Script ran — Path B tests config-blob → script (inline path unexercised) |
| No | Yes | Built inline AND SKILL.md is a complete runtime spec (best result) |
| No | No | Built inline with gaps — SKILL.md findings to fix |
| Yes | No | Script bug (shouldn't happen; 170 tests) |

**The real Path-B risk (if inline):** is `SKILL.md` complete enough that the model,
with no script, produces the SAME correct output the script does? Reference (what the
script produces for a Denver rental picked up 2026-09-15 10:30, returned 2026-09-18
15:00, cushion 45):

- **span** (all-day) `Salt Lake City — Hertz`, start 2026-09-15, **end 2026-09-19
  (exclusive)**, tz America/Denver
- **pickup** (timed) `Pick up — Hertz (Salt Lake City)` 10:30–11:00
- **return** (timed) `Return — Hertz (Denver)` **14:15–14:45** (cushion 45 → leave-by;
  body says `Return by 15:00`)
- every body: `Confirmation: …`, `Loyalty: …` (if configured), base marker
  `[ttc:car:SALTLAKECITY:2026-09-15]`, booking tag `[ttc:booking:car:{CONF}]`

## Pre-flight (already validated from Claude Code, 2026-07-14)

- marketplace.json is installable-shaped: `gruntwork-travel-skills` v0.4.0, source
  resolves, all three skills present.
- The `# ttc-config v1` paste-blob is accepted verbatim by the build script's
  `--config-json` (sentinel stripped) — confirms the config-delivery FORMAT is sound.
- The live Google connector write + idempotent reconcile already PASSED on Incognito
  (script path). Path B re-validates the SAME connector via the **inline** path.

---

## Checkpoints

Each: **do**, **expect**, **paste back** (what to send me to verify), **if it fails**.

### CP0 — Prereqs
- **Do:** Claude Desktop signed in on the **same Claude account** as this session.
  Google Calendar connector authorized (Desktop → connector/settings). Have (or
  create) a **Project** to hold travel config (e.g. "Travel").
- **Expect:** connector shows Google Calendar connected; a Project exists.
- **Paste back:** "CP0 ok" (or what's missing).
- **If it fails:** authorize the hosted Google connector from claude.ai/Desktop
  (README step 2); Claude Code inherits it, so it's likely already on.

### CP1 — Install the plugin
- **Do:** Settings → Customize → Plugins → **Add marketplace** →
  `GruntworkAI/gruntwork-travel-skills` → install the plugin.
- **Expect:** plugin installs; **`cars-to-calendar`** (plus flights, lodging) appears
  in the skill/plugin list at **v0.4.0**.
- **Paste back:** screenshot or the skill list + version.
- **If it fails:** marketplace not found → check the exact repo slug; plugin lists but
  cars missing → stale cache, remove + re-add the marketplace.

### CP2 — First run: skill emits the config blob
- **Do:** In the Travel Project, start a conversation and paste your **real rental
  confirmation**, then: *"add my rental car to my calendar."* (Agency rental — Hertz/
  Avis/Enterprise/etc. NOT Turo/Zipcar; those shouldn't trigger.)
- **Expect:** with no config yet, the skill runs the **first-run interview** —
  **lists your calendars and asks you to pick one** (don't type a name if it lists).
  Pick a real calendar that is **NOT "Travel Agent"**. It should NOT ask time-of-day
  questions (cars needs none). Then it emits a **`# ttc-config v1` blob** and tells you
  to paste it into the **Project's custom instructions**.
- **Paste back:** the emitted blob verbatim + the calendar list it showed.
- **Verify (I'll check):** blob line 1 is exactly `# ttc-config v1`; it's **sparse**
  (only your calendar pick / any knob you changed — no full 20-knob dump, no invented
  values); a `calendar_ref` was captured for your pick; **no** `flights`/`lodging`
  knobs written by a cars interview.
- **If it fails:** no calendar list (interview typed-name fallback) → connector can't
  list; skill tries to run a script → note it (Desktop shouldn't); blob missing the
  sentinel → SKILL.md bug.

### CP3 — Config pickup + the write (the core)
- **Do:** Paste the blob into the **Project → custom instructions** (NOT the chat).
  Start a **fresh conversation** in that Project, paste the same rental, say *"add my
  rental car."*
- **Expect:** this time **no interview** — the skill reads the blob from Project
  context (ladder rung 3), **proposes** the 3 events (span + pickup + return, with
  dates/times/locations and the target calendar), you confirm, and it **writes to your
  chosen calendar**. Then it should confirm done + which calendar + idempotency.
- **Paste back:** the proposal it showed + confirmation of the write (and open the
  calendar to eyeball the 3 events).
- **Verify (I'll check against the script reference above):** all-day span with
  **exclusive end** (covers pickup→return day inclusive); pickup/return timed with the
  right locations (one-way names each); if you set a cushion, the return starts earlier
  with `Return by {time}` in the body; each event body carries the base marker + the
  `[ttc:booking:car:{CONF}]` tag. **This is the inline-vs-script equivalence test.**
- **If it fails:** interview runs again → blob not being read from Project instructions
  (wrong place, or provenance rule); wrong/blank marker or missing exclusive-end →
  SKILL.md inline instructions incomplete (a real finding to fix).

### CP4 — Idempotency (re-paste)
- **Do:** Same Project, paste the **same** confirmation again, *"add my rental car."*
- **Expect:** the skill **reconciles** — gathers by the booking tag over the window,
  **updates in place**, creates nothing, deletes nothing. No duplicate events.
- **Paste back:** what it said (update vs create) + the calendar still showing exactly
  3 events.
- **If it fails:** duplicates appear → the inline reconcile (gather-by-tag) didn't run
  or the model blind-created — a SKILL.md gap on the no-script surface.

### CP5 (optional) — Change reconcile
- **Do:** Paste a **modified** version (new return date, or one-way return city) with
  the **same confirmation number**, *"update my rental."*
- **Expect:** proposes Updating/Adding/Removing sections; executes update→create→
  delete-last; calendar ends with only the new rental, no orphans.
- **Paste back:** the change proposal + final calendar state.

### Cleanup
- Delete the test events (or keep them if real & wanted). Record results below.

---

## Results (2026-07-14)

| CP | Status | Notes |
|----|--------|-------|
| CP0 prereqs | ✅ | same account, Google connector connected |
| CP1 install | ⚠️→✅ | **first attempt failed: 503 (backend), then 404.** Root cause: consumer install resolves via GitHub **release/tag**, and "Latest" was pre-restructure `v0.1.1` (no `plugins/` layout → 404). Cut `v0.4.0` release at `main` + deleted stale `v0.2.0-rc1` → **installed cleanly.** |
| CP2 interview → blob | ✅ (F2) | interview listed calendars, picked "Travel Agent", emitted `# ttc-config v1` blob. **F2:** blob persisted calendar as `{name:{id}}` — off-spec vs `{connector, calendar_name}`+`calendar_ref`. |
| CP3 write | ✅ (script ran) | Transcript "build the rental JSON and run the script" + `BOZEMAN` slug confirm **the script ran on Desktop**. Times, exclusive-end (Aug 24), tz, tag, titles all correct; Delta SkyMiles correctly NOT taken as car loyalty. |
| CP4 idempotency | ⚠️ (F1) | **F1:** model re-composed bodies → span=base marker, pickup/return=suffixed. Reconcile against actual markers → **span churns (delete+recreate).** Protected the live span (added `:span`); now reconciles clean. |
| flights-seam | ✅ (F3) | Detected BZN Uber ground legs, advised per-trip, deleted **only** the 2 BZN legs at user OK, left LAX. Model did a **user-authorized cross-domain delete** (beyond the old "you delete it yourself" wording). |

**Findings & dispositions:**
- **Distribution [fixed]:** consumer install needs a GitHub release/tag; merge-to-main alone is insufficient. Cut v0.4.0 release; CLAUDE.md release section corrected.
- **F1 [fixed]:** SKILL.md under-pinned the body-marker format → inconsistent set → span churn. Fix: self-identifying suffixed marker per event body (script + SKILL.md + tests); real span protected on-calendar.
- **F2 [fixed]:** persist step now pins the calendar-entry shape (`connector`+`calendar_name`+`calendar_ref`, not bare `{id}`).
- **F3 [fixed]:** blessed user-confirmed, explicitly-scoped cross-domain deletion; kept the autonomous-reconcile domain guard.
- **F4 [fixed]:** SKILL.md now pins the city-key slug (upper, strip non-alnum, ≤24) for pure-inline surfaces (didn't bite here because the script ran).

**Verdict:** Path B **works end-to-end on the consumer surface** — install (once a release/tag exists), recognition, script execution, construction, flights-seam. Findings above fixed in `fix/cars-path-b-hardening` → v0.4.1. Determination outcome: **script ran on Desktop (Yes/Yes cell)** — the inline path stays exercised only via the clean-room test, where F1/F4 were first predicted.
