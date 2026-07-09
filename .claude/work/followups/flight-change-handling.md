# Followup: what happens when a flight changes?

Captured 2026-07-08 (pausing to a new thread). New feature/issue raised by Michael.

## The question
A user's itinerary changes after events are already on the calendar — a delay, a
reschedule to another day, a rebooking onto different flights/destinations, or a
cancellation. They get an updated confirmation (or just ask to remove a flight) and
re-run the skill. What should happen?

## The two scenarios to support (Michael's framing)

**1. Same record locator, different flights.** The confirmation comes back under the
**same PNR / record locator** but with changed flights — different times,
destinations, dates, or flight numbers. The skill should **recognize it's the same
booking and swap out the entries**: update the segments that changed, add new ones,
and remove the ones that are gone — reconciling the trip as a *unit* keyed on the
record locator, not leaving stale duplicates behind.

**2. Cancellation or explicit removal.** A flight is cancelled, or the user simply
asks to remove a flight/trip. The skill should **remove the corresponding events**
(propose-before-delete — never silently delete).

## Why this needs work (grounded in current code)
Flight idempotency marker (`flights-to-calendar/scripts/build_events.py:133`):
```
[ttc:{airline}{flight_number}:{departure_date}:{origin}]
```
Keyed on airline+flight number, **departure DATE**, and origin — **not the time, and
not the PNR** (PNR only lives in the event body as `Confirmation: {pnr}`). Write path
is search → update → create → reconcile (marker-matched). Consequences:

| Change | Result today | Verdict |
|--------|--------------|---------|
| Delay / retime **same day** | marker unchanged → updates in place | ✅ works |
| Gate/terminal change (body) | updates in place | ✅ works |
| Reschedule to a **different day** | marker changes → new event; old **orphaned** | ❌ |
| **Rebooked** onto different flight # / destination | marker changes → new event; old orphaned | ❌ |
| **Cancellation** (segment gone) | reconcile checks present markers; nothing deletes a dropped one | ❌ stale lingers |

