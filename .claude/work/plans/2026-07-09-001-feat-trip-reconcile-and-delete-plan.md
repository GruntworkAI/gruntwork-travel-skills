---
title: "feat: Trip-as-a-unit reconcile + propose-before-delete for flight/lodging changes"
date: 2026-07-09
type: feat
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
execution: code
product_contract_source: ce-plan-bootstrap
origin: .claude/work/followups/flight-change-handling.md
depth: deep
---

# feat: Trip-as-a-unit reconcile + propose-before-delete for flight/lodging changes

**Target repo:** gruntwork-travel-skills (public, MIT). Paths are repo-relative.

Product Contract preservation: no upstream `ce-brainstorm` contract. Origin is the
settled architecture in `.claude/work/followups/flight-change-handling.md` (Archer's
ADR-002, D1–D6, the domain-namespaced tag scheme, the three-tier locator ladder, the
full unattended delete guardrails, and the 2026-07-09 real-world fixture + legacy-bridge
decision). This plan enriches that origin into implementation units; it does not re-open
any architectural decision.

---

## Summary

Today both skills reconcile idempotently by a **per-segment marker** and **never delete**.
Any change that alters the marker (a reschedule to another day, a rebooking onto different
flights, a cancellation) orphans the old event and leaves it stale. This plan makes a
booking reconcile **as a unit** and adds a **propose-before-delete** path, so a changed
confirmation swaps entries cleanly and a cancellation removes them — without ever silently
writing or deleting.

The mechanism is settled: add a stable, additive **booking tag**
`[ttc:booking:{DOMAIN}:{LOCATOR}]` to every event body alongside the untouched per-segment
marker; on re-run, search that tag (domain-scoped, collision-proof) to gather the whole
booking, diff by segment marker, and **update matched / create new / delete removed**. A
Python `--plan` diff mode owns the slip-prone set-diff; SKILL.md step 4 orchestrates the
calendar work and every propose/confirm gate. Flights ship and are validated first (on a
real ALX↔ASE → LAX↔SLC rebooking); the proven engine then ports to lodging.

---

## Problem Frame

**Who:** a user whose itinerary changes after events are already on the calendar. They get
an updated confirmation (same record locator, different flights), a cancellation, or simply
ask to remove a trip, and re-run the skill.

**What breaks today** (grounded in `flights-to-calendar/scripts/build_events.py:133` and
`flights-to-calendar/SKILL.md:355-365`):

| Change | Result today | Verdict |
|--------|--------------|---------|
| Delay / retime same day | marker unchanged → updates in place | works |
| Gate/terminal change (body) | updates in place | works |
| Reschedule to a **different day** | marker changes → new event; old **orphaned** | broken |
| **Rebooked** onto different flight # / destination | new event; old orphaned | broken |
| **Cancellation** (segment gone) | reconcile only checks present markers; nothing deletes | broken |

**Root cause:** identity is per-segment (`airline+flight# : depart_date : origin`), so any
change to the key orphans the old event, and reconcile has no deletion path at all — the
Python only builds payloads (`build_events.py`), and SKILL.md step 4 explicitly says "Never
delete events in a normal run."

**Real-world driver:** a live booking under a **preserved PNR** was totally rebooked —
ALX↔ASE round trip → LAX↔SLC round trip — with the original already on the calendar from a
prior run. This is the maximal case (zero marker overlap) *and* the hardest corner: those
original events were written before the booking tag existed, so neither a booking-tag search
nor a marker search will find them.

---

## Scope Boundaries

**In scope:**
- Domain-namespaced booking tag on every event, both skills (additive; per-segment marker unchanged).
- Reconcile-as-a-unit: gather by booking tag, diff by marker, update/create/delete.
- Propose-before-delete path (cancellations, explicit removals, orphan cleanup).
- Three-tier locator ladder (own → related-hybrid via calendar-search-and-offer → user-named).
- Legacy-bridge: PNR/confirmation-in-body search + tag backfill for pre-tag events.
- Unattended delete guardrails (`allow_deletes` default false, `max_deletes_per_run`, marker-only interlock).
- A pytest harness (none exists today) + characterization net before touching event construction.
- Flights built and validated first; proven engine ported to lodging.

