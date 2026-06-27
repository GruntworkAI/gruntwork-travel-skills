# Track A draft — rewritten `flights-to-calendar/SKILL.md` step 0a

Companion to `2026-06-22-001-feat-consumer-config-setup-plan.md`. This is the
**proposed replacement** for the current step 0a interview (v1, Google-only).
Not yet applied to the live SKILL.md — pending review (Ripley prose pass) and the
step-0 resolution-ladder implementation (Paloma) it depends on.

Lodging's step 0a still just points here ("run the shared first-run interview");
no change needed there.

---

### 0a. First run: set up config if it's missing or unconfigured

Before anything else, check whether this install is configured. Treat the profile
as **unconfigured** if any of these hold: `config.json` does not exist; a
`calendar_name` still contains `REPLACE_ME`; or `home_airports` is empty. (A fresh
clone ships only `config.example.json`; `config.json` is gitignored.)

If unconfigured, run a short setup interview before parsing any itinerary. Keep it
to **one question at a time**, lead with the calendar (the one consequential
choice), and let good defaults stand for the rest. The config lives at the **repo
root** (`gruntwork-travel-skills/config.json`): a `shared` section (calendars,
targets, home) used by every skill, plus a per-skill `flights` section. The
interview fills both.

**Open with a one-line orientation, then the promise.** Most users land here right
after installing and invoking the skill — but don't assume. Say what this is and
why setup is running:

> "Quick one-time setup — about a minute. This skill turns one travel confirmation
> into a whole *set* of clean calendar events — not just the flight itself, but the
> gruntwork around it: your ride to the airport, terminal time, layovers, and
> getting home. First I need to know which calendar to use and a little about how
> you travel."

Then the promise:

> "Two things I'll never do: create or delete a calendar. I only write to the one
> calendar you pick, and you approve every batch before it's added."

**1. Pick the travel calendar (the choice that matters).** This skill writes to
**Google Calendar** (Outlook isn't supported yet — see the README for the planned
bridges). Don't make the user type a name if you can avoid it:

- **List their calendars and let them pick.** Use the discover-calendar-tools
  procedure (step 0) to find a *list-calendars* tool. If present, show their
  Google calendars as a short numbered list and ask which to use. Recommend a
  dedicated "Travel" calendar if one exists; otherwise recommend making one.
- On pick, **capture the calendar's id alongside its name** (`calendar_ref`, see
  step 0) so future runs resolve unambiguously even if two calendars share a name.
- **Read it back:** "Got it — I'll write only to 'Travel' (Google)."

Handle these states explicitly — do not improvise:
- **No dedicated travel calendar yet** (the *common* first-run case, not an
  error): don't dead-end. "I don't see a calendar set aside for travel. The
  cleanest setup is a separate one — make an empty calendar called 'Travel' in
  Google Calendar (about 20 seconds), then say 'done' and I'll re-scan." The skill
  still never creates it.
- **No calendars / connector not authorized:** if the calendar connector isn't
  connected, point the user at README step 2 (authorize Google Calendar in
  Claude), then re-scan.
- **Can't list calendars in this runtime** (no list tool found): fall back to
  asking for the calendar name typed exactly, and rely on the first-write
  verification in step 0 to catch a typo. ("Can't list" = no list tool exists;
  "no calendars" = a list tool returned empty. Never infer one from the other.)

**2. Targets (optional).** Personal only, or also a second calendar? If a second,
list-and-pick it the same way and set `default_targets`. (v1: both must be Google.)

**3. Home airport(s).** "Which airport(s) do you fly home to?" Accept one (`LAX`)
or several for a metro (`LAX BUR SNA LGB`). These let a trip that *ends* at one of
them default its final destination to home.

**4. Name for home.** What home is called in event titles, e.g. "Uber to Home"
(default `Home`; most people keep it).

**5. Defaults.** Offer the standard set (90-min airport cushion, 60-min ride,
30-min deplane, Uber) and only ask for changes if they want them.

Then **write `config.json`** from these answers (start from `config.example.json`'s
shape). Put calendars, targets, and home label in `shared`; put home airports and
the ride/cushion knobs in `flights`. **Persistence:** filesystem runtimes
(OpenClaw / ZeroClaw, Claude Code) save the file directly. In **Claude Desktop**
there is no filesystem — rather than dumping JSON at the user, hand off to the
config builder: "I can't save settings on Desktop directly. Open
`config-builder.html` (in the folder you unzipped), fill it in, and drop the
downloaded `config.json` next to the skills." (To change settings later, the user
can just ask to reconfigure, or re-run the builder.)

After config exists, continue to step 0.

---

## What changed vs. the current step 0a (for review)

| Change | Why | Source |
|--------|-----|--------|
| **Leads with the promise + calendar**, demotes airports/label to #3–#4 | Calendar is the consequential, trust-establishing choice | Dino S1 |
| **List-and-pick** instead of "type the name" | Kills the #1 silent-failure mode (typo → events nowhere) | Dino + Max |
| **Four explicit states** (happy / no-cal escort / unauthorized / can't-list) | Apple bar is the edge states; "no calendar yet" is the *common* first run | Dino M1 |
| **Captures `calendar_ref` (id)** on pick | Disambiguates duplicate names; renames self-heal | Archer ADR-001 |
| **Google-only**, Outlook explicitly deferred | Hosted M365 connector is read-only | Scope decision |
| **Desktop hands off to Track B** instead of dumping JSON | The worst current moment; builder is the better Desktop path | Dino M3 |
| **Dropped "bounds blast radius"** jargon; plain-language promise | Consumer copy | Dino N1 |
| "Home label" → **"Name for home"** with example | Was opaque microcopy | prototype review |

## Dependencies before this ships
- **Step 0 (Paloma):** add the discover-calendar-tools procedure + the write-time
  resolution ladder this interview references; `build_events.py` merge must
  tolerate `calendar_ref` absent.
- **First-successful-write confirmation (M4):** lands in step 4, not here.
- **Prose pass:** Ripley / ce-doc-review before PR.
