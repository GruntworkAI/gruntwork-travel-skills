#!/usr/bin/env python3
"""
build_events.py — deterministic event construction for the travel-to-calendar skill.

Takes a parsed flight itinerary plus a config profile and emits the full set of
calendar events (flights, layovers, and door-to-door ground transport), each
with correct local datetimes and IANA timezones. It does the slip-prone parts a
model fumbles inline: the offset arithmetic (including day-boundary crossings)
and the layover-vs-journey-boundary segmentation.

It does NOT touch any calendar. The model takes this JSON, shows the proposal,
and makes the calendar MCP calls itself.

Usage:
    python3 build_events.py --input itinerary.json [--config config.json] [--profile default]
    cat itinerary.json | python3 build_events.py

Input JSON shape:
{
  "config_profile": "default",                 # optional; overrides config's active_profile
  "segments": [
    {
      "airline": "UA", "flight_number": "123",
      "origin": "SFO", "origin_tz": "America/Los_Angeles",
      "dest": "EWR",  "dest_tz": "America/New_York",
      "depart_local": "2026-07-04T09:00:00",   # naive local wall-clock at origin
      "arrive_local": "2026-07-04T17:25:00",   # naive local wall-clock at destination
      "pnr": "ABC123",                          # optional
      "loyalty": "UA MileagePlus 900..."        # optional
    }
  ],
  "journey_overrides": {                        # optional, keyed by 0-based journey index
    "1": { "origin_label": "Hotel Indigo downtown", "to_airport_ride_min": 75,
           "dest_label": "Home", "from_airport_ride_min": 50,
           "to_mode": "dropoff", "to_by": "a friend",  # mode in {uber,pickup,dropoff,self-drive}
           "from_mode": "pickup", "from_by": "family" }  # `by` is optional
  }
}

Output JSON: { "events": [...], "journeys": [...summary...], "needs_input": [...], "warnings": [...] }
Each event: title, location, body, start{dateTime,timeZone}, end{dateTime,timeZone}, marker, targets, kind.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# ---------- helpers ----------

def parse_local(s, tzname):
    """Return a tz-aware datetime from a naive local ISO string + IANA zone name."""
    try:
        tz = ZoneInfo(tzname)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone '{tzname}'. Use a valid IANA name (e.g. 'America/New_York').")
    naive = datetime.fromisoformat(s)
    if naive.tzinfo is not None:
        # If an offset was supplied, drop it and re-anchor to the named zone to
        # avoid double-accounting; the named zone is the source of truth.
        naive = naive.replace(tzinfo=None)
    return naive.replace(tzinfo=tz)

def fmt(dt):
    """Emit {dateTime, timeZone} as local naive ISO + IANA name (what gCal/Outlook want)."""
    return {
        "dateTime": dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "timeZone": str(dt.tzinfo),
    }

def local_with_offset(dtstr, tzname):
    """Naive local ISO + IANA zone -> ISO string carrying the correct UTC offset
    (DST-aware). Used for flight endpoints so the stored instant/duration is exact
    even though the event displays in a single zone."""
    return datetime.fromisoformat(dtstr).replace(tzinfo=ZoneInfo(tzname)).isoformat()

def pretty_time(dtstr):
    return datetime.fromisoformat(dtstr).strftime("%-I:%M %p")

def attach_write_fields(events):
    """Add an API-ready `write` block to each event.

    Single-zone events (ground/airport) write as naive local + their own zone,
    which displays exactly in that zone. Flights cross two zones but a calendar
    event has only one display zone, so the flight is anchored to the DEPARTURE
    zone with both endpoints carrying correct UTC offsets (instant + duration
    stay exact), and the true local departure/arrival is written into the
    description so the destination-local time is never lost."""
    for e in events:
        s, en = e["start"], e["end"]
        if e["kind"] == "flight":
            otz, dtz = s["timeZone"], en["timeZone"]
            dest = e["title"].split("\u2192")[1].strip()
            desc = (f"Departs {pretty_time(s['dateTime'])} {e['location']} / "
                    f"Arrives {pretty_time(en['dateTime'])} {dest} (local)\n" + e["body"])
            e["write"] = {
                "summary": e["title"], "location": e["location"], "description": desc,
                "startTime": local_with_offset(s["dateTime"], otz),
                "endTime": local_with_offset(en["dateTime"], dtz),
                "timeZone": otz,
            }
        else:
            e["write"] = {
                "summary": e["title"], "location": e["location"], "description": e["body"],
                "startTime": s["dateTime"], "endTime": en["dateTime"],
                "timeZone": s["timeZone"],
            }
    return events

def ground_title(direction, airport, other, mode, by):
    """Title for a ground-transport leg. `direction` is 'to' or 'from' relative
    to the airport. `mode` in {uber, pickup, dropoff, self-drive}; `by` is the
    optional person (parents, a friend). Pickup is an arrival-side concept,
    dropoff a departure-side one; the caller attaches each to the right leg."""
    by_clause = f" ({by})" if by else ""
    m = (mode or "uber").lower()
    if m == "uber":
        return (f"Travel to {airport} (Uber) from {other}" if direction == "to"
                else f"Travel from {airport} (Uber) to {other}")
    if m == "self-drive":
        return (f"Drive to {airport} from {other}" if direction == "to"
                else f"Drive from {airport} to {other}")
    if m == "pickup":   # someone collects you at arrival
        return f"Pickup from {airport}{by_clause} \u2192 {other}"
    if m == "dropoff":  # someone takes you to departure
        return f"Dropoff at {airport}{by_clause} from {other}"
    # unknown mode: keep it visible rather than guessing
    return (f"Travel to {airport} ({m}) from {other}" if direction == "to"
            else f"Travel from {airport} ({m}) to {other}")

def flight_marker(seg):
    dep = parse_local(seg["depart_local"], seg["origin_tz"])
    return f"[ttc:{seg['airline']}{seg['flight_number']}:{dep.date().isoformat()}:{seg['origin']}]"

def build_body(seg, marker):
    lines = []
    if seg.get("pnr"):
        lines.append(f"Confirmation: {seg['pnr']}")
    if seg.get("loyalty"):
        lines.append(f"Loyalty: {seg['loyalty']}")
    lines.append(marker)
    return "\n".join(lines)

def normalize_locator(locator):
    """Canonicalize a raw record locator (PNR) for the booking tag: strip all
    whitespace and uppercase. Applied to auto-derived PNRs; a locator resolved
    by the SKILL.md ladder (user-named slug, hybrid) arrives already canonical."""
    return "".join(str(locator).split()).upper()

def canonical_locator(locator):
    """Canonical form of any resolved locator, so the tag we WRITE matches the tag
    we later SEARCH. A user-named `u-{slug}` is already canonical (lowercased by
    slugify); anything else is a record locator and is normalized (uppercase,
    whitespace-stripped). Without this, a caller-supplied `booking_locator` in mixed
    case would be tagged verbatim but searched normalized, silently breaking the
    reconcile-as-a-unit lookup on the next run."""
    locator = str(locator).strip()
    return locator if locator.startswith("u-") else normalize_locator(locator)

def booking_tag(domain, locator):
    """Stable, domain-namespaced booking-scope tag (ADR-002 D1 / Resolution A).

    `[ttc:booking:{domain}:{locator}]` groups every event of one booking. The
    domain segment (`flight`, `lodging`, ...) partitions each skill's reconcile
    search by construction, so two bookings sharing a root locator never collide.
    It is additive to — never a replacement for — the per-segment marker, and is
    bracket-terminated so a `contains` search can't prefix-match a longer locator."""
    return f"[ttc:booking:{domain}:{locator}]"

