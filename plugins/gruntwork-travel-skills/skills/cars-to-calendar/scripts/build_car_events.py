#!/usr/bin/env python3
"""build_car_events.py — deterministic event construction for the
cars-to-calendar skill.

An agency car rental (Hertz, Avis, Enterprise, National, Budget, ...) becomes
THREE calendar events:

  * an all-day SPAN across the rental days (the "I have a car this week" bar,
    city-first title, exclusive end per the Google Calendar convention);
  * a timed PICKUP block at the pickup location;
  * a timed RETURN block at the return location, carrying the return-by deadline.

Unlike lodging, a rental always states its times, so there is no all-day-only
mode and no default-time knobs. One-way rentals are supported: pickup and return
may carry different locations, and every event names its own.

Cars owns NO ground transport (the ride to/from the rental counter belongs to the
flights skill). It also never writes, edits, or deletes another skill's events;
the flights-seam check (`flag_flight_overlaps`) is advisory only.

It does NOT touch any calendar. The model takes this JSON, shows the proposal,
and makes the calendar MCP calls.

Usage:
    python3 build_car_events.py --input rental.json [--config config.json] [--profile default]
    cat rental.json | python3 build_car_events.py

Input JSON shape:
{
  "config_profile": "default",                 # optional; overrides active_profile
  "booking_locator": "u-summer-roadtrip",      # optional; overrides the auto-derived
                                               #   confirmation (the user-named Tier-2 case)
  "rentals": [
    {
      "company": "Hertz",                       # rental agency; used in titles + loyalty match
      "pickup_city": "Salt Lake City",          # used for the title and the marker key
      "pickup_location": "SLC Airport",         # optional; event location + marker fallback
      "return_city": "Denver",                  # optional; defaults to pickup_city (round-trip)
      "return_location": "DEN Airport",         # optional; event location for the return
      "tz": "America/Denver",                   # IANA zone of the rental
      "pickup_date": "2026-08-04",
      "pickup_time": "10:30",
      "return_date": "2026-08-08",
      "return_time": "15:00",
      "confirmation": "H3ZQ9X",                 # optional (usually present for agency rentals)
      "loyalty": "Hertz Gold:123"               # optional; overrides the config loyalty match
    }
  ]
}

Output JSON: { "events": [...], "needs_input": [...], "warnings": [...],
               "expected_count": N, "markers": [...], "booking_tag": "..." }
The all-day "span" event uses an EXCLUSIVE end date (return + 1 day) per the
Google Calendar convention so the bar covers pickup day through return day.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def slug(s):
    # UPPERCASE, separator-less, 24-char marker KEY (e.g. "SALTLAKECITY").
    # Distinct from `slugify` below (the lowercase-hyphenated user-locator slug).
    # Don't cross the wires: the user-named locator path uses `user_named_locator`.
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()[:24]

def car_marker(r):
    # Key on pickup city + pickup date (you rarely start two rentals in the same
    # city on the same day). Fall back to the pickup location, then the company.
    key = slug(r.get("pickup_city")) or slug(r.get("pickup_location")) or slug(r.get("company")) or "CAR"
    return f"[ttc:car:{key}:{r['pickup_date']}]"

def span_title(r):
    # City first, so the "do I have a car" answer survives month-view truncation.
    company, city = r.get("company"), r.get("pickup_city")
    if city and company:
        return f"{city} — {company}"
    return city or company or "Rental car"

def validate_tz(tzname):
    try:
        ZoneInfo(tzname)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone '{tzname}'. Use a valid IANA name (e.g. 'America/Denver').")

def at(date_str, time_str):
    return f"{date_str}T{time_str}:00"

def add_days(date_str, n):
    return (datetime.fromisoformat(date_str).date() + timedelta(days=n)).isoformat()

def plus_30_end(date_str, time_str):
    """End of a 30-minute block starting at date/time, as a full ISO timestamp,
    rolling the date if the block crosses midnight (a 23:45 pickup ends
    00:15 the NEXT day — not 00:15 the same day, which would be end < start and
    is rejected by some calendar backends)."""
    start = datetime.fromisoformat(f"{date_str}T{time_str}:00")
    return (start + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:00")

def shift_earlier(time_str, minutes):
    """Move a HH:MM time earlier by `minutes`, clamped to 00:00 (never crosses to
    the previous day — a return event stays on the return date)."""
    dt = datetime.strptime(time_str, "%H:%M") - timedelta(minutes=int(minutes or 0))
    floor = datetime.strptime("00:00", "%H:%M")
    if dt < floor:
        dt = floor
    return dt.strftime("%H:%M")

def resolve_loyalty(r, profile):
    """The loyalty program/number to stamp on this rental's events. A per-rental
    `loyalty` field (from the confirmation) wins; otherwise match the company name
    against the config `cars.loyalty` list by case-insensitive containment of the
    company in an entry's program part (before the first ':')."""
    if r.get("loyalty"):
        return r["loyalty"]
    company = (r.get("company") or "").strip().lower()
    if not company:
        return None
    for entry in profile.get("loyalty", []) or []:
        program = str(entry).split(":", 1)[0].strip().lower()
        # Word-boundary match, not raw containment: "National" must not match
        # "International Emerald Club" (substring) yet must match "National
        # Emerald Club" and "Hertz" -> "Hertz Gold Plus Rewards".
        if re.search(r"\b" + re.escape(company) + r"\b", program):
            return entry
    return None

