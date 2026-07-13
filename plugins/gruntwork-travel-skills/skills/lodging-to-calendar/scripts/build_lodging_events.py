#!/usr/bin/env python3
"""
build_lodging_events.py — deterministic event construction for the
lodging-to-calendar skill.

Lodging = wherever you're staying: a hotel, an Airbnb, a friend's or family's
place. Two modes:

  * Stays with real check-in semantics (hotel, Airbnb) -> THREE events:
    an all-day span across the stay, a timed check-in, and a timed check-out.
  * Personal stays with no check-in (parents', a friend's place) -> ONE event:
    just the all-day span. (Set "timed": false.)

Lodging only: it does NOT generate ground transport (the flights skill owns
airport/ground movement; adding it here would duplicate).

It does NOT touch any calendar. The model takes this JSON, shows the proposal,
and makes the calendar MCP calls.

Usage:
    python3 build_lodging_events.py --input stay.json [--config config.json] [--profile default]
    cat stay.json | python3 build_lodging_events.py

Input JSON shape:
{
  "config_profile": "default",                 # optional
  "reservations": [
    {
      "name": "Homewood Suites Columbus/OSU",   # the lodging detail / what to call it
      "city": "Columbus",                        # used for the title and the marker key
      "tz": "America/New_York",                  # IANA zone of the stay
      "checkin_date": "2026-07-02",
      "checkout_date": "2026-07-05",
      "timed": true,                             # true: hotel/airbnb (3 events). false: personal stay (1 event). default true
      "checkin_time": "16:00",                   # optional; default from config (only used when timed)
      "checkout_time": "11:00",                  # optional; default from config (only used when timed)
      "confirmation": "ABC123",                  # optional
      "loyalty": "Hilton Honors 9000...",        # optional
      "address": "123 Olentangy River Rd"        # optional; goes in location
    }
  ]
}

Output JSON: { "events": [...], "needs_input": [...], "warnings": [...],
               "expected_count": N, "markers": [...] }
The all-day "stay" event uses an EXCLUSIVE end date (check-out + 1 day) per the
Google Calendar convention so the bar covers check-in day through check-out day.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def slug(s):
    # NB: distinct from `slugify` below. `slug` builds an UPPERCASE, separator-less,
    # 24-char marker KEY (e.g. "SALTLAKECITY"); `slugify` builds a lowercase-hyphenated
    # user-locator slug (e.g. "summer-in-colorado"). Don't cross the wires: the Tier-3
    # user-named path must use `user_named_locator`/`slugify`, never `slug`.
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()[:24]

def lodging_marker(r):
    # Key on city + check-in date (you rarely start two stays in the same city
    # the same day). Fall back to the name if no city is given.
    key = slug(r.get("city")) or slug(r.get("name")) or "STAY"
    return f"[ttc:lodging:{key}:{r['checkin_date']}]"

def stay_title(r):
    # City first, so the "where am I" answer survives month-view truncation.
    name, city = r.get("name"), r.get("city")
    if city and name:
        return f"{city} \u2014 {name}"
    return city or name or "Lodging"

def validate_tz(tzname):
    try:
        ZoneInfo(tzname)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone '{tzname}'. Use a valid IANA name (e.g. 'America/New_York').")

def at(date_str, time_str):
    return f"{date_str}T{time_str}:00"

def add_days(date_str, n):
    return (datetime.fromisoformat(date_str).date() + timedelta(days=n)).isoformat()

def plus_30(hhmm):
    return (datetime.strptime(hhmm, "%H:%M") + timedelta(minutes=30)).strftime("%H:%M")

def build_body(r, marker):
    lines = []
    if r.get("confirmation"):
        lines.append(f"Confirmation: {r['confirmation']}")
    if r.get("loyalty"):
        lines.append(f"Loyalty: {r['loyalty']}")
    if r.get("address"):
        lines.append(f"Address: {r['address']}")
    lines.append(marker)
    return "\n".join(lines)

# ---------- booking identity + reconcile ----------
# Mirrored from the flights skill (ADR-002 D6: no shared core/ until the third
# skill; each SKILL.md stands alone). Domain here is "lodging"; the record locator
# is the reservation/confirmation number.

def normalize_locator(locator):
    """Canonicalize a raw confirmation number for the booking tag: strip all
    whitespace and uppercase. Applied to auto-derived confirmations; a locator
    resolved by the SKILL.md ladder (user-named slug, hybrid) arrives canonical."""
    return "".join(str(locator).split()).upper()

def canonical_locator(locator):
    """Canonical form of any resolved locator, so the tag we WRITE matches the tag
    we later SEARCH. A user-named `u-{slug}` is already canonical; anything else is a
    record locator and is normalized. Critical for the dominant lodging (Tier-2/3)
    path, where the locator is caller-supplied via `booking_locator`."""
    locator = str(locator).strip()
    return locator if locator.startswith("u-") else normalize_locator(locator)

def booking_tag(domain, locator):
    """Stable, domain-namespaced booking-scope tag (ADR-002 D1 / Resolution A).
    `[ttc:booking:{domain}:{locator}]` groups every event of one booking; the domain
    segment partitions each skill's reconcile search so a flight and a lodging
    booking that share a root locator never collide. Bracket-terminated."""
    return f"[ttc:booking:{domain}:{locator}]"

def slugify(text):
    """Lowercase ASCII slug for a user-named trip locator."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).strip().lower()).strip("-")

