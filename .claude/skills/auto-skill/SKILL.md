---
name: auto-skill
description: >
  Project-wide skill router for Relay. Looks at every available skill, picks
  the best match for each weak area of the project, applies it, verifies the
  change, and logs the result. Use when the user says "auto skill",
  "auto-skill", "use every skill", "use the best skill for this", or asks for
  a full-project improvement pass.
---

# Auto Skill — Relay project router

## What this skill does

It turns the skill catalog into a work plan:

1. Inventory every available skill and mark each one as routed or skipped (with a reason).
2. Find weak areas in the project, highest risk first.
3. Apply the best skill for the top area.
4. Verify with the smallest check that covers the change.
5. Log the pass and commit one atomic change.

## Hard rules (win over any skill advice)

- `CONSTRAINTS.md` is the floor. Never skip, weaken, or delete a test or check to get green.
- Human approval is a hard gate. Money, carrier, equipment, and date checks stay deterministic in `backend/app/workflows/freight_rate_confirmation/rules.py`.
- Synthetic data only. Never write to a real TMS. Never send repo secrets, private files, or real freight documents to an external service without explicit user approval.
- Never install a third-party skill or package on your own. Skip any skill that failed its security audit. `find-skills` is search-only unless the user says yes.
- Do not touch global IDE config. `ide-skills-manager` is out of scope for this repo.
- Commit atomically with a conventional message; push only if the user asked.
- Ask the user before: deploy, hosted accounts, secrets, paid services, deleting data, or database resets outside tests.

## Step 1 — Inventory every skill

Read the skill list of the current session plus the project folders `.claude/skills/`, `.agents/skills/`, and `.freebuff/skills/`. For every skill, write one line: route or skip, and why. If a skill is new or unknown, read its description and decide. Do not rely on the table alone; the catalog can change.

### Routed by project area

| Area | Best skill | Fallback | Check |
| --- | --- | --- | --- |
| Triage and approval via `relay_mcp` | `relay-ratecon-triage` | `code-review-and-quality` | MCP smoke test; backend tests |
| Quality bar, constraints, CI checks | `constraint-driven-development` | `karpathy-guidelines` | Read `CONSTRAINTS.md`; no weakened checks |
| Every code change (default guardrail) | `karpathy-guidelines` | `constraint-driven-development` | Smallest covering check |
| FastAPI routes, contracts, module boundaries | `api-and-interface-design` | `architecture-blueprint-generator` | Backend tests |
| Security, auth, uploads, MCP, risky decisions | `doubt-driven-development` | `agent-shield` | `backend/tests/test_security.py`; agent-shield checklist |
| Agent files, skills, prompts, MCP config | `agent-shield` | `context-engineering` | Agent-shield checklist |
| Rules files, context layout, skills setup | `context-engineering` | `agent-shield` | Read files; no secrets |
| Failing test, build, or runtime bug | `debugging-and-error-recovery` | `code-review-and-quality` | Re-run the failing check |
| Multi-file changes | `incremental-implementation` | `planning-and-task-breakdown` | Check after every slice |
| Task bigger than one area | `planning-and-task-breakdown` | `incremental-implementation` | Plan matches checks |
| Review before merge or push | `code-review-and-quality` | `doubt-driven-development` | Full affected checks |
| UI and accessibility in `frontend/src` | `frontend-ui-engineering` | `frontend-design` | `npx tsc --noEmit`, `npm run lint` |
| New visual surface | `frontend-design` | `frontend-ui-engineering` | Same, plus `npm run build` |
| Real browser check of the desk | `browser-testing-with-devtools` | `browser-use` | Console clean; key flow works |
| CI, Docker, deploy config | `ci-cd-and-automation` | `git-workflow-and-versioning` | Workflow YAML parses; local commands pass |
| Logs, metrics, audit trail, worker | `observability-and-instrumentation` | `api-and-interface-design` | Backend tests |
| Slow endpoint, DB query, or page | `performance-optimization` | `frontend-ui-engineering` | Measure before and after |
| Upgrading deps or migrating the schema | `deprecation-and-migration` | `doubt-driven-development` | `pip check`, `npm audit`, full checks |
| README, ADRs, guides | `documentation-and-adrs` | `doc-coauthoring` | Every count and path matches source |
| Architecture overview refresh | `architecture-blueprint-generator` | `documentation-and-adrs` | Paths and symbols exist |
| Unknown or odd code before editing | `commit-archaeologist` | `code-review-and-quality` | Explain the reason first |
| Refactor after behavior is proven | `code-simplification` | `code-review-and-quality` | Full checks before and after |
| `LLM_PROVIDER=anthropic` path | `claude-api` | `api-and-interface-design` | Extractor and workflow tests |
| Commits and branches | `git-workflow-and-versioning` | `karpathy-guidelines` | Clean diff; atomic message |