def slugify(text):
    """Lowercase ASCII slug for a user-named trip locator: runs of non-alphanumeric
    characters collapse to a single hyphen; leading/trailing hyphens are trimmed."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).strip().lower()).strip("-")

def user_named_locator(name):
    """Tier-3 locator from a user-supplied trip name (ADR-002 D3): `u-{slug}`. The
    `u-` prefix keeps user-named locators from colliding with real record locators.
    Raises on a name with no slug-able characters — an empty slug would collapse
    distinct unnamed trips onto the same `u-` tag, defeating collision-safety."""
    slug = slugify(name)
    if not slug:
        raise ValueError(
            f"Cannot build a trip locator from {name!r}: no letters or digits to "
            f"slug. Ask the user for a trip name with alphanumeric characters."
        )
    return f"u-{slug}"

def resolve_booking_locator(data, segments):
    """The trip-level locator for the booking tag. An explicit `booking_locator`
    (injected by the SKILL.md locator ladder for the hybrid/user-named tiers) wins;
    otherwise fall back to the PNR shared by the segments (Tier 1). Returns None
    when no single locator is determinable — the skill then reconciles by
    per-segment marker only (no booking-scoped grouping or deletes)."""
    explicit = data.get("booking_locator")
    if explicit:
        return canonical_locator(explicit)
    # Normalize BEFORE de-duping, so the same PNR written in different case or
    # whitespace across segments doesn't read as two distinct locators (which would
    # wrongly return None and drop the booking tag).
    pnrs = {normalize_locator(s["pnr"]) for s in segments if s.get("pnr")}
    if len(pnrs) == 1:
        return next(iter(pnrs))
    return None

def attach_booking_tag(events, tag):
    """Append the booking tag to every event body (flights and derived legs), so
    the whole booking is reconcilable as a unit. No-op when there is no tag."""
    if not tag:
        return events
    for e in events:
        e["body"] = e["body"] + "\n" + tag
    return events

# ---------- segmentation ----------

def segment_journeys(segments, layover_max_min, ambiguous_max_min):
    """Group segments into journeys. A connection (same journey) requires the
    previous flight's destination to equal the next flight's origin, a gap at or
    under the layover threshold, and no overnight crossing. Everything else is a
    journey boundary."""
    journeys = []
    warnings = []
    if not segments:
        return journeys, warnings
    current = [0]
    for i in range(1, len(segments)):
        prev, cur = segments[i - 1], segments[i]
        prev_arr = parse_local(prev["arrive_local"], prev["dest_tz"])
        cur_dep = parse_local(cur["depart_local"], cur["origin_tz"])
        gap_min = (cur_dep - prev_arr).total_seconds() / 60.0
        same_airport = prev["dest"] == cur["origin"]
        # overnight: local calendar date differs at the connection airport
        overnight = prev_arr.date() != cur_dep.date()
        is_connection = same_airport and (0 <= gap_min <= layover_max_min) and not overnight
        if is_connection:
            current.append(i)
            if layover_max_min < gap_min <= ambiguous_max_min:
                warnings.append(
                    f"Segment {prev['origin']}\u2192{prev['dest']} to {cur['origin']}\u2192{cur['dest']}: "
                    f"gap is {gap_min/60:.1f}h (ambiguous). Treated as a connection/layover; "
                    f"reclassify as a separate journey if you leave the airport."
                )
        else:
            journeys.append(current)
            current = [i]
            if same_airport and not overnight and gap_min > layover_max_min and gap_min <= ambiguous_max_min:
                warnings.append(
                    f"Connection at {prev['dest']} with a {gap_min/60:.1f}h gap was treated as a "
                    f"journey boundary. If you stay airside, reclassify it as a layover."
                )
    journeys.append(current)
    return journeys, warnings

# ---------- event construction ----------

def build_events(data, profile):
    segs = data["segments"]
    overrides = data.get("journey_overrides", {})

    cushion = profile["arrival_cushion_min"]
    home_ride = profile["home_to_airport_ride_min"]
    default_ride = profile["default_ride_min"]
    deplane = profile["deplane_to_curb_min"]
    layover_max = profile["layover_max_min"]
    ambiguous_max = profile["layover_ambiguous_max_min"]
    mode = profile.get("ground_transport_mode", "Uber")
    targets = profile["default_targets"]
    home = profile["home_label"]
    home_airports = set(profile.get("home_airports", []))

    journeys, warnings = segment_journeys(segs, layover_max, ambiguous_max)
    events = []
    needs_input = []
    summary = []

    for j_idx, seg_idxs in enumerate(journeys):
        journey = [segs[k] for k in seg_idxs]
        first, last = journey[0], journey[-1]
        is_first_journey = (j_idx == 0)
        is_last_journey = (j_idx == len(journeys) - 1)
        ov = overrides.get(str(j_idx), {})

        first_dep = parse_local(first["depart_local"], first["origin_tz"])
        last_arr = parse_local(last["arrive_local"], last["dest_tz"])

        # ---- pre-flight pair (journey's first flight only) ----
        apt_start = first_dep - timedelta(minutes=cushion)
        ride_to = ov.get("to_airport_ride_min", home_ride if is_first_journey else default_ride)
        travel_to_start = apt_start - timedelta(minutes=ride_to)
        if is_first_journey:
            origin_label = ov.get("origin_label", home)
        else:
            origin_label = ov.get("origin_label")
            if not origin_label:
                origin_label = "[origin not set]"
                needs_input.append(
                    f"Journey {j_idx}: starting location unknown (e.g. hotel). Used a {ride_to}-min "
                    f"ride default; provide the location and ride time to fix."
                )

        m_first = flight_marker(first)
        events.append({
            "kind": "travel_to_airport",
            "title": ground_title("to", first["origin"], origin_label,
                                   ov.get("to_mode", mode), ov.get("to_by")),
            "location": origin_label,
            "body": m_first + ":to",
            "start": fmt(travel_to_start), "end": fmt(apt_start),
            "marker": m_first + ":to", "targets": targets,
        })
        events.append({
            "kind": "airport_time",
            "title": f"Airport time \u2014 {first['origin']}",
            "location": first["origin"],
            "body": m_first + ":apt",
            "start": fmt(apt_start), "end": fmt(first_dep),
            "marker": m_first + ":apt", "targets": targets,
        })

        # ---- flights + layovers ----
        for k, seg in enumerate(journey):
            dep = parse_local(seg["depart_local"], seg["origin_tz"])
            arr = parse_local(seg["arrive_local"], seg["dest_tz"])
            m = flight_marker(seg)
            events.append({
                "kind": "flight",
                "title": f"{seg['airline']} {seg['flight_number']} \u00b7 {seg['origin']}\u2192{seg['dest']}",
                "location": seg["origin"],
                "body": build_body(seg, m),
                "start": fmt(dep), "end": fmt(arr),
                "marker": m, "targets": targets,
            })
            if k < len(journey) - 1:
                nxt = journey[k + 1]
                nxt_dep = parse_local(nxt["depart_local"], nxt["origin_tz"])
                events.append({
                    "kind": "layover",
                    "title": f"Layover at {seg['dest']}",
                    "location": seg["dest"],
                    "body": m + ":layover",
                    "start": fmt(arr), "end": fmt(nxt_dep),
                    "marker": m + ":layover", "targets": targets,
                })

        # ---- post-flight pair (journey's last flight only) ----
        deplane_end = last_arr + timedelta(minutes=deplane)
        ride_from = ov.get("from_airport_ride_min", default_ride if not is_last_journey else home_ride)
        travel_from_end = deplane_end + timedelta(minutes=ride_from)
        # Default to Home when the trip ends at one of the user's home airports
        # (config `home_airports`), regardless of where the trip started. This
        # correctly handles a one-way/open-jaw that ends home (MIA->...->LAX) and
        # a round trip (LAX->...->LAX), while still flagging a trip that ends
        # somewhere you're staying (e.g. a side-trip that returns to a non-home
        # airport you flew out of). Falls back to the origin-airport check when
        # home_airports isn't configured, for backward compatibility.
        ends_at_home = (last["dest"] in home_airports) or (
            not home_airports and last["dest"] == segs[0]["origin"])
        if is_last_journey and ends_at_home:
            dest_label = ov.get("dest_label", home)
        else:
            dest_label = ov.get("dest_label")
            if not dest_label:
                dest_label = "[destination not set]"
                why = ("trip does not end at a home airport" if is_last_journey
                       else "intermediate stay")
                needs_input.append(
                    f"Journey {j_idx}: arrival destination unknown ({why}; e.g. hotel/"
                    f"family). Used a {ride_from}-min ride default; provide the location "
                    f"and ride time to fix."
                )

        m_last = flight_marker(last)
        events.append({
            "kind": "deplane_to_curb",
            "title": f"Deplane / to curb \u2014 {last['dest']}",
            "location": last["dest"],
            "body": m_last + ":curb",
            "start": fmt(last_arr), "end": fmt(deplane_end),
            "marker": m_last + ":curb", "targets": targets,
        })
        events.append({
            "kind": "travel_from_airport",
            "title": ground_title("from", last["dest"], dest_label,
                                  ov.get("from_mode", mode), ov.get("from_by")),
            "location": last["dest"],
            "body": m_last + ":from",
            "start": fmt(deplane_end), "end": fmt(travel_from_end),
            "marker": m_last + ":from", "targets": targets,
        })

        summary.append({
            "journey_index": j_idx,
            "flights": [f"{s['airline']} {s['flight_number']} {s['origin']}\u2192{s['dest']}" for s in journey],
            "is_first_journey": is_first_journey,
            "is_last_journey": is_last_journey,
        })

    booking_locator = resolve_booking_locator(data, segs)
    tag = booking_tag("flight", booking_locator) if booking_locator else None
    attach_booking_tag(events, tag)
    attach_write_fields(events)
    return {
        "events": events,
        "journeys": summary,
        "needs_input": needs_input,
        "warnings": warnings,
        "expected_count": len(events),
        "markers": [e["marker"] for e in events],
        "booking_tag": tag,
    }

# ---------- reconcile ----------

def plan_reconcile(new_events, existing):
    """Diff a freshly built event set against the booking's existing calendar
    events and return the reconcile actions (ADR-002 D2/D4).

    new_events: the `events` list from build_events (each carries a `marker`).
    existing:   [{"marker": str, "event_id": str}] — events already on the
                calendar carrying THIS booking's tag (gathered by a domain-scoped
                booking-tag search, so every entry provably belongs to the booking).

    Returns {"to_update": [...], "to_create": [...], "to_delete": [event_id, ...]}:
      - to_update: new events whose marker matches an existing event; each is the
        new event annotated with the matched `event_id` so the caller updates it
        in place.
      - to_create: new events with no existing marker match.
      - to_delete: event_ids of existing events whose marker is absent from the new
        set — segments that dropped out of the itinerary (a reschedule that changed
        the marker, or a cancellation). Because `existing` is booking-scoped, a
        delete candidate is provably an event of this booking, never a foreign one.

    A deleted flight takes its derived legs with it automatically: their markers
    (`<flight>:to`, `:apt`, ...) are equally absent from the new set.
    """
    existing_by_marker = {e["marker"]: e["event_id"] for e in existing}
    new_markers = {e["marker"] for e in new_events}
    to_update, to_create = [], []
    for ev in new_events:
        match = existing_by_marker.get(ev["marker"])
        if match is not None:
            to_update.append({**ev, "event_id": match})
        else:
            to_create.append(ev)
    to_delete = [e["event_id"] for e in existing if e["marker"] not in new_markers]
    return {"to_update": to_update, "to_create": to_create, "to_delete": to_delete}

def delete_guardrail(plan, auto_approve):
    """Decide how a reconcile plan's deletes may proceed in an UNATTENDED run
    (ADR-002 D4 delete guardrails). Interactive runtimes always confirm and ignore
    this. Deletes are gated harder than creates:

      - no deletes in the plan            -> allowed, no stop;
      - `updates_via_marker_only` is set  -> deletes forbidden (updates/creates still
                                             flow per the existing marker-only rule);
      - `allow_deletes` is false (default)-> deletes not executed, surfaced for a human;
      - deletes exceed `max_deletes_per_run` -> STOP the whole run and report
                                                (write nothing — never silently truncate);
      - otherwise                         -> deletes allowed.

    Returns {"action", "deletes_allowed", "stop", "reasons"}. Key on `action` — a
    single authoritative verdict so a model caller can't act on half the contract:
      - "proceed"      -> apply updates, creates, and deletes;
      - "skip_deletes" -> apply updates and creates, surface the removals, delete nothing;
      - "abort_run"    -> write NOTHING (guardrail breach). `stop` mirrors this.
    `deletes_allowed`/`stop` are retained for back-compat. Note: `future_dated_only`
    intentionally does NOT gate deletes — removing a past cancelled event is desired."""
    to_delete = plan.get("to_delete", [])
    if not to_delete:
        return {"action": "proceed", "deletes_allowed": True, "stop": False, "reasons": []}
    if auto_approve.get("updates_via_marker_only"):
        return {"action": "skip_deletes", "deletes_allowed": False, "stop": False,
                "reasons": ["updates_via_marker_only is set: deletes forbidden; "
                            "surface them, let marker-matched updates proceed."]}
    if not auto_approve.get("allow_deletes", False):
        return {"action": "skip_deletes", "deletes_allowed": False, "stop": False,
                "reasons": ["allow_deletes is false (default): deletes not executed "
                            "unattended; surface them for a human."]}
    cap = auto_approve.get("max_deletes_per_run")
    if cap is not None and len(to_delete) > cap:
        return {"action": "abort_run", "deletes_allowed": False, "stop": True,
                "reasons": [f"{len(to_delete)} deletes exceed max_deletes_per_run "
                            f"({cap}): stop and report; write nothing."]}
    return {"action": "proceed", "deletes_allowed": True, "stop": False, "reasons": []}

# ---------- legacy bridge (events written before the booking tag existed) ----------

def base_marker(marker):
    """The flight marker without any derived-event suffix:
    `[ttc:UA5:2026-08-10:LAX]:to` -> `[ttc:UA5:2026-08-10:LAX]`. A bare flight
    marker is returned unchanged. Used to gather a flight's derived legs, which
    share its base but carry no PNR to match on directly."""
    end = marker.find("]")
    return marker[:end + 1] if end != -1 else marker

def owns_marker(marker):
    """True if `marker` belongs to THIS skill's domain (flights). A flight marker is
    `[ttc:{AIRLINE}{FLIGHT#}:...]`; another domain's is `[ttc:lodging:...]` (or a
    `[ttc:booking:...]` tag line). The legacy bridge matches events by a
    `Confirmation:` line, which is NOT domain-scoped — so without this guard a flight
    reconcile could adopt (and then delete-candidate) a lodging event that shares the
    locator string. This is not hypothetical: a Tier-2 lodging stay deliberately reuses
    the flight's PNR, so its bodies carry the same confirmation. Restores the
    cross-domain disjointness the tag search has by construction."""
    return marker.startswith("[ttc:") and not (
        marker.startswith("[ttc:lodging:") or marker.startswith("[ttc:booking:"))

def is_legacy_booking_event(body, locator):
    """True if a calendar event body marks it as part of booking `locator` — it
    carries a `Confirmation: {locator}` line — but predates the booking tag (no
    `[ttc:booking:` token). Confirmation match is normalization-insensitive (case +
    whitespace), since legacy bodies store the PNR exactly as the user pasted it."""
    if "[ttc:booking:" in body:
        return False
    want = normalize_locator(locator)
    for line in body.splitlines():
        if line.lower().startswith("confirmation:"):
            if normalize_locator(line.split(":", 1)[1]) == want:
                return True
    return False

def adopt_legacy_events(candidates, locator):
    """From calendar events found by a PNR-in-body search, split into (adopt, skip):
    adopt = the skill's own legacy events for this booking (safe to reconcile);
    skip  = matches that are foreign (`event_type == 'fromGmail'`) or otherwise not
            ours, to be surfaced for user confirmation rather than auto-adopted."""
    adopt, skip = [], []
    for ev in candidates:
        if not is_legacy_booking_event(ev.get("body", ""), locator):
            continue
        if not owns_marker(ev.get("marker", "")):
            continue  # foreign-domain event sharing the locator string; never ours
        if ev.get("event_type") == "fromGmail":
            skip.append(ev)
        else:
            adopt.append(ev)
    return adopt, skip

def gather_legacy_existing(calendar_events, locator):
    """Reconstruct a booking's existing-event set for reconcile when no booking tag
    is present yet (legacy events). Finds the booking's flight events by PNR-in-body,
    then gathers their derived legs by shared marker base — so a total rebooking
    deletes the old ground/airport legs too, not just the flights. Returns
    (existing, skipped): existing feeds plan_reconcile (the to_update path backfills
    the booking tag on matched events); skipped are foreign matches to surface."""
    adopt, skip = adopt_legacy_events(calendar_events, locator)
    flight_bases = {base_marker(e["marker"]) for e in adopt}
    existing = [
        e for e in calendar_events
        if owns_marker(e.get("marker", ""))
        and base_marker(e["marker"]) in flight_bases
        and e.get("event_type") != "fromGmail"
    ]
    return existing, skip

# ---------- config ----------

CONFIG_SENTINEL = "# ttc-config v1"

def strip_config_sentinel(text):
    """Tolerate the paste-blob grammar on an inline config: line 1 is the
    literal sentinel `# ttc-config v1`, the remainder is the exact config.json
    content. If the first line is the sentinel, strip it; otherwise return the
    text unchanged. Lets a consumer paste-blob be passed to --config-json
    verbatim."""
    first, _, rest = text.partition("\n")
    if first.strip() == CONFIG_SENTINEL:
        return rest
    return text

def flatten_profile(cfg, profile_name, skill="flights", source="config"):
    """Select + flatten a profile from an already-parsed config dict. Pure
    (no file I/O), so an inline --config-json dict and a file-loaded one take
    the exact same path. `source` labels where the dict came from, for errors.

    Family schema: {"shared": {...}, "<skill>": {...}} -> flatten for this skill.
    Legacy flat profile (all keys at top level) is passed through unchanged.
    Calendar entries under "calendars" carry the portable identity
    (connector + calendar_name) and MAY carry an optional, skill-managed
    `calendar_ref` ({id, captured_by, captured_at, account_hint}; ADR-001).
    This builder never reads calendar entries — live calendar resolution is the
    SKILL.md runtime's job — so the whole "calendars" dict, including any
    `calendar_ref`, passes through this merge untouched. Don't add strict-shape
    validation here that would choke on `calendar_ref` (present or absent)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("profiles"), dict):
        raise ValueError(
            f"No 'profiles' object in {source}. Expected the config.json shape: "
            f"{{\"active_profile\": \"default\", \"profiles\": {{...}}}}."
        )
    name = profile_name or cfg.get("active_profile", "default")
    profiles = cfg["profiles"]
    if name not in profiles:
        raise ValueError(f"Profile '{name}' not found in {source}. Available: {list(profiles)}")
    prof = profiles[name]
    if "shared" in prof or skill in prof:
        merged = {}
        merged.update(prof.get("shared", {}))
        merged.update(prof.get(skill, {}))
        return merged, name
    return prof, name