def build_body(r, marker, loyalty_val, tag, extra_lines=None):
    lines = []
    if r.get("confirmation"):
        lines.append(f"Confirmation: {r['confirmation']}")
    if loyalty_val:
        lines.append(f"Loyalty: {loyalty_val}")
    for line in (extra_lines or []):
        lines.append(line)
    lines.append(marker)
    if tag:
        lines.append(tag)
    return "\n".join(lines)

# ---------- booking identity + reconcile ----------
# Mirrored from the flights/lodging skills (ADR-002 D6: no shared core/ until the
# third skill confirms the seam; each SKILL.md stands alone). Domain here is "car";
# the record locator is the rental confirmation number.

def normalize_locator(locator):
    """Canonicalize a raw confirmation number for the booking tag: strip all
    whitespace and uppercase."""
    return "".join(str(locator).split()).upper()

def canonical_locator(locator):
    """Canonical form of any resolved locator, so the tag we WRITE matches the tag
    we later SEARCH. A user-named `u-{slug}` is already canonical; anything else is a
    record locator and is normalized."""
    locator = str(locator).strip()
    return locator if locator.startswith("u-") else normalize_locator(locator)

def booking_tag(domain, locator):
    """Stable, domain-namespaced booking-scope tag (ADR-002 D1 / Resolution A).
    `[ttc:booking:{domain}:{locator}]` groups every event of one booking; the domain
    segment partitions each skill's reconcile search so a flight, a lodging, and a car
    booking that share a root locator never collide. Bracket-terminated."""
    return f"[ttc:booking:{domain}:{locator}]"

def slugify(text):
    """Lowercase ASCII slug for a user-named trip locator."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).strip().lower()).strip("-")

def user_named_locator(name):
    """Tier-2 (user-named) locator from a user-supplied trip name (ADR-002 D3):
    `u-{slug}`. Raises on a name with no slug-able characters — an empty slug would
    collapse distinct unnamed trips onto the same `u-` tag, defeating collision-safety."""
    slug_val = slugify(name)
    if not slug_val:
        raise ValueError(
            f"Cannot build a trip locator from {name!r}: no letters or digits to "
            f"slug. Ask the user for a trip name with alphanumeric characters."
        )
    return f"u-{slug_val}"

def resolve_booking_locator(data, rentals):
    """The trip-level locator for the booking tag. An explicit `booking_locator`
    (the user-named Tier-2 case) wins; otherwise fall back to the confirmation number
    shared by the rentals (Tier 1, the common car path). Returns None when no single
    locator is determinable — the skill then reconciles by per-rental marker only.

    NB: cars deliberately has NO flight-PNR hybrid tier (unlike lodging). A rental
    almost always carries its own confirmation, so anchoring to a flight's PNR would
    only invite the car reconcile to adopt flight events — the two-tier ladder keeps
    the domain guard clean."""
    explicit = data.get("booking_locator")
    if explicit:
        canon = canonical_locator(explicit)
        # Reject a degenerate locator with no alphanumeric payload (a bare "u-",
        # a whitespace confirmation that normalizes to ""). Left unguarded it
        # would emit a blank, collidable tag like "[ttc:booking:car:]" that a
        # later reconcile could match against an UNRELATED booking's events and
        # over-scope a delete. Symmetric with user_named_locator's empty-slug guard.
        payload = canon[2:] if canon.startswith("u-") else canon
        return canon if any(c.isalnum() for c in payload) else None
    # Normalize BEFORE de-duping, so the same confirmation in different case or
    # whitespace across rentals doesn't read as two distinct locators. Drop
    # confirmations that normalize to empty (a whitespace-only value) so they
    # never resolve to a blank tag.
    confs = {
        n for r in rentals
        if r.get("confirmation") and (n := normalize_locator(r["confirmation"]))
    }
    if len(confs) == 1:
        return next(iter(confs))
    return None

def plan_reconcile(new_events, existing):
    """Diff a freshly built event set against the booking's existing calendar events
    and return {"to_update", "to_create", "to_delete"} (ADR-002 D2/D4). `existing` is
    [{"marker", "event_id"}] gathered by a domain-scoped booking-tag search, so a
    delete candidate is provably an event of this booking that dropped out.

    Defense-in-depth: the family invariant is "a skill touches only its own
    markers." `existing` is caller-supplied, so drop any non-car entry before
    diffing — a caller/model over-gather can never put a flight or lodging
    event_id into `to_delete`, keeping the invariant enforced in code, not only
    in the SKILL.md prompt."""
    existing = [e for e in existing if owns_marker(e.get("marker", ""))]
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
    """Decide how a reconcile plan's deletes may proceed UNATTENDED (ADR-002 D4).
    Interactive runtimes always confirm and ignore this. Returns
    {"action", "deletes_allowed", "stop", "reasons"}. Key on `action`:
    "proceed" | "skip_deletes" | "abort_run" (abort = write nothing). `future_dated_only`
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

