# Plan 001 — Consumer-friendly config setup

**Date:** 2026-06-22
**Status:** Draft v4 — scope decided (2026-06-22): **v1 Google-only**; Outlook deferred to v2 bridges. Ready for prototype.
**Archetype:** Usable (optimize for installer/end-user experience)

> **Reframe from Dino's review:** Track A and Track B are **not two equal tracks** —
> they are a **primary (chat interview) and a fallback (HTML), producing an
> identical `config.json`.** Track A is the canonical setup; Track B is "the
> screen for when chat isn't the right tool" (Desktop, or the power user doing
> `auto_approve`). README and copy should organize by *runtime/who-am-I*, not as
> three equivalent doors. The Apple bar is set by the **edge states**, not the
> happy path.

## Problem

Non-technical users hit a wall at config setup. The single consequential,
error-prone field is the **dedicated calendar** (connector + exact calendar
name) — connectors match by exact name, so a typo means events silently land
nowhere. Everything else either has good defaults (flight/lodging knobs) or is
power-user-only (`auto_approve`, for unattended runtimes).

User chose **Both** delivery paths:
- **Track A (primary):** Apple-grade conversational first-run interview — the
  native medium; can read the user's live calendar list so they *pick* instead
  of *type*.
- **Track B (secondary):** a single offline `config-builder.html` — a real
  visual screen; also the friendlier home for the power-user `auto_approve`
  setup.

## Scope decision (2026-06-22) — v1 is Google-only

The built-in/hosted **Microsoft 365 connector is read-only** (confirmed by
Michael), so it cannot create events. Rather than force a write-capable Outlook
path into v1, we scope:

**v1 — Google only.** Direct connector writes to a personal (and optionally a
second/"work") **Google** calendar. The consumer setup paths offer Google only;
no Outlook connector promise is made anywhere. The config *schema* keeps the
per-target `connector` field (so v2 slots in without migration), but every v1
target resolves to Google.

**v2 — Outlook bridges** (do not build now; captured in "v2 backlog" below):
- (a) **Subscribe to the Google calendar from Outlook** — docs/instructions for
  adding the gcal as a subscribed calendar in Outlook (read-only mirror; no
  connector write needed).
- (b) **Add an invitee to some/all events** — write to Google as today, but add
  the Outlook user as an invitee so Google emails them an invite that lands in
  their Outlook calendar. Per-event or whole-itinerary opt-in.
- (c) **Generate & download `.ics`** — for an entire itinerary ("full block") as
  one file, or one `.ics` per event. `UID` = the existing idempotency marker.

This keeps the v1 promise truthful (no write that silently fails) and ships the
consumer story now.

## Design principles (the Apple lens)

1. **One decision per screen / one question at a time.** Already partly honored.
2. **Lead with the consequential, trust-establishing decision** (the calendar),
   not home airports.
