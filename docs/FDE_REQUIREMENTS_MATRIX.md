# Anthropic Forward Deployed Engineer (Applied AI) — Requirements Matrix

This matrix maps the core requirements of Anthropic's **Forward Deployed Engineer, Applied AI** role to concrete, verified artifacts in **Relay**.

| Role Requirement | How Relay Demonstrates It | Exact File / Artifact |
| --- | --- | --- |
| **Python + TypeScript full-stack production engineering** | Python 3.13 + FastAPI + SQLAlchemy 2 + Postgres 17 backend; Next.js 15 + React 19 + TypeScript + Tailwind v4 frontend | `backend/app/main.py`, `frontend/src/app/` |
| **Claude Messages API (`POST /v1/messages`)** | Native `anthropic` provider with `cache_control` prompt caching, `output_config.format` JSON-schema structured outputs, and `claude-opus-4-7` adaptive thinking | `backend/app/workflows/freight_rate_confirmation/extractor.py`, `prompt.py` |
| **Model Context Protocol (MCP) server** | `relay_mcp` stdio JSON-RPC 2.0 server with 6 annotated tools, 2 resources, and 1 triage prompt | `backend/app/mcp_server.py`, `.mcp.json.example` |
| **Agent Skills & Reusable Workflows** | Packaged vertical workflow pack (`fr-ratecon-v1`) + Claude Agent Skill SOP for operator triage + project-wide auto-skill router | `backend/app/workflows/freight_rate_confirmation/`, `.claude/skills/relay-ratecon-triage/SKILL.md`, `.claude/skills/auto-skill/SKILL.md` |
| **Safety, Guardrails & Prompt-Injection Defense** | Untrusted `<document>` isolation, `UNTRUSTED_CONTENT` detection, deterministic money/date/TMS rules, human approval hard gate | `backend/app/workflows/freight_rate_confirmation/rules.py`, `services.py` |
| **Evaluation Frameworks & Honest Failure Reporting** | 40-case synthetic eval set (`24 dev / 16 holdout`), CLI runner, slice breakdown, in-product Eval Lab, and root-cause failure report | `backend/app/evals/runner.py`, `evals/dataset.jsonl`, `docs/FAILURE_REPORT.md` |
| **Enterprise Deployment, CI & Quality Gates** | Multi-service Docker Compose (Postgres 17 + backend + frontend), GitHub Actions CI, free Render blueprint, agent rules file, and written `CONSTRAINTS.md` | `docker-compose.yml`, `.github/workflows/ci.yml`, `render.yaml`, `AGENTS.md`, `CONSTRAINTS.md` |
| **Customer Stewardship & Architecture Decisions** | Discovery log, 3-minute demo script, runbook, case study, and 6 ADRs | `docs/DISCOVERY_LOG.md`, `docs/DEMO_SCRIPT.md`, `docs/CASE_STUDY.md`, `docs/adr/` |