**Outside this product's identity (not this plan, not later):**
- Creating or targeting any calendar the skill doesn't own (dedicated-calendar guarantee).
- Emailing/forwarding to Flighty or calling any Flighty endpoint.
- A local state store of trip→events (calendar is the only durable memory).

### Deferred to Follow-Up Work
- `cars-to-calendar` (the third skill) and the resulting extraction of the booking-tag +
  diff logic into `core/` (rule-of-three; leave a breadcrumb, do not build the seam now).
- The foreign-event collision scan (known limitation #2, `flights-to-calendar/SKILL.md:419`)
  as a full feature — this plan only requires the delete path to *respect* its principle
  (never mutate a non-skill event), not to implement the classifier.
- Airport→IANA timezone table (unrelated known limitation #1).

---

## Key Technical Decisions

**KTD1 — Domain-namespaced booking tag (Archer Resolution A).**
`[ttc:booking:{DOMAIN}:{LOCATOR}]`, `DOMAIN ∈ {flight, lodging, …}`, stored as an additive
second token in the event body. The per-segment marker format is unchanged (zero migration
break). The domain segment immediately after `booking:` partitions each skill's reconcile
scope *by construction*: a flight search (`[ttc:booking:flight:ABC123]`) can never match a
lodging event even when they share the root locator. The booking-scope search string is the
**full tag including the closing `]`**, matched by `contains` — which also kills prefix
collisions (`ABC12` vs `ABC123`). Rejected: PNR-in-marker (conflates stable/volatile keys,
forces migration), a separate anchor event (calendar clutter, Flighty noise), a local state
DB (impossible in Desktop).

**KTD2 — Diff in Python, execution in SKILL.md (Archer D4/D6).** Add a pure, calendar-free
`--plan` mode to each build script that takes `{new_event_set, existing:[{marker, event_id}]}`
and returns `{to_update, to_create, to_delete:[event_id]}`. Set-diff of suffixed markers is
exactly the slip-prone determinism the script should own. Mirror the algorithm into SKILL.md
step 4 as an inline fallback for no-code-execution runtimes (as event-building already is).

**KTD3 — Three-tier locator ladder + Resolution B (Archer D3).** Resolve the locator in
order, stop at first hit: (1) **own** PNR/confirmation → `[ttc:booking:{DOMAIN}:{LOCATOR}]`;
(2) **related-hybrid** — no own locator but a related booking has one → obtain it via
Resolution B (user-stated wins; else search the stay's date window for a
`[ttc:booking:flight:*]` tag and **offer** it) → anchor with the own domain,
`[ttc:booking:lodging:{ROOT_LOCATOR}]`; (3) **user-named** → `[ttc:booking:{DOMAIN}:u-{slug}]`.
Config-supplied locator is intentionally not first-class (per-trip, not per-install).

**KTD4 — Legacy-bridge via body-text search + backfill (real-example KTD).** `build_body`
already writes `Confirmation: {locator}` into every event (`build_events.py:139-140`,
`build_lodging_events.py:92-93`), including pre-tag events. So when the booking-tag search
returns empty **and** a locator is present, run a secondary **locator-in-body** search
(scoped to the own dedicated calendar + a plausible date window), surface the candidates for
confirmation (propose-before-write), **backfill the booking tag** onto confirmed events, then
reconcile as a unit. This is Resolution B applied to migration, keyed on the locator string
instead of the tag. It composes with the collision principle: only ever adopt/annotate events
the search links to this locator; never touch `fromGmail`/foreign events.

**KTD5 — Delete ordering + unattended guardrails (Archer D4, Michael: FULL).** Execute
**update, then create, then delete last** — a mid-run failure leaves recoverable duplicates,
never a hole (a removed flight with no replacement). A delete candidate is removable **only
if** it carries this domain-scoped booking tag **and** its marker is absent from the new set.
Unattended (`shared.auto_approve`) gates deletion harder than creation: new `allow_deletes`
(default **false**) + `max_deletes_per_run`; when `updates_via_marker_only` is true, deletes
are **forbidden entirely**. A run that would breach a guardrail stops and reports.

**KTD6 — No premature `core/` (Archer D6).** The booking-tag *format* is a documented
convention in each SKILL.md (like the existing marker); the diff *code* is mirrored into each
skill's own `scripts/`. This is the second occurrence, not the rule-of-three trigger; leave a
breadcrumb to extract into `core/` when `cars-to-calendar` lands.

**KTD7 — Test posture: characterization-first, then test-first.** No test harness exists
today. Stand up pytest, pin current build-script output with characterization tests **before**
adding the booking tag (so event construction can't silently regress), then TDD the new diff
engine and delete logic. Tests live in a **top-level `tests/` tree**, outside the packaged
skill dirs — `scripts/package.sh` copies skill dirs wholesale via allowlist, so co-located
tests would leak into the installer zip.

---

## High-Level Technical Design

### Booking-tag scheme

| Case | Tag |
|------|-----|
| Flight, own PNR (Tier 1) | `[ttc:booking:flight:ABC123]` |
| Lodging, own confirmation (Tier 1) | `[ttc:booking:lodging:HIL789]` |
| Lodging anchored to a flight PNR (Tier 2) | `[ttc:booking:lodging:ABC123]` |
| User-named (Tier 3) | `[ttc:booking:lodging:u-tokyo-march]` |

Every event still carries its unchanged per-segment marker (`[ttc:UA1234:2026-08-01:SFO]`)
as the within-booking match key. Booking tag = what groups; segment marker = what changed.

### Reconcile-and-delete flow (SKILL.md step 4, backed by the `--plan` diff engine)

```mermaid
flowchart TD
  A[Parse confirmation → new event set N<br/>each event tagged per KTD3 ladder] --> B[Resolve locator: Tier 1/2/3]
  B --> C{Booking-tag search<br/>domain-scoped, bracket-terminated}
  C -->|hits| E[Existing set E]
  C -->|empty AND locator present| D[Legacy bridge: locator-in-body search<br/>→ confirm → backfill tag]
  D --> E
  C -->|empty, no locator| F[Per-segment idempotency only<br/>update-matched / create-new, NO auto-delete]
  E --> G["--plan diff by segment marker"]
  G --> H[in both → UPDATE]
  G --> I[N only → CREATE]
  G --> J[E only → DELETE candidate<br/>tag present AND marker absent from N]
  H & I & J --> K[Propose: Updating n / Adding n / Removing n w/ reason]
  K --> L{Confirmed?<br/>human, or auto_approve guardrails}
  L -->|yes| M[Execute: UPDATE → CREATE → DELETE last]
  L -->|no / guardrail breach| Z[Stop, surface proposal]
```

### Locator ladder (KTD3)

```mermaid
flowchart LR
  T1{Own PNR /<br/>confirmation?} -->|yes| U1["[ttc:booking:DOMAIN:LOCATOR]"]
  T1 -->|no| T2{Related booking's<br/>locator discoverable?}
  T2 -->|user-stated| U2[use it directly]
  T2 -->|calendar search| O[offer nearby flight trip → confirm]
  O --> U2b["[ttc:booking:DOMAIN:ROOT]"]
  T2 -->|none / ambiguous| T3{User names<br/>the trip?}
  T3 -->|yes| U3["[ttc:booking:DOMAIN:u-slug]"]
  T3 -->|no| P[per-segment idempotency only, no auto-delete]
```

---

## Output Structure

```
tests/                       # NEW — top-level, excluded from the installer zip
  conftest.py
  flights/
    test_build_events.py     # characterization of current output (U1)
    test_booking_tag.py      # tag emission (U2)
    test_reconcile_plan.py   # diff engine + ALX→LAX fixture (U3)
    fixtures/
      alx_ase_roundtrip.json # original booking (real fixture)
      lax_slc_roundtrip.json # rebooked itinerary (real fixture)
  lodging/
    test_build_lodging.py    # characterization (U7)
    test_reconcile_plan.py   # ported diff engine (U7)
pyproject.toml               # NEW — pytest config (excluded from zip)
```

`flights-to-calendar/scripts/build_events.py` and
`lodging-to-calendar/scripts/build_lodging_events.py` gain the booking tag + `--plan` mode
(product code, ships). Both `SKILL.md` files gain the reconcile/delete orchestration and the
booking-tag convention. `config.example.json` gains the `auto_approve` delete keys.

---

## Implementation Units

### Phase A — Foundation and flights

### U1. Test harness + characterization net
**Goal:** stand up pytest and lock the *current* output of `build_events.py` so later units
can't silently regress event construction when the booking tag is added.
**Requirements:** KTD7. Prerequisite for every behavior-changing unit.
**Dependencies:** none.
**Files:** `pyproject.toml` (new), `tests/conftest.py` (new),
`tests/flights/test_build_events.py` (new),
`tests/flights/fixtures/alx_ase_roundtrip.json` (new),
`tests/flights/fixtures/lax_slc_roundtrip.json` (new).
**Approach:** minimal pytest config; invoke `build_events.build_events`/`emit` directly on
fixture JSON and snapshot the returned events, `markers`, and `expected_count`. Capture the
real ALX↔ASE and LAX↔SLC itineraries as fixtures now (used again in U3). Confirm `tests/` and
`pyproject.toml` are **not** in the `scripts/package.sh` allowlist so they never ship.
**Execution note:** Characterization-first — write these against current behavior before any
change in U2.
**Patterns to follow:** the script's existing `main()`/`emit()` contract
(`build_events.py:374`, `:337`).
**Test scenarios:**
- Current outbound+return round trip → exact event list, marker list, and `expected_count` are pinned.
- Derived events (`:to`, `:apt`, `:layover`, `:curb`, `:from`) present with correct suffixes.
- Body contains `Confirmation: {pnr}` and the segment marker for a booking with a PNR.
- `package.sh` dry file list contains no `tests/`, `pyproject.toml`, or `__pycache__`.
**Verification:** `pytest` green against unmodified scripts; packaging file list unchanged.

### U2. Domain-namespaced booking tag on the flight event model
**Goal:** every flight event carries `[ttc:booking:flight:{LOCATOR}]` in its body, additive to
the untouched segment marker.
**Requirements:** KTD1.
**Dependencies:** U1.
**Files:** `flights-to-calendar/scripts/build_events.py` (modify `build_body`),
`flights-to-calendar/SKILL.md` (metadata-convention section, `:367`),
`tests/flights/test_booking_tag.py` (new).
**Approach:** append the booking tag as a second bracketed token in `build_body`; locator
comes from the resolved ladder value (U4) but for Tier-1 flights it is the PNR already in the
receipt. Keep the body lean; tag is Flighty-invisible (parser reads titles). Document the tag
convention in SKILL.md alongside the existing marker convention.
**Execution note:** Test-first for the new tag; U1's characterization guards everything else.
**Test scenarios:**
- PNR present → body contains both `[ttc:booking:flight:{PNR}]` and the segment marker.
- Tag survives on every derived event of the booking, not just the flight event.
- Locator normalized (uppercase, whitespace stripped) into the tag.
- Characterization snapshot from U1 updates in exactly one way: the added tag line (no other drift).
**Verification:** `pytest` green; a built event set shows the tag on all segments.

### U3. Reconcile diff engine — `--plan` mode
**Goal:** a pure, calendar-free function that diffs a new event set against existing events
and returns update/create/delete instructions.
**Requirements:** KTD2, KTD5 (delete predicate).
**Dependencies:** U2.
**Files:** `flights-to-calendar/scripts/build_events.py` (add `--plan` CLI mode + diff fn),
`flights-to-calendar/SKILL.md` (step 4: inline-fallback mirror of the algorithm),
`tests/flights/test_reconcile_plan.py` (new).
**Approach:** input `{new_event_set, existing:[{marker, event_id}]}`; output
`{to_update, to_create, to_delete}`. Match by full segment marker (with suffixes). A delete
candidate is an existing event whose marker is absent from N — the caller guarantees `existing`
was gathered by the domain-scoped booking tag, so scope safety holds. Mirror the exact
algorithm into SKILL.md prose as the no-Python fallback.
**Execution note:** Test-first, including the real fixture as the headline case.
**Technical design (directional):** `plan(N, existing) -> {update: [...], create: [...], delete: [event_id...]}`;
`delete = [e for e in existing if e.marker not in {n.marker for n in N}]`. Directional only.
**Test scenarios:**
- **Covers AE1.** ALX↔ASE existing → LAX↔SLC new (zero marker overlap): every existing → delete, every new → create, zero updates.
- **Covers AE2.** One segment retimed to another day: that marker → (delete old + create new); unchanged segments → update-in-place, no orphan.
- **Covers AE3.** Cancellation — a segment dropped from N: its existing event → delete; survivors untouched.
- Same itinerary re-run (no change): all update, zero create, zero delete (idempotent).
- Empty `existing` (first write): all create, zero delete.
- Derived events follow their parent (a deleted flight takes its `:to`/`:apt`/… with it).
**Verification:** `pytest` green; the ALX→LAX fixture yields all-delete/all-create/zero-update.

### U4. Locator-resolution ladder + tag helpers
**Goal:** resolve the booking locator through the three tiers and format the tag consistently.
**Requirements:** KTD3.
**Dependencies:** U2.
**Files:** `flights-to-calendar/scripts/build_events.py` (locator normalize/slug/format helpers),
`flights-to-calendar/SKILL.md` (step 1/step 4: the ladder as orchestration),
`tests/flights/test_booking_tag.py` (extend).
**Approach:** helpers own the deterministic bits (normalize a locator, slugify a user name,
format `[ttc:booking:{domain}:{locator}]`). The ladder itself is SKILL.md orchestration:
Tier 1 reads the PNR; Tier 2 (rare for flights, first-class for lodging) is Resolution B —
user-stated wins, else calendar-search-and-offer; Tier 3 prompts for a name and mints
`u-{slug}`. If declined, degrade to per-segment idempotency only (no auto-delete).
**Test scenarios:**
- Tier-1 PNR → `[ttc:booking:flight:ABC123]`.
- User-named slug → `[ttc:booking:flight:u-{slug}]`; slug is lowercase, hyphenated, ASCII-safe.
- Locator with lowercase/whitespace → normalized identically in tag and search string.
- Search string for a locator is bracket-terminated (`…:{loc}]`) — prefix `ABC12` does not match `ABC123`.
**Verification:** `pytest` green; helpers produce collision-safe, normalized tags.

### U5. Legacy-bridge: locator-in-body search + tag backfill
**Goal:** find and adopt pre-tag events (written before this feature) so a post-launch change
reconciles as a unit instead of orphaning.
**Requirements:** KTD4.
**Dependencies:** U3, U4.
**Files:** `flights-to-calendar/SKILL.md` (step 4: legacy-bridge branch),
`tests/flights/test_reconcile_plan.py` (extend — the bridge feeds the diff engine).
**Approach:** SKILL.md orchestration — when the booking-tag search is empty but a locator is
present, run a secondary body-text search for `Confirmation: {locator}` (own calendar +
date window), surface the candidates for confirmation, backfill the booking tag onto confirmed
events (update-in-place), then feed them to the diff engine as `existing`. Respect the
collision principle: only adopt events the locator search links; never touch `fromGmail`/foreign
events — surface anything ambiguous.
**Execution note:** No new pure logic beyond feeding the engine; validated via the fixture +
live Incognito run (U6 verification). The testable slice is that adopted events, once tagged,
diff correctly.
**Test scenarios:**
- **Covers AE1.** Existing ALX-ASE events carry the segment marker + `Confirmation: {PNR}` but **no booking tag**; after bridge-backfill they enter `existing` and the LAX-SLC diff proposes remove-all-old / add-all-new.
- Legacy event whose body locator matches but whose `eventType == fromGmail` → surfaced, not auto-adopted.
- Booking-tag search non-empty → bridge is skipped entirely (no redundant body search).
**Verification:** `pytest` green; the fixture reconciles as a unit through the bridge path.

### U6. Delete-path orchestration, change-diff UX, and unattended guardrails
**Goal:** rewrite flights step 4 to reconcile-as-a-unit with a propose-before-delete flow and
delete-hardened unattended guardrails.
**Requirements:** KTD2, KTD5; change-diff UX (moved / new / gone).
**Dependencies:** U3, U4, U5.
**Files:** `flights-to-calendar/SKILL.md` (step 3 propose + step 4 write/reconcile),
`config.example.json` (auto_approve delete keys), `flights-to-calendar/SKILL.md` version note.
**Approach:** step 4 becomes: resolve locator → domain-scoped booking-tag search (wide forward
window) → legacy bridge if empty → `--plan` diff → **propose three sections** (Updating n /
Adding n / **Removing n, each with title + reason**) → on confirm, execute **update, create,
delete last**. Extend `shared.auto_approve` with `allow_deletes` (default false) and
`max_deletes_per_run`; forbid deletes when `updates_via_marker_only` is true; stop-and-report
on any guardrail breach. Add the keys and a comment to `config.example.json`.
**Execution note:** Test-first where logic is Python (guardrail evaluation if factored into a
helper); the orchestration prose is validated by live Incognito run.
**Test scenarios:**
- **Covers AE5.** `auto_approve.enabled=true, allow_deletes=false` + a diff with deletes → deletes refused/surfaced; updates+creates proceed.
- `allow_deletes=true, max_deletes_per_run=2` + 3 deletes → run stops and reports, writes nothing.
- `updates_via_marker_only=true` → deletes forbidden regardless of `allow_deletes`.
- Proposal renders a Removing section with a human-readable reason per event.
- Execution order is update → create → delete (delete strictly last).
**Verification:** `pytest` green on guardrail logic; **live**: on the **Incognito** calendar
(not the Flighty-wired one), seed ALX-ASE with the current skill, run the new reconcile with
LAX-SLC, confirm the proposal shows remove-4 / add-4 and executes delete-last with no orphans.

### Phase B — Lodging port

### U7. Port booking tag + diff engine to lodging
**Goal:** mirror U2+U3 into the lodging build script (no shared `core/`).
**Requirements:** KTD1, KTD2, KTD6, D5.
**Dependencies:** U3 (proven engine).
**Files:** `lodging-to-calendar/scripts/build_lodging_events.py` (booking tag in `build_body`
+ `--plan` mode), `lodging-to-calendar/SKILL.md` (metadata convention + step 4 inline
fallback), `tests/lodging/test_build_lodging.py` (new — characterization),
`tests/lodging/test_reconcile_plan.py` (new).
**Approach:** characterize current lodging output first, then add `[ttc:booking:lodging:{LOCATOR}]`
to `build_body` (`build_lodging_events.py:90`) and the same pure diff mode. Locator is the
reservation/confirmation number (already written as `Confirmation: {confirmation}` at `:92-93`).
Mirror, don't share.
**Execution note:** Characterization-first on `build_lodging_events`, then test-first on the port.
**Test scenarios:**
- Characterization: current stay/`:in`/`:out` events + markers + count pinned before change.
- Confirmation present → body carries `[ttc:booking:lodging:{CONF}]`.
- Diff engine parity: moved check-in date → delete-old/create-new; same stay re-run → idempotent.
**Verification:** `pytest` green; lodging tags and diffs identically to flights.

### U8. Lodging reconcile/delete orchestration + lodging-dominant Tier 2/3
**Goal:** lodging step 4 gains the unit reconcile + delete path, with the locator ladder's
Tier 2/3 as first-class (no-confirmation is the dominant lodging case).
**Requirements:** KTD3 (Resolution B), KTD4, KTD5, D5.
**Dependencies:** U6 (proven orchestration), U7.
**Files:** `lodging-to-calendar/SKILL.md` (step 3 propose + step 4 reconcile/delete + ladder),
`config.example.json` (shared auto_approve keys already added in U6 — confirm lodging reads them).
**Approach:** mirror U5+U6 orchestration into lodging SKILL.md. Elevate Tier 2 (Resolution B:
a stay with no own confirmation searches its date window for a `[ttc:booking:flight:*]` tag
and offers to anchor to the trip PNR) and Tier 3 (user-named) since most stays lack a
confirmation. Legacy bridge keys on `Confirmation: {conf}` in the body, identical mechanism.
**Execution note:** Orchestration prose; validated live on Incognito.
**Test scenarios:**
- **Covers AE4.** Stay with no confirmation, a flight `[ttc:booking:flight:ABC123]` in the same window → offered → on confirm, tagged `[ttc:booking:lodging:ABC123]`, reconciles as a unit.
- No own confirmation and no nearby flight → Tier 3 prompt; declined → per-segment idempotency, no auto-delete.
- Cancelled stay → propose-remove the `:stay`/`:in`/`:out` events; delete-last.
- Unattended guardrails behave identically to flights (shared `auto_approve`).
**Verification:** `pytest` green on shared logic; **live** Incognito: a no-confirmation stay
anchors to a flight PNR and a cancelled stay removes cleanly.

---

## Acceptance Examples

- **AE1 (golden, real fixture):** ALX↔ASE round trip already on the calendar (pre-tag,
  same PNR) → rebooked to LAX↔SLC → skill finds the old events via the legacy bridge, backfills
  the tag, proposes remove-4 / add-4, executes delete-last, leaves zero orphans.
- **AE2:** Same PNR, one segment moved to another day → that segment relocates, the rest
  unchanged, no duplicate.
- **AE3:** Same PNR, one segment cancelled → propose-remove that event only; survivors intact.
- **AE4:** Lodging stay with no confirmation number, part of a trip whose flight has a PNR →
  anchored to the trip via calendar-search-and-offer (Tier 2), reconciles as a unit.
- **AE5:** Unattended run, `allow_deletes=false` → deletes surfaced not executed; updates and
  creates proceed within guardrails.

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Connector search is title-only, not body/`contains` | Pre-existing assumption — today's marker idempotency already relies on body-text search. If it breaks, both the marker and the booking tag fail together (no *new* risk). Degrade note in SKILL.md. |
| A trip rescheduled beyond the scope-search window is missed | Wide forward window (recommend today−2d … latest+400d) + per-segment fallback catches within-window changes. |
| Legacy locator-in-body search false-positives (same locator string elsewhere) | Scoped to the own dedicated calendar + date window + **propose-before-write** (user confirms candidates). Never auto-adopt `fromGmail`/foreign events. |
| Deleting a flight event Flighty already synced | Flighty dedupes by flight#/date and re-scans; deletion + recreate under the same title is the same as an update to Flighty. Validate on Incognito, not the Flighty-wired calendar. Note in SKILL.md. |
| Live-calendar deletion is destructive | Propose-before-delete, delete-last ordering, unattended guardrails default-off; all validation on the **Incognito** calendar per the testing invariant. |
| Tests leaking into the installer zip | `package.sh` is allowlist-based; `tests/`+`pyproject.toml` are top-level and unlisted. U1 asserts the packaged file list. |

**Dependencies:** a connected calendar with create + list/search tools (existing step-0 gate);
no new external dependencies.

---

## System-Wide Impact

- **Both skills' SKILL.md step 4** change from "search→update/create, never delete" to
  "gather-by-booking→diff→update/create/delete-last." The dedicated-calendar guarantee and
  propose-before-write invariants are *strengthened*, not relaxed (delete scope is provably
  domain+locator).
- **`config.example.json`** gains `auto_approve.allow_deletes` + `max_deletes_per_run`;
  document them and their safe defaults.
- **Invariant check:** `core/` stays empty (KTD6); `config.json` stays gitignored;
  idempotent-writes invariant extended, not regressed.
- **Version bumps:** flights SKILL.md (from v0.7) and lodging SKILL.md (from v0.2) — a release
  tag follows the CLAUDE.md tag mechanism after merge (out of plan scope; noted for handoff).

---

## Definition of Done

- Both skills reconcile a changed booking as a unit and delete removed/cancelled segments,
  always behind a propose/confirm gate.
- The real ALX↔ASE → LAX↔SLC fixture passes as an automated test **and** as a live Incognito
  run (legacy bridge → remove-4/add-4 → delete-last, zero orphans).
- Unattended guardrails enforce `allow_deletes` default-false, `max_deletes_per_run`, and the
  `updates_via_marker_only` interlock.
- pytest harness green; `package.sh` file list contains no test/dev artifacts.
- `core/` still empty; breadcrumb recorded for the `cars-to-calendar` extraction.

---

## Sources & Research

- Origin: `.claude/work/followups/flight-change-handling.md` (Archer ADR-002 + 2026-07-09
  decisions and real-world fixture).
- Current reconcile: `flights-to-calendar/SKILL.md:311-365` (propose + write/reconcile),
  `:419-434` (collision-scan principle the delete path must respect).
- Marker + body: `flights-to-calendar/scripts/build_events.py:133` (`flight_marker`),
  `:137-146` (`build_body`, `Confirmation: {pnr}`); `lodging-to-calendar/scripts/build_lodging_events.py:62`
  (`lodging_marker`), `:90-98` (`build_body`, `Confirmation: {confirmation}`).
- Packaging constraint: `CLAUDE.md` Releases & packaging (allowlist `package.sh`).
- Testing invariant: memory — use the **Incognito** calendar, not the Flighty-wired one.