def base_marker(marker):
    """The car marker without any suffix: `[ttc:car:SLC:date]:pickup` ->
    `[ttc:car:SLC:date]`. Groups a rental's :span/:pickup/:return events."""
    end = marker.find("]")
    return marker[:end + 1] if end != -1 else marker

def owns_marker(marker):
    """True if `marker` belongs to THIS skill's domain (car) — i.e. starts
    `[ttc:car:`. The legacy bridge matches by a `Confirmation:` line, which is not
    domain-scoped, so without this guard a car reconcile could adopt (and then
    delete-candidate) a FLIGHT or LODGING event sharing the confirmation string."""
    return marker.startswith("[ttc:car:")

def is_legacy_booking_event(body, locator):
    """True if an event body marks it as part of booking `locator` (a
    `Confirmation: {locator}` line) but predates the booking tag. Match is
    normalization-insensitive (case + whitespace)."""
    if "[ttc:booking:" in body:
        return False
    want = normalize_locator(locator)
    for line in body.splitlines():
        if line.lower().startswith("confirmation:"):
            if normalize_locator(line.split(":", 1)[1]) == want:
                return True
    return False

def adopt_legacy_events(candidates, locator):
    """Split confirmation-in-body matches into (adopt, skip): adopt = the skill's own
    legacy car events for this booking; skip = foreign (`event_type == 'fromGmail'`)
    matches to surface for confirmation rather than auto-adopt."""
    adopt, skip = [], []
    for ev in candidates:
        if not is_legacy_booking_event(ev.get("body", ""), locator):
            continue
        if not owns_marker(ev.get("marker", "")):
            continue  # foreign-domain event (a flight/lodging booking) sharing the locator
        if ev.get("event_type") == "fromGmail":
            skip.append(ev)
        else:
            adopt.append(ev)
    return adopt, skip

def gather_legacy_existing(calendar_events, locator):
    """Reconstruct a booking's existing-event set when no booking tag is present yet.
    A rental always writes its confirmation into the body, so the confirmation-line
    match is the reliable Tier-1 bridge. Returns (existing, skipped)."""
    adopt, skip = adopt_legacy_events(calendar_events, locator)
    bases = {base_marker(e["marker"]) for e in adopt}
    existing = [
        e for e in calendar_events
        if owns_marker(e.get("marker", ""))
        and base_marker(e["marker"]) in bases
        and e.get("event_type") != "fromGmail"
    ]
    return existing, skip

# ---------- flights-seam advisory (KTD2) ----------
# Advisory only: cars NEVER writes, edits, or deletes a flight event. These helpers
# classify a gathered calendar event as a flight GROUND LEG and detect time overlap
# with a car pickup/return, so the proposal can surface it (R11/R12).

def is_flight_ground_leg(marker):
    """True when `marker` is a flights-skill GROUND LEG: a flight-domain marker
    (`[ttc:<AIRLINE>...]`, i.e. `[ttc:` but not lodging/car/booking) carrying a
    `:to` or `:from` suffix — precisely what the flights builder stamps on the ride
    to/from the airport. A bare flight-segment marker (no `:to`/`:from`) is a flight,
    not a ground leg, and does not match."""
    if not marker.startswith("[ttc:"):
        return False
    if marker.startswith(("[ttc:car:", "[ttc:lodging:", "[ttc:booking:")):
        return False
    return marker.endswith(":to") or marker.endswith(":from")

