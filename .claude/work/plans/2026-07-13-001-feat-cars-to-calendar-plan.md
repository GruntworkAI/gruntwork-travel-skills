---
title: Cars to Calendar - Plan
type: feat
date: 2026-07-13
deepened: 2026-07-14
topic: cars-to-calendar
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-brainstorm
execution: code
---

# Cars to Calendar - Plan

## Goal Capsule

- **Objective:** add `cars-to-calendar`, the family's third skill — agency car-rental confirmations become calendar events with the full family guarantees.
- **Product authority:** this Product Contract (confirmed 2026-07-13); family invariants in `CLAUDE.md` and the shipped flights/lodging SKILL.md patterns.
- **Open blockers:** none. The `core/` extraction question is explicitly out of scope (see Scope Boundaries).
- **Product Contract preservation:** unchanged. Planning enriched this artifact in place (requirements-only → implementation-ready); no R/F/AE IDs were altered. The four planning-deferred questions are resolved as KTD1–KTD4 below.

---

## Product Contract

### Summary

A new `cars-to-calendar` skill turns an agency rental confirmation (round-trip or one-way) into three or four calendar events: a lodging-style all-day "have a car" bar across the rental days plus timed pickup and return events. It ships as a third standalone copy of the family pattern — markers, booking tag, idempotent reconcile, propose-before-write, config ladder — and stays advisory-only at the boundary with flights-to-calendar's ground legs.

### Problem Frame

Car rentals are the one major travel-confirmation type the family ignores. Today a pasted rental confirmation either does nothing or tempts the model into improvising a bare calendar event with none of the family's guarantees — no marker, no booking tag, invisible to reconcile when the booking changes. The family's roadmap has always named this skill (`README.md:30`), and its absence also blocks the long-planned rule-of-three decision on `core/`.

### Key Decisions