def user_named_locator(name):
    """Tier-3 locator from a user-supplied trip name (ADR-002 D3): `u-{slug}`. Raises
    on a name with no slug-able characters — an empty slug would collapse distinct
    unnamed trips onto the same `u-` tag, defeating collision-safety."""
    slug_val = slugify(name)
    if not slug_val:
        raise ValueError(
            f"Cannot build a trip locator from {name!r}: no letters or digits to "
            f"slug. Ask the user for a trip name with alphanumeric characters."
        )
    return f"u-{slug_val}"

def resolve_booking_locator(data, reservations):
    """The trip-level locator for the booking tag. An explicit `booking_locator`
    (injected by the SKILL.md ladder for the hybrid/user-named tiers, e.g. a stay
    anchored to the trip's flight PNR) wins; otherwise fall back to the confirmation
    number shared by the reservations (Tier 1). Returns None when no single locator
    is determinable — the skill then reconciles by per-stay marker only."""
    explicit = data.get("booking_locator")
    if explicit:
        return canonical_locator(explicit)
    # Normalize BEFORE de-duping, so the same confirmation in different case or
    # whitespace across reservations doesn't read as two distinct locators.
    confs = {normalize_locator(r["confirmation"]) for r in reservations if r.get("confirmation")}
    if len(confs) == 1:
        return next(iter(confs))
    return None

def plan_reconcile(new_events, existing):
    """Diff a freshly built event set against the booking's existing calendar events
    and return {"to_update", "to_create", "to_delete"} (ADR-002 D2/D4). `existing` is
    [{"marker", "event_id"}] gathered by a domain-scoped booking-tag search, so a
    delete candidate is provably an event of this booking that dropped out."""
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
    "proceed" | "skip_deletes" | "abort_run" (abort = write nothing). `deletes_allowed`
    /`stop` are retained for back-compat. `future_dated_only` intentionally does NOT
    gate deletes — removing a past cancelled event is desired."""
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
    """The lodging marker without any suffix: `[ttc:lodging:CITY:date]:in` ->
    `[ttc:lodging:CITY:date]`. Groups a stay's :stay/:in/:out events."""
    end = marker.find("]")
    return marker[:end + 1] if end != -1 else marker

def owns_marker(marker):
    """True if `marker` belongs to THIS skill's domain (lodging) — i.e. starts
    `[ttc:lodging:`. The legacy bridge matches by a `Confirmation:` line, which is not
    domain-scoped, so without this guard a lodging reconcile could adopt (and then
    delete-candidate) FLIGHT events. That is the expected Tier-2 path — a lodging stay
    anchored to the flight's PNR searches for that PNR and finds the flight's events —
    so this guard is what keeps the two skills' delete scopes disjoint."""
    return marker.startswith("[ttc:lodging:")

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
    """Split PNR/confirmation-in-body matches into (adopt, skip): adopt = the skill's
    own legacy events for this booking; skip = foreign (`event_type == 'fromGmail'`)
    matches to surface for confirmation rather than auto-adopt."""
    adopt, skip = [], []
    for ev in candidates:
        if not is_legacy_booking_event(ev.get("body", ""), locator):
            continue
        if not owns_marker(ev.get("marker", "")):
            continue  # foreign-domain event (e.g. the flight) sharing the locator
        if ev.get("event_type") == "fromGmail":
            skip.append(ev)
        else:
            adopt.append(ev)
    return adopt, skip

