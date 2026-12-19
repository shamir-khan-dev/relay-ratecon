# Auto Skill Log

One entry per Auto Skill pass. New entries go on top.

## 2026-12-19 — Build the auto-skill router
- Area: agent setup → skill: `context-engineering` (fallback: `agent-shield`)
- Gap: no skill existed to scan the catalog and route the best skill to each project area.
- Catalog: 42 session skills reviewed and given a route, conditional, or skip reason; `auto-skill` added as the router.
- Change: added `.claude/skills/auto-skill/SKILL.md` and this log; added README pointers.
- Check: every skill name in the router matches the session catalog; agent-shield checklist passes (no secrets, no shell interpolation of untrusted text, no external data flow, prompt-injection rule kept); docs-only change, so no code test run.
- Next gap: no root rules file (`CLAUDE.md` or `AGENTS.md`) exists for agents that do not read the client-level rules.