def load_profile(config_path, profile_name, skill="flights"):
    """Thin file-reading wrapper around flatten_profile."""
    p = Path(config_path)
    if not p.exists():
        raise FileNotFoundError(
            f"{config_path} not found. This skill needs a config. Run the first-run "
            f"setup interview (see SKILL.md / README.md), or copy config.example.json "
            f"to config.json and edit it."
        )
    cfg = json.loads(p.read_text())
    return flatten_profile(cfg, profile_name, skill=skill, source=str(config_path))

# ---------- main ----------

def main():
    here = Path(__file__).resolve().parent
    # Look for config.json skill-locally first (back-compat), then at the plugin
    # root (plugin layout: <plugin>/skills/<skill>/scripts/ -> three levels up to
    # <plugin>/config.json, shared by all skills).
    skill_local = here.parent / "config.json"
    plugin_root = here.parent.parent.parent / "config.json"
    default_config = skill_local if skill_local.exists() else plugin_root

    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="Path to itinerary JSON (default: stdin)")
    ap.add_argument("--config", default=str(default_config), help="Path to config.json")
    ap.add_argument("--config-json",
                    help="Config passed inline: the config.json content as a JSON "
                         "string (no file needed). Wins over --config when both are "
                         "given. A leading '# ttc-config v1' sentinel line (the "
                         "consumer paste-blob grammar) is tolerated and stripped.")
    ap.add_argument("--profile", help="Config profile name (overrides active_profile)")
    ap.add_argument("--plan", action="store_true",
                    help="Reconcile mode: also diff the built events against the "
                         "`existing` calendar events in the input (a list of "
                         "{marker, event_id} gathered by a booking-tag search) and "
                         "emit update/create/delete actions under `plan`.")
    args = ap.parse_args()

    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)

    profile_name = data.get("config_profile") or args.profile
    if args.config_json is not None:
        # Inline config wins over --config. Fail with a clear one-line error
        # (never a traceback) — the caller here is typically a model runtime
        # that assembled the JSON and needs an actionable message back.
        try:
            cfg = json.loads(strip_config_sentinel(args.config_json))
        except json.JSONDecodeError as e:
            sys.exit(f"Error: invalid config JSON in --config-json: {e}")
        try:
            profile, used = flatten_profile(cfg, profile_name, source="--config-json")
        except ValueError as e:
            sys.exit(f"Error: {e}")
    else:
        profile, used = load_profile(args.config, profile_name)

    result = build_events(data, profile)
    result["profile_used"] = used
    if args.plan:
        result["plan"] = plan_reconcile(result["events"], data.get("existing", []))
        # Emit the unattended delete verdict alongside the plan so a code-execution
        # run gets it deterministically instead of re-deriving it from prose.
        result["delete_guardrail"] = delete_guardrail(
            result["plan"], profile.get("auto_approve", {}))
    print(json.dumps(result, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