**Root cause:** identity is per-segment (date+flight#+origin), so any change to the
key orphans the old event, and reconcile never removes markers that dropped out of
the itinerary. Both of Michael's scenarios fail today.

## Design direction
- **Trip identity = record locator (PNR).** Promote PNR to a first-class trip anchor
  so all segments of a booking are reconciled together. On re-run with a known PNR:
  find every event carrying that PNR, diff against the new itinerary, then
  **update matched / create new / delete removed** — the "swap out entries" behavior.
  - Marker-key decision (architecture — Archer): keep the per-segment marker for
    within-trip matching, but add PNR as the grouping key. Handle PNR-absent
    confirmations (fallback to a best-effort trip window + user confirm).
- **Change-diff UX (Dino).** When a changed confirmation overlaps an existing trip,
  show what moved / what's new / what's gone and confirm before writing or deleting.
- **Deletion path.** Add a propose-before-delete flow for cancellations and explicit
  removals (respects the never-silent-write invariant); reuse for orphan cleanup.
- **Lodging parity.** Lodging marker is city + check-in date — same orphan class for a
  moved/cancelled stay; design should cover both skills (its "record locator" is the
  reservation/confirmation number).

## First steps for the new thread
1. Read reconcile logic in step 4 of both SKILL.md — confirm it never deletes today.
2. Archer: promote PNR to trip identity + the marker-key change (gates everything).
3. Plan the reconcile-as-a-unit + change-diff + propose-before-delete UX.

## Decisions locked (2026-07-09 — Archer consult ADR-002 + Michael sign-off)
Step 1 verified: `build_events.py` has no delete path; reconcile is SKILL.md-driven and
never removes a dropped marker. Both scenarios fail today, as described above.

Archer's ADR-002 (full text in the 2026-07-09 session; spine below) + Michael's calls.
**Tag scheme FINAL: domain-namespaced `[ttc:booking:{DOMAIN}:{LOCATOR}]`** (DOMAIN ∈
{flight, lodging, car…}). This supersedes the earlier `[ttc:booking:{LOCATOR}]` and the
`ABC123-lodging` suffix — Michael adopted the namespaced form (collision-proof by
construction, contains-safe). Examples: flight `[ttc:booking:flight:ABC123]`; lodging own
conf `[ttc:booking:lodging:HIL789]`; lodging anchored to a flight PNR
`[ttc:booking:lodging:ABC123]` (same root locator, own domain).
- **D1 — Two orthogonal keys.** Keep the per-segment marker unchanged (zero migration
  break). Add the stable, body-stored **booking tag** above to every event. Segment marker
  = what changed; booking tag = what groups. Additive body token, Flighty-invisible.
- **D2 — Reconcile-as-a-unit.** Re-run searches the **full domain-scoped tag**
  `[ttc:booking:{own-domain}:{LOCATOR}]` (bracket-terminated `]` included, `contains`-matched)
  over a wide forward window → that set is both the existing events and the deletion scope.
  Diff by segment marker: in-both → update, new-only → create, existing-only → **delete
  candidate** (removable ONLY if it carries this domain-scoped tag AND its marker is absent
  from the new set). Reconcile scope is ALWAYS domain+locator, never locator alone — a
  flight reconcile physically cannot enumerate lodging events even sharing a root locator.
- **D3 — Locator ladder (FINAL; IN SCOPE this cut — "lodging needs it"):** run in order,
  stop at first that resolves.
  1. **Tier 1 — Own locator** → `[ttc:booking:{DOMAIN}:{LOCATOR}]`. Full unit-reconcile.
  2. **Tier 2 — Related-confirmation hybrid.** No own locator but a related booking has one
     (canonical: a stay inside a trip whose flight has a PNR). Obtain the root locator via
     **Resolution B**, then anchor with the OWN domain: `[ttc:booking:lodging:{ROOT_LOCATOR}]`.
     *Resolution B (how lodging learns the flight PNR):* (i) **user-stated wins** ("this hotel
     is for my UA trip ABC123") → use directly; else (ii) **calendar-search-and-offer** —
     lodging searches the stay's date window (±1–2d) for a `[ttc:booking:flight:*]` tag and
     OFFERS it (propose-before-write; coincidental overlap is why the user confirms); else
     (iii) multiple trips → ask which; nothing found → fall to Tier 3. Never auto-picks.
     Config-supplied locator is NOT first-class (per-trip, not per-install).
  3. **Tier 3 — User-provided** → prompt for a name → `[ttc:booking:{DOMAIN}:u-{slug}]`.
     If declined, degrade to per-segment idempotency only (update-matched/create-new, NO
     auto-delete); deletions then only via the user-confirmed trip-window scope.
- **D4 — Deletion path.** Diff/plan in Python (`--plan` mode, pure/calendar-free) mirrored
  as SKILL.md inline fallback; execution in SKILL.md proposes update/add/**remove-with-reason**
  and executes **delete last**. Legacy events self-heal (backfill booking tag on next touch);
  marker-orphans without a booking tag are surfaced, never auto-deleted.
  **Unattended guardrails (Michael: FULL):** `allow_deletes` (default false) +
  `max_deletes_per_run`; no deletes when `updates_via_marker_only` is true.
- **D5 — Lodging parity.** Same model; no-confirmation is the *dominant* lodging case, so
  the D3 ladder is first-class there (drives the "lodging needs it" call on Tier 3).
- **D6 — No premature `core/`.** Booking-tag format = documented convention in each
  SKILL.md; diff code mirrored into each skill's `scripts/`. Breadcrumb: extract to `core/`
  when `cars-to-calendar` (third skill) lands. Second occurrence, not the rule-of-three trigger.

Downstream ownership (per Archer): **Dino** = moved/new/gone change-diff UX; **Paloma** =
`--plan` diff mode + SKILL.md delete orchestration.

**Next:** fold Archer's revised D3 → `/ce-plan` for the implementation plan.

## Real-world acceptance fixture + legacy bridge (2026-07-09, Michael)
Michael has a live example: a flight totally rebooked under a **preserved PNR** —
originally **ALX↔ASE round trip**, now **LAX↔SLC round trip**. The original was
written to his calendar by the *current* skill. This is the **maximal reconcile case**:
same PNR, zero segment-marker overlap → every old event is a delete-candidate, every
new event a create, nothing updates. Adopted as the plan's **golden acceptance fixture**.

**The corner it exposes — legacy events predate the booking tag.** The old ALX-ASE
events carry only per-segment markers, NOT `[ttc:booking:flight:{PNR}]` (the tag doesn't
exist yet). On re-run with LAX-SLC: booking-tag search finds nothing (no tag) AND
per-segment search finds nothing (different flights) → old events would orphan.

**Legacy-bridge KTD (Michael: FOLD INTO PLAN — extends D4).** `build_body` already
writes `Confirmation: {pnr}` into every event body, legacy ones included. So: when the
booking-tag search is empty **but a PNR is present**, run a **secondary PNR-in-body
search** (scoped to own calendar + plausible date window) to catch legacy events →
**backfill the booking tag** onto them → reconcile as a unit. This is Resolution B
(calendar-search-and-offer) applied to the migration case, keyed on the PNR string
instead of the tag; same propose-before-write safety. Turns a post-launch rebooking
from "orphan + manual confirm" into a clean automatic swap.

**Live validation caveat.** End-to-end validation runs against the **Incognito** calendar,
NOT the Flighty-wired "Travel Agent" calendar (testing invariant). Reproduce the legacy
corner by adding ALX-ASE to Incognito with the current skill, then running the new
reconcile with LAX-SLC.

## Plan scoping decisions (2026-07-09, confirmed)
- **Landing shape:** flights-first (build + prove the full diff/delete/reconcile path on
  flights, validated on the ALX→LAX fixture), THEN port the proven engine to lodging.
- **Test posture:** characterization-first on the existing reconcile (lock current
  update/create behavior), THEN test-first on the new diff/delete logic before implementing.
  Carry an `Execution note` on the risky units.