def gather_legacy_existing(calendar_events, locator):
    """Reconstruct a booking's existing-event set when no booking tag is present yet.
    For lodging every event body already carries the confirmation, so the base-marker
    gather mainly guards against partial matches. Returns (existing, skipped)."""
    adopt, skip = adopt_legacy_events(calendar_events, locator)
    bases = {base_marker(e["marker"]) for e in adopt}
    existing = [
        e for e in calendar_events
        if owns_marker(e.get("marker", ""))
        and base_marker(e["marker"]) in bases
        and e.get("event_type") != "fromGmail"
    ]
    return existing, skip


def build_events(data, profile):
    reservations = data["reservations"]
    targets = profile["default_targets"]
    default_in = profile.get("default_checkin_time", "16:00")
    default_out = profile.get("default_checkout_time", "11:00")

    booking_locator = resolve_booking_locator(data, reservations)
    tag = booking_tag("lodging", booking_locator) if booking_locator else None

    events, needs_input, warnings, markers = [], [], [], []

    for r in reservations:
        validate_tz(r["tz"])
        tz = r["tz"]
        title = stay_title(r)
        loc = r.get("address") or r.get("city") or r.get("name") or ""
        marker = lodging_marker(r)
        ci_date, co_date = r["checkin_date"], r["checkout_date"]
        timed = r.get("timed", True)
        if co_date < ci_date:
            warnings.append(f"{title}: check-out date {co_date} is before check-in {ci_date}.")
        body = build_body(r, marker)
        if tag:
            body = body + "\n" + tag

        # 1. All-day span (always). Exclusive end = check-out + 1.
        events.append({
            "kind": "stay",
            "title": title,
            "marker": marker + ":stay",
            "targets": targets,
            "write": {
                "summary": title,
                "location": loc,
                "description": body,
                "allDay": True,
                "startTime": f"{ci_date}T00:00:00",
                "endTime": f"{add_days(co_date, 1)}T00:00:00",
                "timeZone": tz,
            },
            "display": {"checkin_date": ci_date, "checkout_date": co_date, "timed": timed},
        })
        markers.append(marker + ":stay")

        # 2 & 3. Timed check-in / check-out — only for stays that have them.
        if timed:
            ci_time = r.get("checkin_time") or default_in
            co_time = r.get("checkout_time") or default_out
            if not r.get("checkin_time"):
                needs_input.append(f"{title}: check-in time not given; used default {default_in}.")
            if not r.get("checkout_time"):
                needs_input.append(f"{title}: check-out time not given; used default {default_out}.")
            name_for_action = r.get("name") or r.get("city") or "lodging"
            events.append({
                "kind": "checkin",
                "title": f"Check-in \u2014 {name_for_action}",
                "marker": marker + ":in",
                "targets": targets,
                "write": {
                    "summary": f"Check-in \u2014 {name_for_action}",
                    "location": loc, "description": body, "allDay": False,
                    "startTime": at(ci_date, ci_time), "endTime": at(ci_date, plus_30(ci_time)),
                    "timeZone": tz,
                },
            })
            events.append({
                "kind": "checkout",
                "title": f"Check-out \u2014 {name_for_action}",
                "marker": marker + ":out",
                "targets": targets,
                "write": {
                    "summary": f"Check-out \u2014 {name_for_action}",
                    "location": loc, "description": body, "allDay": False,
                    "startTime": at(co_date, co_time), "endTime": at(co_date, plus_30(co_time)),
                    "timeZone": tz,
                },
            })
            markers.extend([marker + ":in", marker + ":out"])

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
    """Tolerate the paste-blob grammar on an inline config: line 1 is the
    literal sentinel `# ttc-config v1`, the remainder is the exact config.json
    content. If the first line is the sentinel, strip it; otherwise return the
    text unchanged. Lets a consumer paste-blob be passed to --config-json
    verbatim."""
    first, _, rest = text.partition("\n")
    if first.strip() == CONFIG_SENTINEL:
        return rest
    return text

def flatten_profile(cfg, profile_name, skill="lodging", source="config"):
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


def load_profile(config_path, profile_name, skill="lodging"):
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
    ap.add_argument("--input", help="Path to reservation JSON (default: stdin)")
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
                         "update/create/delete actions under `plan`.")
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
