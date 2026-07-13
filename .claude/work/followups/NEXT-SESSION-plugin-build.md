# Next session: build the consumer-plugin distribution (autonomous loop)

Captured 2026-07-12 (session paused here by Michael). Everything below is ready to hand to a looping agent.

## State
- **Plan (loop-ready):** `.claude/work/plans/2026-07-12-001-feat-consumer-plugin-distribution-plan.md`
  — reviewed by 3 lenses (coherence/feasibility/adversarial), hardened for autonomous execution.
- **Architecture (settled):** `.claude/work/followups/consumer-plugin-distribution.md` (ADR-003 final,
  all sign-offs approved).
- **Shipped earlier this session:** trip-reconcile/delete (PR #3, merged + live-validated); config-setup
  interview (PR #4, merged); `v0.2.0-rc1` pre-release (will go stale — the plan retires the zip path).
- Repo is on `main`, clean apart from these `.claude/work/` docs.

## How to kick off the loop next session
Paste this as a `/goal` (or run `/loop /ce-work <plan>` self-paced). It's deliberately thin — the plan
carries the detail:

> Implement `.claude/work/plans/2026-07-12-001-feat-consumer-plugin-distribution-plan.md` to its
> Definition of Done. **Read the "Autonomous Execution & Loop Handoff" section first** — it defines the
> terminal condition (implement U1→U4 in dependency order, get every agent-checkable DoD gate green, open
> a PR, then STOP for the human checkpoints), the two **must-verify-first facts** (`${CLAUDE_PLUGIN_DATA}`
> existence/persistence; `userConfig` field types — resolve each before building the dependent unit, and
> STOP and surface if a fact is false rather than guessing), and the pre-PR gates (full pytest,
> `/run-audit-plugin`, `/run-scan-secrets`, the package.sh content assertion). Work each unit with its
> test scenarios and verification; branch first, never commit to `main`, open the PR but do not merge.
> Surface any genuine blocker instead of improvising.

## The human checkpoints (Michael's step AFTER the loop opens the PR)
1. Live install on Claude Code AND the consumer app (add `GruntworkAI/gruntwork-travel-skills` as a
   marketplace → install → skills appear).
2. A consumer-installed plugin skill can invoke the calendar connector and write an event.
3. `${CLAUDE_PLUGIN_DATA}` persists a written config across `/plugin update`.
4. Full real-confirmation → change reconcile flow on the **Incognito** calendar.

## Loose ends
- Delete or relabel the `v0.2.0-rc1` pre-release once the plugin install is live.
- Update the travel-skills memory notes (they reference the pre-restructure layout).