def _minutes(iso_local):
    """Naive-local ISO timestamp -> comparable datetime (family v1 single-zone
    assumption; a car rental sits in one zone)."""
    return datetime.fromisoformat(iso_local)

def intervals_overlap(a_start, a_end, b_start, b_end):
    """True when [a_start, a_end) and [b_start, b_end) intersect. Inputs are naive
    ISO-local strings."""
    return _minutes(a_start) < _minutes(b_end) and _minutes(b_start) < _minutes(a_end)

R12_OPTIONS = [
    "Leave the flights ride leg as-is (both will show; harmless if you want the buffer).",
    "Delete the overlapping ride leg(s) — on your explicit confirmation I can remove "
    "exactly the flights event(s) named above (never a wider sweep).",
    "Re-run flights for this trip with a self-drive ground override so it writes no ride "
    "leg. (Note: ground_transport_mode is a global default — change it per-trip, not "
    "globally, unless you want it changed for every trip.)",
]

def flag_flight_overlaps(car_events, calendar_events):
    """Advisory-only: find flights GROUND LEGS that overlap this rental's pickup or
    return window (KTD2 / R11). `car_events` is the built event list (uses each timed
    event's write.startTime/endTime). `calendar_events` is a list of gathered events
    `{marker, summary, start, end}` (naive ISO-local). Returns advisory records
    `{car_kind, car_title, flight_event, options}`. NEVER emits a write/edit/delete —
    the flight event id appears nowhere in the reconcile plan."""
    advisories = []
    timed = [e for e in car_events if e["kind"] in ("pickup", "return")]
    for ce in calendar_events:
        if not is_flight_ground_leg(ce.get("marker", "")):
            continue
        for ev in timed:
            w = ev["write"]
            if intervals_overlap(w["startTime"], w["endTime"], ce["start"], ce["end"]):
                advisories.append({
                    "car_kind": ev["kind"],
                    "car_title": ev["title"],
                    "flight_event": ce.get("summary") or ce.get("marker"),
                    "options": R12_OPTIONS,
                })
                break
    return advisories


def build_events(data, profile):
    rentals = data["rentals"]
    targets = profile["default_targets"]
    # Clamp to >= 0: a negative cushion would push the return LATER and could
    # wrap the time, and the "moved N min earlier" note would read as nonsense.
    cushion = max(0, profile.get("return_cushion_min", 0) or 0)

    booking_locator = resolve_booking_locator(data, rentals)
    tag = booking_tag("car", booking_locator) if booking_locator else None

    events, needs_input, warnings, markers = [], [], [], []

    for r in rentals:
        validate_tz(r["tz"])
        tz = r["tz"]
        company = r.get("company") or "Rental"
        pickup_city = r.get("pickup_city")
        return_city = r.get("return_city") or pickup_city
        pickup_loc = r.get("pickup_location") or pickup_city or ""
        # One-way: an explicit return place wins. Pure round-trip (no return place of
        # any kind): the car comes back where it was picked up, so mirror pickup_loc.
        if r.get("return_location"):
            return_loc = r["return_location"]
        elif r.get("return_city"):
            return_loc = r["return_city"]
        else:
            return_loc = pickup_loc
        marker = car_marker(r)
        loyalty_val = resolve_loyalty(r, profile)
        pu_date, ret_date = r["pickup_date"], r["return_date"]
        pu_time, ret_time = r["pickup_time"], r["return_time"]
        if ret_date < pu_date:
            warnings.append(f"{span_title(r)}: return date {ret_date} is before pickup {pu_date}.")

        # Each event's body carries its OWN suffixed marker (self-identifying), so a
        # reconcile gather reads the marker literally from the body — no need to
        # infer the suffix from the event's kind. (A model that re-composes the
        # description instead of using this output verbatim would otherwise produce
        # an inconsistent set; self-identifying markers remove that failure mode.)

        # 1. All-day span (always). Exclusive end = return + 1.
        events.append({
            "kind": "span",
            "title": span_title(r),
            "marker": marker + ":span",
            "targets": targets,
            "write": {
                "summary": span_title(r),
                "location": pickup_loc,
                "description": build_body(r, marker + ":span", loyalty_val, tag),
                "allDay": True,
                "startTime": f"{pu_date}T00:00:00",
                "endTime": f"{add_days(ret_date, 1)}T00:00:00",
                "timeZone": tz,
            },
            "display": {"pickup_date": pu_date, "return_date": ret_date},
        })
        markers.append(marker + ":span")

        # 2. Timed pickup — 30-min block at the pickup location.
        pu_place = pickup_city or pickup_loc or company
        events.append({
            "kind": "pickup",
            "title": f"Pick up — {company} ({pu_place})",
            "marker": marker + ":pickup",
            "targets": targets,
            "write": {
                "summary": f"Pick up — {company} ({pu_place})",
                "location": pickup_loc,
                "description": build_body(r, marker + ":pickup", loyalty_val, tag),
                "allDay": False,
                "startTime": at(pu_date, pu_time),
                "endTime": plus_30_end(pu_date, pu_time),
                "timeZone": tz,
            },
        })
        markers.append(marker + ":pickup")

        # 3. Timed return — starts `return_cushion_min` before the deadline (so the
        #    calendar shows when to LEAVE); body states the return-by time.
        ret_place = return_city or return_loc or company
        ret_start = shift_earlier(ret_time, cushion)
        if cushion:
            needs_input.append(
                f"{span_title(r)}: return event moved {cushion} min earlier "
                f"(leave by {ret_start}; return by {ret_time})."
            )
        return_body = build_body(r, marker + ":return", loyalty_val, tag, extra_lines=[f"Return by {ret_time}"])
        events.append({
            "kind": "return",
            "title": f"Return — {company} ({ret_place})",
            "marker": marker + ":return",
            "targets": targets,
            "write": {
                "summary": f"Return — {company} ({ret_place})",
                "location": return_loc,
                "description": return_body,
                "allDay": False,
                "startTime": at(ret_date, ret_start),
                "endTime": plus_30_end(ret_date, ret_start),
                "timeZone": tz,
            },
            "display": {"return_by": ret_time, "leave_by": ret_start},
        })
        markers.append(marker + ":return")

    return {
        "events": events,
        "needs_input": needs_input,
        "warnings": warnings,
        "expected_count": len(events),
        "markers": markers,
        "booking_tag": tag,
    }