3. **Don't make them type the calendar name — show their calendars, let them
   pick.** (#1 failure-mode killer; only Track A can do this.)
4. **Defaults that just work.** Offer the standard set; only ask on opt-in.
5. **Hide power-user controls.** `auto_approve` never appears in the consumer
   flow (Track A); in Track B it lives behind an "Advanced / unattended"
   disclosure, collapsed by default.
6. **Make safety legible.** The dedicated-calendar guarantee ("we only ever add
   to this one calendar — never create or delete others") is a visible promise,
   not fine print.

## Track A — Conversational interview upgrade

**File:** `flights-to-calendar/SKILL.md` step `0a` (canonical interview;
`lodging-to-calendar/SKILL.md:54-58` already points at it as "the shared
first-run interview" — keep that pointer, do not duplicate text).

**Flow ordering (S1 — split the calendar into distinct beats):**
1. **Promise first** — one calm sentence before any question (the guarantee, see
   "Trust copy" below).
2. **Connector** (Google / Outlook). *Auto-detect:* if only one connector is
   authorized at runtime, state it and let the user correct — don't ask (N2).
3. **Pick the calendar** — the consequential beat (list-and-pick, below).
4. **Read-back verify** — echo the resolved calendar before continuing.
5. **Demote the rest** — targets → home airport(s) → home label → defaults
   (offered-not-asked), one question at a time, *after* the calendar.

**List-and-pick mechanic + its required states (M1 — must specify all four):**
- **Happy (1+ calendars):** numbered pick-list; recommend a "Travel"-named one
  if present, else recommend creating a dedicated one.
- **No dedicated calendar yet (the COMMON first-run state — not an error):**
  do **not** dead-end and do **not** silently fall back to a primary calendar
  (honors the step-0 "never fall back silently" invariant). *Escort* the user:
  "I don't see a calendar set aside for travel. The cleanest setup is a
  dedicated one — here's the 20-second way to make one in Google/Outlook, then
  say 'done' and I'll re-scan." Skill still never creates it.
- **Zero calendars / connector not authorized:** distinguish *not connected*
  (→ point at README step 2, connector auth) from *connected but empty*
  (→ fall through to the create-one escort).
- **Runtime can't list calendars:** degrade to typed entry (Track-B style) but
  keep the first-write read-back as the backstop. Don't assume every runtime's
  calendar tool exposes a list op (→ runtime-capability handoff, below).

**Duplicate / ambiguous names (M2 — RESOLVED by Archer, ADR-001 below).**
Schema: `connector` + `calendar_name` **required** (name = the portable
identity); optional skill-managed `calendar_ref { id, captured_by, captured_at,
account_hint }` captured silently on first successful resolve. The id is a
**per-connector cache/disambiguator, never the portable key** (ids aren't
portable across connectors/runtimes). Backward-compatible superset of name-only
configs — no migration, no version bump. `config.example.json` stays name-only
(HTML builder + hand-editors can't know an id); `calendar_ref` is documented as
skill-filled. Disambiguation becomes a **one-time explicit pick, then permanently
resolved by id**; renames self-heal (resolve by id, refresh stored name).

**Write-time resolution ladder (goes in step 0 of both SKILL.md):**
1. List calendars on `connector`. If listing unavailable → name-trust path
   (step 5) with forced first-write read-back.
2. If `calendar_ref` present AND `captured_by == connector`: match by id →
   (a) id+name match = fast path; (b) id matches, name differs = renamed, use id
   + refresh name; (c) id not found → fall through.
3. Else match by exact `calendar_name`: (a) exactly one → resolve + capture
   `calendar_ref`; (b) >1 → **ambiguous, do not write**, disambiguate via
   `account_hint` then persist id; (c) zero → **no-calendar escort, never silent
   fallback**.
4. Persist refreshed `calendar_ref` (filesystem runtimes) for the fast path next
   run.
5. Name-trust path (listing genuinely unavailable): trust the name, but first
   write must do the post-write reconcile read-back as backstop.

**First successful write = the trust payoff (M4):** on the first write of a new
install, close the loop human-visibly: "Done. 10 events are on your Google
'Travel' calendar. Open your calendar to see them; if anything's off, tell me
and I'll fix it in place — I won't create duplicates." Confirms success, tells
them *where to look*, and restates idempotency. (Add to step 0a/step 4.)

**Persistence (M3 — Desktop cliff, see Track B):** filesystem runtimes persist
`config.json` automatically. On Desktop, Track A **hands off to Track B** rather
than dumping JSON: "I can't save settings on Desktop directly. Open
`config-builder.html` (in the folder you unzipped), fill it in, and drop the
downloaded `config.json` next to the skills."

Constraint: `core/` stays empty (rule of three) — interview text stays in the
flights SKILL.md; no shared-spine extraction yet.

## Runtime capability verdict (Max) — the picker is progressive enhancement

Calendar enumeration is **connector-defined, not uniformly available.** List-and-pick
is an *enhancement*, not a guarantee; for Outlook and most self-hosted setups the
typed-name fallback is the **primary** path.

| Connector | List calendars? | Notes |
|-----------|-----------------|-------|
| **Google** (hosted) | ✅ confirmed (`list_calendars`) | returns stable id (email-like) + name |
| **Microsoft 365 / Outlook** (hosted) | ⚠️ unconfirmed (only `outlook_calendar_search` / availability verbs seen) | assume fallback; detect at runtime |
| **Self-hosted (OpenClaw/ZeroClaw)** | depends on installed MCP server | discover by *shape*, never by name |

**Three-state degradation contract (must be explicit in SKILL.md):**
- **Can list + calendars exist** → show picker, persist chosen id+name+connector.
- **Can list + zero calendars** → escort to create a dedicated one (skill never
  creates); do *not* fall back to typed name.
- **Can't list** (no enumeration tool discovered, or it errors) → typed name +
  **verify-on-first-write** (probe via the search/reconcile tool we already
  require; a typo fails *loudly on event #1*, then self-heals into the id path).
- **Detection rule:** "can't list" is a *tool-availability* fact; "no calendars"
  is a *tool-result* fact. **Never infer "no calendars" from absence of the tool.**

**Discover-by-shape procedure (write once, reference from steps 0a/0/4):** identify
calendar tools by capability shape — a *create* tool, a *list-events/search* tool
(required for reconcile/idempotency), and an *optional* *list-calendars* tool —
matching on name substring + input schema, not the full `mcp__claude_ai_*` string.
Re-run discovery per session; **persist calendar ids (durable data), never tool
names (ephemeral runtime wiring).**

> ✅ **RESOLVED by scope decision (2026-06-22):** the hosted M365 connector is
> read-only — confirmed. **v1 is Google-only**; we make no Outlook write promise.
> Outlook reaches the user via v2 bridges (subscribe / invitee / `.ics`). The
> discover-by-shape *create-tool* check still applies for Google targets and is
> the latent hook v2(b)/(c) builds on.

## Track B — `config-builder.html`

**New file:** `config-builder.html` at repo root. Single self-contained file
(inline CSS + vanilla JS, no build step, works offline via `file://` —
mirrors the viewer-substrate ethos used elsewhere). Produces `config.json` via
copy-to-clipboard **and** download.

Captures, in Apple-styled sections:
- Connector — **v1: Google only** (no segmented control; or Google preselected
  with Outlook shown as "coming in v2" and disabled). The schema still writes
  `"connector": "google"` per target so v2 can add Outlook without migration.
- Calendar name — text input. Mitigations for the can't-list weakness (S3),
  best-first:
  1. **Reframe as a draft, not the last line of defense.** Track B's output
     says, on screen and in a comment: "On your first trip, the skill checks
     this calendar exists before writing — if the name's off, it'll tell you
     then." Track A's first-run read-back (M1) is the real verification.
  2. **Echo-and-confirm:** after typing, re-display styled as a calendar entry
     ("You'll write to: 📅 Travel · Google") with a checkbox "I've confirmed
     this matches my calendar exactly (capitalization included)."
  3. **Paste, don't type:** "Tip: copy the calendar's name from your calendar
     app and paste it here to avoid typos."
- Targets — personal only, or add work (name + connector).
- Home label, home airports (flights).
- Check-in / check-out (lodging) — under "Advanced," sensible defaults shown.
- **Advanced / unattended (collapsed):** the full `auto_approve` block with
  inline explanations of each guardrail. Disabled by default.
- **Visible validation (N3):** a green "✓ Looks good" gate before copy/download
  enable — never let a malformed config copy silently.
- **"Why a separate calendar?" expander (N4)** rather than an inline paragraph —
  keeps the screen calm.
- **Where the file goes (M3):** the download step states the exact location
  ("save next to README.md, in the folder you unzipped"), not just "download
  config.json."

Supporting changes:
- `scripts/package.sh` — add `"config-builder.html"` to the `include=()`
  allowlist so it ships in the zip.
- `README.md` step 4 — **reframe by runtime, not "third option" (S5):**
  - Filesystem (Code / OpenClaw) → just start a skill; it interviews you
    (Track A) and saves automatically.
  - Desktop → use `config-builder.html` (Track B), or let the skill interview
    you and save the file it gives you.
  - Power user / unattended → Track B's Advanced section for `auto_approve`.

## Trust copy (the guarantee, calibrated per track — S2)
- **Track A:** one calm sentence at the very top, then never repeat in full —
  *"Two things I'll never do: create or delete a calendar. I only write to the
  one calendar you pick, and you approve every batch before it's added."* A short
  "(writing only to 'Travel', as promised)" at the write step suffices.
- **Track B:** a quiet, persistent footer under the calendar-name field —
  typographically *calm* (secondary text, a small lock/shield glyph at most). Not
  a modal, not a banner. Shouting a safety promise undermines it.
- **Scope it honestly:** the promise covers *no create/delete of calendars*. It
  does **not** promise no collisions with other writers inside the named calendar
  (Known Limitation). Don't let copy imply more safety than exists.
- **Drop the jargon (N1):** "bounds blast radius" stays in dev docs only. User
  copy: *"A separate calendar just for travel keeps these events tidy and easy to
  hide, and means the skill can never touch your other events."*
- **Editing later (N5):** one-liner in both — Track A: "say 'reconfigure my
  travel calendar'"; Track B: "re-open this page and re-download."

## Out of scope (v1)
- **Any Outlook/M365 write path** — deferred to v2 (see backlog). v1 makes no
  Outlook promise.
- Live calendar listing inside the HTML (no connector access — Track A owns
  that capability).
- Any change to the write-path, idempotency, or `auto_approve` enforcement
  (already correct and verified 2026-06-22).
- `core/` extraction (gated on the third skill).

## v2 backlog — Outlook bridges (do not build now)
Captured from the 2026-06-22 scope decision so it isn't lost. Each is a separate
unit needing its own plan:
- **v2(a) Subscribe gcal from Outlook** — instructions/docs to add the Google
  calendar as a subscribed (read-only) calendar in Outlook. No code in the write
  path; pure documentation + possibly surfacing the calendar's subscribe URL.
- **v2(b) Add invitee(s)** — extend the Google write to optionally add an Outlook
  user as an event invitee (Google emails the invite → lands in their Outlook).
  Per-event or whole-itinerary opt-in; respects propose-before-write. Builds on
  the discover-by-shape create-tool hook.
- **v2(c) Generate & download `.ics`** — deterministic Python emitter (fits the
  existing `scripts/` builders). One file for a full itinerary ("block") or one
  per event; `UID` = the existing hidden idempotency marker; set `SEQUENCE` for
  updates. Note the known re-import duplicate behavior in some clients.

## Acceptance criteria
1. A non-technical user can complete setup without typing a calendar name
   (Track A) — picks from a listed set.
2. The dedicated-calendar guarantee is stated up front in both tracks.
3. `auto_approve` is invisible in the consumer paths; reachable only via Track
   B's collapsed Advanced section.
4. `config-builder.html` produces a `config.json` that validates against
   `config.example.json`'s shape and round-trips through both builders' merge
   logic.
5. `package.sh` ships the HTML; built zip's printed file list includes it and
   still excludes dev/personal data.
6. README step 4 documents the paths **organized by runtime** (S5).
7. **(M3)** A Desktop user completes setup once and is **not** re-interviewed
   next session.
8. **(M1)** Track A handles no-dedicated-calendar by escorting the user to
   create one and re-scanning — it never dead-ends or silently falls back to a
   primary calendar.

## Review gate
- **Dino (UX/product):** ✅ reviewed 2026-06-22 — folded into v2.
- **Archer (M2 config schema):** ✅ resolved 2026-06-22 — ADR-001 (id-optional,
  name-required, `calendar_ref` provenance + resolution ladder). Write ADR to
  `docs/` when code lands.
- **Max (runtime capability):** ✅ resolved 2026-06-22 — picker is progressive
  enhancement; three-state degradation; discover-by-shape; **M365 read-only risk
  flagged (open decision).**
- **Still open:**
  - **M365 write-capability** — verify hosted connector can create events; decide
    degrade behavior (Paloma probe; possibly Max/Adam on connector options).
  - **ce-doc-review** / **Ripley:** tighten SKILL.md interview prose once drafted.
  - **Paloma:** implement the resolution ladder in step 0 of both SKILL.md + the
    `build_*.py` merge tolerating `calendar_ref` absent.
- HTML prototype lands in `.claude/work/plans/prototypes/01-config-builder/`
  before it becomes the shipped `config-builder.html`.

## Risks
- **✅ M365 read-only — RESOLVED by scope.** v1 Google-only; Outlook via v2
  bridges. No write that silently fails. **Action item carried to v1:** audit the
  existing README/SKILL.md copy and `config.example.json` for any lingering
  "Outlook for work" promise and remove/reword it (the `work: outlook` example in
  `config.example.json` should become a Google example for v1).
- **Connector calendar-listing variance.** Picker is progressive enhancement;
  discover tools by shape, degrade per the three-state contract. Google ✅,
  Outlook list ⚠️ unconfirmed, self-hosted varies.
- **Desktop persistence.** Track A hands off to Track B on Desktop (M3); the
  HTML builder is the *better* Desktop path — say so in README.
- **Two producers of the config shape** (interview + HTML). `config.example.json`
  stays canonical and name-only; `calendar_ref` is skill-filled, never
  hand-authored.
