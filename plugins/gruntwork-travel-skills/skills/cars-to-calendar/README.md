# cars-to-calendar

Turn an agency car-rental confirmation into calendar events — an all-day "I have
a car this week" bar plus a timed pickup and a timed return.

Part of [`gruntwork-travel-skills`](../../../../). **Shared setup (dedicated calendar,
connectors, install, config) lives in the [family README](../../../../README.md).** This
file covers what's specific to cars.

---

## What it produces

**Three** events per rental:

- an all-day **span** across the rental days — the month-view "do I have a car"
  bar, title leading with the pickup **city** (`Salt Lake City — Hertz`) so it's
  readable when truncated;
- a timed **pickup** at the pickup location and time;
- a timed **return** at the return location, carrying the **return-by deadline**
  in its body.

**One-way rentals** are supported: pickup and return can be different cities, and
each event names its own location.

## Agency rentals only (by design)

Triggers on agency rentals — Hertz, Avis, Enterprise, National, Budget, Alamo,
Sixt, and the like. It does **not** trigger on Turo/peer-to-peer rentals or
car-share/hourly services (Zipcar-style); those aren't agency confirmations.

## Cars only (no ground transport)

No "drive to the rental counter" events. In this family,
[`flights-to-calendar`](../flights-to-calendar) owns the ride to and from the
airport, so cars stays cars and the two compose without duplicating. When a
rental pickup or return overlaps a flights-created ride leg, cars **surfaces an
advisory** in its proposal and lets you decide — it never edits or deletes the
flights event.

## Usage

From a confirmation:

> "Add my rental car: [Hertz confirmation]"

Or describe it:

> "Renting a car in Denver, picking up Aug 4 and returning Aug 8"

## Cars-specific config (`cars` section)

| Field | Meaning |
|---|---|
| `return_cushion_min` | minutes to move the **return event** earlier than the stated deadline, so the calendar shows when to *leave* (fuel, return-counter queue, shuttle). Default `0` — no shift. |
| `loyalty` | a list of `Program:Number` entries (e.g. `Hertz Gold Plus Rewards:1234567`); the skill stamps the entry whose program name matches the rental company onto that rental's events. |

Both are optional — a rental confirmation always states its times, so cars needs
no default-time knobs.

## Idempotency

Marker keyed on pickup city + pickup date, e.g.
`[ttc:car:SALTLAKECITY:2026-08-04]`. Re-running the same rental updates in place;
a re-dated rental reconciles as a unit (booking tag `[ttc:booking:car:{LOCATOR}]`,
where the locator is the rental confirmation number, or a user-named `u-{slug}`
when there's no number).

## Scope and limitations

- **Cars only** (ground transport is the flights skill's job).
- **Advisory-only flights seam** — cars flags an overlapping ride leg but never
  edits it.
- **Single timezone per rental** — a one-way rental crossing zones uses the
  pickup zone.
- **No cross-source collision scan yet** (a shared family limitation).
