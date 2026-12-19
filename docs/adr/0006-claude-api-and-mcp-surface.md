# ADR 0006 — Claude Messages API adapter and MCP server surface

- Status: accepted
- Date: 2026-12-18

## Context

Relay originally shipped with an OpenAI-compatible `freellmapi` adapter and a deterministic `offline-parser` fallback. While that keeps the local demo at zero marginal cost, Forward Deployed Engineering deployments on the Anthropic stack require native support for Claude's Messages API (`POST /v1/messages`) and Model Context Protocol (MCP) tooling without breaking offline or zero-cost modes.

## Decision

- Add `LLM_PROVIDER=anthropic` in `backend/app/workflows/freight_rate_confirmation/extractor.py` and `prompt.py` using `httpx` (zero new dependencies):
  - **Prompt Caching**: place the frozen system instructions and 24-field specification in `system` with `cache_control: {"type": "ephemeral"}` and isolate the volatile `<document>` payload in the `user` message.
  - **Structured Outputs**: use `output_config.format` (`type: "json_schema"`) for the 24 canonical fields.
  - **Adaptive Thinking**: support `LLM_THINKING=adaptive` and `LLM_EFFORT` for `claude-opus-4-7` / `claude-sonnet-4-6`, omitting `temperature` on `claude-opus-4-7`.
- Add `backend/app/mcp_server.py` (`relay_mcp`, stdio JSON-RPC 2.0) exposing 6 tools (`relay_list_documents`, `relay_get_document`, `relay_validate_rate_confirmation`, `relay_patch_document_fields`, `relay_approve_document`, `relay_get_operations_summary`), 2 resources, and 1 triage prompt, plus `.claude/skills/relay-ratecon-triage/SKILL.md`.
- Preserve `freellmapi` and `heuristic` (`offline-parser`) as zero-cost defaults.

## Consequences

- Switching between zero-cost local models and Claude Opus 4.7 / Sonnet 4.6 is an environment-variable change.
- Claude Code, Claude Desktop, and other MCP clients can inspect queues, pre-validate rate confirmations, and triage exceptions while still being blocked by `rules.py` on any unresolved money or load-record mismatch.