CONFIG_SENTINEL = "# ttc-config v1"

def strip_config_sentinel(text):
    """Tolerate the paste-blob grammar on an inline config: line 1 is the literal
    sentinel `# ttc-config v1`, the remainder is the exact config.json content."""
    first, _, rest = text.partition("\n")
    if first.strip() == CONFIG_SENTINEL:
        return rest
    return text

def flatten_profile(cfg, profile_name, skill="cars", source="config"):
    """Select + flatten a profile from an already-parsed config dict. Pure (no file
    I/O), so an inline --config-json dict and a file-loaded one take the same path.

    Family schema: {"shared": {...}, "<skill>": {...}} -> flatten for this skill.
    Legacy flat profile (all keys at top level) is passed through unchanged. Calendar
    entries under "calendars" (with an optional skill-managed `calendar_ref`) pass
    through untouched — this builder never reads them; live calendar resolution is the
    SKILL.md runtime's job."""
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


def load_profile(config_path, profile_name, skill="cars"):
    """Thin file-reading wrapper around flatten_profile."""
    p = Path(config_path)
    if not p.exists():
        raise FileNotFoundError(
            f"{config_path} not found. Run the first-run setup (see SKILL.md / README.md), "
            f"or copy config.example.json to config.json and edit it."
        )
    cfg = json.loads(p.read_text())
    return flatten_profile(cfg, profile_name, skill=skill, source=str(config_path))


def main():
    here = Path(__file__).resolve().parent
    # Skill-local config first (back-compat), then the plugin root
    # (<plugin>/skills/<skill>/scripts/ -> three levels up to <plugin>/config.json).
    skill_local = here.parent / "config.json"
    plugin_root = here.parent.parent.parent / "config.json"
    default_config = skill_local if skill_local.exists() else plugin_root

    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="Path to rental JSON (default: stdin)")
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
                         "{marker, event_id} from a booking-tag search) and emit "
                         "update/create/delete actions under `plan`. If the input "
                         "carries `calendar_events`, also emit `flight_overlaps` "
                         "(advisory-only flights-seam matches).")
    args = ap.parse_args()

    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    profile_name = data.get("config_profile") or args.profile
    if args.config_json is not None:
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
        result["delete_guardrail"] = delete_guardrail(
            result["plan"], profile.get("auto_approve", {}))
        if data.get("calendar_events"):
            result["flight_overlaps"] = flag_flight_overlaps(
                result["events"], data["calendar_events"])
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
