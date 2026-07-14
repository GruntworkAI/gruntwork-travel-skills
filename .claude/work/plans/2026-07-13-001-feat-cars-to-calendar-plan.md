---
title: Cars to Calendar - Plan
type: feat
date: 2026-07-13
topic: cars-to-calendar
artifact_contract: ce-unified-plan/v1
artifact_readiness: requirements-only
product_contract_source: ce-brainstorm
execution: code
---

# Cars to Calendar - Plan

## Goal Capsule

- **Objective:** add `cars-to-calendar`, the family's third skill — agency car-rental confirmations become calendar events with the full family guarantees.
- **Product authority:** this Product Contract (confirmed 2026-07-13); family invariants in `CLAUDE.md` and the shipped flights/lodging SKILL.md patterns.
- **Open blockers:** none. The `core/` extraction question is explicitly out of scope (see Scope Boundaries).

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

### Dependencies / Assumptions

- A connected Google Calendar tool at runtime (family-wide v1 constraint; Outlook remains unsupported).
- Rental confirmations state pickup/return times — no default-time knobs needed (unlike lodging's check-in/out defaults).
- Loyalty knobs must fit `userConfig`'s scalar/multiple-string types; representation (e.g. a multiple-string list of `program:number` entries vs flat scalars) is a planning decision.

### Outstanding Questions

**Deferred to planning**

- Exact per-rental marker key (city + pickup date? confirmation-derived?) and the `:pickup`/`:return`/`:span` suffix grammar.
- How cars detects "a flights ground leg" for the advisory (marker-suffix match on `[ttc:...:from]`-style tokens vs time-window heuristics).
- Loyalty knob representation within scalar-only `userConfig`.
- Whether the lodging interview-delegation pattern (canonical interview lives in flights) extends cleanly to a third skill or cars carries its own knob questions.

### Sources / Research

- Grounding dossier (verbatim repo quotes with file:line): `/tmp/compound-engineering/ce-brainstorm/cars-scope/grounding.md` — family conventions, marker/tag grammar, flights' `ground_transport_mode` modes (`uber`/`pickup`/`dropoff`/`self-drive`), lodging's event-shape precedent, CLI and test contracts.
- Family invariants: `CLAUDE.md` (propose-before-write, dedicated-calendar, rule-of-three); `plugins/gruntwork-travel-skills/core/README.md` (extraction breadcrumb).
- Live incident shaping R9's gather rule: issue #6 (fixed in PR #8).