### Only on explicit request

| Skill | Why it waits |
| --- | --- |
| `interview-me` | Needs a live user to answer questions |
| `internal-comms` | Drafts only; never send without approval |
| `find-skills` | Can search, but installs need a clear yes |
| `idea-refine` | For vague ideas, not finished work |
| `ponytail-audit` | Report-only over-engineering audit |
| `ponytail-debt` | Report-only debt ledger |
| `doc-coauthoring` | Long-form drafting; use `documentation-and-adrs` for routine doc updates |

### Skipped for this project

| Skill | Reason |
| --- | --- |
| `mongodb` | Data store is Postgres (SQLite in tests) |
| `nodejs-backend-patterns` | Backend is Python and FastAPI |
| `nodejs-express-server` | Backend is Python and FastAPI |
| `algorithmic-art` | No generative art in Relay |
| `brand-guidelines` | Relay has its own UI style |
| `hyperframes-cli` | No video work |
| `hyperframes-registry` | No video work |
| `template-skill` | Placeholder only |
| `ponytail-gain` | Generic scoreboard, not project work |
| `ide-skills-manager` | Changes global IDE config, outside this repo |

## Step 2 — Find gaps

Read `git status --short`, `CONSTRAINTS.md`, and `docs/AUTO_SKILL_LOG.md`. Use the Graphify MCP tools first when `graphify-out/graph.json` exists and has graph data. Run the fast baseline checks, or reuse results from the current session only if the code has not changed since.

Order gaps by risk:

1. Security and correctness: auth, uploads, MCP, approval, secrets, dependencies.
2. Failing checks or tests.
3. API and architecture consistency.
4. Frontend accessibility and responsiveness.
5. CI, deploy, and observability.
6. Docs drift: test counts, ADR counts, paths, eval reports.
7. Cleanup and simplification.

Skip any gap that is already closed. Do not invent work for a skill with no matching gap.

## Step 3 — Apply the best skill

- Pick one area for this pass. Use one primary skill and at most one fallback.
- Read the skill before you act: `cloud_read_skill` for account skills, `read_files` for project skills.
- Ask the lowest-cost model tier that fits. Use `flash_lite` or `flash` for scans and edits, and `pro` for security, concurrency, or multi-file architecture. Use the `freellmapi` MCP `ask_freellmapi` (`model: "auto"`) first for drafts and second opinions when it is up.
- For behavior changes, write the failing test first, then the smallest code that passes it.
- Keep the human approval gates, synthetic data, and offline test rules intact.

## Step 4 — Verify

Run the smallest check that covers the change:

- Backend: `cd backend && ../.venv/Scripts/python -m pytest -q`
- Frontend: `cd frontend && npx tsc --noEmit && npm run lint`
- UI or route changes: also `cd frontend && npm run build`
- Live desk changes: check the running app and the browser console.
- Docs only: check that counts, paths, and skill names match the source.

A check that passed before must pass after. On failure, switch to `debugging-and-error-recovery` and fix the cause.

## Step 5 — Log and commit

Add a new entry at the top of `docs/AUTO_SKILL_LOG.md`:

```markdown
## YYYY-MM-DD — Short title
- Area: <area> → skill: `<name>` (fallback: `<name>` or none)
- Gap: <what was weak>
- Change: <files and behavior>
- Check: <command and result>
- Next gap: <next item, or none>
```

Then make one atomic commit with a conventional message. Do not push unless the user asked.

## Step 6 — Continue or stop

If the user asked for a full sweep, repeat from Step 2 until the agreed scope is done. Otherwise stop after one verified pass and report: area, skill used, change, check result, and next gap. Stop and ask the user when a decision needs their input: deploy, accounts, secrets, paid services, or data deletion.

## Report to the user

Keep it short and plain:

1. What area was weak.
2. Which skill was used and why.
3. What changed.
4. What check ran and its result.
5. What gap is next.