- **Event shape: all-day span + timed pickup + timed return.** The span is the month-view payoff (mirrors lodging's "where am I this week" bar: city-first title, exclusive end date); the timed events carry the operational detail (location, confirmation number, return-by deadline). A single spanning timed event was rejected as week-view noise; timed-only was rejected as losing glanceability.
- **Advisory-only at the flights seam.** When a rental pickup or return overlaps a flights-created ground leg on the same calendar, cars surfaces the overlap in its proposal and lets the user decide. It never writes, edits, or deletes another skill's events — the domain-guard invariant (a skill touches only its own markers) holds family-wide.
- **Two config knobs plus loyalty.** A `cars` config section carries `return_cushion_min` (pads the return event earlier for fuel/queue/shuttle) and rental loyalty program/number (carried into event bodies, mirroring flights' loyalty handling). Everything else comes from the confirmation, which — unlike hotels — always states times.
- **Third standalone copy; no shared-code work.** Cars mirrors the proven flights/lodging pattern file-for-file. The `core/` extraction is deliberately not part of this work (see Scope Boundaries).

### Requirements

**Parsing and trigger scope**

- R1. The skill triggers on agency car-rental confirmations (Hertz, Avis, Enterprise, National, Budget, etc.) — forwarded confirmation emails, pasted booking details, or a described rental — and extracts company, confirmation number, pickup/return locations, dates, and times.
- R2. One-way rentals are supported: pickup and return may carry different locations, and every event names its own location.
- R3. The skill description explicitly names Turo/peer-to-peer and car-share/hourly (Zipcar-style) confirmations as non-triggers so the skill does not misfire on them.

**Event shape**

- R4. A confirmed rental produces: an all-day span across the rental days (city-first title, exclusive end date per the lodging convention), a timed pickup event at the pickup location, and a timed return event at the return location carrying the return-by deadline.
- R5. The return event starts `return_cushion_min` before the stated return time when the knob is set, so the calendar reflects when to leave, not just the deadline.
- R6. Event bodies carry the confirmation number, loyalty program/number when configured, and the family's two hidden identity tokens.

**Family guarantees**

- R7. Every event carries a per-rental marker and the booking tag `[ttc:booking:car:{LOCATOR}]` (exact marker key chosen during planning), namespaced so no other skill's reconcile can match it.
- R8. Propose-before-write: parse → propose (showing dates, times, locations, and target calendar) → write only on confirmation, honoring `auto_approve` guardrails in unattended runtimes.
- R9. Re-running the same confirmation updates in place; a changed booking reconciles as a unit (gather via window list + tag match — never a confirmation-text search — diff, update/create/delete-last, delete-scope sanity check), matching the family reconcile contract.
- R10. Config resolves through the family's four-source ladder unchanged; the first-run interview extends with the `cars` knobs; persistence follows the sparse/verbatim rule.

**Flights seam (advisory)**

- R11. During propose, cars checks the target calendar for a flights-created ground leg overlapping its pickup or return window. On overlap it adds an advisory to the proposal naming the specific overlapping event and the user's options; it performs no cross-domain write.
- R12. The advisory must not instruct the user to change a global config value as a per-trip remedy — flights' `ground_transport_mode` is global, so the advisory offers per-trip options (leave the leg, delete it yourself, or re-run flights for this trip with self-drive) with the global-knob caveat stated.

**Distribution and tests**

- R13. The skill ships inside the existing plugin (`plugins/gruntwork-travel-skills/skills/cars-to-calendar/` with SKILL.md, README.md, and a deterministic build script exposing the family CLI contract: `--input`, `--config`, `--config-json`, `--profile`, `--plan`).
- R14. `cars` knobs appear in `plugin.json` `userConfig` (scalar/multiple-string types only) and `config.example.json`; version bumps to 0.4.0 across the triple-file invariant.
- R15. Tests mirror the family layout (`tests/cars/`), and the prose-gate suite extends to cover the cars SKILL.md (ladder sources, forbidden sinks, gather/persist literals, knob placement).

### Key Flows

- F1. New rental
  - **Trigger:** user pastes an agency rental confirmation.
  - **Steps:** config resolves via the ladder (interview on first run) → parse → propose span + pickup + return with zones and target calendar → user confirms → write → verify markers present exactly once.
  - **Outcome:** three events on the travel calendar; re-paste is idempotent.
- F2. Rental change
  - **Trigger:** a changed confirmation (new dates, different return location) with the same confirmation number.
  - **Steps:** resolve booking tag → gather old events by window list + tag match → diff → propose update/create/delete sections with the delete-scope sanity check → execute update, create, delete-last → verify.
  - **Outcome:** the calendar reflects only the new rental; no stale or orphaned events.
- F3. Airport-rental advisory
  - **Trigger:** propose runs and the pickup window overlaps a flights ground leg on the same calendar.
  - **Steps:** cars names the overlapping event in the proposal with per-trip options (R12) → user decides → cars writes only its own events.
  - **Outcome:** informed user, untouched flights events.

### Acceptance Examples

- AE1. **Covers R2, R4.** Given a one-way rental (pick up SLC Tue 10:30 AM, return DEN Fri 3:00 PM), when confirmed, then the span runs Tue–Fri (exclusive end Sat), the pickup event sits at SLC, and the return event sits at DEN with the 3:00 PM deadline in its body.
- AE2. **Covers R5.** Given `return_cushion_min: 45` and a 3:00 PM return, when events build, then the return event starts at 2:15 PM and its body states the 3:00 PM return-by time.
- AE3. **Covers R3.** Given a Turo trip confirmation, when pasted, then cars-to-calendar does not trigger (and nothing else in the family claims it).
- AE4. **Covers R11, R12.** Given flights previously wrote "Travel from SLC Airport" 10:45–11:45 and a rental pickup at SLC 10:30, when cars proposes, then the proposal names that flights event and offers per-trip options without suggesting a global config change as the fix.
- AE5. **Covers R9.** Given a rental rebooked from 3 days to 5 days under the same confirmation number, when reconciled, then the span and return event update in place, nothing duplicates, and no event outside the booking tag is a delete candidate.

### Scope Boundaries

**Deferred for later**

- **The `core/` extraction — deliberately unplanned.** Cars shipping puts the family at the rule-of-three bridge; whether to extract the shared seam is a fresh decision made afterward with three real copies in hand, not a unit of this plan.
- Turo/peer-to-peer and car-share/hourly support.
- Any per-trip transport-mode mechanism in flights (the advisory works around today's global knob; changing flights is not this skill's job).

**Outside this product's identity**

- Cross-domain event writes (cars editing or deleting flights/lodging events) — the domain-guard invariant is family law.
- Ground-transport events (rides to/from the rental counter) — flights owns all ground movement.
- Creating or targeting calendars outside the configured ones.

**Deferred to Follow-Up Work** (plan-local sequencing)

- No follow-up work carved out of this plan yet. If U2's overlap helper proves it wants a richer time-model (multi-day overlap, timezone-crossing legs), that becomes a follow-up, not an in-plan expansion.

### Dependencies / Assumptions

- A connected Google Calendar tool at runtime (family-wide v1 constraint; Outlook remains unsupported).
- Rental confirmations state pickup/return times — no default-time knobs needed (unlike lodging's check-in/out defaults).
- Loyalty knobs must fit `userConfig`'s scalar/multiple-string types; representation resolved in KTD3.

---

## Planning Contract

### Key Technical Decisions

**KTD1 — Marker key + suffix grammar (resolves deferred Q1).**
Per-rental marker `[ttc:car:{PICKUP_KEY}:{PICKUP_DATE}]` with three suffixes: `:span`, `:pickup`, `:return`. `PICKUP_KEY` is the uppercased, separator-less, 24-char slug of the pickup **city** (fall back to the pickup location string, then the rental company) — the exact `slug()` helper lodging uses. Keying on pickup city + pickup date mirrors lodging's city + check-in-date rationale: you rarely start two rentals in the same city on the same day. The booking tag is `[ttc:booking:car:{LOCATOR}]` per R7, `car` domain-namespaced so no other skill's reconcile matches it.
**Locator ladder is two-tier, not three** (a deliberate divergence from lodging): a rental almost always carries its *own* confirmation number, so Tier 1 (own confirmation, normalized) is the common path — the reverse of lodging, where the hybrid PNR-anchor is common. Cars therefore **drops** lodging's Tier-2 related-confirmation/flight-PNR hybrid entirely; the ladder is (1) own confirmation → (2) user-named `u-{slug}` fallback when a rental somehow lacks a number. Rationale: the hybrid tier exists to give confirmation-less lodging a group key; cars doesn't have that problem, and adding the hybrid would invite cars to adopt a flight's PNR, muddying the domain guard for no benefit.

**KTD2 — Flights-seam detection (resolves deferred Q2).**
Window-list + marker-domain match — never a time-window heuristic alone. The runtime lists the target calendar over the pickup window and the return window (each ± a small pad), and the pure helper `flag_flight_overlaps` selects events whose hidden marker is a **flight ground leg**: the marker matches `[ttc:<AIRLINECODE>…]` (starts `[ttc:` and is NOT `[ttc:lodging:`, `[ttc:car:`, or `[ttc:booking:`) **and** carries a `:to` or `:from` suffix. That suffix is precisely what flights stamps on ground legs (`m_first + ":to"`, `m_last + ":from"` in `build_events.py`), so the match targets rides, not flight segments. "Overlap" = the leg's time interval intersects the pickup or return event's interval. This reuses the family's "window list + marker match, never text search" reconcile discipline and avoids false positives from unrelated calendar events. The seam is **advisory only** (R11/R12): name the overlapping event, offer per-trip options, write nothing cross-domain. Detection is split the same way reconcile is — the runtime gathers live events; the script classifies and computes overlaps deterministically, giving AE4 a unit-testable surface.

**KTD3 — Loyalty knob representation in scalar-only `userConfig` (resolves deferred Q3).**
Two `cars`-section knobs, both within `userConfig`'s scalar/multiple-string constraint:
- `car_loyalty` — `type: string, multiple: true`; each entry is `Program:Number` (e.g. `Hertz Gold Plus Rewards:1234567`). Maps to `cars.loyalty` (an array; kept as an array through assembly exactly like `home_airports`). At build time the script matches the rental company against the loyalty list by case-insensitive program-name containment and injects the matched `Loyalty:` line into event bodies. A per-rental `loyalty` field in the input JSON (when the confirmation itself states one) overrides, mirroring flights' per-segment loyalty.
- `return_cushion_min` — `type: number, min: 0, default: 0`. Default 0 means "return event = the stated deadline" so the skill never silently shifts an event earlier; the user opts in per R5's "when the knob is set" phrasing. When applied it is surfaced in `needs_input`.

Both map flatly into the `cars` section via the step-0 assembly table (`car_loyalty` → `cars.loyalty`, `return_cushion_min` → `cars.return_cushion_min`), and both key names are unique across the existing flights/lodging knobs (no collision).

> **Shipped as `loyalty`, not `car_loyalty`.** During implementation the loyalty knob was renamed to the bare `loyalty` (field `cars.loyalty`) so the userConfig key matches its config-section field name — the family's mapping-pin test (`SECTION_FOR_KEY`) requires `key == section-field`, which `car_loyalty → cars.loyalty` would have violated. No collision exists (flights loyalty lives in input JSON, not config). References to `car_loyalty` in KTD3 and U5 below read `loyalty` as shipped.

**KTD4 — Interview delegation extends cleanly (resolves deferred Q4).**
Yes — the third confirmation proves the pattern, it doesn't strain it. Cars delegates the `shared` interview to flights' canonical step-0a (calendar-first list-and-pick, dedicated-calendar promise, Google-only), then appends its own `cars`-section knob questions — exactly as lodging appends its check-in/out-time questions. Because a rental confirmation always states pickup/return times, cars asks **nothing time-related**; the only cars-specific interview touches are the optional `return_cushion_min` and `car_loyalty`, both defaulted, so the interview often adds zero cars-specific questions. Persistence is sparse/verbatim per the family rule (a cars interview writes no flights/lodging knobs).

### Alternatives Considered

- **Marker keyed on confirmation number instead of city+date** — rejected: a marker is the *within-booking* match key (which event changed), and the booking tag already carries the confirmation. Keying the marker on the confirmation too would collapse span/pickup/return distinctions onto one key and break the suffix model the whole family uses.
- **Seam detection by pure time-window overlap** (any calendar event overlapping the pickup window) — rejected: false-positives on meetings, lodging check-ins, anything on the travel calendar in that window. The marker-domain match is what makes the advisory precise.
- **Loyalty as a single scalar string** (`"Hertz:123"`) — rejected: a traveler holds loyalty numbers with several agencies; a `multiple: true` list is the honest shape and matches the `home_airports` precedent.

---

## High-Level Technical Design

Identity-token grammar and the three-event shape (mirrors lodging; `car` domain):

```
Rental: Hertz, conf H3ZQ9X, pick up Salt Lake City 2026-08-04 10:30,
        return Denver 2026-08-08 15:00, return_cushion_min = 45

  span     all-day   "Salt Lake City — Hertz"     [ttc:car:SALTLAKECITY:2026-08-04]:span
           start 2026-08-04T00:00:00, end 2026-08-09T00:00:00 (return +1, exclusive)
  pickup   timed     "Pick up — Hertz (SLC)"      [ttc:car:SALTLAKECITY:2026-08-04]:pickup
           2026-08-04 10:30–11:00, America/Denver
  return   timed     "Return — Hertz (DEN)"       [ttc:car:SALTLAKECITY:2026-08-04]:return
           2026-08-08 14:15–14:45  (15:00 − 45m);  body: "Return by 15:00"

  booking tag on every body:  [ttc:booking:car:H3ZQ9X]
```

Flights-seam advisory (KTD2), advisory-only:

```
for each new car event in {pickup, return}:
    gather live calendar events over [event.start − pad … event.end + pad]
    keep e where is_flight_ground_leg(e.marker):        # [ttc:<AIRLINE>…] + :to/:from
        marker starts "[ttc:"  AND NOT lodging|car|booking  AND suffix in {:to,:from}
    keep e where intervals_overlap(e, car_event)
    → emit advisory: name e, offer per-trip options (leave / delete-yourself /
      re-run flights self-drive for this trip);  state ground_transport_mode is global
    → NEVER write, edit, or delete e            # domain guard
```

Reconcile is the family contract unchanged (booking-tag window gather → `plan_reconcile` diff → update, create, delete-last → verify; `delete_guardrail` for unattended runs), reused verbatim from lodging with `domain="car"`.

---

## Output Structure

```
plugins/gruntwork-travel-skills/skills/cars-to-calendar/
  SKILL.md                       # U3 — standalone instruction text
  README.md                      # U4 — domain-specific detail
  scripts/
    build_car_events.py          # U1 (construct + reconcile) + U2 (seam helper)
tests/cars/
  test_build_car.py              # U1
  test_reconcile_plan.py         # U1
  test_flight_seam.py            # U2
  test_config_json.py            # U5
  fixtures/
    slc_den_oneway.json          # U1
    slc_roundtrip.json           # U1
```

Modified in place: `plugins/gruntwork-travel-skills/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `README.md`, `plugins/gruntwork-travel-skills/config.example.json`, `plugins/gruntwork-travel-skills/config-builder.html`, `tests/test_skill_ladder_gates.py`. `core/` is untouched (rule-of-three decision is post-plan).

---

## Implementation Units

### U1. `build_car_events.py` — event construction, locator ladder, reconcile

- **Goal:** the deterministic builder that turns a parsed rental into the span/pickup/return event set, resolves the booking locator (KTD1 two-tier), and diffs against existing events for idempotent reconcile — the cars analogue of `build_lodging_events.py`.
- **Requirements:** R1, R2, R4, R5, R6, R7, R9; KTD1, KTD3.
- **Dependencies:** none.
- **Files:**
  - `plugins/gruntwork-travel-skills/skills/cars-to-calendar/scripts/build_car_events.py` (create)
  - `tests/cars/test_build_car.py` (create)
  - `tests/cars/test_reconcile_plan.py` (create)
  - `tests/cars/fixtures/slc_den_oneway.json`, `tests/cars/fixtures/slc_roundtrip.json` (create)
- **Approach:** copy `build_lodging_events.py` as the spine and adapt: `car_marker(r)` → `[ttc:car:{slug(city|location|company)}:{pickup_date}]`; three events with suffixes `:span`/`:pickup`/`:return`; span is all-day, exclusive end = return_date + 1, full-midnight-ISO timestamps (the lodging all-day lesson); pickup/return are 30-min timed blocks in the rental's zone; return event start = return_time − `return_cushion_min` (clamped ≥ 0), body carries a `Return by {return_time}` line. One-way support: pickup and return each carry their own location; span title uses pickup city. Loyalty injection per KTD3 (config list match by company, or per-rental `loyalty` override). Reuse `normalize_locator`/`canonical_locator`/`booking_tag`/`user_named_locator`/`plan_reconcile`/`delete_guardrail`/`base_marker`/`owns_marker` (owns = `[ttc:car:`) — adapt `resolve_booking_locator` to the two-tier ladder (drop the hybrid). `flatten_profile(..., skill="cars")`; keep `--config`/`--config-json`/`--profile`/`--plan` CLI parity. Include a Tier-1-only `gather_legacy_existing` (rentals always have a confirmation, so the legacy bridge is the simple case).
- **Patterns to follow:** `skills/lodging-to-calendar/scripts/build_lodging_events.py` end-to-end; input-JSON docstring shape at file top.
- **Execution note:** build the event-construction path test-first from the AE1/AE2 fixtures before wiring reconcile.
- **Test scenarios** (`test_build_car.py`, `test_reconcile_plan.py`):
  - `Covers AE1.` One-way SLC→DEN: span start = pickup date, end = return date + 1 (exclusive); pickup event location = SLC, return event location = DEN; return body contains the 3:00 PM deadline. Marker keys are `[ttc:car:SALTLAKECITY:…]` with `:span`/`:pickup`/`:return`.
  - `Covers AE2.` `return_cushion_min: 45`, 15:00 return → return event start 14:15, end 14:45; body states "Return by 15:00"; a `needs_input` entry notes the cushion was applied.
  - `return_cushion_min` default 0 → return event start == stated return time; no `needs_input` cushion note.
  - Round-trip (same pickup/return city) builds the same three events; span title city-first `{City} — {Company}`.
  - Loyalty: company `Hertz` + config `["Hertz Gold:123","Avis Preferred:9"]` → body `Loyalty: Hertz Gold:123`; no match → no Loyalty line; per-rental `loyalty` field overrides the config match.
  - `expected_count` == 3; `markers` lists the three suffixed markers; `booking_tag` == `[ttc:booking:car:{CONF}]` (normalized).
  - Locator ladder: own confirmation (normalized upper/whitespace) is Tier 1; no confirmation + user-named → `u-{slug}`; no confirmation + no name → `booking_tag` is null and reconcile falls back to per-rental marker only.
  - Timezone: invalid IANA raises a one-line error; return date before pickup date emits a warning.
  - `--plan` reconcile: `Covers AE5.` existing set with same markers → all `to_update`; a re-dated rental (new pickup date, same confirmation) → span+return `to_update`/`to_create`, stale events in `to_delete`; nothing outside the booking tag is a delete candidate. `delete_guardrail` verdicts (`proceed`/`skip_deletes`/`abort_run`) match lodging's semantics under the same `auto_approve` inputs.

### U2. Flights-seam advisory helper in `build_car_events.py`

- **Goal:** the pure, testable classifier + overlap detector that powers the advisory-only flights seam (KTD2).
- **Requirements:** R11, R12; KTD2.
- **Dependencies:** U1.
- **Files:**
  - `plugins/gruntwork-travel-skills/skills/cars-to-calendar/scripts/build_car_events.py` (modify — add `is_flight_ground_leg(marker)`, `intervals_overlap(...)`, `flag_flight_overlaps(car_events, calendar_events)`; surface results in `--plan` output under `flight_overlaps` and/or a `--flag-overlaps` path)
  - `tests/cars/test_flight_seam.py` (create)
- **Approach:** `is_flight_ground_leg(marker)` returns true when `marker` starts `[ttc:` and is not `[ttc:lodging:`/`[ttc:car:`/`[ttc:booking:` and ends with a `:to` or `:from` suffix. `flag_flight_overlaps` takes the built car events (pickup/return with start/end/zone) plus a list of gathered calendar events (`{marker, summary, start, end}`), keeps flight ground legs whose interval intersects a pickup/return interval, and returns advisory records `{car_event, flight_event_summary, options}` — options are the three per-trip choices from R12, never a global-config change. The helper never mutates or emits a write for a flight event. Interval math is naive-local within a single zone (family v1 single-zone assumption); document the boundary.
- **Patterns to follow:** `owns_marker`/`base_marker` domain-guard style in the lodging/flights scripts; the "window list + marker match, never text search" rule in both SKILL.md step-4 sections.
- **Test scenarios** (`test_flight_seam.py`):
  - `Covers AE4.` A flight ground leg `[ttc:UA5:2026-08-04:SLC]:from` "Travel from SLC…" 10:45–11:45 and a car pickup at SLC 10:30–11:00 → one advisory naming the flight event; options are the three per-trip choices; no option mentions changing `ground_transport_mode` globally; the flight event id never appears in any write/delete list.
  - `is_flight_ground_leg`: true for `[ttc:AA100:…:LAX]:to` and `…:from`; false for a bare flight segment marker (no `:to`/`:from`), false for `[ttc:car:…]:pickup`, `[ttc:lodging:…]:in`, `[ttc:booking:car:…]`.
  - No overlap (flight leg outside pickup/return windows) → empty advisory list.
  - Return-window overlap is detected as well as pickup-window overlap.

### U3. `cars-to-calendar/SKILL.md`

- **Goal:** the standalone instruction text a model follows at runtime — configure → parse → propose → write, the metadata convention, and the seam advisory prose.
- **Requirements:** R1, R3, R6, R7, R8, R9, R10, R11, R12; KTD1, KTD2, KTD4.
- **Dependencies:** U1, U2 (the prose references the script's flags and output shape).
- **Files:** `plugins/gruntwork-travel-skills/skills/cars-to-calendar/SKILL.md` (create)
- **Approach:** mirror `lodging-to-calendar/SKILL.md` section-for-section: frontmatter `name`/`description` with the R3 non-trigger sentence (Turo/peer-to-peer and Zipcar-style car-share are NOT this skill); the "no ground transport — flights owns it" note; the all-day span rules; step 0a (delegate the shared interview to flights' canonical step-0a, append the two `cars` knob questions — KTD4); step 0 four-source read ladder verbatim (the prose-gate asserts all four sources and structural equivalence); the full step-0 assembly table naming **every** `userConfig` knob (flights + lodging + cars) so the file stands alone; step 1 parse (company, confirmation, pickup/return locations+dates+times, IANA zone derivation, loyalty); step 2 build via `build_car_events.py`; step 2a two-tier locator ladder (KTD1); step 3 propose with the update/add/remove sections **and the flights-seam advisory** (R11/R12 wording — per-trip options, global-knob caveat); step 4 reconcile-as-a-unit with the "window list + tag match, never a confirmation-text search" gather rule and delete-scope sanity check; metadata convention (two identity tokens, `car` domain). Keep the sparse/verbatim persist rule literal (prose-gate asserts it).
- **Execution note:** after drafting, run the prose-gate suite (U6 wires cars into it) and fix any missing literal until green.
- **Test scenarios:** enforced by the parametrized prose-gates in U6 (`test_step0_names_all_four_ladder_sources`, `test_step0_ladders_are_structurally_equivalent`, `test_step0_assembly_table_names_every_userconfig_knob`, `test_reconcile_gather_forbids_text_search_and_checks_delete_scope`, `test_persist_rule_is_sparse_and_verbatim`) once cars is added to `SKILLS`. No separate unit test for prose.

### U4. `cars-to-calendar/README.md`

- **Goal:** domain-specific user detail for the cars skill (the root README stays the shared family entry point).
- **Requirements:** R13.
- **Dependencies:** U3.
- **Files:** `plugins/gruntwork-travel-skills/skills/cars-to-calendar/README.md` (create)
- **Approach:** mirror the lodging README shape — what it does, the three-event shape, one-way support, the two config knobs, the flights-seam advisory behavior, Google-only v1 caveat, and the "no ground transport" boundary.
- **Test expectation:** none — documentation, no runtime behavior. (`test_manifests.py` only checks manifest identity, not README prose.)

### U5. Manifests, config surfaces, and version bump to 0.4.0

- **Goal:** register the cars knobs and cut the release across the triple-file version invariant.
- **Requirements:** R13, R14; KTD3.
- **Dependencies:** U1 (knob names finalized).
- **Files:**
  - `plugins/gruntwork-travel-skills/.claude-plugin/plugin.json` (modify — add `return_cushion_min` and `car_loyalty` to `userConfig`; refresh `description` to name cars; `version` → `0.4.0`)
  - `.claude-plugin/marketplace.json` (modify — `metadata.version` and `plugins[0].version` → `0.4.0`; refresh `plugins[0].description`)
  - `README.md` (modify — version reference and cars in the skill list)
  - `plugins/gruntwork-travel-skills/config.example.json` (modify — add a `cars` section: `return_cushion_min`, `loyalty`)
  - `plugins/gruntwork-travel-skills/config-builder.html` (modify — add a cars section producing `cars: { return_cushion_min, loyalty }`)
  - `tests/cars/test_config_json.py` (create — mirror `tests/flights/test_config_json.py`)
- **Approach:** `return_cushion_min` as `{type: number, min: 0, default: 0}`; `car_loyalty` as `{type: string, multiple: true}` (KTD3). Keep the `min` schema shape the existing `test_userconfig_options_use_only_supported_schema` gate accepts. The config-builder change follows its existing flights/lodging field pattern (the roundtrip test asserts the emitted object shape).
- **Test scenarios** (`test_config_json.py`, plus existing gates):
  - `flatten_profile(skill="cars")` merges `shared` + `cars`, exposing `return_cushion_min` and `loyalty`; a legacy flat profile passes through.
  - `--config-json` inline (with and without the `# ttc-config v1` sentinel line) parses to the same cars profile as `--config` on a file.
  - Existing `test_versions_match_everywhere` passes at 0.4.0 across all three version sites.
  - Existing `test_userconfig_options_use_only_supported_schema` and `test_home_airports_is_a_multi_string_array`-style checks accept the two new options; `car_loyalty` is a multi-string array.

### U6. Wire cars into the prose-gate and config-builder test suites

- **Goal:** the family test harness covers cars automatically, so cars can't drift from the ladder/persist/gather invariants.
- **Requirements:** R15.
- **Dependencies:** U3, U5.
- **Files:**
  - `tests/test_skill_ladder_gates.py` (modify — add `"cars": PLUGIN_ROOT / "skills" / "cars-to-calendar" / "SKILL.md"` to `SKILLS`; extend `test_step0_ladders_are_structurally_equivalent` to assert `orders["cars"] == LADDER_SOURCES`)
  - `tests/test_config_builder_roundtrip.py` (modify — assert the config-builder emits the cars section)
- **Approach:** adding cars to the `SKILLS` dict auto-parametrizes the per-skill gates; the one explicit assertion to extend is the structural-equivalence test (it names flights and lodging by hand). Extend the config-builder roundtrip to cover the cars fields added in U5.
- **Test scenarios:**
  - All parametrized gates now run for `cars` and pass (four ladder sources present; assembly table names every knob; gather forbids text search + names the delete-scope check; persist rule is sparse/verbatim).
  - `test_step0_ladders_are_structurally_equivalent` asserts cars presents the same four sources in the same order as flights and lodging.
  - Config-builder roundtrip: filling the cars fields yields `cars: { return_cushion_min: <n>, loyalty: [...] }` in the built config object.

---

## Verification Contract

- `python3 -m pytest tests/` is green, including the new `tests/cars/` suites and the newly-parametrized cars prose-gates.
- `test_versions_match_everywhere` passes with `0.4.0` at all three version sites (plugin.json, marketplace metadata, marketplace entry).
- Each feature-bearing unit's enumerated test scenarios pass; AE1, AE2, AE4, AE5 have direct `Covers AE#` tests.
- Manual live smoke (execution-time, not automated): paste a real agency rental confirmation in Claude Code, confirm the proposal shows span + pickup + return with the right zones and target calendar, write, and verify the three markers appear exactly once; re-paste and confirm idempotent update (no duplicates). Use the "Incognito" calendar for testing, not "Travel Agent". Record in a session note.
- `/run-scan-secrets` clean before push (public repo; this change touches config + scripts).

## Definition of Done

- All six units landed; `cars-to-calendar/` ships SKILL.md + README.md + `scripts/build_car_events.py`.
- `tests/cars/` mirrors the family layout and passes; prose-gates cover cars.
- Version is `0.4.0` across the triple-file invariant; `cars` knobs live in `plugin.json` `userConfig`, `config.example.json`, and `config-builder.html`.
- The flights seam is advisory-only and proven by the AE4 test: cars never writes, edits, or deletes a flight event.
- `core/` is untouched — the rule-of-three extraction decision is explicitly left for a post-cars session.
- Scope boundaries honored: no Turo/car-share support, no ground-transport events, no cross-domain writes, no new/foreign calendars.

---

## Sources / Research

- Requirements origin: this file's Product Contract (ce-brainstorm, confirmed 2026-07-13).
- Family template read during planning: `skills/lodging-to-calendar/SKILL.md` and `scripts/build_lodging_events.py` (event shape, all-day exclusive-end + midnight-ISO lesson, locator ladder, `plan_reconcile`/`delete_guardrail`/`gather_legacy_existing`, domain-guard `owns_marker`).
- Flights ground-leg grammar for KTD2: `skills/flights-to-calendar/scripts/build_events.py` — `ground_title(...)` and the `:to`/`:from` suffix assignment (`m_first + ":to"`, `m_last + ":from"`); `ground_transport_mode` modes (uber/pickup/dropoff/self-drive).
- Interview delegation source: `skills/flights-to-calendar/SKILL.md` step 0a (canonical shared interview) and lodging's delegation of it.
- Test gates to extend: `tests/test_skill_ladder_gates.py` (`SKILLS` dict, structural-equivalence assertion, parametrized per-skill gates), `tests/test_manifests.py` (version parity), `tests/test_config_builder_roundtrip.py`.
- Version-bump invariant: `CLAUDE.md` "Cutting a release" (triple-file bump in one commit).
- Live incident shaping R9's gather rule: issue #6 (fixed in PR #8).
